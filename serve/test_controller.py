#!/usr/bin/env python3
"""
Core security, recipe/launcher, and smoke tests for serve/controller.py and serve/companion/.
Standard library only; no GPU, container engine, or network needed.

    python3 serve/test_controller.py
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

SERVE = Path(__file__).resolve().parent
REPO = SERVE.parent
sys.path[:0] = [str(SERVE), str(REPO / "dashboard/scripts")]

import controller  # noqa: E402
import mock_tabby  # noqa: E402
from companion import ApiError, CONTAINER  # noqa: E402
from companion.desktop import PACKAGES, release  # noqa: E402
from companion.detect import System, choose_models_dir, list_folder  # noqa: E402
from companion.jobs import JobFailed, Jobs  # noqa: E402
from companion.proc import clean_env, redact, run  # noqa: E402
from companion.profiles import MODES, Catalog  # noqa: E402
from companion.state import Store  # noqa: E402

MIB = 1024 * 1024
CATALOG = Catalog()


def write(path: Path, text: str, mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


def link(path: Path, target: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)


class FakeMachine:
    """/sys, /proc and /dev of a 9700X with an RX 9070 XT and an iGPU."""

    def __init__(self, root: Path, held_mib: int = 57, total_kib: int = 31_684_334, avail_kib: int = 21_810_000,
                 device: str = "0x7550", gfx: int = 120001, vram_mib: int = 16304) -> None:
        self.root = root
        pci = root / "sys/devices/pci0000:00"
        self.card, igpu = pci / "0000:03:00.0", pci / "0000:13:00.0"
        for dev, device_id, total, used in ((self.card, device, vram_mib, held_mib), (igpu, "0x13c0", 512, 20)):
            write(dev / "vendor", "0x1002\n")
            write(dev / "device", device_id + "\n")
            write(dev / "mem_info_vram_total", str(total * MIB))
            write(dev / "mem_info_vram_used", str(used * MIB))
        write(self.card / "pp_od_clk_voltage", "OD_SCLK_OFFSET:\n0Mhz\nOD_VDDGFX_OFFSET:\n0mV\n")
        write(self.card / "hwmon/hwmon4/power1_cap", "304000000")
        write(self.card / "hwmon/hwmon4/power1_cap_default", "304000000")
        link(root / "sys/class/drm/card1/device", self.card)
        link(root / "sys/class/drm/card2/device", igpu)
        for n, (version, location) in enumerate(((0, 0), (100306, 0x1300), (gfx, 0x300))):
            write(root / f"sys/class/kfd/kfd/topology/nodes/{n}/properties", f"gfx_target_version {version}\nlocation_id {location}\ndomain 0\n")
        disk = root / "sys/devices/nvme/nvme1n1"
        write(disk / "queue/rotational", "0\n")
        write(disk / "nvme1n1p3/partition", "3\n")
        link(root / "sys/class/block/nvme1n1", disk)
        link(root / "sys/class/block/nvme1n1p3", disk / "nvme1n1p3")
        for name in ("kfd", "dri/renderD128", "nvme1n1p3"):
            write(root / "dev" / name, "")
        self.memory(total_kib, avail_kib)
        write(root / "proc/cpuinfo", "model name\t: AMD Ryzen 7 9700X 8-Core Processor\nflags\t\t: fpu avx2 avx512f avx512_vbmi\n")
        write(root / "proc/self/mountinfo", "65 46 0:38 /home / rw,relatime shared:173 - btrfs /dev/nvme1n1p3 rw,ssd,subvol=/home\n")

    def memory(self, total_kib: int, avail_kib: int) -> None:
        write(self.root / "proc/meminfo", f"MemTotal: {total_kib} kB\nMemAvailable: {avail_kib} kB\nSwapTotal: 8388604 kB\n")

    def system(self) -> System:
        r = self.root
        return System(drm_root=str(r / "sys/class/drm"), proc=str(r / "proc"), sys_root=str(r / "sys"), dev=str(r / "dev"))


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="exl3-companion-test-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()


# ---------------------------------------------------------------------------
# Hardware detection, recommendations, and profile/launcher alignment
# ---------------------------------------------------------------------------


class DetectAndRecommendTest(TempCase):
    BASE = {
        "gpu_ok": True, "vram_total_mib": 16304, "held_mib": 57, "ram_gib": 30.2, "ram_class_gb": 32,
        "available_gib": 20.8, "storage": "ssd", "simd": "avx512-vbmi",
    }

    def test_9060_xt_needs_16_gb(self) -> None:
        for vram, supported in ((16304, True), (8176, False)):
            gpu = FakeMachine(self.tmp / str(vram), device="0x7590", gfx=120000, vram_mib=vram).system().gpu()
            self.assertEqual((gpu["name"], gpu["gfx"], gpu["supported"]), ("Radeon RX 9060 XT", "gfx1200", supported))

    def test_detect_gpu_ram_cpu_and_folders(self) -> None:
        system = FakeMachine(self.tmp, held_mib=1200).system()
        gpu = system.gpu()
        self.assertEqual((gpu["name"], gpu["gfx"], gpu["supported"]), ("Radeon RX 9070 XT", "gfx1201", True))
        self.assertEqual((gpu["vram_total_mib"], gpu["vram_used_mib"], gpu["vram_free_mib"]), (16304, 1200, 15104))
        self.assertEqual(system.ram(), {"total_gib": 30.2, "available_gib": 20.8, "class_gb": 32})
        self.assertEqual(system.cpu(), {"name": "Ryzen 7 9700X", "simd": "avx512-vbmi"})

        home = self.tmp / "home"
        for name in ("Models", "apps", ".hidden"):
            (home / name).mkdir(parents=True)
        got = list_folder(system, str(home), home)
        self.assertEqual([e["name"] for e in got["entries"]], ["apps", "Models"])
        self.assertEqual((got["path"], got["parent"], got["writable"], got["kind"]), (str(home), str(self.tmp), True, "ssd"))
        # 2_500_000 * 4096 = 10_240_000_000 bytes -> 10.2 GB decimal (vs 9.5 GiB binary)
        with mock.patch("companion.detect.os.statvfs", return_value=SimpleNamespace(f_bavail=2_500_000, f_frsize=4096)):
            self.assertEqual(system.folder(home)["free_gb"], 10.2)
        for bad in ("relative", "/proc/1", "/sys", str(home / "x\0y")):
            with self.assertRaises(ApiError):
                list_folder(system, bad, home)
        for bad in (None, "", "models", "/", str(self.tmp / "a:b")):
            with self.assertRaises(ApiError):
                choose_models_dir(bad)

    def test_recommendations_and_cutoffs(self) -> None:
        def pick(**changes: Any) -> tuple[Any, Any, str]:
            r = CATALOG.recommend({**self.BASE, **changes})
            self.assertNotIn("qwen38-96k", r["alternatives"])
            return r["profile_id"], r["env"].get("SPLIT"), r["fit"]

        for changes, want in (
            ({}, ("glimmer-256k", None, "tight")),
            ({"available_gib": 29}, ("glimmer-256k", None, "tight")),
            ({"held_mib": 2048, "ram_gib": 15.5}, ("glimmer-256k", None, "tight")),
            ({"held_mib": 2049}, (None, None, "none")),
            ({"gpu_ok": False}, (None, None, "none")),
        ):
            with self.subTest(changes):
                self.assertEqual(pick(**changes), want)

    def test_1m_requires_full_gpu(self) -> None:
        p = CATALOG.require("qwen4-1m")
        self.assertEqual(p.fit(self.BASE, CATALOG.card_mib, "desktop")["fit"], "none")
        self.assertEqual(CATALOG.start_mode(p, dict(self.BASE, held_mib=1000)), "full_gpu")
        self.assertIsNone(p.mode_of({"MODEL": "qwen4", "CTX": "1m", "SPLIT": "252"}))

    def test_desktop_limits_and_mode_recovery(self) -> None:
        for p in CATALOG.profiles:
            if p.backend != "radiance":
                continue
            with self.subTest(profile=p.id):
                desktop = p.recipe("desktop")
                limit = desktop["max_held_mib"]
                self.assertEqual(limit, 2048)
                m = dict(self.BASE, available_gib=28, held_mib=limit)
                self.assertEqual(p.fit(m, CATALOG.card_mib, "desktop")["fit"], "tight")
                self.assertEqual(p.fit(dict(m, held_mib=limit + 1), CATALOG.card_mib, "desktop")["fit"], "none")
                self.assertEqual(p.mode_of(p.settings("desktop")), "desktop")
                self.assertEqual(p.mode_of(p.settings("full_gpu")), "full_gpu")
                self.assertEqual(p.mode_of({"MODEL": p["container_model"]}), "full_gpu")
                self.assertEqual(p.settings("desktop")["RADIANCE_DESKTOP"], "1")
                with self.assertRaises(ApiError):
                    p.check_overrides({"RADIANCE_DESKTOP": "1"})
                expected = {"radiance-glimmer": 98304, "radiance-glimmer-wave3": 131072, "radiance-breadchonk": 131072}
                self.assertEqual(desktop["context"], expected.get(p["container_model"], 262144))
                self.assertEqual(desktop["slots"], p.recipe("full_gpu")["slots"])


    def test_exl3_desktop_leaves_2_gib(self) -> None:
        for name in ("qwen4-256k", "glimmer-256k", "qwen38-96k", "inkling-128k", "nemochonk-256k"):
            with self.subTest(profile=name):
                p = CATALOG.require(name)
                desktop, env, full = p.recipe("desktop"), p.settings("desktop"), p.settings("full_gpu")
                self.assertEqual(desktop["max_held_mib"], 2048)
                self.assertEqual(p.expected("desktop", env)["context"], desktop["context"])
                self.assertEqual(env["EXL3_DESKTOP"], "1")
                self.assertNotEqual(env.get("DRAFT"), "none")
                self.assertEqual((p.mode_of(env), p.mode_of(full)), ("desktop", "full_gpu"))
                self.assertIsNone(p.mode_of({**full, "EXL3_DESKTOP": "1"}))
                with self.assertRaises(ApiError):
                    p.check_overrides({"EXL3_DESKTOP": "0"})
        # Its weights and drafter don't fit next to 2 GiB, so it stays a light-desktop preset.
        self.assertNotIn("EXL3_DESKTOP", CATALOG.require("glimmer-128k").settings("desktop"))


class ProfilesTest(unittest.TestCase):
    RUN_SH = "\n".join((REPO / "container" / name).read_text(encoding="utf-8") for name in ("run.sh", "glimmer.sh", "nemochonk/tlwu.sh"))

    def test_match_the_launcher(self) -> None:
        ids = ["qwen4-256k", "qwen4-1m", "glimmer-256k", "glimmer-128k", "qwen38-96k", "inkling-128k", "nemochonk-256k"]
        self.assertEqual([p.id for p in CATALOG.profiles if p.backend == "tabby"], ids)
        for p in CATALOG.profiles:
            if p.backend == "radiance":  # .github/scripts/test_radiance.py exercises these downloads
                continue
            self.assertIn(p["served_model"], self.RUN_SH)
            for f in p["files"]:
                self.assertIn(f["dir"].split("/")[-1], self.RUN_SH)
                if f["marker"]:
                    self.assertIn(f["marker"], self.RUN_SH)
            self.assertAlmostEqual(p.total_bytes(p.settings("desktop")) / 1e9, p["download_gb"], delta=0.15, msg=p.id)

    def test_radiance_files_and_quant_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            selectors = {p["env"]["MODEL"]: p for p in CATALOG.profiles if p.backend == "radiance"}
            self.assertEqual(set(selectors), {"radiance-iq4r", "radiance-iq3r", "radiance-glimmer", "radiance-breadchonk",
                                              "radiance-glimmer-wave3", "radiance-breadchonk-wave3"})
            for selector, p in selectors.items():
                if selector.endswith("-wave3"):
                    self.assertEqual(p.files({}), selectors[selector.removesuffix("-wave3")].files({}))
                self.assertEqual([x for x in selectors.values() if x.matches({"MODEL": selector})], [p])
                self.assertAlmostEqual(p.total_bytes() / 1e9, p["download_gb"], delta=0.05)
                self.assertFalse(p.matches({"MODEL": "qwen4"}))
                artifact, = p.files({})
                folder = root / artifact["dir"]
                stamp = write(folder / ".download-complete", artifact["marker"] + "\n")
                model = write(folder / artifact["needs"][0], "incomplete")
                self.assertFalse(p.downloaded(root))
                with model.open("wb") as f:
                    f.truncate(artifact["bytes"])
                self.assertTrue(p.downloaded(root))
                stamp.write_text("older drafter")
                self.assertFalse(p.downloaded(root))

    def test_two_modes_and_allowlist(self) -> None:
        for p in CATALOG.profiles:
            for env in [r["env"] for r in map(p.recipe, MODES)] + [x["overrides"] for x in p["presets"]]:
                own = {k: v for k, v in env.items() if k not in p["env"]}
                self.assertEqual(p.check_overrides(own), own, p.id)
        nemo = CATALOG.require("nemochonk-256k")
        self.assertIsNone(nemo.mode_of({"MODEL": "nemochonk"}))
        env = {"MODEL": "nemochonk", "SPLIT": "400", "DRAFT": "dflash2-tlwu"}
        self.assertEqual(nemo.mode_of({**env, "CTX": "512k", "CHUNK": "8192"}), "full_gpu")
        self.assertEqual(nemo.mode_of({**env, "CTX": "256k", "CHUNK": "4096", "EXL3_DESKTOP": "1"}), "desktop")
        self.assertIsNone(nemo.mode_of({**env, "CTX": "256k", "CHUNK": "4096"}), "no VRAM limit")
        self.assertEqual([len(nemo.files(e)) for e in (env, {"DRAFT": "mtp"}, {})], [2, 1, 1], "only this drafter has a download")

    def test_glimmer_ablation_and_revisions(self) -> None:
        for profile in CATALOG.profiles:
            if profile.id in ("qwen4-256k", "qwen4-1m"):
                self.assertEqual(profile.check_overrides({"EXL3_ABLATION": 1}), {"EXL3_ABLATION": "1"})
                continue
            if profile.id not in ("glimmer-256k", "glimmer-128k"):
                with self.assertRaises(ApiError):
                    profile.check_overrides({"EXL3_ABLATION": "1"})
                continue
            for switch in ("0", "1"):
                flag = {"EXL3_ABLATION": switch}
                self.assertEqual(profile.check_overrides(flag), flag)
                self.assertNotIn("EXL3_ABLATION", profile.settings("desktop"))
            for value in ("yes", "2", True, 123):
                with self.assertRaises(ApiError):
                    profile.check_overrides({"EXL3_ABLATION": value})
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                item = profile["files"][0]
                folder = root / item["dir"]
                write(folder / "config.json", "{}")
                repo, current = item["marker"].split("@")
                for revision in [current, *item["previous_revisions"]]:
                    self.assertIn(revision, self.RUN_SH)
                    stamp = write(folder / ".download-complete", f"{repo}@{revision}\n")
                    self.assertTrue(profile.downloaded(root, {"DRAFT": "none"}))
                    self.assertFalse(profile.downloaded(root))
                    stamp.write_text(f"different-repo@{revision}\n")
                    self.assertFalse(profile.downloaded(root, {"DRAFT": "none"}))

    def test_overrides_are_an_allowlist(self) -> None:
        p = CATALOG.require("qwen4-256k")
        self.assertEqual(p.check_overrides({"SPLIT": 144}), {"SPLIT": "144"})
        for bad in ({"IMAGE": "evil"}, {"MODELS": "/"}, {"EXL3_X": "1"}, {"SPLIT": "256"}, {"SPLIT": "1;id"}, {"SPLIT": True}, {"SPLIT": "١٤٤"}, []):
            with self.assertRaises(ApiError, msg=bad):
                p.check_overrides(bad)


# ---------------------------------------------------------------------------
# Private state, secrets, and HTTP server harness
# ---------------------------------------------------------------------------


class StateTest(TempCase):
    def wait_saved(self, folder: Path, job: Any, timeout: float = 5.0) -> dict[str, Any]:
        path = folder / f"{job.id}.json"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if job.finished and path.exists():
                try:
                    view = json.loads(path.read_text(encoding="utf-8"))
                    if view.get("state") in ("succeeded", "failed", "cancelled"):
                        return view
                except (OSError, ValueError):
                    pass
            time.sleep(0.01)
        self.fail(f"job {job.id} did not persist terminal state in {timeout}s")

    def test_private_state_files_and_secret_redaction(self) -> None:
        store = Store(self.tmp / "state")
        store.set(onboarding_complete=True)
        store.secret("webui", lambda: "hunter2hunter2")
        for name in ("control.token", "companion.json", "secrets.json"):
            self.assertEqual(stat.S_IMODE((store.root / name).stat().st_mode), 0o600, name)
        self.assertEqual(stat.S_IMODE(store.root.stat().st_mode), 0o700)
        self.assertEqual(Store(store.root).secret("webui", lambda: "other"), "hunter2hunter2")

        text = redact("Bearer abc.def hf_abcdefghijk \x1b[31mapi_key: s3cret, my-own-token-value", ["my-own-token-value"])
        for leaked in ("abc.def", "hf_abc", "s3cret", "my-own", "\x1b"):
            self.assertNotIn(leaked, text)
        with mock.patch.dict(os.environ, LD_LIBRARY_PATH="/x", PYTHONHOME="/x", EXL3_TUNING="0"):
            self.assertEqual({k for k in clean_env() if k.startswith(("LD_", "PYTHON", "EXL3_"))}, set())

        jobs = Jobs(self.tmp / "jobs", lambda: ["my-own-secret-value"])
        job = jobs.start("start_model", None, lambda j: (_ for _ in ()).throw(RuntimeError("refused my-own-secret-value")), ("start_model",), "Done")
        view = self.wait_saved(self.tmp / "jobs", job)
        self.assertEqual(view["error"]["message"], "refused <redacted>")
        self.assertNotIn("my-own-secret", json.dumps(jobs.list()) + "\n".join(job.lines()))

    def test_who_has_the_port(self) -> None:
        def table(*rows: tuple[str, int, str, int]) -> str:
            lines = [f"   {n}: {a}:{p:04X} 00000000:0000 {st} 00000000:00000000 00:00000000 00000000  {uid}        0 1" for n, (a, p, st, uid) in enumerate(rows)]
            return "\n".join(["  sl  local_address ...", *lines]) + "\n"

        me, other = os.getuid(), os.getuid() + 1
        loopback, anywhere, lan = "0100007F", "00000000", "0501A8C0"
        for v4, v6, ours in (
            ([(loopback, 8097, "0A", me)], [], True), ([(loopback, 8097, "0A", other)], [], False),
            ([(lan, 8097, "0A", me)], [], False), ([(anywhere, 8097, "0A", me)], [], True),
            ([(loopback, 8097, "0A", other)], [("0" * 32, 8097, "0A", me)], False),
        ):
            write(self.tmp / "net/tcp", table(*v4))
            write(self.tmp / "net/tcp6", table(*v6))
            self.assertEqual(controller.listener_is_ours(8097, self.tmp), ours, (v4, v6))


FAKE_PODMAN = """\
#!/bin/bash
here=$(dirname "$0"); echo "$*" >> "$here/calls"
case $1 in
    --version) echo "podman version 6.2.1" ;;
    info) echo crun ;;
    inspect) [ -f "$here/container.json" ] && cat "$here/container.json" ;;
    ps) echo '[]' ;;
    logs) echo "Using draft model: x" ;;
    rm) rm -f "$here/container.json" ;;
