"""Run the real launcher offline against tiny .rad fixtures, a fake Podman and a fake curl."""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PROFILES = json.loads((REPO / "serve/companion/profiles.json").read_text())["profiles"]
WAVE3 = dict(line.split("=", 1) for line in (REPO / "container/wave3/version.sh").read_text().splitlines()
             if line.startswith("WAVE3_"))

PODMAN = r"""
case "$1" in
    info) echo crun ;;
    image) [[ $* == *localhost/* ]] && tree=$LOCAL_TREE || tree=$PULLED_TREE
        # Like Podman, fail for an image that isn't here. The published one arrives with the pull.
        [[ $* == *localhost/* || -e $HOME/pulled ]] || exit 125
        [[ $tree ]] || exit 125
        echo "$tree" ;;
    pull) touch "$HOME/pulled" ;;
    inspect) printf '%064d %s ["radiance"]\n' 1 "${OWNER:-1}" ;;
    run) if [[ " $* " == *" --check "* ]]; then exit "${CHECK_RC:-0}"; fi
         printf '%064d\n' 2 ;;
esac
"""

CURL = r"""
case "$*" in
    */metrics*) printf 'radiance:kv_cache_max_tokens{model_name="%s",engine="0"} %s\n' "$EXPECTED" "${CACHE:-524288}" ;;
    */health*) printf '{"status":"ok","models":{"%s":"resident"}}' "${RESIDENT:-$EXPECTED}" ;;
    */v1/model) printf '{"id":"%s"}' "$EXPECTED" ;;
    */v1/models*) printf '{"data":[{"id":"%s"},{"id":"exl3-local"},{"id":"%s:edited"}]}' "${SERVED:-$EXPECTED}" "${VARIANT:-$EXPECTED}" ;;
    *huggingface.co/*)
        while [[ $# -gt 0 && $1 != -o && $1 != --output ]]; do shift; done
        printf %s "${PAYLOAD:-$MODEL}" > "$2" ;;
    *) exit 1 ;;
esac
"""


class RadianceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, body in (("podman", PODMAN), ("curl", CURL), ("sleep", "")):
            exe = self.root / name
            exe.write_text(f'#!/bin/bash\necho "{name} $*" >> "$HOME/calls"\n' + body)
            exe.chmod(0o755)

        # Substitute ordinary files for the render nodes, and tiny known payloads for the downloads.
        container = shutil.copytree(REPO / "container", self.root / "container")
        (self.root / "setup").mkdir()
        shutil.copy(REPO / "setup/gpu_check.sh", self.root / "setup")
        (self.root / "serve/templates").mkdir(parents=True)
        shutil.copy(REPO / "serve/templates/LICENSE.nemochonk-mistral5", self.root / "serve/templates")
        shutil.copytree(REPO / "serve/ablation", self.root / "serve/ablation", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "dri").mkdir()
        (self.root / "dri/renderD128").touch()
        (self.root / "kfd").touch()
        node = self.root / "sys/class/kfd/kfd/topology/nodes/1"
        node.mkdir(parents=True)
        (node / "properties").write_text("gfx_target_version 120001\ndrm_render_minor 129\n")
        self.used = self.root / "sys/class/drm/renderD129/device/mem_info_vram_used"
        self.used.parent.mkdir(parents=True)
        self.used.write_text(f"{2048 << 20}\n")
        run = container / "run.sh"
        run.write_text(run.read_text().replace("/dev/kfd", "./kfd").replace("/dev/dri", "./dri").replace("/sys/class/kfd", "./sys/class/kfd")
                       .replace("/sys/class/drm", "./sys/class/drm"))
        script = container / "radiance.sh"
        source = script.read_text()
        self.files = {}
        self.expected = {}
        for profile in PROFILES:
            if profile.get("backend") != "radiance":
                continue
            name = profile["env"]["MODEL"]
            self.expected[name] = profile["served_model"]
            artifact, = profile["files"]
            pin, sha = artifact["marker"].split()
            weights = name.removesuffix("-wave3")
            digest = hashlib.sha256(weights.encode()).hexdigest()
            source = source.replace(str(artifact["bytes"]), str(len(weights))).replace(sha, digest)
            self.files[name] = (self.root / "models" / artifact["dir"] / artifact["needs"][0], pin, digest)
        # The Glimmer adapter files also arrive as the fake curl's payload.
        for sha in re.findall(r"^([0-9a-f]{64}) adapter_", source, re.M):
            source = source.replace(sha, hashlib.sha256(b"radiance-glimmer").hexdigest())
        script.write_text(source)

    def launch(self, action="serve", model="radiance-iq4r", *, ok=True, **env):
        calls = self.root / "calls"
        calls.write_text("")
        (self.root / "pulled").unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", "container/run.sh", action], cwd=self.root, text=True, capture_output=True, timeout=10,
            env={"PATH": f"{self.root}:/usr/bin:/bin", "HOME": str(self.root), "CT": "podman", "MODEL": model,
                 "MODELS": str(self.root / "models"), "PORT": "18296", "EXPECTED": self.expected[model],
                 "PAYLOAD": model.removesuffix("-wave3"), "LOCAL_TREE": "", "PULLED_TREE": WAVE3["WAVE3_TREE"], **env},
        )
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr + calls.read_text())
        return calls.read_text()

    def mounted_config(self, calls):
        run = next(line for line in calls.splitlines() if line.startswith("podman run -d "))
        return Path(re.search(r"-v (\S+):/radiance.yaml:ro", run)[1]).read_text()

    def test_9060_xt_gets_its_own_image(self):
        node = self.root / "sys/class/kfd/kfd/topology/nodes/1/properties"
        node.write_text("gfx_target_version 120000\ndrm_render_minor 129\n")
        total = self.used.with_name("mem_info_vram_total")
        total.write_text(f"{16304 << 20}\n")
        wave3 = self.root / "container/wave3/version.sh"
        wave3.write_text(re.sub("(?m)^WAVE3_DIGEST_GFX1200=.*", "WAVE3_DIGEST_GFX1200=sha256:9060", wave3.read_text()))
        calls = self.launch(model="radiance-glimmer-wave3")
        self.assertRegex(calls, "podman run -d .*@sha256:9060 ")
        self.assertNotIn(WAVE3["WAVE3_DIGEST"], calls)
        # Stock Radiance is one image for both chips
        self.assertRegex(self.launch(), "podman run -d .*stilldeadcode/radiance@")
        total.write_text(f"{8176 << 20}\n")
        self.assertNotIn("podman run", self.launch(ok=False))
        # Next to a 16 GB RX 9070 XT, that card is the one to use
        other = node.parents[1] / "2/properties"
        other.parent.mkdir()
        other.write_text("gfx_target_version 120001\ndrm_render_minor 130\nunique_id 255\n")
        big = self.root / "sys/class/drm/renderD130/device/mem_info_vram_total"
        big.parent.mkdir(parents=True)
        big.write_text(f"{16304 << 20}\n")
        calls = self.launch(model="radiance-glimmer-wave3")
        self.assertRegex(calls, f"ROCR_VISIBLE_DEVICES=GPU-00000000000000ff .*@{WAVE3['WAVE3_DIGEST']} ")
        self.assertNotIn("podman run", self.launch(ok=False, RDNA4_GFX="gfx1200"))

    def test_desktop_counts_occupied_memory_once(self):
        for held in (0, 57, 1024, 2048, 2300):
            with self.subTest(held=held):
                self.used.write_text(f"{held << 20}\n")
                config = self.mounted_config(self.launch(RADIANCE_DESKTOP="1"))
                self.assertIn(f"gpu-headroom-mib: {384 + max(0, 2048 - held)}\n", config)
        self.used.unlink()
        self.assertIn("gpu-headroom-mib: 2432", self.mounted_config(self.launch(RADIANCE_DESKTOP="1")))
        calls = self.launch()
        self.assertIn("gpu-headroom-mib: 128", self.mounted_config(calls))
        self.assertIn("-e RADIANCE_DESKTOP=0 ", calls)

    def test_exl3_desktop_limit(self):
        glimmer = next(p for p in PROFILES if p["id"] == "glimmer-256k")
        self.expected["glimmer"] = self.expected[""] = glimmer["served_model"]
        for f in glimmer["files"]:
            folder = self.root / "models" / f["dir"]
            folder.mkdir(parents=True)
            (folder / "config.json").write_text("{}")
            (folder / ".download-complete").write_text(f["marker"] + "\n")
        pins = dict(line.split("=", 1) for line in (self.root / "container/image.sh").read_text().splitlines()
                    if line.startswith("IMAGE_"))
        node = self.root / "sys/class/kfd/kfd/topology/nodes/1/properties"
        self.used.with_name("mem_info_vram_total").write_text(f"{16304 << 20}\n")
        for gfx, digest in ((120000, "IMAGE_DIGEST_GFX1200"), (120001, "IMAGE_DIGEST")):
            node.write_text(f"gfx_target_version {gfx}\ndrm_render_minor 129\n")
            self.assertIn(f"@{pins[digest]} ", self.launch(model=""))
        for held in (57, 2048, 2300):
            self.used.write_text(f"{held << 20}\n")
            calls = self.launch(model="glimmer", EXL3_DESKTOP="1", IMAGE="test")
            self.assertIn(f"-e RDNA4_VRAM_RESERVE_MIB={900 + max(2048, held)} ", calls)
            hooks = re.search(r"-v (\S+):/opt/rdna4:ro", calls)[1]
            self.assertIn("def reserve_vram", (Path(hooks) / "sitecustomize.py").read_text())
            self.assertIn("-e EXL3_DESKTOP=1", calls)
        # With nothing chosen, the launcher starts the app's Desktop preset.
        self.assertIn("RDNA4_VRAM_RESERVE_MIB", self.launch(model="", IMAGE="test"))
        for model, env in (("glimmer", {}), ("", {"CTX": "256k"}), ("", {"EXL3_DESKTOP": "0"})):
            self.assertNotIn("RDNA4_VRAM_RESERVE_MIB", self.launch(model=model, IMAGE="test", **env))
        self.assertNotIn("podman rm", self.launch(model="glimmer", EXL3_DESKTOP="2", ok=False))
        self.assertNotIn("podman rm", self.launch(EXL3_DESKTOP="1", ok=False))
        self.expected["qwen4"] = ""
        self.assertNotIn("podman rm", self.launch(model="qwen4", EXL3_DESKTOP="1", CTX="1024k", ok=False))
        self.expected["glimmer35"] = ""
        self.assertNotIn("podman rm", self.launch(model="glimmer35", EXL3_DESKTOP="1", ok=False))

    def test_nemochonk_tlwu_drafter(self):
        nemo = next(p for p in PROFILES if p["id"] == "nemochonk-256k")
        self.expected["nemochonk"] = nemo["served_model"]
        main, draft = nemo["files"]
        for f in nemo["files"]:
            folder = self.root / "models" / f["dir"]
            folder.mkdir(parents=True)
            (folder / "config.json").write_text("{}")
        (self.root / "models" / main["dir"] / ".download-complete").write_text(main["marker"] + "\n")
        calls = self.launch(model="nemochonk", DRAFT="dflash2-tlwu", CTX="512k", IMAGE="test")
        self.assertIn(f"glimmer_fetch \"$1\" \"$2\" _ {draft['marker']} /models/{draft['dir']}", calls)
        self.assertIn("-e DRAFT=dflash2-tlwu ", calls)
        self.assertRegex(calls, r"--entrypoint env .* test -u DRAFT /opt/recipe/container/entrypoint.sh")
        config = Path(re.search(r"-v (\S+):/opt/recipe/container/config.nemochonk.yml:ro", calls)[1]).read_text()
        for line in ("draft_mode: model", f"draft_model_name: {draft['dir'].split('/')[1]}", "draft_num_tokens: 15",
                     "draft_confidence: 0.35", "sysmem_recurrent_cache: 256"):
            self.assertIn(f"\n  {line}\n", config)
        experts = json.loads(Path(re.search(r"-v (\S+):/opt/nemochonk-experts.json:ro", calls)[1]).read_text())
        self.assertEqual({len(counts) for counts in experts["layers"].values()}, {512})
        self.assertNotIn("nemochonk-experts", self.launch(model="nemochonk", IMAGE="test"))

    def test_control_vector_is_explicit_and_qwen_only(self):
        self.assertNotIn("podman rm", self.launch(RADIANCE_CONTROL_VECTOR="1", ok=False))
        base = self.root / "models/ablation"
        base.mkdir(parents=True, exist_ok=True)
        (base / "qwen4-35b-a3b.gguf").write_bytes(b"fixture")
        (base / "qwen4-35b-a3b.json").write_text("{}")
        for model in ("radiance-iq4r", "radiance-iq3r"):
            self.assertNotIn("/models/profile.", self.launch(model=model))
            self.assertIn("gpu-headroom-mib: 128", self.mounted_config(self.launch(model=model, RADIANCE_CONTROL_VECTOR="1")))
            calls = self.launch(model=model, RADIANCE_CONTROL_VECTOR="1", RADIANCE_DESKTOP="1")
            config = self.mounted_config(calls)
            self.assertIn("control-vector-variant: edited", config)
            self.assertIn("gpu-headroom-mib: 384", config)
            self.assertIn("/models/profile.gguf:ro", calls)
            self.assertIn("/models/profile.json:ro", calls)
        self.assertNotIn("podman rm", self.launch(model="radiance-glimmer", RADIANCE_CONTROL_VECTOR="1", ok=False))
        self.assertIn(f"podman rm -f {2:064d}", self.launch(RADIANCE_CONTROL_VECTOR="1", VARIANT="other", ok=False))

    def test_glimmer_ablation_is_explicit(self):
        for model in ("radiance-glimmer", "radiance-glimmer-wave3"):
            calls = self.launch(model=model)
            self.assertNotIn("/models/edited", calls)
            self.assertNotIn("lora", self.mounted_config(calls))
            calls = self.launch(model=model, RADIANCE_ABLATION="1", RADIANCE_DESKTOP="1")
            self.assertRegex(calls, r"podman run -d .*/ablation/glimmer-1\.5-30b-lora-\w+:/models/edited:ro")
            config = self.mounted_config(calls)
            self.assertIn('    lora: ["edited=/models/edited"]\n', config)
            # Radiance refuses aliases next to an adapter, so apps reach the model through a virtual id.
            self.assertNotIn("aliases: [exl3-local", config)
            self.assertTrue(config.endswith(f"  exl3-local:\n    aliases: [x]\n    pool: [{self.expected[model]}]\n"))
        self.assertIn(f"podman rm -f {2:064d}", self.launch(model=model, RADIANCE_ABLATION="1", VARIANT="other", ok=False))
        adapter, = (self.root / "models/ablation").glob("*/adapter_model.safetensors")
        adapter.write_text("damaged")
        for model, value in (("radiance-glimmer", "1"), ("radiance-breadchonk", "1"), ("radiance-glimmer", "2")):
            self.assertNotIn("podman rm", self.launch(model=model, RADIANCE_ABLATION=value, ok=False))

    def test_download_and_cached_launch(self):
        for model in self.files:
            with self.subTest(model=model):
                file, pin, digest = self.files[model]
                wave3 = model.endswith("-wave3")
                if wave3:
                    self.launch("download", model.removesuffix("-wave3"))
                calls = self.launch("download", model)
                if wave3:
                    self.assertNotIn("huggingface.co", calls)
                else:
                    self.assertIn(pin.replace("@", "/resolve/") + "/" + file.name, calls)
                self.assertEqual((file.parent / ".download-complete").read_text().strip(), f"{pin} {digest}")
                self.assertNotIn("podman rm", calls)
                self.assertNotIn("podman run -d", calls)
                calls = self.launch(model=model)
                self.assertNotIn("huggingface.co", calls)
                self.assertIn(f"podman rm -f {1:064d}", calls)
                if wave3:
                    published = f"{WAVE3['WAVE3_REPO']}@{WAVE3['WAVE3_DIGEST']}"
                    self.assertIn(f"podman pull {published}\n", calls)
                    self.assertRegex(calls, r"podman run -d .*--pull=never .*" + re.escape(published))
                    if "glimmer" in model:
                        self.assertIn("RADIANCE_GLIMMER_SELECTOR_GTT=1", calls)
                    else:
                        self.assertIn("RADIANCE_TOWER_DISK_HOLD_MS=0", calls)
                else:
                    self.assertRegex(calls, r"podman run -d .*docker\.io/stilldeadcode/radiance@sha256:[0-9a-f]{64}")
                path = Path(re.search(r"-v (\S+):/radiance.yaml:ro", calls)[1])
                self.assertFalse(path.is_relative_to(self.root / "container"))
                config = path.read_text()
                self.assertIn(f"  {self.expected[model]}:\n", config)
                mount = re.search(r"^    model: (\S+)$", config, re.M)[1]
                self.assertIn(f"{file}:{mount}:ro", calls)
                self.assertIn("    aliases: [exl3-local, x]", config)
                self.assertIn("  no-cors: true", config)
                if model.startswith("radiance-breadchonk"):
                    self.assertIn("-e RADIANCE_CPU_TAIL=0", calls)
                    self.assertEqual((file.parent / "LICENSE.nemochonk-mistral5").read_bytes(),
                                     (REPO / "serve/templates/LICENSE.nemochonk-mistral5").read_bytes())
                self.assertIn("MODEL=" + model, calls)
                self.assertIn("127.0.0.1:18296:8096", calls)
                self.assertIn("127.0.0.1:18296/v1/models", calls)

    def test_wave3_prefers_a_matching_local_build(self):
        model = "radiance-breadchonk-wave3"
        calls = self.launch(model=model, LOCAL_TREE=WAVE3["WAVE3_TREE"])
        self.assertNotIn("podman pull", calls)
        self.assertRegex(calls, r"podman run -d .*--pull=never .*" + re.escape(WAVE3["WAVE3_IMAGE"]))
        self.assertRegex(self.launch(model=model, LOCAL_TREE="other"), "podman run -d .*" + WAVE3["WAVE3_DIGEST"])

    def test_wave3_rejects_other_source_before_replacing_server(self):
        calls = self.launch(model="radiance-breadchonk-wave3", PULLED_TREE="other", ok=False)
        for op in ("podman run", "podman rm", "huggingface.co"):
            self.assertNotIn(op, calls)

    def test_desktop_cache(self):
        self.assertNotIn("podman rm", self.launch(RADIANCE_DESKTOP="2", ok=False))
        for model in self.files:
            with self.subTest(model=model):
                limit = {"radiance-glimmer": 98304, "radiance-glimmer-wave3": 131072, "radiance-breadchonk": 131072}.get(model, 262144)
                calls = self.launch(model=model, RADIANCE_DESKTOP="1", CACHE=str(limit))
                self.assertIn("-e RADIANCE_DESKTOP=1", calls)
                config = self.mounted_config(calls)
                margin = {"radiance-glimmer": 96, "radiance-glimmer-wave3": 64}.get(model, 384)
                self.assertIn(f"gpu-headroom-mib: {margin}\n", config)
                if "glimmer" in model:
                    self.assertIn("max-num-batched-tokens: 256", config)
                if model == "radiance-breadchonk-wave3":
                    self.assertIn("host-pool-mib: 21504", config)
                    self.assertIn("  host-headroom-mib: 640\n", config)
                    self.assertIn("max-num-batched-tokens: 2048", config)
                    self.assertIn("    copyless-residents: true\n    heat-decay: 0.90\n", config)
                self.assertIn(f"max-model-len: {limit}", config)
                self.assertIn("127.0.0.1:18296/metrics", calls)
        for cache in ("98303", "invalid"):
            calls = self.launch(model="radiance-glimmer", RADIANCE_DESKTOP="1", CACHE=cache, ok=False)
            self.assertIn(f"podman rm -f {2:064d}", calls)

    def test_wave3_rejects_short_cache(self):
        calls = self.launch(model="radiance-glimmer-wave3", CACHE="516752", ok=False)
        self.assertIn("127.0.0.1:18296/metrics", calls)
        self.assertIn(f"podman rm -f {2:064d}", calls)

    def test_bad_download_cannot_replace_server(self):
        file, _, _ = self.files["radiance-iq4r"]
        for data in ("short", "radiance-iq3r"):  # truncated, then correct length but wrong SHA
            calls = self.launch(PAYLOAD=data, ok=False)
            self.assertIn("huggingface.co", calls)
            self.assertFalse((file.parent / ".download-complete").exists())
            self.assertNotIn("podman rm", calls)

    def test_preflight_and_readiness(self):
        self.assertEqual(self.launch(SPLIT="160", ok=False), "")
        calls = self.launch(CHECK_RC="1", ok=False)
        self.assertIn("--check", calls)
        self.assertNotIn("podman rm", calls)
        self.assertNotIn("podman rm", self.launch(OWNER="0", ok=False))
        self.assertIn("/v1/models", self.launch(SERVED="other", ok=False))
        self.assertNotIn("/v1/models", self.launch(model="radiance-glimmer", RESIDENT="qwen4-35b-a3b", ok=False))


if __name__ == "__main__":
    unittest.main()