esac
"""

FAKE_RUN_SH = """\
#!/bin/bash
here=$(cat "$(dirname "$0")/bin"); env > "$here/env"
[ "$MODEL" = qwen38 ] && MODEL=qwen
settings=
for key in CTX SPLIT EXL3_ABLATION EXL3_DESKTOP BATCH VISION EXL3_CUSTOM EXL3_TUNING DRAFT PYTORCH_NO_HIP_MEMORY_CACHING; do
    if [ -n "${!key}" ]; then settings+=", \\"$key=${!key}\\""; fi
done
cat > "$here/container.json" <<END
[{"Id": "c$RANDOM$RANDOM$RANDOM", "State": {"Running": true, "ExitCode": 0, "StartedAt": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"},
  "Config": {"Labels": {"io.exl3.companion": "1", "io.exl3.companion.launch": "$COMPANION_JOB", "io.exl3.companion.mode": "$COMPANION_MODE"}, "Env": ["MODEL=$MODEL"$settings]}}]
END
echo "starting exl3-rdna4 ($CT, $MODEL, ${CTX:-default} context)"
echo "ready: $MODEL on http://127.0.0.1:$PORT/v1 (OpenAI-compatible, no API key; local only)"
"""


class MockServer(mock_tabby.MockState):
    """Loaded exactly while the fake container runs."""

    container: Path

    @property
    def loaded(self) -> bool:  # type: ignore[override]
        return self.container.exists() and '"Running": true' in self.container.read_text()

    @loaded.setter
    def loaded(self, value: bool) -> None:
        pass


class ServerCase(TempCase):
    held_mib = 57

    def setUp(self) -> None:
        super().setUp()
        self.bin = self.tmp / "bin"
        write(self.bin / "notify-send", "#!/bin/sh\nexit 0\n", 0o755)
        write(self.bin / "podman", FAKE_PODMAN, 0o755)
        write(self.bin / "docker", "#!/bin/sh\nexit 1\n", 0o755)
        write(self.tmp / "recipe/container/run.sh", FAKE_RUN_SH, 0o755)
        write(self.tmp / "recipe/container/bin", str(self.bin))
        write(self.tmp / "recipe/triage.sh", textwrap.dedent("""\
            f=$(mktemp "${TMPDIR:-/tmp}/exl3-rdna4-triage.XXXXXX.md")
            printf 'prompt\\n### System\\npassword=letmein123\\nkey executors-own-key\\n' > "$f"; echo "$f"
            """))
        patch = mock.patch.dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", HOME=str(self.tmp / "home"), EXL3_TUNING="0")
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("XDG_CACHE_HOME", None)

        self.machine = FakeMachine(self.tmp / "machine", held_mib=self.held_mib)
        self.models_dir = self.tmp / "models"
        self.models_dir.mkdir()
        # Scope fake free space strictly to self.tmp; all other paths delegate to real os.statvfs.
        real_statvfs, tmp_root = os.statvfs, self.tmp

        def scoped_statvfs(path: os.PathLike[str] | str) -> Any:
            p = Path(os.path.realpath(path))
            if p == tmp_root or tmp_root in p.parents:
                return SimpleNamespace(f_bavail=500 * 1024**3 // 4096, f_frsize=4096)
            return real_statvfs(path)

        self.enterContext(mock.patch("companion.detect.os.statvfs", side_effect=scoped_statvfs))

        self.tabby = MockServer("Qwen4-35B-A3B-EXL3-3.65bpw", 261888, None, 200.0, 20.0, None)
        self.tabby.container = self.bin / "container.json"
        upstream = mock_tabby.make_server("127.0.0.1", 0, self.tabby)
        self.serve(upstream)

        args = controller.parse_args([
            "--listen", "127.0.0.1:0", "--upstream", f"http://127.0.0.1:{upstream.server_address[1]}", "--no-browser",
            "--state-dir", str(self.tmp / "state"), "--models-dir", str(self.models_dir), "--recipe", str(self.tmp / "recipe"),
        ])
        self.state, server = controller.make_companion(args, self.machine.system())
        self.port = server.server_address[1]
        self.token = self.state.store.token
        self.serve(server)
        self.addCleanup(self.state.stop)
        self.addCleanup(self.state.jobs.stop_all)

    def serve(self, server: Any) -> None:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def installed(self, *profile_ids: str) -> None:
        for profile_id in profile_ids:
            for f in CATALOG.require(profile_id)["files"]:
                write(self.models_dir / f["dir"] / ".download-complete", (f["marker"] or "x") + "\n")
                for name in f["needs"]:
                    write(self.models_dir / f["dir"] / name, "{}")

    def request(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None, token: bool = True) -> tuple[int, http.client.HTTPMessage, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        send = {"X-EXL3-Token": self.token} if token else {}
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            send["Content-Type"] = "application/json"
        send.update(headers or {})
        try:
            conn.request(method, path, data, {k: v for k, v in send.items() if v is not None})
            r = conn.getresponse()
            return r.status, r.headers, r.read()
        finally:
            conn.close()

    def get(self, path: str, **kw: Any) -> Any:
        code, _, raw = self.request("GET", path, **kw)
        self.assertEqual(code, 200, raw)
        return json.loads(raw)

    def post(self, path: str, body: Any = None, want: int = 202) -> Any:
        code, _, raw = self.request("POST", path, {} if body is None else body)
        self.assertEqual(code, want, raw)
        return json.loads(raw)

    def wait_job(self, job_id: str, timeout: float = 20.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            view = self.get(f"/api/jobs/{job_id}")
            if view["state"] in ("succeeded", "failed", "cancelled"):
                return view
            time.sleep(0.02)
        self.fail(f"job still {view}")

    def start_model(self, profile_id: str, **body: Any) -> dict[str, Any]:
        view = self.wait_job(self.post(f"/api/models/{profile_id}/start", body)["job_id"])
        self.assertEqual(view["state"], "succeeded", view)
        return view

    def run_env(self) -> dict[str, str]:
        return dict(line.split("=", 1) for line in (self.bin / "env").read_text().splitlines() if "=" in line)


class StorageTest(ServerCase):
    def download(self, profile_id):
        profile = CATALOG.require(profile_id)
        for item in profile["files"]:
            folder = self.models_dir / item["dir"]
            for name in [*item["needs"], "model.safetensors"]:
                path = write(folder / name, "weights")
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                rev = item["marker"].split("@")[1]
                write(folder / ".cache/huggingface/download" / (name + ".metadata"), f"{rev}\n{digest}\n1.0")
            write(folder / ".download-complete", item["marker"])
        return self.models_dir / profile["files"][0]["dir"]

    def manage(self, path, **body):
        err = self.post(path, body, 409)["error"]
        self.assertEqual(err["code"], "needs_confirm", err)
        return self.wait_job(self.post(path, {**body, "confirm": err["confirm"]})["job_id"])

    def test_presets_share_a_download_and_keep_personal_files(self):
        folder = self.download("qwen4-256k")
        mine = write(folder / "notes.txt", "mine")
        rows = self.get("/api/system/detect")["storage"]["downloads"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0]["names"]), 2)
        self.assertEqual(rows[0]["bytes"], sum(p.stat().st_blocks * 512 for p in self.models_dir.rglob("*") if p.is_file() and p != mine))
        self.assertEqual(self.manage("/api/models/qwen4-1m/delete")["state"], "succeeded")
        self.assertEqual(mine.read_text(), "mine")
        self.assertFalse((folder / "model.safetensors").exists())

    def test_keep_shared_draft_links_and_active_download(self):
        folder = self.download("glimmer-256k")
        self.download("glimmer-128k")
        self.assertEqual(self.manage("/api/models/glimmer-128k/delete")["state"], "succeeded")
        self.assertTrue(CATALOG.require("glimmer-256k").downloaded(self.models_dir))
        path = "/api/models/glimmer-256k/delete"
        self.start_model("glimmer-256k")
        self.assertEqual(self.post(path, {}, 409)["error"]["code"], "conflict")
        weight = folder / "model.safetensors"
        weight.rename(self.tmp / "mine")
        link(weight, self.tmp / "mine")
        self.assertFalse(self.get("/api/system/detect")["storage"]["downloads"][0]["managed"])

    def test_move_keeps_originals_until_verified(self):
        folder = self.download("qwen4-256k")
        mine = write(folder / "notes.txt", "mine")
        target = self.tmp / "new"
        path = "/api/system/storage/move"
        weight = folder / "model.safetensors"
        modified = weight.stat().st_mtime_ns
        weight.write_text("changed")
        os.utime(weight, ns=(modified, modified))
        self.assertEqual(self.manage(path, models_dir=str(target))["state"], "failed")
        self.assertEqual(weight.read_text(), "changed")
        self.assertEqual(self.state.models.models_dir, self.models_dir)
        self.assertFalse(list(target.iterdir()))
        self.download("qwen4-256k")
        foreign = write(target / "other", "mine")
        self.assertEqual(self.post(path, {"models_dir": str(target)}, 409)["error"]["code"], "conflict")
        foreign.unlink()
        with mock.patch.object(self.state.store, "set", side_effect=OSError("disk full")):
            self.assertEqual(self.manage(path, models_dir=str(target))["state"], "failed")
        self.assertTrue(weight.exists())
        self.assertFalse(list(target.iterdir()))
        job = self.manage(path, models_dir=str(target))
        self.assertEqual(job["state"], "succeeded", job)
        self.assertEqual(mine.read_text(), "mine")
        self.assertEqual(self.state.models.models_dir, target)
        self.assertTrue(CATALOG.require("qwen4-256k").downloaded(target))
        self.assertFalse(weight.exists())


class DesktopTest(ServerCase):
    def test_release_links_and_versions(self):
        for package, asset in PACKAGES.items():
            data = {"tag_name": "companion-v1.10.0", "draft": False, "prerelease": False,
                    "assets": [{"name": asset, "browser_download_url": "https://example.com"}]}
            result = release(data, package, "1.9.9")
            self.assertEqual(result["url"], f"https://github.com/parth-thakre/rdna4-lab/releases/download/companion-v1.10.0/{asset}")
            self.assertEqual(release(data, package, "1.10.0")["status"], "current")
            self.assertEqual(release(data, package, "1.10.0-rc1")["status"], "available")
            for changes in ({"prerelease": True}, {"draft": True}, {"tag_name": "companion-v2.0.0-rc1"}, {"tag_name": "v3"}):
                with self.assertRaises(ValueError):
                    release({**data, **changes}, package)

    def test_login_entry(self):
        d = self.state.desktop
        d.entry = self.tmp / "config/autostart/exl3-companion.desktop"
        d.command = str(self.tmp / "Lab 100%.AppImage")
        def set_pref(name, enabled, status=200):
            return self.post("/api/system/desktop", {"name": name, "enabled": enabled}, status)
        self.assertFalse(any(d.view()[k] for k in ("login", "restore", "idle")))
        set_pref("restore", True, 409)
        self.assertTrue(set_pref("login", True)["login"])
        self.assertIn('Lab 100%%.AppImage" login', d.entry.read_text())
        self.assertTrue(set_pref("restore", True)["restore"])
        self.assertFalse(set_pref("login", False)["restore"])
        self.assertFalse(d.entry.exists())
        write(d.entry, "mine")
        set_pref("login", True, 409)
        set_pref("login", False, 409)
        self.assertEqual(d.entry.read_text(), "mine")

    def test_notifications(self):
        notified = threading.Event()
        self.installed("qwen4-256k")
        with mock.patch("companion.desktop.GameHook.tell", side_effect=lambda *_: notified.set()) as tell:
            self.start_model("qwen4-256k")
            self.assertTrue(notified.wait(5))
            tell.assert_called_once_with("Qwen4 35B is ready", "RDNA4 Lab")


class SecurityTest(ServerCase):
    CHANGES = ("/api/system/storage/move", "/api/models/qwen4-256k/delete", "/api/system/desktop", "/api/system/updates", "/api/models/glimmer-256k/ablation", "/api/system/onboarding", "/api/models/qwen4-256k/start", "/api/models/stop",
               "/api/models/pause", "/api/models/resume", "/api/game/start", "/api/apps/open-webui/install", "/api/system/launch-code",
               "/api/protection", "/api/system/gpu-optimizations", "/api/system/exl3-settings", "/api/requests/req-0123456789ab/stop")

    def assert_refused(self, want: int, code: str, *args: Any, **kw: Any) -> None:
        status_, headers, raw = self.request(*args, **kw)
        self.assertEqual((status_, json.loads(raw)["error"]["code"]), (want, code), (args, kw))
        self.assertEqual([k for k in headers if k.lower().startswith("access-control-")], [])

    def test_only_listens_on_this_computer(self) -> None:
        for listen in ("0.0.0.0:8097", "192.168.1.5:8097", "[::]:8097", "example.com:8097", "127.0.0.1:x"):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                controller.parse_args(["--listen", listen])

    def test_wrong_host_and_foreign_origin_refused(self) -> None:
        for host in ("evil.example", f"127.0.0.1:{self.port}.evil.example", "127.0.0.1:1"):
            self.assert_refused(403, "forbidden_origin", "GET", "/api/models", headers={"Host": host})
            self.assert_refused(403, "forbidden_origin", "POST", "/api/models/stop", {}, headers={"Host": host})
        for origin in ("https://evil.example", "null", f"https://127.0.0.1:{self.port}"):
            self.assert_refused(403, "forbidden_origin", "GET", "/api/logs", headers={"Origin": origin})
            self.assert_refused(403, "forbidden_origin", "POST", "/api/models/stop", {}, headers={"Origin": origin})
        self.assert_refused(403, "forbidden_origin", "GET", "/api/logs", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(self.request("GET", "/api/jobs", headers={"Host": f"localhost:{self.port}"})[0], 200)

    def test_changes_require_token_and_json(self) -> None:
        for path in self.CHANGES:
            self.assert_refused(401, "token_required", "POST", path, {}, token=False)
            self.assert_refused(401, "token_required", "POST", path, {}, headers={"X-EXL3-Token": "wrong"})
            self.assert_refused(400, "bad_request", "POST", path, b"{}", headers={"Content-Type": "text/plain"})
        self.assert_refused(401, "token_required", "GET", "/api/system/folders?path=/", token=False)
        for body in (b"{", b"[]", b"{" + b" " * 70_000 + b"}"):
            self.assert_refused(400, "bad_request", "POST", "/api/system/onboarding", body)

    def test_pdf_attachment_is_private_and_bounded(self) -> None:
        path = "/api/chat/pdf"
        headers = {"Content-Type": "application/pdf"}
        data = b"%PDF-1.4\nfixture"
        with mock.patch("controller.subprocess.run") as run:
            self.assert_refused(401, "token_required", "POST", path, data, headers, token=False)
            self.assert_refused(403, "forbidden_origin", "POST", path, data, {**headers, "Origin": "https://example.org"})
            self.assert_refused(400, "bad_request", "POST", path, data)
            self.assert_refused(400, "bad_request", "POST", path, b"/etc/passwd", headers)
            self.assert_refused(400, "bad_request", "POST", path, data, {**headers, "Content-Length": "20000000"})
            run.assert_not_called()

            def extract(argv, **kwargs):
                self.assertEqual(kwargs["input"], data)
                self.assertEqual(argv[-2:], ["-", "-"])
                kwargs["stdout"].write(b"sample text\n")
                return SimpleNamespace(returncode=0)

            run.side_effect = extract
            code, response, body = self.request("POST", path, data, headers)
            self.assertEqual((code, response["Cache-Control"], json.loads(body)), (200, "no-store", {"text": "sample text"}))
            run.side_effect = FileNotFoundError()
            self.assert_refused(503, "unavailable", "POST", path, data, headers)

    def test_launch_code_single_use_and_never_leaks_token(self) -> None:
        code = self.post("/api/system/launch-code", {}, 200)["code"]
        own = {"Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin"}
        status_, headers, raw = self.request("POST", "/api/system/redeem", {"code": code}, headers=own, token=False)
        self.assertEqual((status_, headers["Cache-Control"]), (200, "no-store"))
        session = json.loads(raw)["token"]
        self.assertNotIn(session, (self.token, code))
        self.assert_refused(401, "token_required", "POST", "/api/system/redeem", {"code": code}, headers=own, token=False)
        self.assertEqual(self.get("/api/system/auth", headers={"X-EXL3-Token": session}), {"writable": True})
        self.assertEqual(self.get("/api/system/auth", token=False), {"writable": False})
        with mock.patch.object(controller.webbrowser, "open", return_value=True) as browser, mock.patch("builtins.print"):
            self.assertEqual(controller.main(["--listen", f"127.0.0.1:{self.port}", "--state-dir", str(self.tmp / "state")]), 0)
            url = browser.call_args.args[0]
            self.assertRegex(url, rf"^http://127\.0\.0\.1:{self.port}/#c=[\w-]{{40,}}$")
            self.assertNotIn(self.token, url)

    def test_shared_interface_and_legacy_urls(self) -> None:
        code, headers, page = self.request("GET", "/", token=False)
        self.assertEqual(code, 200)
        self.assertIn(b'data-runtime="local"', page)
        self.assertIn(b'href="#activity"', page)
        self.assertIn(b'href="#benchmarks"', page)
        self.assertIn("connect-src 'self';", headers["Content-Security-Policy"])
        self.assertEqual(self.request("GET", "/advanced/")[2], page)
        for path in ("ui/app.js", "ui/api.js", "ui/styles.css", "ui/nemo.png", "app.js", "styles.css", "data/recipes.json"):
            status, _, asset = self.request("GET", "/" + path, token=False)
            self.assertEqual(status, 200, path)
            self.assertEqual(asset, self.request("GET", "/advanced/" + path)[2])
        for old in ("/ui/", "/ui/index.html"):
            status, headers, _ = self.request("GET", old)
            self.assertEqual((status, headers["Location"]), (301, "/"))

    def test_static_files_stay_in_their_folder(self) -> None:
        for path in ("/ui/../profiles.json", "/ui/%2e%2e/profiles.json", "/ui/../state.py", "/ui/%2e%2e/state.py", "/advanced/../serve/controller.py", "/advanced/scripts/mock_tabby.py"):
            self.assertNotEqual(self.request("GET", path)[0], 200, path)
        _, headers, page = self.request("GET", "/advanced/")
        self.assertIn(b"<html", page)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])


class PhoneTest(ServerCase):
    def setUp(self):
        super().setUp()
        # Exercise the real foreground process lifetime without changing the host's Serve configuration.
        write(self.bin / "tailscale", """#!/bin/sh
here=$(dirname "$0")
echo "$*" >> "$here/serve-calls"
case "$*" in
    'status --json') echo '{"BackendState":"Running","Self":{"DNSName":"pc.example.","UserID":1},"User":{"1":{"LoginName":"owner"}}}' ;;
    'serve status --json') echo '{"TCP":{"8098":{}},"Foreground":{"other":{"TCP":{"8099":{}}}},"AllowFunnel":{"pc.example:8100":true}}' ;;
    'serve --https=8101 http://127.0.0.1:'*)
        echo "$3" > "$here/target"
        echo "https://pc.example:8101/"
        exec sleep 60 ;;
    *) exit 1 ;;
esac
""", 0o755)

    def test_owner_and_route_boundaries(self):
        toggle = "/api/system/phone"
        self.assertEqual(self.request("POST", toggle, {"enabled": True}, token=False)[0], 401)
        self.assertFalse((self.bin / "serve-calls").exists())
        with mock.patch("companion.phone.port_free", return_value=True):
            url = self.post(toggle, {"enabled": True}, 200)["url"]
        self.assertEqual(url, "https://pc.example:8101/")
        self.assertEqual(self.get("/api/system/auth")["phone_url"], url)
        port = int((self.bin / "target").read_text().split(":")[-1])
        self.assertNotEqual(port, self.port)
        headers = {"Host": "pc.example:8101", "Tailscale-User-Login": "owner", "X-Forwarded-Proto": "https"}
        origin = {"Origin": url.rstrip("/")}

        def phone(path, body=None, **extra):
            with mock.patch.object(self, "port", port):
                return self.request("GET" if body is None else "POST", path, body, {**headers, **extra}, token=False)

        if os.getuid() != 0:
            self.assertEqual(phone("/")[0], 403)  # a local client forged all the headers
        with mock.patch("controller.root_peer", return_value=True):
            for bad in ({"Host": "localhost"}, {"Tailscale-User-Login": None}, {"Tailscale-User-Login": "guest"},
                        {"Tailscale-Funnel-Request": "?1"}, {"Origin": "https://other.example"}, {"X-Forwarded-Proto": "http"}):
                self.assertEqual(phone("/api/models", **bad)[0], 403)
            self.assertIn(b'data-runtime="phone"', phone("/")[2])
            self.assertEqual(json.loads(phone("/api/system/auth")[2]), {"writable": True})
            for path in ("/api/apps", "/api/system/folders", "/v1/models", "/metrics", "/admin", "/api/export.csv"):
                self.assertEqual(phone(path)[0], 404, path)
            for path in (toggle, "/api/system/redeem", "/api/system/launch-code", "/api/probe", "/api/protection",
                         "/api/apps/open-webui/start", "/v1/chat/completions", "/api/chat/pdf", "/api/diagnostics/run"):
                self.assertEqual(phone(path, {}, **origin)[0], 404, path)
            unrelated = self.state.jobs.start("diagnostics", None, lambda job: None, (), "Done")
            self.assertEqual(json.loads(phone("/api/jobs")[2]), {"jobs": []})
            self.assertEqual(phone(f"/api/jobs/{unrelated.id}/logs")[0], 404)
            self.assertEqual(phone(f"/api/jobs/{unrelated.id}/cancel", {}, **origin)[0], 404)
            start = "/api/models/qwen4-256k/start"
            self.installed("qwen4-256k")
            self.assertEqual(phone(start, {})[0], 403)
            self.assertEqual(phone(start, {}, Origin="https://pc.example:8098")[0], 403)
            code, _, raw = phone(start, {}, **origin)
            self.assertEqual(code, 202, raw)
            self.assertEqual(self.wait_job(json.loads(raw)["job_id"])["state"], "succeeded")
            self.assertEqual(json.loads(phone("/api/usage/bar")[2])["model"]["id"], "qwen4-256k")
            self.post(toggle, {"enabled": False}, 200)
            with self.assertRaises(ConnectionRefusedError):
                phone("/")
        self.assertEqual(self.get("/api/models")["active"]["state"], "ready")
        self.assertEqual(len((self.bin / "serve-calls").read_text().splitlines()), 3)


class ControllerSmokeTest(ServerCase):
    def test_wave3_needs_no_local_build(self) -> None:
        rows = self.get("/api/models")["models"]
        ready = [row["modes"]["full_gpu"] for row in rows if "wave3" in row["id"]]
        self.assertEqual(sorted(m["slots"] for m in ready), [1, 2])
        self.assertEqual(sorted(m["draft"] for m in ready), ["dflash2", "mtp"])
        self.assertTrue(all(m["fit"] == "tight" and m["vision"] and m["context"] == 524288 for m in ready))

    def test_radiance_discovery_metrics_and_switch_back(self) -> None:
        model = "qwen4-35b-a3b"
        card = {"id": model, "state": "resident", "owned_by": "radiance", "max_model_len": 262144,
                "capabilities": {"image": False}}
        health = {"models": {model: "resident"}}
        metrics = """
radiance:prefill_tokens_total{model_name="qwen4-35b-a3b",engine="0"} 402
radiance:decode_tokens_total{model_name="qwen4-35b-a3b",engine="0"} 100
vllm:request_success_total{model_name="qwen4-35b-a3b",engine="0",finished_reason="stop"} 3
vllm:request_success_total{model_name="qwen4-35b-a3b",engine="0",finished_reason="length"} 1
vllm:num_requests_running{model_name="qwen4-35b-a3b",engine="0"} 2
radiance:decode_tokens_per_second{model_name="qwen4-35b-a3b",engine="0"} 131.7
"""
        replies = {"/health": health, "/v1/models": {"data": [{**card, "id": "x", "parent": model}, card]},
                   "/metrics": metrics}

        def fetch(path, *args, **kwargs):
            return (200 if path in replies else 404, replies.get(path), None, 1)

        with mock.patch.object(self.state, "fetch_upstream_json", fetch):
            self.assertEqual(self.state.poll_status_once(), "ok")
            self.assertEqual(self.get("/v1/models")["data"][0]["max_model_len"], 262144)
            self.assertEqual(len(self.get("/v1/models")["data"]), 1)
            replies["/v1/models"]["data"].append({**card, "state": None, "id": model + ":edited", "parent": model})
            self.assertEqual([m["id"] for m in self.get("/v1/models")["data"]], ["exl3-local", model + ":edited"])
            self.assertEqual(self.get("/api/usage/bar")["speed"]["jobs"], 2)
            self.assertEqual(self.state.models.model_card()["served_model"], model)
            self.assertEqual(self.state.usage.counters, (100, 402, 4))
            self.assertEqual(self.get("/api/usage/bar")["speed"]["now_tps"], 131.7)
            self.assertEqual(self.request("POST", "/run/test/admin/reload", {})[0], 404)
            health["models"][model] = card["state"] = "loading"
            self.assertEqual(self.state.poll_status_once(), "down")
            self.assertFalse(self.get("/v1/models")["data"])
            replies["/v1/models"] = {"data": [{"id": "tabby-model"}]}
            replies["/v1/model"] = {"id": "tabby-model", "parameters": {"max_seq_len": 98048}}
            self.assertEqual(self.get("/v1/models")["data"][0]["max_model_len"], 98048)
            self.assertFalse(self.state.radiance)
            # A status poll can also be the first request after a CLI switch.
            self.state.radiance = True
            replies.update({"/health": {"status": "healthy"}, "/v1/status": {"model": "tabby-model"}})
            self.assertEqual(self.state.poll_status_once(), "ok")
            self.assertFalse(self.state.radiance)
            self.assertEqual(self.state.usage.model, "tabby-model")

    def test_first_launch_uses_glimmer_desktop_on_a_free_card(self) -> None:
        pick = self.get("/api/system/detect")["recommendation"]
        self.assertEqual((pick["profile_id"], pick["mode"], pick["env"]),
                         ("glimmer-256k", "desktop", {"MODEL": "glimmer", "CTX": "128k", "EXL3_DESKTOP": "1"}))
        catalog = self.get("/api/models")
        recommended, = [m for m in catalog["models"] if m["recommended"]]
        self.assertEqual((catalog["default_mode"], recommended["id"], recommended["context"], recommended["slots"]),
                         ("desktop", pick["profile_id"], 130816, 2))
        self.installed(pick["profile_id"])
        self.start_model(pick["profile_id"])
        self.assertEqual(self.run_env()["CTX"], "128k")
        self.start_model(pick["profile_id"], mode="full_gpu", confirm=["replace_running"])
        self.assertEqual(self.run_env()["CTX"], "256k")

    def test_live_control_requires_an_owned_matching_server(self) -> None:
        endpoint = "/api/models/glimmer-256k/ablation"
        self.post(endpoint, {"enabled": "false"}, 400)
        self.post(endpoint, {"enabled": True}, 409)
        self.installed("glimmer-256k")
        self.start_model("glimmer-256k", mode="desktop")
        self.post(endpoint, {"enabled": True}, 409)
        server = self.state.models.container(max_age=0)
        server["live"] = True
        with mock.patch.object(self.state.models, "container", return_value=server), mock.patch.object(
            self.state.models, "_control", return_value="on"
        ) as control:
            self.post("/api/models/glimmer-128k/ablation", {"enabled": True}, 409)
            result = self.post(endpoint, {"enabled": True}, 200)
            self.assertTrue(result["ablation"])
            control.assert_called_once_with("podman", server["id"], "on")

    def test_qwen_catalog_only_offers_profiles_with_local_vectors(self) -> None:
        def available():
            return {m["id"] for m in self.get("/api/models")["models"] if m["ablation_profile"]}
        glimmer = {"glimmer-256k", "glimmer-128k"}
        self.assertEqual(available(), glimmer)
        write(self.models_dir / "ablation/qwen4-35b-a3b.gguf", "fixture")
        radiance = {"qwen4-radiance-iq4r-256k", "qwen4-radiance-iq3r-256k"}
        self.assertEqual(available(), glimmer | radiance)
        write(self.models_dir / "ablation/qwen4-35b-a3b.safetensors", "fixture")
        self.assertEqual(available(), glimmer | radiance | {"qwen4-256k", "qwen4-1m"})

    def test_restart_preserves_idle_switch(self) -> None:
        self.installed("glimmer-256k")
        self.start_model("glimmer-256k", mode="desktop", overrides={"EXL3_ABLATION": "1"})
        server = self.state.models.container(max_age=0)
        server.update(live=True)
        with mock.patch.object(self.state.models, "container", return_value=server), mock.patch.object(
            self.state.models, "_control", side_effect=["off", None]
        ) as control:
            self.get("/api/usage/bar")
            control.assert_not_called()
            self.assertFalse(self.get("/api/models")["active"]["ablation"])
            job = self.post("/api/models/glimmer-256k/start", {"restart": True, "confirm": ["replace_running"]})
            self.assertEqual(control.call_count, 2)
        self.assertEqual(self.wait_job(job["job_id"])["state"], "succeeded")
        self.assertEqual(self.run_env()["EXL3_ABLATION"], "0")
        self.assertEqual(self.run_env()["EXL3_LIVE_ABLATION"], "1")

    def test_glimmer_restart_toggles_ablation(self) -> None:
        self.installed("glimmer-256k")
        self.start_model("glimmer-256k", mode="desktop", overrides={"EXL3_ABLATION": "1", "CTX": "64k"})
        self.assertTrue(self.get("/api/models")["active"]["ablation"])
        self.start_model("glimmer-256k", restart=True, overrides={"EXL3_ABLATION": "0"}, confirm=["replace_running"])
        self.assertFalse(self.get("/api/models")["active"]["ablation"])
        self.assertEqual(self.run_env()["CTX"], "64k")

    def test_restart_after_an_update_uses_the_new_desktop_limits(self) -> None:
        # Older Desktop presets had no VRAM limit, and their larger settings don't fit under it.
        self.installed("qwen38-96k")
        self.start_model("qwen38-96k", mode="desktop", overrides={"CTX": "96k", "BATCH": "2"})
        last = self.state.store.get("last_start")
        del last["env"]["EXL3_DESKTOP"]
        self.state.store.set(last_start=last)
        self.start_model("qwen38-96k", restart=True, confirm=["replace_running"])
        env = self.run_env()
        self.assertEqual((env["CTX"], env["BATCH"], env["EXL3_DESKTOP"]), ("56k", "2", "1"))
        self.wait_job(self.post("/api/models/pause", {"when": "now"})["job_id"])
        paused = self.state.store.get("paused")
        del paused["env"]["EXL3_DESKTOP"]
        paused["env"]["CTX"] = "96k"
        self.state.store.set(paused=paused)
        self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")
        env = self.run_env()
        self.assertEqual((env["CTX"], env["BATCH"], env["EXL3_DESKTOP"]), ("56k", "2", "1"))
        # Smaller settings of the user's own already fit, and Full GPU has no limit.
        glimmer, nemo = CATALOG.require("glimmer-256k"), CATALOG.require("nemochonk-256k")
        self.assertEqual(glimmer.updated("desktop", {"MODEL": "glimmer", "CTX": "64k"})["CTX"], "64k")
        env = nemo.updated("desktop", {"MODEL": "nemochonk", "SPLIT": "450", "CHUNK": "8192"})
        self.assertEqual((env["CTX"], env["SPLIT"], env["CHUNK"], env["DRAFT"]), ("192k", "450", "4096", "mtp"), "MTP needs more VRAM")
        self.assertEqual(glimmer.updated("full_gpu", {"CTX": "256k"}), {"CTX": "256k"})

    def test_nemochonk_from_before_its_new_drafter(self) -> None:
        self.installed("nemochonk-256k")
        nemo = CATALOG.require("nemochonk-256k")
        shutil.rmtree(self.models_dir / nemo["files"][1]["dir"])
        with mock.patch.object(self.state.models, "_run_script") as run:
            self.wait_job(self.post("/api/models/nemochonk-256k/download")["job_id"])
        self.assertEqual(run.call_args.args[2]["DRAFT"], "dflash2-tlwu")
        # An earlier start keeps the settings it ran with, and doesn't need the drafter.
        self.start_model("nemochonk-256k", mode="full_gpu", overrides={"CTX": "256k", "SPLIT": "368", "DRAFT": "mtp"}, confirm=["low_ram"])
        last = self.state.store.get("last_start")
        for key in ("CTX", "CHUNK", "DRAFT"):
            del last["env"][key]  # the launcher only records what was set
        self.state.store.set(last_start=last)
        self.assertEqual(nemo.expected("full_gpu", last["env"])["context"], 261888)
        self.start_model("nemochonk-256k", restart=True, confirm=["replace_running", "low_ram"])
        env = self.run_env()
        self.assertEqual((env["CTX"], env["SPLIT"], env["CHUNK"], env["DRAFT"]), ("256k", "368", "12288", "mtp"))
        self.wait_job(self.post("/api/models/pause", {"when": "now"})["job_id"])
        with mock.patch.object(self.state.models.system, "ram", return_value={"total_gib": 30.2, "available_gib": 26.0, "class_gb": 32}):
            self.post("/api/models/nemochonk-256k/start", {"mode": "full_gpu", "confirm": ["large_download"]}, 409)  # 512k needs more
            self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")

    def test_start_switch_stop_usage_bar_and_proxy(self) -> None:
        self.installed("qwen4-256k", "qwen38-96k")
        view = self.start_model("qwen4-256k")
        self.assertEqual(view["result"], {"profile_id": "qwen4-256k", "alias": "exl3-local", "context": 261888})
        env = self.run_env()
        self.assertEqual((env["MODEL"], env["SPLIT"], env["CT"]), ("qwen4", "128", "podman"))
        self.assertNotIn("EXL3_TUNING", env)
        catalog = self.get("/api/models")
        active = catalog["active"]
        self.assertEqual((active["mode"], active["context"], active["slots"]), ("full_gpu", 261888, 4))
        inkling = next(m for m in catalog["models"] if m["id"] == "inkling-128k")
        desktop = inkling["modes"]["desktop"]
        self.assertEqual(desktop["draft"], "mtp")
        for mode in ("desktop", "full_gpu"):
            for key in ("speed_tps", "direct_tps", "prefill_tps"):
                self.assertGreater(inkling["modes"][mode][key], 0)
        self.assertGreater(desktop["free_ram_gib"], 0)
        self.assertGreater(desktop["max_held_mib"], 0)
        self.assertEqual([m["id"] for m in self.get("/v1/models")["data"]], ["exl3-local"])

        err = self.post("/api/models/qwen38-96k/start", {}, 409)["error"]
        self.assertEqual((err["code"], err["confirm"]), ("needs_confirm", ["replace_running"]))
        self.start_model("qwen38-96k", confirm=["replace_running"])
        self.assertEqual(self.get("/api/models")["active"]["id"], "qwen38-96k")

        self.tabby.active_jobs["x"] = {"stage": "generating", "tokens_per_second": 141.84, "prompt_tokens": 9, "gen_tokens": 5}
        self.state.poll_status_once()
        bar = self.get("/api/usage/bar")
        self.assertEqual((bar["state"], bar["speed"]["now_tps"]), ("generating", 141.8))

        code, _, raw = self.request("POST", "/v1/chat/completions", {"model": "exl3-local", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 4}, token=False)
        self.assertEqual((code, json.loads(raw)["object"]), (200, "chat.completion"))
        self.assertEqual(len(self.get("/api/logs", token=False)["requests"]), 1)
        self.assertEqual(self.get("/api/metrics/summary?window=1h", token=False)["requests"], 1)
        series = self.get("/api/metrics/series?window=1h&step=30s", token=False)
        self.assertIn("gen_tps", series)
        self.assertIn("ttft_ms", series)

        self.assertEqual(self.post("/api/models/stop", {}, 409)["error"]["confirm"], ["requests_in_flight"])
        self.assertEqual(self.wait_job(self.post("/api/models/stop", {"confirm": ["requests_in_flight"]})["job_id"])["state"], "succeeded")
        self.assertEqual(self.get("/api/models")["active"]["state"], "stopped")
        self.post("/api/models/stop", {}, 409)

    def test_custom_launch_without_server_limits(self) -> None:
        models = self.state.models
        env = {"MODEL": "qwen4", "CTX": "64k", "BATCH": "1", "SPLIT": "144"}
        with (mock.patch.object(self.state.usage, "snapshot", return_value={"ready": True, "since_ms": 1}),
              mock.patch.object(models, "model_card", return_value={}),
              mock.patch.object(models, "container", return_value={"running": True, "env": env})):
            live = models.active()
            self.assertEqual((live["mode"], live["context"], live["slots"]), (None, 64 * 1024 - 256, 1))

    def test_9060_xt_first_launch(self) -> None:
        for size in (16304, 8176):
            gpu = FakeMachine(self.tmp / str(size), device="0x7590", gfx=120000, vram_mib=size).system().gpu()
            with mock.patch.object(self.state.system, "gpu", return_value=gpu):
                detected = self.get("/api/system/detect")
                if size == 16304:
                    self.assertFalse(detected["blockers"])
                    self.assertEqual(detected["recommendation"]["profile_id"], "glimmer-256k")
                else:
                    self.assertIn("16 GB RX 9060 XT", detected["blockers"][0]["title"])

    def test_detect_storage_space_and_diagnostics(self) -> None:
        d = self.get("/api/system/detect")
        self.assertEqual((d["gpu"]["held_mib"], d["engine"]["selected"], d["recommendation"]["profile_id"]), (57, "podman", "glimmer-256k"))
        self.assertEqual(self.post("/api/system/onboarding", {"complete": True}, 200), {"onboarding_complete": True})
        folder = self.tmp / "other"
        self.assertEqual(self.post("/api/system/storage", {"models_dir": str(folder)}, 200)["models_dir"], str(folder))
        with mock.patch.object(System, "folder", return_value={"writable": True, "free_gb": 12.0, "kind": "ssd", "fs": "btrfs"}):
            self.assertIn("only 12 GB is free", self.post("/api/models/qwen4-256k/download", {}, 409)["error"]["message"])
        report = self.post("/api/diagnostics/run", {"deep": False}, 200)
        with mock.patch.object(self.state.apps.executor, "secrets", return_value=["executors-own-key"]):
            code, _, text = self.request("GET", f"/api/diagnostics/{report['report_id']}")
        self.assertEqual(code, 200)
        self.assertIn(controller.tabby_telemetry.VERSION.encode(), text)
        self.assertIn(b"### System", text)
        self.assertNotIn(b"letmein123", text)
        self.assertNotIn(b"executors-own-key", text)


class PauseTest(ServerCase):
    CHAT = {"messages": [{"role": "user", "content": "hi"}], "stream": True}

    def setUp(self) -> None:
        super().setUp()
        self.installed("qwen4-256k")
        self.enterContext(mock.patch.object(self.state.models, "_wait_for_vram"))  # the fake card's never changes

    def settings(self) -> dict[str, str]:
        return {k: v for k, v in self.run_env().items() if k in ("MODEL", "CTX", "SPLIT", "BATCH", "VISION", "EXL3_CUSTOM")}

    def pause(self, **body: Any) -> dict[str, Any]:
        return self.wait_job(self.post("/api/models/pause", body)["job_id"])

    def wait_for(self, check: Any) -> None:
        deadline = time.monotonic() + 10
        while not check():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)

    def slow_chat(self) -> tuple[threading.Thread, list[Any]]:
        """A request that runs until self.tabby.tps goes up."""
        self.tabby.tps = 15.0
        answer: list[Any] = []
        thread = threading.Thread(target=lambda: answer.extend(self.request("POST", "/v1/chat/completions", self.CHAT, token=False)))
        thread.start()
        self.wait_for(lambda: self.state.models.gate.count == 1 and self.tabby.active_jobs)
        return thread, answer

    def test_gpu_optimizations_apply_to_new_exl3_launches_only(self) -> None:
        path = "/api/system/gpu-optimizations"
        self.assertTrue(self.get("/api/system/detect")["gpu_optimizations"])
        self.post(path, {"enabled": "0"}, 400)
        self.post(path, {"enabled": False}, 200)
        self.assertFalse(Store(self.state.store.root).get("gpu_optimizations"))
        with mock.patch.object(self.state.models.catalog.require("glimmer-radiance-256k"), "downloaded", return_value=True):
            self.start_model("glimmer-radiance-256k", mode="full_gpu")
        self.assertNotIn("EXL3_TUNING", self.run_env())
        self.start_model("qwen4-256k", confirm=["replace_running"])
        self.assertEqual(self.run_env()["EXL3_TUNING"], "0")
        self.assertEqual(self.pause()["state"], "succeeded")
        self.post(path, {"enabled": True}, 200)
        self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")
        self.assertEqual(self.run_env()["EXL3_TUNING"], "0")
        self.start_model("qwen4-256k", restart=True, confirm=["replace_running"])
        self.assertNotIn("EXL3_TUNING", self.run_env())

    def test_capped_full_gpu_survives_pause(self):
        # At 64k both Glimmer 3.5 bpw presets have identical container settings.
        self.installed("glimmer-128k")
        self.post("/api/system/exl3-settings", {"limit_context_64k": True}, 200)
        self.start_model("glimmer-128k", mode="full_gpu")
        self.assertEqual(self.run_env()["CTX"], "64k")
        self.assertEqual(self.pause()["state"], "succeeded")
        self.post("/api/system/exl3-settings", {"limit_context_64k": False}, 200)
        self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")
        self.start_model("glimmer-128k", restart=True, confirm=["replace_running"])
        self.assertEqual(self.run_env()["CTX"], "128k")

    def test_exl3_troubleshooting_restart_resume_and_report(self):
        path = "/api/system/exl3-settings"
        self.installed("glimmer-256k")
        defaults = self.state.store.exl3_settings()
        for bad in ({"hip_memory_caching": "0"}, {"engine": True}, {}):
            self.post(path, bad, 400)
        prefs = {key: not value for key, value in defaults.items()}
        self.assertEqual(self.post(path, prefs, 200), prefs)
        self.assertEqual(Store(self.state.store.root).exl3_settings(), prefs)
        catalog = {m["id"]: m for m in self.get("/api/models")["models"]}
        desktop = catalog["glimmer-256k"]["modes"]["desktop"]
        self.assertEqual((desktop["context"], desktop["draft"]), (64 * 1024 - 256, "none"))
        self.assertEqual(catalog["inkling-128k"]["modes"]["desktop"]["env"]["CTX"], "32k")
        self.assertEqual(catalog["qwen38-96k"]["modes"]["desktop"]["draft"], "dflash2")
        self.assertEqual(catalog["qwen4-1m"]["modes"]["full_gpu"]["env"]["CTX"], "1m")
        self.assertNotIn("PYTORCH_NO_HIP_MEMORY_CACHING", catalog["glimmer-radiance-256k"]["advanced"])
        question = self.post("/api/models/glimmer-256k/start", {"mode": "desktop"}, 409)
        self.assertEqual(question["error"]["confirm_code"], "uncached_hip")
        self.start_model("glimmer-256k", mode="desktop", confirm=["uncached_hip"])
        self.assertEqual(self.pause()["state"], "succeeded")
        self.post(path, defaults, 200)
        self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")
        env = self.run_env()
        self.assertEqual([env[k] for k in ("CTX", "DRAFT", "EXL3_TUNING", "PYTORCH_NO_HIP_MEMORY_CACHING")],
                         ["64k", "none", "0", "1"])
        report = self.post("/api/diagnostics/run", {"deep": False}, 200)
        text = self.request("GET", f"/api/diagnostics/{report['report_id']}")[2].decode()
        self.assertIn("Next start: GPU optimizations on, HIP memory caching on, speculative decoding on", text)
        self.assertIn("Running (glimmer-256k): GPU optimizations off, HIP memory caching off, speculative decoding off", text)
        self.start_model("glimmer-256k", restart=True, confirm=["replace_running"])
        self.assertEqual(self.run_env()["CTX"], "128k")
        for key in ("DRAFT", "EXL3_TUNING", "PYTORCH_NO_HIP_MEMORY_CACHING"):
            self.assertNotIn(key, self.run_env())

    def idle(self):
        self.state.models.check_idle()
        self.state.models.last_activity -= 901
        self.state.models.check_idle()

    def test_idle_unload_and_wake_on_request(self):
        self.start_model("qwen4-256k", mode="desktop", overrides={"SPLIT": "170"})
        self.idle()
        self.assertTrue(self.tabby.loaded, "off by default")
        self.post("/api/system/desktop", {"name": "idle", "enabled": True}, 200)
        thread, answer = self.slow_chat()
        self.idle()
        self.assertTrue(self.tabby.loaded)
        self.tabby.tps = 5000
        thread.join(10)
        self.assertEqual(answer[0], 200)
        self.state.poll_status_once()
        self.idle()
        active = self.get("/api/models")["active"]
        self.assertTrue(active["auto_resume"])
        self.assertEqual(active["vision"], self.tabby.use_vision)
        self.assertEqual(self.get("/api/usage/bar")["state"], "sleeping")
        self.assertEqual(self.get("/v1/models")["data"][0]["status"], "sleeping")
        self.assertFalse(self.tabby.loaded)
        with mock.patch.object(self.state.models, "resume", wraps=self.state.models.resume) as resume:
            result = []
            def request():
                result.append(self.request("POST", "/run/test/v1/chat/completions", self.CHAT, token=False)[0])
            threads = [threading.Thread(target=request) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(10)
            self.assertEqual(result, [200, 200])
            self.assertEqual(resume.call_count, 1)
        self.assertEqual(self.settings()["SPLIT"], "170")

    def test_interrupt_a_shared_wake(self):
        models = self.state.models
        self.state.store.set(idle=True)
        for action in ("pause", "stop", "cancel", "failure"):
            self.start_model("qwen4-256k")
            self.idle()
            loading = threading.Event()
            def delayed(job, *_):
                loading.set()
                if action == "failure" or not job.cancel_event.wait(5):
                    raise JobFailed("load failed")
                job.check_cancelled()

            with mock.patch.object(models, "_run_script", side_effect=delayed) as launch:
                results = []
                waiters = [threading.Thread(target=lambda: results.append(models.admit()[0])) for _ in range(2)]
                for waiter in waiters:
                    waiter.start()
                self.assertTrue(loading.wait(2))
                if action == "cancel":
                    self.post(f"/api/jobs/{models._automatic.id}/cancel")
                elif action != "failure":
                    job = self.wait_job(self.post("/api/models/" + action)["job_id"])
                    self.assertEqual(job["state"], "succeeded", job)
                for waiter in waiters:
                    waiter.join(5)
                self.assertEqual(results, [None, None])
                self.assertEqual(launch.call_count, 1)
                self.assertFalse(self.tabby.loaded)
                self.assertFalse(models.sleeping(models.paused()))
                self.assertFalse(self.state.store.get("restore_allowed"))

    def test_manual_actions_override_idle_and_login(self):
        self.state.store.set(idle=True)
        for action in ("pause", "stop"):
            self.start_model("qwen4-256k")
            self.idle()
            self.assertFalse(self.tabby.loaded)
            self.assertEqual(self.wait_job(self.post("/api/models/" + action)["job_id"])["state"], "succeeded")
            self.state.models.restore()
            self.assertNotEqual(self.request("POST", "/v1/chat/completions", self.CHAT, token=False)[0], 200)
            self.assertFalse(self.tabby.loaded)

    def shut_down(self):
        """The container stays, as after a reboot."""
        write(self.tabby.container, self.tabby.container.read_text().replace('"Running": true', '"Running": false'))
        self.state.poll_status_once()
        self.state.models.container(max_age=0)

    def test_restore_at_boot(self):
        models, offline = self.state.models, self.tmp / "offline"
        self.enterContext(mock.patch("companion.models.BOOT_POLL_S", 0.02))
        said = self.enterContext(mock.patch("builtins.print"))
        self.start_model("qwen4-256k", overrides={"SPLIT": "170"})
        self.shut_down()
        kfd = self.machine.root / "dev/kfd"
        kfd.unlink()
        self.models_dir.rename(offline)

        def wait_for(text):
            deadline = time.monotonic() + 10
            while text not in str(said.call_args_list):
                self.assertLess(time.monotonic(), deadline, said.call_args_list)
                time.sleep(0.02)

        boot = threading.Thread(target=models.restore_at_boot)
        boot.start()
        wait_for("/dev/kfd is missing")
        write(kfd, "")
        wait_for("files aren't in")
        self.assertFalse(self.tabby.loaded)
        offline.rename(self.models_dir)
        boot.join(10)
        self.assertTrue(self.tabby.loaded)
        self.assertEqual(self.settings()["SPLIT"], "170")

        self.shut_down()
        self.models_dir.rename(offline)
        with mock.patch("companion.models.BOOT_WAIT_S", 0.0):
            models.restore_at_boot()
        active = self.get("/api/models")["active"]
        self.assertEqual((active["state"], (active["error"] or {}).get("code")), ("failed", "restore_failed"))
        self.assertTrue(self.state.store.get("restore_allowed"), "the next boot tries again")

        for action, state in (("pause", "paused"), ("stop", "stopped")):  # while it still waits, such as for a game
            said.reset_mock()
            boot = threading.Thread(target=models.restore_at_boot)
            boot.start()
            wait_for("files aren't in")
            self.assertEqual(self.get("/api/models")["active"]["state"], "starting")
            self.assertEqual(self.wait_job(self.post("/api/models/" + action)["job_id"])["state"], "succeeded")
            offline.rename(self.models_dir)
            boot.join(10)
            self.assertFalse(boot.is_alive() or self.tabby.loaded or self.state.store.get("restore_allowed"))
            self.assertEqual(self.get("/api/models")["active"]["state"], state)
            self.start_model("qwen4-256k")
            self.shut_down()
            self.models_dir.rename(offline)
        offline.rename(self.models_dir)

        run_script, tries = models._run_script, []

        def no_network_yet(job, *args):
            tries.append(job)
            if len(tries) == 1:
                raise JobFailed("Couldn't pull the image")
            run_script(job, *args)

        with mock.patch.object(models, "_run_script", side_effect=no_network_yet):
            models.restore_at_boot()
        self.assertEqual((len(tries), self.tabby.loaded), (2, True))
        self.shut_down()

        self.state.store.set(idle=True, paused={**self.state.store.get("last_start"), "name": "Qwen4", "idle": True})
        said.reset_mock()
        kfd.unlink()
        boot = threading.Thread(target=models.restore_at_boot)
        boot.start()
        wait_for("/dev/kfd is missing")
        self.models_dir.rename(offline)
        code, _, raw = self.request("POST", "/v1/chat/completions", self.CHAT, token=False)
        self.assertEqual((code, b"once the computer is ready" in raw), (503, True))
        offline.rename(self.models_dir)
        write(kfd, "")
        boot.join(10)
        self.assertTrue(self.tabby.loaded, "a request while it waited changed nothing")
        self.state.store.set(idle=False)
        self.shut_down()

        self.tabby.container.unlink()  # container/run.sh stop
        models.restore_at_boot()
        self.assertFalse(self.tabby.loaded)

    def test_login_restore_needs_a_download_and_respects_stop(self):
        self.start_model("qwen4-256k", mode="desktop", overrides={"SPLIT": "170"})
        self.shut_down()
        self.models_dir.rename(self.tmp / "offline")
        self.state.models.restore()
        self.assertFalse(self.tabby.loaded)
        (self.tmp / "offline").rename(self.models_dir)
        self.state.models.restore()
        self.assertTrue(self.tabby.loaded)
        self.assertEqual(self.settings()["SPLIT"], "170")
        self.wait_job(self.post("/api/models/stop")["job_id"])
        self.state.models.restore()
        self.assertFalse(self.tabby.loaded)
        self.start_model("qwen4-256k")
        self.shut_down()
        with mock.patch.object(self.state.models, "_require_engine", side_effect=ApiError("unavailable", "offline")):
            self.state.models.restore()
        self.assertIsNone(self.state.models.paused())
        self.assertEqual(self.get("/api/models")["active"]["error"]["message"], "Couldn't restore Qwen4 35B. offline")
        self.state.models.restore()
        self.assertTrue(self.tabby.loaded, "a refusal isn't the last word")

    def test_resume_brings_back_the_same_settings(self) -> None:
        self.start_model("qwen4-256k", mode="desktop", overrides={"SPLIT": "170", "CTX": "128k", "BATCH": "2", "VISION": "0"})
        before, mode = self.settings(), self.get("/api/models")["active"]["mode"]
        self.assertEqual(self.pause()["state"], "succeeded")
        self.assertFalse((self.bin / "container.json").exists())
        active = self.get("/api/models")["active"]
        self.assertEqual((active["state"], active["id"], active["mode"]), ("paused", "qwen4-256k", mode))
        self.assertIn("Experts per layer in RAM: 170 · Image input: off", active["summary"])
        self.assertEqual(self.get("/api/usage/bar")["paused"], active["summary"])

        code, headers, raw = self.request("POST", "/v1/chat/completions", self.CHAT, token=False)
        self.assertEqual((code, headers["X-Should-Retry"], json.loads(raw)["error"]["code"]), (503, "false", "model_paused"))
        for path in ("/v1/responses", "/run/game/v1/messages"):
            code, headers, raw = self.request("POST", path, self.CHAT, token=False)
            self.assertEqual((code, headers["X-Should-Retry"], json.loads(raw)["error"]["code"]), (503, "false", "model_paused"))
            if path.endswith("/messages"):
                self.assertEqual(json.loads(raw)["type"], "error")
        self.assertEqual(self.get("/v1/models")["data"][0]["status"], "paused")
        self.assertEqual(self.get("/api/logs")["requests"], [])
        self.assertEqual(Store(self.state.store.root).get("paused")["env"]["SPLIT"], "170", "survives a restart")

        (self.bin / "env").unlink()
        self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "succeeded")
        self.assertEqual((self.settings(), self.get("/api/models")["active"]["mode"]), (before, mode))
        self.post("/api/models/resume", {}, 409)

    def test_settings_of_a_server_that_the_script_started(self) -> None:
        env = {"MODEL": "qwen4", "CTX": "200k", "SPLIT": "133", "BATCH": "", "EXL3_CUSTOM": "7"}
        run(["bash", str(self.tmp / "recipe/container/run.sh")], env=env)
        self.state.poll_status_once()
        self.pause()
        self.wait_job(self.post("/api/models/resume")["job_id"])
        self.assertEqual({k: self.settings().get(k, "") for k in env}, env)

    def test_finish_waits_and_takes_nothing_new(self) -> None:
        self.start_model("qwen4-256k")
        thread, whole = self.slow_chat()
        error = self.post("/api/models/pause", {}, 409)["error"]
        self.assertEqual((error["choices"], error["requests"]), (["finish", "now"], 1))
        job = self.post("/api/models/pause", {"when": "finish"})["job_id"]
        self.wait_for(lambda: self.get("/api/usage/bar")["state"] == "draining")
        kept = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(kept.close)
        kept.request("POST", "/v1/chat/completions", json.dumps(self.CHAT))
        answer = kept.getresponse()
        self.assertEqual((answer.status, answer.read()[:9]), (503, b'{"error":'))
        self.assertTrue((self.bin / "container.json").exists())
        self.post(f"/api/jobs/{job}/cancel")
        self.assertEqual(self.wait_job(job)["state"], "cancelled")
        self.assertEqual((self.get("/api/models")["active"]["state"], self.state.store.get("paused")), ("ready", None))

        job = self.post("/api/models/pause", {"when": "finish"})["job_id"]
        self.tabby.tps = 1000.0
        self.assertEqual(self.wait_job(job)["state"], "succeeded")
        thread.join(10)
        self.assertEqual(whole[0], 200)
        self.assertIn(b"[DONE]", whole[2])
        self.wait_job(self.post("/api/models/resume")["job_id"])
        kept.request("GET", "/v1/status")
        answer = kept.getresponse()
        answer.read()
        self.assertEqual(answer.status, 200, "a refused request leaves nothing behind on its connection")

    def test_now_ends_the_wait(self) -> None:
        self.start_model("qwen4-256k")
        thread, _ = self.slow_chat()
        job = self.post("/api/models/pause", {"when": "finish"})["job_id"]
        self.assertEqual(self.post("/api/models/pause", {"when": "now"})["job_id"], job)
        self.assertEqual(self.wait_job(job)["state"], "succeeded")
        self.tabby.tps = 1000.0
        thread.join(10)

    def test_a_silent_server_counts_as_busy(self) -> None:
        self.start_model("qwen4-256k")
        for answer in ("down", "busy"):
            with mock.patch.object(self.state, "poll_status_once", return_value=answer), mock.patch("companion.models.SILENT_S", 0.2):
                self.assertEqual(self.pause(when="finish")["error"]["code"], "not_answering")
        self.state.usage.jobs = [{"stage": "generating"}]  # as it was when the server stopped answering
        with mock.patch.object(self.state, "poll_status_once", return_value="busy"), mock.patch("companion.models.LONG_PROMPT_S", 0.2):
            self.assertEqual(self.pause(when="finish")["error"]["code"], "not_answering")
        self.assertTrue((self.bin / "container.json").exists())

    def test_a_request_cut_off_while_it_arrives_never_reaches_the_next_model(self) -> None:
        self.start_model("qwen4-256k")
        body = json.dumps(self.CHAT).encode()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(conn.close)
        conn.putrequest("POST", "/v1/chat/completions")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body[:5])
        self.wait_for(lambda: self.state.models.gate.count == 1)
        self.pause(when="now")
        self.wait_job(self.post("/api/models/resume")["job_id"])
        self.assertEqual(self.state.models.gate.count, 0)
        conn.send(body[5:])
        answer = conn.getresponse()
        self.assertEqual((answer.status, answer.read()[:9], self.state.models.gate.count), (503, b'{"error":', 0))

    def test_resume_cancelled_late_or_after_a_new_undervolt(self) -> None:
        self.start_model("qwen4-256k")
        write(self.machine.card / "pp_od_clk_voltage", "OD_VDDGFX_OFFSET:\n-80mV\n")
        self.pause()
        self.assertEqual(self.post("/api/models/resume", {}, 409)["error"]["confirm"], ["gpu_not_stock"])
        with mock.patch.object(self.state, "poll_status_once", return_value="down"):
            job = self.post("/api/models/resume", {"confirm": ["gpu_not_stock"]})["job_id"]
            self.wait_for(lambda: self.get(f"/api/jobs/{job}")["phase"] == "verifying")
            self.post(f"/api/jobs/{job}/cancel")
            self.assertEqual(self.wait_job(job)["state"], "cancelled")
        self.assertFalse((self.bin / "container.json").exists())
        self.assertEqual(self.get("/api/models")["active"]["state"], "paused")
        self.wait_job(self.post("/api/models/resume", {"confirm": ["gpu_not_stock"]})["job_id"])
        self.pause()
        write(self.machine.card / "mem_info_vram_used", str(950 * MIB))
        self.assertEqual(self.post("/api/models/resume", {}, 409)["error"]["confirm"], ["desktop_vram_held"], "never asked before")
        self.wait_job(self.post("/api/models/resume", {"confirm": ["desktop_vram_held"]})["job_id"])
        self.pause()
        self.wait_job(self.post("/api/models/resume")["job_id"])  # agreed to both already

    def test_failures_leave_a_way_back(self) -> None:
        self.start_model("qwen4-256k")
        with mock.patch.object(self.state.store, "set", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(self.pause()["state"], "failed")
        write(self.bin / "podman", FAKE_PODMAN.replace("rm) rm -f", "rm) exit 1; rm -f"), 0o755)
        self.assertEqual(self.pause()["state"], "failed")
        self.assertEqual((self.get("/api/models")["active"]["state"], self.state.models.gate.reason), ("ready", None))
        write(self.bin / "podman", FAKE_PODMAN, 0o755)
        self.assertEqual(self.pause()["state"], "succeeded")
        with mock.patch.object(self.state.models, "_run_script", side_effect=JobFailed("no memory")):
            self.assertEqual(self.wait_job(self.post("/api/models/resume")["job_id"])["state"], "failed")
        active = self.get("/api/models")["active"]
        self.assertEqual((active["state"], active["error"]["message"]), ("paused", "no memory"))
        self.wait_job(self.post("/api/models/resume")["job_id"])
        self.assertEqual(self.get("/api/models")["active"]["state"], "ready")

    def test_a_server_of_the_users_own_is_left_alone(self) -> None:
        with mock.patch.object(MockServer, "loaded", True):
            self.state.poll_status_once()
            self.assertIn("didn't start", self.post("/api/models/pause", {}, 409)["error"]["message"])
        self.assertNotRegex((self.bin / "calls").read_text(), r"(?m)^(stop|rm) ")

    def test_game_hook(self) -> None:
        """Its token opens only the hook, and the model comes back only if the user says so."""
        key = "k" * 40
        hook = {"headers": {"X-EXL3-Token": key}}
        self.assertEqual(self.request("POST", "/api/game/start", {}, **hook)[0], 401)
        write(self.state.store.root / "hook.token", key)
        self.assertEqual(self.request("POST", "/api/models/pause", {}, **hook)[0], 401)
        write(self.bin / "notify-send", '#!/bin/bash\nhere=$(dirname "$0"); echo "$*" >> "$here/notices"; cat "$here/answer"\n', 0o755)
        write(self.bin / "answer", "dismiss")
        notices = lambda: (self.bin / "notices").read_text() if (self.bin / "notices").exists() else ""  # noqa: E731

        self.assertEqual(json.loads(self.request("POST", "/api/game/start", {}, **hook)[2]), {"paused": False})
        self.start_model("qwen4-256k")
        self.assertEqual(json.loads(self.request("POST", "/api/game/start", {}, **hook)[2]), {"paused": True})
        self.assertNotIn("is paused", notices())
        self.request("POST", "/api/game/end", {}, **hook)
        self.wait_for(lambda: "Qwen4 35B is paused Full GPU · 256k context · 4 slots" in notices())
        self.wait_for(lambda: not [t for t in threading.enumerate() if t.name == "game-resume"])
        self.assertEqual(self.get("/api/models")["active"]["state"], "paused")
        write(self.bin / "answer", "resume")
        self.request("POST", "/api/game/end", {}, **hook)
        self.wait_for(lambda: self.get("/api/models")["active"]["state"] == "ready")


class LauncherTest(TempCase):
    def test_default_downloads_agree(self) -> None:
        write(self.tmp / "podman", '#!/bin/bash\necho "$*" >> "$HOME/calls"\n', 0o755)
        write(self.tmp / "hf", '#!/bin/bash\nmkdir -p "${!#}"\necho "$2"\n', 0o755)
        env = {"PATH": f"{self.tmp}:/usr/bin:/bin", "HOME": str(self.tmp), "CT": "podman",
               "MODELS": str(self.tmp / "m"), "MODELS_DIR": str(self.tmp / "host"), "VENV": str(self.tmp)}
        profile = CATALOG.require("glimmer-256k")
        desktop = profile.settings("desktop")
        # Inspect the resolved launch settings after download, without starting a GPU server.
        probe = """trap 'echo "selected: $MODEL $CTX"' EXIT
source "$0" download"""
        for overrides, ctx in (({}, desktop["CTX"]), ({"CTX": "96k"}, "96k"), ({"MODEL": "glimmer"}, "")):
            code, out, err = run(["bash", "-c", probe, str(REPO / "container/run.sh")], env={**env, **overrides})
            self.assertEqual(code, 0, err)
            self.assertIn(f"selected: {desktop['MODEL']} {ctx}\n", out)
        self.assertIn("/opt/glimmer.sh glimmer /models /models/draft", (self.tmp / "calls").read_text())
        for args in ([], ["default"], ["nemochonk"]):
            code, out, err = run(["bash", str(REPO / "setup/download_models.sh"), *args], env=env)
            self.assertEqual(code, 0, err)
            expected = CATALOG.require("nemochonk-256k") if args == ["nemochonk"] else profile
            self.assertEqual(out.splitlines(), [f["marker"].split("@")[0] for f in expected.files({})])

    def test_download_subcommand(self) -> None:
        """The real container/run.sh with a fake podman: downloads and never touches the server container."""
        fake = write(self.tmp / "podman", '#!/bin/bash\necho "$*" >> "$(dirname "$0")/calls"\n', 0o755)
        env = {"PATH": f"{fake.parent}:/usr/bin:/bin", "HOME": str(self.tmp), "CT": "podman", "MODEL": "qwen38", "MODELS": str(self.tmp / "m"), "COMPANION_JOB": "a" * 32}
        code, out, err = run(["bash", str(REPO / "container/run.sh"), "download"], timeout=20, env=env)
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out, r"(?m)^downloaded: qwen38 is ready")
        calls = (self.tmp / "calls").read_text().splitlines()
        labels = f"--label io.exl3.companion=1 --label io.exl3.companion.job={'a' * 32} "
        self.assertTrue(any(re.search(rf"^run --rm --name exl3-rdna4-download {labels}.* download qwen$", c) for c in calls), calls)
        self.assertFalse([c for c in calls if re.search(rf"(--name|rm -f) {CONTAINER}( |$)", c)], calls)

    def test_qwen4_image_probe_pull_and_error(self) -> None:
        """require_image_feature pulls once on probe exit 1, fails if still missing, and fails fast on exit 125."""
        fake = write(self.tmp / "podman", textwrap.dedent("""\
            #!/bin/bash
            here=$(dirname "$0"); echo "$*" >> "$here/calls"
            case $1 in
                image) exit 0 ;;
                pull) touch "$here/pulled"; exit 0 ;;
                run)
                    if [ "$3" = "--entrypoint" ]; then
                        [ -f "$here/runtime-err" ] && { echo "Error: cannot start container" >&2; exit 125; }
                        [ -f "$here/always-missing" ] && exit 1
                        [ -f "$here/pulled" ] && exit 0 || exit 1
                    fi
                    exit 0 ;;
            esac
            """), 0o755)
        env = {"PATH": f"{fake.parent}:/usr/bin:/bin", "HOME": str(self.tmp), "CT": "podman", "MODEL": "qwen4", "MODELS": str(self.tmp / "m"), "NO_TRIAGE": "1"}

        code, out, err = run(["bash", str(REPO / "container/run.sh"), "download"], timeout=20, env=env)
        self.assertEqual(code, 0, err)
        self.assertIn("pulling ", out)
        calls = (self.tmp / "calls").read_text().splitlines()
        probe_idxs = [i for i, c in enumerate(calls) if "--entrypoint sh" in c]
        pull_idxs = [i for i, c in enumerate(calls) if c.startswith("pull ")]
        self.assertEqual((len(probe_idxs), len(pull_idxs)), (2, 1), calls)
        self.assertTrue(probe_idxs[0] < pull_idxs[0] < probe_idxs[1], calls)
        for idx in probe_idxs:
            self.assertIn("has_qwen4 /opt/recipe/container/config.qwen4.yml", calls[idx])

        (self.tmp / "calls").unlink()
        (self.tmp / "pulled").unlink()
        write(self.tmp / "always-missing", "1")
        code, out, err = run(["bash", str(REPO / "container/run.sh"), "download"], timeout=20, env=env)
        self.assertEqual(code, 1)
        self.assertIn("has no Qwen4 3.65 bpw DFlash2 support", err)
        calls = (self.tmp / "calls").read_text().splitlines()
        probe_idxs = [i for i, c in enumerate(calls) if "--entrypoint sh" in c]
        pull_idxs = [i for i, c in enumerate(calls) if c.startswith("pull ")]
        self.assertEqual((len(probe_idxs), len(pull_idxs)), (2, 1), calls)
        self.assertTrue(probe_idxs[0] < pull_idxs[0] < probe_idxs[1], calls)

        (self.tmp / "calls").unlink()
        (self.tmp / "always-missing").unlink()
        write(self.tmp / "runtime-err", "1")
        code, _, err = run(["bash", str(REPO / "container/run.sh"), "download"], timeout=20, env=env)
        self.assertEqual(code, 1)
        self.assertIn("failed to inspect", err)
        self.assertIn("exit 125", err)
        self.assertIn("Error: cannot start container", err)
        self.assertEqual([c for c in (self.tmp / "calls").read_text().splitlines() if c.startswith("pull ")], [])


if __name__ == "__main__":
    unittest.main()
