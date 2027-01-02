"""Downloading, starting and stopping models with container/run.sh."""

from __future__ import annotations

import hashlib
import json
import os
import re
import select
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import tabby_telemetry

from . import CONTAINER, LABEL, MODEL_ALIAS, ApiError
from .detect import System, choose_models_dir, within
from .jobs import Cancelled, Job, JobFailed, Jobs
from .pause import Gate
from .proc import clean_env, kill_group, run
from .profiles import DESKTOP, FULL_GPU, MODES, Catalog, Profile
from .state import Store
from .storage import Library, space, transfer

if TYPE_CHECKING:
    from controller import CompanionState

MODEL_JOBS = ("start_model", "download_model", "stop_model", "pause_model")
STORAGE_JOBS = (*MODEL_JOBS, "storage_model")  # transfers stay local and exclude all model jobs
RUN_JOBS = ("start_model", "stop_model", "pause_model")  # what a model that is already downloaded has to wait for
BEFORE_REPLACING = ("checking", "pulling_image", "downloading_model", "checking_weights")  # before run.sh replaces a model
STOPPED_ON_PURPOSE = (0, 130, 143)
KILLED = 137  # our own stop deletes the container, so something else killed it: mostly Linux, when RAM runs out
OUT_OF_RAM = "The model was stopped, most likely because the computer ran out of RAM. Close other apps or browser tabs, then start it again."
IDLE_S = 15 * 60
BOOT_WAIT_S = 300.0  # for a drive or a container engine that comes up late
BOOT_POLL_S = 3.0
CONTAINER_TTL_S = 5.0
SILENT_S = 20.0  # how long a model server may fail to say whether it is busy before a pause gives up
LONG_PROMPT_S = 900.0  # the same if it was last seen at work: a 1M-token prompt takes over 9 minutes to read
SPEED_WINDOW_S = 900.0
SPEED_AFTER_S = 20.0
MAX_ETA_S = 24 * 3600
# What container/run.sh was told, as far as the container's environment shows it
RUN_SETTINGS = re.compile(
    r"MODEL|CTX|BATCH|SPLIT|CHUNK|VISION|DRAFT|PINNED|BALANCE|NOSWAP|NGRAM_RAM|EXL3_(?!MODELS$|TREE$).+|AMD_LOG_LEVEL|AMD_LOG_MASK"
    r"|AMD_SERIALIZE_KERNEL|AMD_SERIALIZE_COPY|HIP_LAUNCH_BLOCKING|PYTORCH_NO_HIP_MEMORY_CACHING"
)
RADIANCE_SETTINGS = re.compile(r"MODEL|RADIANCE_CONTROL_VECTOR|RADIANCE_DESKTOP")
MODE_NAMES = {DESKTOP: "Desktop headroom", FULL_GPU: "Full GPU"}
PROGRESS_BAR = re.compile(r"\d+%\||^\s*(Fetching|Copying blob|Copying config)\b")


def confirm_list(body: dict[str, Any]) -> list[str]:
    confirm = body.get("confirm", [])
    if not isinstance(confirm, list) or not all(isinstance(c, str) for c in confirm):
        raise ApiError("bad_request", "confirm must be a list of codes")
    return confirm


def require_confirmed(needed: list[tuple[str, str, str]], confirmed: list[str]) -> None:
    """needed: (code, message, button label). Asks for the first one the user hasn't agreed to."""
    missing = [n for n in needed if n[0] not in confirmed]
    if missing:
        code, message, label = missing[0]
        raise ApiError("needs_confirm", message, label, confirm_code=code, confirm=[n[0] for n in missing])


def count_requests(n: int) -> str:
    return "1 request is" if n == 1 else f"{n} requests are"


def exl3_flags(env: dict[str, str]) -> dict[str, bool]:
    """Only expose the troubleshooting switches, never the entire container environment."""
    return {
        "gpu_optimizations": env.get("EXL3_TUNING") != "0",
        "hip_memory_caching": env.get("PYTORCH_NO_HIP_MEMORY_CACHING") != "1",
        "desktop_limit_requested": env.get("EXL3_DESKTOP") == "1",
        "speculative_decoding": env.get("DRAFT") != "none",
    }


def boot_ms() -> int:
    """When this computer started."""
    return int((time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)) * 1000)


class Models:
    def __init__(
        self, state: CompanionState, store: Store, jobs: Jobs, system: System, catalog: Catalog,
        recipe: Path, models_dir: str | None = None,
    ) -> None:
        self.state, self.store, self.jobs, self.system, self.catalog = state, store, jobs, system, catalog
        self.recipe = recipe
        self._dir_flag = models_dir
        self._lock = threading.Lock()
        self._mode_lock = threading.Lock()
        self._last_mode: tuple[str, str] | None = None
        self._container: tuple[float, dict[str, Any] | None] | None = None
        self._card: tuple[int, dict[str, Any]] | None = None
        self._error: dict[str, Any] | None = None
        self._starting_mode: str | None = None  # of the start_model job, if there is one
        self.gate = Gate()
        self.transition = threading.RLock()
        self._automatic: Job | None = None
        self._holding = False
        self._boot_wait = False
        self.last_activity = time.monotonic()
        self._counters = {}
        self.on_ready: Callable[[Job], None] = lambda job: None  # set by Apps: tells agents the new context size

    # ---- Folder, engine and container ----

    @property
    def models_dir(self) -> Path:
        chosen = self._dir_flag or self.store.get("models_dir")
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        return Path(chosen).expanduser().absolute() if chosen else Path(cache) / "exl3-rdna4/models"

    def set_models_dir(self, path: Path) -> None:
        if self.jobs.active(STORAGE_JOBS):
            raise ApiError("busy", "Wait for the current download or start to finish first")
        self.store.set(models_dir=str(path))
        self._dir_flag = None

    def manage(self, body: dict, target: str | None = None) -> Job:
        """Move the library or delete a single quant, after confirming this exact set of files."""
        if self.jobs.active(STORAGE_JOBS):
            raise ApiError("busy", "Wait for model tasks to finish first.")
        library = Library(self.models_dir, self.catalog)
        plan = library.plan(target)
        if not plan:
            raise ApiError("conflict", "Only complete downloads with verifiable files can be managed.")
        destination = None
        if target:
            profile = self.catalog.require(target)
            group = library.groups[profile["files"][0]["dir"]]
            names = " and ".join(p.name for p in group)
            size = sum(f.allocated for f in plan.values())
            question = f"Delete the download for {names} from {library.root}? This frees about {space(size)}."
            action, done = "Delete download", "Download deleted"
        else:
            destination = choose_models_dir(body.get("models_dir"))
            if destination.is_relative_to(library.root) or any(destination.iterdir()):
                raise ApiError("conflict", "Choose an empty folder outside your current models folder.")
            disk = os.statvfs(destination)
            size = sum(f.size for f in plan.values())
            if disk.f_bavail * disk.f_frsize < size:
                raise ApiError("conflict", f"The new folder needs {space(size)} of free space.")
            question = (f"Move {space(size)} of downloads from {library.root} to {destination}? "
                        "Other files stay where they are. New downloads will use this folder.")
            action, done = "Move downloads", "Downloads moved"

        def check():
            if self.state.poll_status_once() in ("busy", "auth") or self._is_up(max_age=0) or self.requests_left() or self.paused():
                raise ApiError("conflict", "Stop the model before managing downloads.")
            engines = self.engine(refresh=True)
            for engine in ("podman", "docker"):
                if engines[engine]:
                    code, out, err = run([engine, "ps", "--format", "{{.Names}}"])
                    if (engine == "docker" and code and "unix://" in err and "permission denied" not in err.lower()
                            and re.search("cannot connect to the docker daemon|connection refused|no such file", err, re.I)):
                        continue  # CLI installed, local daemon stopped
                    if code or {CONTAINER, CONTAINER + "-download"}.intersection(out.splitlines()):
                        raise ApiError("conflict", "Check that the model and downloader are stopped.")
            if self.models_dir.resolve() != library.root or Library(library.root, self.catalog).plan(target) != plan:
                raise ApiError("conflict", "The downloads changed. Refresh and try again.")

        check()
        code = hashlib.sha256((question + repr(plan)).encode()).hexdigest()[:24]
        require_confirmed([("storage_" + code, question, action)], confirm_list(body))

        def work(job):
            def publish(path):
                self.store.set(models_dir=str(path))
                self._dir_flag = None
            try:
                transfer(job, library.root, plan, destination, check, publish)
            except (ApiError, OSError, ValueError) as exc:
                raise JobFailed(str(exc) or "A file changed. Refresh and try again.") from exc

        return self.jobs.start("storage_model", target, work, STORAGE_JOBS, done)

    def engine(self, refresh: bool = False) -> dict[str, Any]:
        return self.system.engine(self.store.get("engine"), refresh)

    def container(self, max_age: float = CONTAINER_TTL_S) -> dict[str, Any] | None:
        """The model's container, as the engine reports it."""
        with self._lock:
            if self._container is None or time.monotonic() - self._container[0] > max_age:
                current = self._inspect()
                self._container = (time.monotonic(), current)
            return self._container[1]

    def _inspect(self) -> dict[str, Any] | None:
        engine = self.engine()["selected"]
        if not engine:
            return None
        code, out, _ = run([engine, "inspect", "--type", "container", CONTAINER])
        try:
            info = json.loads(out)[0] if code == 0 else None
            if not info:
                return None
            config = info["Config"]
            labels = config.get("Labels") or {}
            # Older EXL3 launches only had the recipe entrypoint. A name alone isn't ownership.
            entry = "/opt/recipe/container/entrypoint.sh"
            if labels.get(LABEL) != "1" and config.get("Entrypoint") not in (entry, [entry]):
                return None
            st = info["State"]
            live = labels.get("io.exl3.live") == "1" and labels.get(LABEL) == "1"
            return {
                "id": info["Id"],
                "image": config.get("Image"),
                "live": live,
                "launch": labels.get(f"{LABEL}.launch"),
                "launch_mode": labels.get(f"{LABEL}.mode"),
                "running": bool(st.get("Running")),
                "exit_code": int(st.get("ExitCode") or 0),
                "oom": bool(st.get("OOMKilled")),
                "started_ms": tabby_telemetry.parse_timestamp_ms(st.get("StartedAt")),
                "finished_ms": tabby_telemetry.parse_timestamp_ms(st.get("FinishedAt")),
                "env": dict(e.split("=", 1) for e in config.get("Env") or [] if "=" in e),
            }
        except (ValueError, KeyError, IndexError, TypeError):
            return None

    @staticmethod
    def _control(engine: str, cid: str, action: str) -> str | None:
        code, out, err = run([engine, "exec", cid, "/opt/recipe/.venv/bin/python3", "/opt/rdna4/live.py", action], timeout=6)
        if code == 0 and out.strip() in ("on", "off"):
            return out.strip()
        if action == "status":
            return None
        if err.strip() == "busy":
            raise ApiError("busy", "Wait for generation to finish before changing ablation.")
        raise ApiError("unavailable", "The model did not confirm the change. Refresh to check its mode.")

    def _live_mode(self, current: dict[str, Any], *, refresh: bool) -> str | None:
        # Only explicit model queries and restarts need the control socket.
        # The usage bar must never wait on the generator or its control lock.
        cid = current["id"]
        if refresh and current["running"]:
            with self._mode_lock:
                mode = self._control(self.engine()["selected"], cid, "status")
                if mode:
                    self._last_mode = (cid, mode)
        previous = self._last_mode
        return previous[1] if previous and previous[0] == cid else None

    def set_ablation(self, profile_id: str, enabled: bool) -> dict[str, bool]:
        if not isinstance(enabled, bool):
            raise ApiError("bad_request", "enabled must be true or false")
        profile = self.catalog.require(profile_id)
        current = self.container(max_age=0)
        if (not profile.data.get("ablation_profile") or not current or not current.get("live")
                or not current["running"] or not profile.matches(current["env"]) or self.jobs.active(RUN_JOBS)):
            raise ApiError("conflict", "Start this model with live ablation first.")
        with self._mode_lock:
            result = self._control(self.engine()["selected"], current["id"], "on" if enabled else "off")
            if result:
                self._last_mode = (current["id"], result)
        return {"ablation": result == "on"}

    def session_hint(self) -> tuple[str, int | None] | None:
        c = self.container(max_age=0)
        if c and c["running"] and self.store.get("paused") and not self.jobs.active(RUN_JOBS):
            self.store.set(paused=None)  # someone started a model without us, so that one is what runs now
        return (f"{c['id'][:12]}:{c['started_ms']}", c["started_ms"]) if c and c["running"] else None

    # ---- What is running ----

    def model_card(self) -> dict[str, Any]:
        """The loaded model's real name and context, asked once per load."""
        snap = self.state.usage.snapshot()
        if not snap["ready"]:
            return {}
        if self._card is None or self._card[0] != snap["since_ms"]:
            code, data, _, _ = self.state.fetch_model(timeout=3.0)
            if code != 200 or not isinstance(data, dict):
                return {}
            params = data.get("parameters") if isinstance(data.get("parameters"), dict) else {}
            card = {
                "served_model": data.get("id"), "context": params.get("max_seq_len") or data.get("max_model_len"),
                "vision": params.get("use_vision"), "slots": params.get("max_batch_size"),
                "backend": data.get("backend", "tabby"),
            }
            self._card = (snap["since_ms"], card)
        return self._card[1]

    def running_profile(self) -> Profile | None:
        c = self.container()
        if c and c["running"]:
            return next((p for p in self.catalog.profiles if p.matches(c["env"])), None)
        # Not our container (a host install): go by the name and context it serves
        card = self.model_card()
        # Both Radiance quants advertise the same id and context. Only the launcher knows the quant.
        if card.get("backend") == "radiance":
            return None
        same = [p for p in self.catalog.profiles if p.backend == "tabby" and p["served_model"] == card.get("served_model")]
        return next((p for p in same if p["context"] == card.get("context")), same[0] if same else None)

    def active(self, *, refresh_mode: bool = False) -> dict[str, Any]:
        snap = self.state.usage.snapshot()
        job = self.jobs.active(RUN_JOBS)
        if job is not None and job.kind == "pause_model":
            if job.phase != "draining":
                return {"id": job.target, "state": "pausing", "mode": None, "since": None, "context": None, "error": None}
            draining, job = job, None  # it still runs
        else:
            draining = None
        out: dict[str, Any] = {"id": None, "state": "stopped", "mode": None, "since": None, "context": None, "error": None}
        replacing = job is not None and not (job.kind == "start_model" and job.phase in BEFORE_REPLACING and snap["ready"])
        if job is not None and replacing:
            if job.kind == "start_model":
                return {**out, "id": job.target, "state": "starting", "mode": self._starting_mode}
            return {**out, "id": job.target, "state": "stopping"}
        if snap["ready"]:
            profile = self.running_profile()
            card = self.model_card()
            mode = self.running_mode(profile)
            context, slots = card.get("context"), card.get("slots")
            # Custom container settings can have no matching preset. Never infer a host install's
            # live settings from the catalog or from an old, stopped container.
            container = self.container()
            if profile and container and container["running"]:
                env = container["env"]
                if profile.backend == "tabby":
                    out["exl3"] = exl3_flags(env)
                if "EXL3_ABLATION" in profile["overrides"]:
                    out["live_ablation"] = container.get("live", False)
                    value = env.get("EXL3_ABLATION", "0")
                    if out["live_ablation"]:
                        value = self._live_mode(container, refresh=refresh_mode and not self._in_flight())
                    out["ablation"] = None if value is None else value in ("1", "on")
                if "RADIANCE_CONTROL_VECTOR" in profile["overrides"]:
                    out["control_vector"] = env.get("RADIANCE_CONTROL_VECTOR") == "1"
                if not context:
                    context = profile.expected(mode or FULL_GPU, {**env, "CTX": env.get("CTX", "").lower()})["context"]
                if not slots:
                    batch = env.get("BATCH", "")
                    slots = int(batch) if batch.isdecimal() else profile.recipe(mode or FULL_GPU)["slots"]
            return {
                **out, "id": profile.id if profile else card.get("served_model"), "state": "draining" if draining else "ready", "mode": mode,
                "since": tabby_telemetry.epoch_ms_to_iso(snap["since_ms"]), "context": context, "slots": slots,
                "vision": card.get("vision"),
            }
        c = self.container()
        if c and c["running"]:
            profile = self.running_profile()
            return {**out, "id": profile.id if profile else None, "state": "starting", "mode": self.running_mode(profile)}
        left = self._left_running() if self._boot_wait else None
        if left:
            return {**out, "id": left[0].id, "state": "starting", "mode": left[1].get("mode")}
        saved = self.paused()
        if saved and c and not c["launch"] and (c["started_ms"] or 0) > (tabby_telemetry.parse_timestamp_ms(saved["at"]) or 0):
            self.store.set(paused=None)  # container/run.sh started another model since, and that one has ended
            saved = None
        if saved:
            return {
                **out, "id": saved["profile_id"], "state": "paused", "error": self._error, "auto_resume": self.sleeping(saved),
                "vision": saved.get("vision"), **{k: saved[k] for k in ("mode", "context", "slots", "summary")},
            }
        # Shutting the computer down kills it as well, and that's no failure
        killed_before_boot = c and c["exit_code"] == KILLED and 0 < (c["finished_ms"] or 0) < boot_ms()
        if c and (c["oom"] or c["exit_code"] not in STOPPED_ON_PURPOSE) and not killed_before_boot:
            profile = next((p for p in self.catalog.profiles if p.matches(c["env"])), None)
            why = "The model server stopped unexpectedly"
            if c["oom"] or c["exit_code"] == KILLED:
                why = OUT_OF_RAM
            error = self._error or {"code": "server_exited", "message": why, "action": None}
            return {**out, "id": profile.id if profile else None, "state": "failed", "error": error}
        if self._error:
            return {**out, "id": self._error.get("profile_id"), "state": "failed", "error": self._error}
        return out

    def running_mode(self, profile: Profile | None) -> str | None:
        """The mode our container runs in. None for a host install, or settings that are neither mode's."""
        c = self.container()
        if profile is None or not c or not c["running"]:
            return None
        last = self.store.get("last_start") or {}
        # A capped Full GPU launch can look identical to the 64k Desktop preset.
        if c.get("launch") and c["launch"] == last.get("job") and last.get("profile_id") == profile.id:
            return last.get("mode")
        if c.get("launch_mode") in MODES:
            return c["launch_mode"]
        mode = profile.mode_of(c["env"])
        if mode is None and last.get("profile_id") == profile.id:
            # The user changed one of the mode's own settings when starting it here
            changed = any(c["env"].get(k) != v for k, v in (last.get("env") or {}).items() if k != "MODEL")
            mode = None if changed else last.get("mode")
        return mode

    def _is_up(self, max_age: float = CONTAINER_TTL_S) -> bool:
        c = self.container(max_age)
        return self.state.usage.ready or bool(c and c["running"])

    def limits(self, ask: bool = True) -> tuple[int | None, bool | None]:
        """
        Context size and vision of the running model, else what the last one that ran reported. ask=False: don't wait for
        the model server, which may be busy; go by its last answer.
        """
        card = self.model_card() if ask else self._card[1] if self._card else {}
        profile = self.running_profile() if card else None
        last = self.store.get("last_start") or {}
        if profile is None:
            profile = self.catalog.get(last.get("profile_id"))
        known: dict[str, Any] = {}
        if profile is not None:
            known = {"context": profile["context"], "vision": profile["vision"]}
            if last.get("profile_id") == profile.id:
                known |= {k: last[k] for k in known if last.get(k) is not None}
        context, vision = card.get("context"), card.get("vision")
        if not isinstance(context, int) or isinstance(context, bool):
            context = known.get("context")
        if not isinstance(vision, bool):
            vision = known.get("vision")
        return context, vision

    # ---- What fits ----

    def measure(self, gpu: dict[str, Any], ram: dict[str, Any], cpu: dict[str, str], storage: dict[str, Any]) -> dict[str, Any]:
        """
        While a model is loaded, the card and RAM show the model's own use. Then use what was held before it started,
        and leave available RAM out.
        """
        up = self._is_up()
        idle = self.store.get("last_idle") or {}
        return {
            "gpu_ok": gpu["found"] and gpu["supported"],
            "vram_total_mib": gpu["vram_total_mib"],
            "held_mib": idle.get("held_mib") if up else gpu["vram_used_mib"],
            "held_source": "last_idle" if up else "live",
            "ram_gib": ram["total_gib"],
            "ram_class_gb": ram["class_gb"],
            "available_gib": None if up else ram["available_gib"],
            "storage": storage["kind"],
            "simd": cpu["simd"],
        }

    def _measure_now(self) -> dict[str, Any]:
        s = self.system
        return self.measure(s.gpu(), s.ram(), s.cpu(), s.storage(self.models_dir))

    def detect(self, refresh: bool = False) -> dict[str, Any]:
        s = self.system
        gpu, ram, cpu, storage, engine = s.gpu(), s.ram(), s.cpu(), s.storage(self.models_dir), self.engine(refresh)
        m = self.measure(gpu, ram, cpu, storage)
        recommendation = self.catalog.recommend(m)
        blockers = []

        def block(code: str, title: str, detail: str, label: str | None = None, command: str | None = None) -> None:
            action = {"label": label, "command": command} if label else None
            blockers.append({"code": code, "title": title, "detail": detail, "status": "fail", "action": action})

        if not gpu["found"]:
            block("gpu_present", "No AMD graphics card found", "RDNA4 Lab needs an RX 9070, RX 9070 XT or 16 GB RX 9060 XT.")
        elif not gpu["supported"]:
            if gpu["gfx"] == "gfx1200":
                block("gpu_supported", "These models need the 16 GB RX 9060 XT", "The 8 GB version has too little video memory.")
            else:
                block("gpu_supported", f"{gpu['name']} isn't supported", "RDNA4 Lab needs an RX 9070, RX 9070 XT or 16 GB RX 9060 XT.")
        if not engine["ready"]:
            block("engine", engine["issue"], "Models run in a container.", "Show the command" if engine["fix"] else None, engine["fix"])
        if not storage["writable"]:
            block("disk_space", "Can't write to the models folder", str(self.models_dir), "Choose another folder")
        return {
            "gpu": {**gpu, "held_mib": m["held_mib"], "held_source": m["held_source"]},
            "ram": ram, "cpu": cpu, "storage": storage, "engine": engine,
            "recommendation": recommendation,
            "blockers": blockers,
            "onboarding_complete": bool(self.store.get("onboarding_complete")),
            **self.store.exl3_settings(),
        }

    def list(self) -> dict[str, Any]:
        m = self._measure_now()
        recommendation = self.catalog.recommend(m)
        default, best = recommendation["mode"], recommendation["profile_id"]
        folder = self.models_dir
        rows = []
        prefs = self.store.exl3_settings()
        for p in self.catalog.profiles:
            modes = {}
            for mode in MODES:
                recipe, fit = p.recipe(mode), p.fit(m, self.catalog.card_mib, mode)
                options = p.troubleshooting(mode, prefs)
                env = p.settings(mode, options)
                modes[mode] = {
                    "supported": recipe["fit"] != "none", "fit": fit["fit"], "fit_reason": fit["reason"],
                    **{k: recipe[k] for k in ("context", "slots", "speed_tps", "env", "note")},
                    "direct_tps": recipe.get("direct_tps"), "prefill_tps": recipe.get("prefill_tps"),
                    "vision": p.expected(mode, env)["vision"],
                    "free_ram_gib": p.free_ram_gib(mode, env), "max_held_mib": recipe.get("max_held_mib"),
                    "draft": env.get("DRAFT", "mtp" if p["container_model"] in ("nemochonk", "radiance-breadchonk", "radiance-breadchonk-wave3") else "dflash2"),
                }
                if options and recipe["fit"] != "none":
                    modes[mode].update(context=p.expected(mode, env)["context"], env={**recipe["env"], **options},
                                       speed_tps=None, direct_tps=None, prefill_tps=None)
                    if fit["reason"] == recipe["note"]:
                        modes[mode]["fit_reason"] = None
                    modes[mode]["note"] = "EXL3 troubleshooting settings apply. See Health for details."
            env = p.settings(default, p.troubleshooting(default, prefs))
            on_disk = p.disk_bytes(folder, env)
            keys = ("served_model", "tagline", "tools", "min_ram_gb", "download_gb", "presets", "overrides")
            family = p.data.get("ablation_profile")
            available = family == "glimmer"
            if family in ("qwen4", "qwen4-radiance"):
                ext = "gguf" if family == "qwen4-radiance" else "safetensors"
                vector = folder / f"ablation/qwen4-35b-a3b.{ext}"
                available = vector.is_file() and not vector.is_symlink()
            rows.append({
                "ablation_profile": family if available else None,
                "id": p.id, "name": p.name, "backend": p.backend, **{k: p[k] for k in keys},
                "context": modes[default]["context"], "slots": modes[default]["slots"],
                "downloaded": p.downloaded(folder, env),
                "disk_gb": round(on_disk / 1e9, 1), "fit": modes[default]["fit"], "fit_reason": modes[default]["fit_reason"],
                "speed_tps": modes[default]["speed_tps"], "vision": modes[default]["vision"], "recommended": p.id == best,
                "advanced": {k: v for k, v in env.items() if k != "MODEL"}, "modes": modes,
            })
        return {"active": self.active(refresh_mode=True), "alias": MODEL_ALIAS, "default_mode": default, "models": rows}

    # ---- Actions ----

    def _require_engine(self, gpu: bool = True) -> str:
        """gpu=False: for a download, which works on a computer whose card doesn't yet."""
        works = "ready" if gpu else "can_download"
        engine = self.engine()
        if not engine[works]:
            engine = self.engine(refresh=True)  # it may have been fixed since
        if not engine[works]:
            raise ApiError("unavailable", engine["issue"], "Fix it, then try again" if engine["fix"] else None, engine["fix"])
        return engine["selected"]

    def _require_space(self, profile: Profile, env: dict[str, str]) -> int:
        """Bytes still to download; refuses if they won't fit."""
        if profile.downloaded(self.models_dir, env):
            return 0
        left = max(0, profile.total_bytes(env) - profile.disk_bytes(self.models_dir, env))
        free = self.system.storage(self.models_dir)["free_gb"]
        if free is not None and free * 1e9 < left + 1e9:
            raise ApiError(
                "conflict", f"{profile.name} needs {left / 1e9:.1f} GB more, but only {free:.0f} GB is free", "Choose another folder"
            )
        return left

    def _in_flight(self) -> int:
        return max(self.state.in_flight, self.state.usage.snapshot()["jobs"])

    def _requests(self) -> tuple[set[str], set[str]]:
        """What is running now: requests through this proxy, and every request the model server lists."""
        with self.state.lock:
            ours = set(self.state._open_requests)
        with self.state.usage.lock:
            return ours, {str(j.get("request_id")) for j in self.state.usage.jobs}

    def _busy_question(self, verb: str) -> list[tuple[str, str, str]]:
        n = self._in_flight()
        return [("requests_in_flight", f"{count_requests(n)} still running and will be cut off.", verb)] if n else []

    def _host_install(self) -> tuple[str, str | None]:
        """Label and command to stop a model server that isn't ours."""
        if self.state.radiance:
            return "Stop Radiance where you started it", None
        return "Stop a host install", shlex.quote(str(self.recipe / "serve/stop_tabby.sh"))

    def start(self, profile_id: str, body: dict[str, Any]) -> Job:
        profile = self.catalog.require(profile_id)
        mode = body.get("mode")
        if mode is not None and mode not in MODES:
            raise ApiError("bad_request", f"mode must be {' or '.join(MODES)}")
        overrides = profile.check_overrides(body.get("overrides", {}))
        last = self.store.get("last_start") or {}
        current = self.container(max_age=0) or {}
        runs = current.get("env") or {}  # the user may have started another server since
        same = all(runs.get(k) == v for k, v in (last.get("env") or {}).items() if k != "MODEL")
        if body.get("restart") and same and last.get("profile_id") == profile.id and last.get("mode") in MODES:
            mode, usual = last["mode"], profile.settings(last["mode"])
            env = profile.updated(mode, last.get("env") or {})
            saved = {k: v for k, v in env.items() if k in profile["overrides"] and usual.get(k) != v}
            # Reapply today's preferences instead of pinning yesterday's diagnostic overrides.
            for key in last.get("diagnostic_keys", []):
                saved.pop(key, None)
            overrides = {**saved, **overrides}
        # Preserve an idle switch across recovery and preset changes. A crashed
        # server cannot answer, so fall back to its last confirmed or launch mode.
        if (current.get("live") and profile.matches(runs) and (body.get("restart") or current["running"])
                and "EXL3_ABLATION" not in body.get("overrides", {})):
            live_mode = self._live_mode(current, refresh=True)
            enabled = live_mode == "on" if live_mode else runs.get("EXL3_ABLATION") == "1"
            overrides.update(EXL3_ABLATION="1" if enabled else "0", EXL3_LIVE_ABLATION="1")
        return self._launch(profile, mode, overrides, confirm_list(body))

    def _launch(self, profile: Profile, mode: str | None, overrides: dict[str, str], confirmed: list[str], saved: dict[str, Any] | None = None) -> Job:
        """saved: what pause() remembered, to start with exactly those settings."""
        other = self.jobs.active(RUN_JOBS)
        if other:
            raise ApiError("busy", "Another model task is still running. Wait for it or cancel it first.", job_id=other.id)
        engine = self._require_engine()
        up = self._is_up()
        if up and not (self.container(max_age=0) or {}).get("running"):
            raise ApiError(
                "conflict", "A model server that RDNA4 Lab didn't start is using the graphics card. Stop it first.",
                *self._host_install(),
            )
        m = self._measure_now()
        launch_mode = mode = mode or (FULL_GPU if saved else self.catalog.start_mode(profile, m))
        if saved:  # mode is what the checks below go by, and the user's own settings may be neither's
            saved = {**saved, "env": profile.updated(saved["mode"], saved["env"])}
            launch_mode = saved["mode"]
            usual = profile.settings(mode)
            overrides = {k: v for k, v in saved["env"].items() if k in profile["overrides"] and usual.get(k) != v}
        fit = profile.fit(m, self.catalog.card_mib, mode)
        # With settings of their own, users may know better than the table. A card that can't run it is still a no, and so is
        # a mode that the profile doesn't have.
        changes_fit = overrides.keys() - {"EXL3_ABLATION", "EXL3_LIVE_ABLATION", "RADIANCE_CONTROL_VECTOR"}
        if saved:
            changes_fit.difference_update(saved.get("diagnostic_keys", []))
        if fit["fit"] == "none" and (not changes_fit or not m["gpu_ok"] or profile.recipe(mode)["fit"] == "none"):
            raise ApiError("conflict", f"{profile.name} won't fit: {fit['reason']}")
        # Resume restores the exact paused settings. On a fresh start explicit API overrides win.
        if saved:
            env = dict(saved["env"])
            diagnostic_keys = saved.get("diagnostic_keys", [])
        else:
            options = profile.troubleshooting(mode, self.store.exl3_settings())
            diagnostic_keys = sorted(options.keys() - overrides.keys())
            env = profile.settings(mode, {**options, **overrides})
        to_download = self._require_space(profile, env)
        exclusive = (*RUN_JOBS, "storage_model") if profile.downloaded(self.models_dir, env) else STORAGE_JOBS
        other = self.jobs.active(exclusive)
        if other:
            raise ApiError("busy", "Another model task is still running. Wait for it or cancel it first.", job_id=other.id)

        questions = []
        if not saved and env.get("PYTORCH_NO_HIP_MEMORY_CACHING") == "1" and env.get("EXL3_DESKTOP") == "1":
            questions.append(("uncached_hip", "With HIP memory caching off, PyTorch cannot reserve 2 GiB for your desktop. "
                              "Close other GPU apps first. This test can be much slower.", "Start without caching"))
        # Don't ask again what the user agreed to when they started what was paused
        agreed_before = (saved or {}).get("agreed") or {}
        shared_before = agreed_before.get("held_mib")
        same_room = shared_before is not None and (m["held_mib"] or 0) <= shared_before + 100
        shared = profile.card_is_shared(m, mode)
        if shared and not same_room:
            questions.append((
                "desktop_vram_held",
                f"Other apps are using {m['held_mib'] / 1024:.1f} GB of the graphics card's memory. With these settings {profile.name} "
                "needs all of it, so it may not start, or may run out of memory later.", "Start anyway",
            ))
        questions += self._busy_question("Interrupt and switch")
        if up:
            current = self.running_profile()
            name = current.name if current else "The current model"
            again = current is not None and current.id == profile.id
            questions.append(("replace_running", f"{name} will be {'restarted' if again else 'stopped'} first.", "Restart" if again else "Switch"))
        not_stock = self.system.gpu()["not_stock"]
        if not_stock and agreed_before.get("not_stock") != not_stock:
            questions.append((
                "gpu_not_stock",
                f"Your card isn't at stock settings ({', '.join(not_stock)}). Undervolts and power limits that games pass "
                "can hang long prompts. Reset the card in LACT or CoreCtrl if that happens.", "Start anyway",
            ))
        need = profile["requires"]
        if m["ram_gib"] < need["ram_gib"]:
            if not agreed_before.get("low_ram"):
                questions.append(("low_ram", f"{profile.name} needs {profile['min_ram_gb']} GB of RAM.", "Start anyway"))
        elif m["available_gib"] is not None and m["available_gib"] < profile.free_ram_gib(mode, env):
            questions.append((
                "low_ram",
                f"{m['available_gib']:.1f} GB of RAM is free and {profile.name} needs about {profile.free_ram_gib(mode, env)} GB. "
                "Close other apps first.", "Start anyway",
            ))
        if to_download:
            questions.append(("large_download", f"This downloads {to_download / 1e9:.1f} GB to {self.models_dir}.", "Download and start"))
        require_confirmed(questions, confirmed)
        accepted = {
            "low_ram": "low_ram" in confirmed or bool(agreed_before.get("low_ram")), "not_stock": not_stock,
            "held_mib": shared_before if same_room else m["held_mib"] if shared else None,
        }
        agreed = self._requests() if "requests_in_flight" in confirmed else None

        def work(job: Job) -> dict[str, Any]:
            self._starting_mode = launch_mode
            self._error = None
            replacing = False
            try:
                if up or to_download:
                    # All that takes long comes first, while the model that is running still answers
                    self._run_script(job, "download", env, profile, engine)
                    if to_download:
                        self.state.games.tell(f"{profile.name} is downloaded", "Starting the model.")
                    self._check_requests(job, profile, up, agreed)
                    job.check_cancelled()
                replacing = True
                if not self._is_up():
                    self._save_idle()
                self._run_script(job, None, env, profile, engine)
                job.update(phase="verifying", message="Checking that it answers")
                deadline = time.monotonic() + 30
                while self.state.poll_status_once() != "ok" or not self.state.usage.ready:
                    job.check_cancelled()
                    if time.monotonic() > deadline:
                        raise JobFailed("The model loaded but isn't answering", "not_answering")
                    time.sleep(0.5)
                self._card = None  # of the model before, if this one was up before a poll saw it gone
                job.commit()
            except (JobFailed, Cancelled) as exc:
                if replacing:
                    self._drop_unfinished(job, engine)
                if isinstance(exc, JobFailed) and (replacing or not up):  # else the model that was running still is
                    self._error = {**exc.error, "profile_id": profile.id}
                raise
            finally:
                self.container(max_age=0)
            card, expected = self.model_card(), profile.expected(mode, env)
            able = {k: card[k] if card.get(k) is not None else expected[k] for k in expected}
            self.last_activity = time.monotonic()
            self.store.set(
                engine=engine, paused=None, restore_allowed=True, last_start={"profile_id": profile.id, "mode": launch_mode, "env": {k: v for k, v in env.items() if k != "IMAGE"}, **able, "at": tabby_telemetry.utc_now_iso(),
                            "job": job.id, "agreed": accepted, "diagnostic_keys": diagnostic_keys},
            )
            try:
                self.on_ready(job)
            except Exception as exc:  # the model is up whether or not an agent's settings could follow it
                job.log(f"Couldn't update the connected agents: {type(exc).__name__}: {exc}")
            return {"profile_id": profile.id, "alias": MODEL_ALIAS, "context": self.model_card().get("context")}

        return self.jobs.start("start_model", profile.id, work, exclusive, f"{profile.name} is ready")

    def download(self, profile_id: str) -> Job:
        profile = self.catalog.require(profile_id)
        env = profile.settings(FULL_GPU, profile.troubleshooting(FULL_GPU, self.store.exl3_settings()))
        engine = self._require_engine(gpu=False)
        if not self._require_space(profile, env) and profile.downloaded(self.models_dir, env):
            raise ApiError("conflict", f"{profile.name} is already downloaded")

        def work(job: Job) -> dict[str, Any]:
            self._run_script(job, "download", env, profile, engine)
            return {"profile_id": profile.id}

        return self.jobs.start("download_model", profile.id, work, STORAGE_JOBS, f"{profile.name} is downloaded")

    def stop(self, body: dict[str, Any]) -> Job:
        return self._hold(body, stop=True)

    def _hold(self, body: dict, stop: bool, heartbeat=None) -> Job:
        """Manual intent wins even if a request is waiting for the model to reload."""
        with self.transition:
            if self._holding:
                raise ApiError("busy", "The model is already being stopped or paused.")
            pending = self._automatic
            if not pending or pending.finished:
                return self._begin_hold(body, stop, interrupted=False)
            self._holding = True
        try:
            if pending.kind == "start_model":
                pending.cancel()
            while not pending.done.wait(0.3):
                if heartbeat:
                    heartbeat()  # keep the game hook alive through container cleanup
            with self.transition:
                return self._begin_hold(body, stop, interrupted=True)
        finally:
            with self.transition:
                self._holding = False

    def _begin_hold(self, body: dict, stop: bool, interrupted: bool) -> Job:
        saved = self.paused()
        left = self._left_running()
        if self._boot_wait and left and not saved:  # it still waits for the card or a drive
            saved = {**self._as_paused(*left), "idle": True}
        self._boot_wait = False
        if saved and (stop or interrupted or saved.get("idle")) and not self._is_up(max_age=0):
            return self._manual_hold(saved, stop)
        return self._stop(body) if stop else self._pause(body)

    def _stop(self, body: dict[str, Any]) -> Job:
        confirmed = confirm_list(body)
        c = self.container(max_age=0)
        if not c or not c["running"]:
            if self.state.usage.ready:
                raise ApiError(
                    "conflict", "RDNA4 Lab didn't start this model server, so it can't stop it.", *self._host_install(),
                )
            raise ApiError("conflict", "No model is running")
        engine = self.engine()["selected"]
        profile = self.running_profile()
        require_confirmed(self._busy_question("Stop anyway"), confirmed)

        def work(job: Job) -> None:
            job.update(phase="checking", message="Stopping the model")
            self.store.set(restore_allowed=False)
            self._remove_server(job, engine, c["id"])
            self.store.set(paused=None)

        return self.jobs.start("stop_model", profile.id if profile else None, work, RUN_JOBS, "Model stopped")

    def _remove_server(self, job: Job, engine: str, container_id: str) -> None:
        run([engine, "stop", "-t", "20", container_id], timeout=60)
        code, _, err = run([engine, "rm", "-f", container_id], timeout=60)
        if code:
            job.log(err)
            raise JobFailed("Couldn't stop the model", "stop_failed")
        self._error = None
        self.container(max_age=0)
        self.state.poll_status_once()
        self._wait_for_vram()
        self._save_idle()

    # ---- Pause and resume ----

    def name_of(self, profile_id: str | None) -> str:
        profile = self.catalog.get(profile_id)
        return profile.name if profile else "The model"

    def paused(self) -> dict[str, Any] | None:
        """What resume() starts again. None while a model server answers, whoever started it."""
        saved = self.store.get("paused")
        return saved if saved and not self.state.usage.ready and self.catalog.get(saved.get("profile_id")) else None

    def requests_left(self) -> int:
        """Those that go through the proxy, and those that reach the model server directly."""
        return max(self.gate.count, self._in_flight())

    def refusal(self) -> str | None:
        """For clients: why there is no model to answer them."""
        reason = self.gate.reason
        saved = self.paused()
        if reason or not saved:
            return reason
        if self.jobs.active(("start_model",)):
            return f"{saved['name']} isn't ready: RDNA4 Lab is loading a model. Try again in a few minutes."
        return self._paused_message(saved["name"])

    @staticmethod
    def _paused_message(name: str) -> str:
        return f"{name} is paused to free the graphics card. Choose Resume in RDNA4 Lab or its tray icon, then try again."

    def sleeping(self, saved: dict | None) -> bool:
        return bool(saved and saved.get("idle") and self.store.get("idle"))

    def _manual_hold(self, saved: dict, stop: bool) -> Job:
        """A game or an explicit Stop can arrive while the card is already free."""
        def work(job):
            job.commit()
            self.store.set(paused=None if stop else {**saved, "idle": False}, restore_allowed=False)
            self._error = None

        return self.jobs.start("stop_model" if stop else "pause_model", saved["profile_id"], work, RUN_JOBS,
                               "Model stopped" if stop else "Model paused")

    def check_idle(self) -> None:
        """Called even without a browser. Include work observed directly on the server."""
        now = time.monotonic()
        counters = self.state.usage.sample_fields()
        changed, self._counters = counters != self._counters, counters
        if (not self.store.get("idle") or not self.state.usage.ready or changed or self.requests_left()
                or self.jobs.active(STORAGE_JOBS)):
            self.last_activity = now
            return
        if now - self.last_activity < IDLE_S:
            return
        # A request that arrives during the unload waits here, then initiates a single shared restart.
        with self.transition:
            if self._holding or time.monotonic() - self.last_activity < IDLE_S or self.requests_left():
                return
            self.last_activity = time.monotonic()
            c = self.container(max_age=0)
            last = self.store.get("last_start") or {}
            if not c or not c["running"] or not c["launch"] or c["launch"] != last.get("job"):
                return
            if self.state.poll_status_once() != "ok" or self.requests_left() or counters != self.state.usage.sample_fields():
                return
            self._automatic = job = self._pause({}, idle=True)
        job.done.wait()

    def admit(self, inference: bool = True) -> tuple[int | None, str]:
        while True:
            with self.transition:
                self.last_activity = time.monotonic()
                job = self._automatic
                if self._holding:
                    return None, "The model is being stopped or paused."
                if not job or job.finished:
                    saved = self.paused()
                    if not inference or not self.sleeping(saved) or self.jobs.active(RUN_JOBS):
                        return self._ticket()
                    if self._boot_wait:
                        return None, f"{saved['name']} starts once the computer is ready. Try again in a few minutes."
                    if not self.catalog.require(saved["profile_id"]).downloaded(self.models_dir, saved["env"]):
                        return None, "The model files are missing. Check the models folder in RDNA4 Lab."
                    try:
                        # Consume the wake once. Failure or cancellation leaves a manual pause.
                        self.store.set(paused={**saved, "idle": False}, restore_allowed=False)
                        self._automatic = job = self.resume({})
                    except (ApiError, OSError) as exc:
                        return None, f"Couldn't reload the model. {exc} Open RDNA4 Lab to resume."
            # Requests arriving during unload or reload join the same job without blocking controls.
            job.done.wait()
            if job.kind == "start_model":
                with self.transition:
                    if job.state != "succeeded":
                        return None, f"Couldn't reload the model. {job.message}"
                    if self._holding or self.jobs.active(RUN_JOBS) or self._automatic is not job or not self.state.usage.ready:
                        return None, "The model was stopped or replaced while loading."
                    return self._ticket()

    def _ticket(self) -> tuple[int | None, str]:
        """A ticket that lets a request through to the model, to be given back with gate.leave(), or None and why not."""
        ticket = self.gate.enter()
        reason = self.refusal()
        if ticket is not None and reason:
            self.gate.leave(ticket)
            ticket = None
        return ticket, reason or "The model was just paused or resumed. Try again."

    def pause(self, body: dict[str, Any], heartbeat=None) -> Job:
        return self._hold(body, stop=False, heartbeat=heartbeat)

    def _pause(self, body: dict[str, Any], idle: bool = False) -> Job:
        """
        Free the card and remember the settings. when: "finish" (running requests first) or "now". Without it, asks if there
        are any. While it waits, "now" ends the wait.
        """
        when = body.get("when")
        if when not in (None, "finish", "now"):
            raise ApiError("bad_request", "when must be finish or now")
        pausing = self.jobs.active(("pause_model",))
        if pausing:
            if when == "now":
                pausing.hurry.set()
            return pausing
        other = self.jobs.active(RUN_JOBS)
        if other:
            raise ApiError("busy", "A model is being started or stopped. Wait for that or cancel it first.", job_id=other.id)
        c = self.container(max_age=0)
        if not c or not c["running"]:
            if self.state.usage.ready:
                raise ApiError("conflict", "RDNA4 Lab didn't start this model server, so it can't pause it.", *self._host_install())
            saved = self.paused()
            raise ApiError("conflict", f"{saved['name']} is paused already" if saved else "No model is running")
        profile = self.running_profile()
        if profile is None:
            raise ApiError("conflict", "RDNA4 Lab doesn't know this model, so it couldn't bring it back. You can stop it instead.")
        if when is None and not self.gate.count:
            self.state.poll_status_once()  # don't ask about a request that has just finished
        left = self.requests_left()
        if left and when is None:
            raise ApiError(
                "needs_confirm", f"{count_requests(left)} still running.", "Pause now", confirm_code="requests_in_flight",
                confirm=["requests_in_flight"], choices=["finish", "now"], requests=left,
            )
        engine = self.engine()["selected"]

        def work(job: Job) -> dict[str, Any]:
            if when == "now":
                job.hurry.set()
            self.gate.close(f"{profile.name} is about to be paused to free the graphics card, so it takes no new requests.")
            try:
                job.update(phase="draining", message="Checking for running requests")
                self._drain(job)
                now = self.container(max_age=0)
                if not now or not now["running"] or now["id"] != c["id"]:
                    raise JobFailed("The model was stopped or replaced in the meantime, so there was nothing to pause", "conflict")
                saved = self._remember(now, profile)
                if idle:
                    if (not self.store.get("idle") or now["launch"] != (self.store.get("last_start") or {}).get("job")
                            or self.state.poll_status_once() != "ok" or self.requests_left()
                            or self._counters != self.state.usage.sample_fields()):
                        raise Cancelled
                    saved["idle"] = True
                job.commit()
                job.update(phase="pausing", message="Freeing the graphics card")
                self.gate.cut(self._paused_message(profile.name))
                try:
                    self.store.set(paused=saved, restore_allowed=idle)  # first: it mustn't stop without a way back
                except OSError as exc:
                    raise JobFailed(f"The settings couldn't be saved, so the model keeps running: {exc.strerror}", "internal") from exc
                try:
                    self._remove_server(job, engine, c["id"])
                except JobFailed:
                    after = self.container(max_age=0)
                    if not after:  # the engine doesn't answer. The settings stay, in case the model did stop.
                        raise
                    if after["running"]:
                        self.store.set(paused=None)
                        raise
                    self.state.poll_status_once()  # it did stop, and only its container is left
            finally:
                self.gate.open()
            return {"profile_id": profile.id}

        return self.jobs.start("pause_model", profile.id, work, RUN_JOBS, f"{profile.name} is paused")

    def _drain(self, job: Job) -> None:
        """Until the model server itself says that nothing is running, or the user is in a hurry."""
        heard = time.monotonic()
        while not job.hurry.is_set():
            job.check_cancelled()
            # While it reads a long prompt it takes 10 s not to answer, so don't ask as long as we know of a request
            answer = None if self.gate.count else self.state.poll_status_once()
            left = self.requests_left()
            if answer == "ok" and not left:
                return
            if answer in (None, "ok"):  # else what is left is what it last said, which may be long over
                heard = time.monotonic()
            elif answer != "busy" and not (self.container(max_age=0) or {}).get("running"):
                return  # it ended, which the caller finds out
            elif time.monotonic() - heard > (LONG_PROMPT_S if left else SILENT_S):
                raise JobFailed("The model server doesn't say whether it is busy, so it keeps running. Pause now would stop it anyway.", "not_answering")
            job.update(message=f"Waiting for {left} request{'' if left == 1 else 's'} to finish" if left else "Waiting for the model to answer")
            job.waiting = True
            job.hurry.wait(0.3)

    def _remember(self, c: dict[str, Any], profile: Profile) -> dict[str, Any]:
        """The settings that the container runs with, whether we started it or container/run.sh did."""
        live = self.active()
        last = self.store.get("last_start") or {}
        known = RADIANCE_SETTINGS if profile.backend == "radiance" else RUN_SETTINGS
        env = {k: v for k, v in c["env"].items() if v and known.fullmatch(k)}
        if c.get("live"):
            switched = self._live_mode(c, refresh=True)  # it may have been turned on or off since the start
            env |= {"EXL3_LIVE_ABLATION": "1", "EXL3_ABLATION": str(int(switched == "on" if switched else env.get("EXL3_ABLATION") == "1"))}
        if profile.backend == "tabby" and c.get("image") and not self._is_stock_image(c["image"]):
            env["IMAGE"] = c["image"]
        mode = live["mode"]
        k = live.get("context")
        parts = [
            MODE_NAMES.get(mode, "Custom settings"), f"{round(k / 1024)}k context" if k else "",
            f"{live['slots']} slot{'' if live['slots'] == 1 else 's'}" if live.get("slots") else "",
        ]
        usual = profile.settings(mode or FULL_GPU)
        parts += [
            f"{rule['label']}: {({'0': 'off', '1': 'on'} if rule.get('values') == ['0', '1'] else {}).get(env[key], env[key])}"
            for key, rule in profile["overrides"].items() if key not in ("CTX", "BATCH") and env.get(key, usual.get(key)) != usual.get(key)
        ]
        return {
            "profile_id": profile.id, "name": profile.name, "mode": mode, "env": env, "context": k, "slots": live.get("slots"),
            "diagnostic_keys": last.get("diagnostic_keys", []) if c["launch"] and c["launch"] == last.get("job") else [],
            "summary": " · ".join(filter(None, parts)), "vision": live.get("vision"),
            "agreed": last.get("agreed") if c["launch"] and c["launch"] == last.get("job") else None, "at": tabby_telemetry.utc_now_iso(),
        }

    def _is_stock_image(self, image: str) -> bool:
        """Whether container/run.sh would pick it by itself."""
        try:
            pins = dict(re.findall(r"^(IMAGE_\w+)=(\S+)", (self.recipe / "container/image.sh").read_text(), re.M))
            return image in {f"{pins['IMAGE_REPO']}@{pins[k]}" for k in ("IMAGE_DIGEST", "IMAGE_DIGEST_GFX1200") if k in pins}
        except (OSError, KeyError):
            return True

    def restore(self) -> None:
        with self.transition:
            job = self._restore()
        if job:
            job.done.wait()

    def restore_at_boot(self) -> None:
        """The card, the container engine and the drive with the weights can all be ready later than we are."""
        self._boot_wait = True
        try:
            self._wait_and_restore(time.monotonic() + BOOT_WAIT_S)
        finally:
            self._boot_wait = False

    def _wait_and_restore(self, deadline: float) -> None:
        told = None
        while True:
            with self.transition:
                if not self._boot_wait or self.jobs.active(RUN_JOBS):
                    return
                left = self._left_running()
                if not left:
                    print("No model was left running, so none starts", flush=True)
                    return
            profile, last = left
            missing, pause = self._not_ready(profile, last), BOOT_POLL_S
            if not missing:
                with self.transition:
                    if not self._boot_wait or self.jobs.active(RUN_JOBS):
                        return
                    saved, job = self.store.get("paused"), self._restore()
                if not job:
                    return
                print(f"Starting {profile.name}, which was running before", flush=True)
                job.done.wait()
                print(job.message, flush=True)
                if job.state != "failed" or not job.message.startswith("Couldn't pull "):
                    return
                # An update can need a new runtime, and the network can be late too
                with self.transition:
                    if not self._boot_wait or self._holding or self.jobs.active(RUN_JOBS):
                        return
                    self.store.set(paused=saved, restore_allowed=True)
                missing, pause = "Its runtime couldn't be downloaded", 10 * BOOT_POLL_S
            if time.monotonic() > deadline:
                message = f"{profile.name} didn't start with the computer. {missing}."
                self._not_restored(profile, message)
                return
            if missing != told:
                told = missing
                print(f"Waiting to start {profile.name}. {missing}.", flush=True)
            if self.state.stop_event.wait(pause):
                return

    def _not_restored(self, profile: Profile, message: str) -> None:
        self._error = {"code": "restore_failed", "message": message, "action": None, "profile_id": profile.id}
        print(message, flush=True)

    def _not_ready(self, profile: Profile, last: dict[str, Any]) -> str | None:
        """What a start still needs, for someone who reads it in the journal."""
        engine, usual = self.engine(refresh=True), self.store.get("engine")
        if engine["selected"] and usual and engine["selected"] != usual:
            return f"{usual.capitalize()} isn't running"
        if not engine["ready"]:
            return engine["issue"]
        if self._replaced(last):
            return None  # _restore says so
        gpu = self.system.gpu()
        if not gpu["supported"] or not gpu["vram_total_mib"]:
            return "The graphics card isn't ready"
        try:
            here = within(5.0, lambda: profile.downloaded(self.models_dir, last["env"]), "")
        except ApiError:  # a network drive that hangs
            here = False
        return None if here else f"Its files aren't in {self.models_dir}"

    def _left_running(self) -> tuple[Profile, dict[str, Any]] | None:
        """The model to bring back and its settings. None if it was stopped or paused."""
        saved = self.store.get("paused")
        last = saved or self.store.get("last_start")
        if self._holding or not last or not self.store.get("restore_allowed") or (saved and not self.sleeping(saved)):
            return None
        profile = self.catalog.get(last["profile_id"])
        return (profile, last) if profile else None

    def _replaced(self, last: dict[str, Any]) -> bool:
        """Whether container/run.sh stopped or replaced it. Shutting down leaves its container, an idle unload doesn't."""
        c = self.container(max_age=0)
        return not self.store.get("paused") and (not c or c["launch"] != last.get("job"))

    @staticmethod
    def _as_paused(profile: Profile, last: dict[str, Any]) -> dict[str, Any]:
        return {"name": profile.name, "summary": "Last launch settings", "slots": None, **last, "idle": False}

    def _restore(self) -> Job | None:
        """This never replaces a server, downloads weights or answers a confirmation."""
        left = self._left_running()
        self.state.poll_status_once()
        if not left or self._is_up(max_age=0):
            return None
        profile, last = left
        saved = self.store.get("paused")
        try:
            self._require_engine()
            if self._replaced(last):
                print(f"{profile.name} was stopped or replaced outside RDNA4 Lab, so it stays off", flush=True)
                return None
            if not profile.downloaded(self.models_dir, last["env"]):
                return None
            # A cancelled restore must also leave Stop and Pause a way back.
            self.store.set(paused=self._as_paused(profile, last), restore_allowed=False)
            self._automatic = self._launch(profile, last["mode"], {}, [], last)
            return self._automatic
        except ApiError as exc:  # nothing was started, so the next login or boot may try again
            self.store.set(paused=saved, restore_allowed=True)
            self._not_restored(profile, f"Couldn't restore {profile.name}. {exc}")
            self.state.games.tell(f"Couldn't restore {profile.name}", str(exc))
            return None

    def resume(self, body: dict[str, Any]) -> Job:
        with self.transition:
            return self._resume(body)

    def _resume(self, body: dict[str, Any]) -> Job:
        confirmed = confirm_list(body)
        saved = self.paused()
        c = self.container(max_age=0)
        if not saved or (c and c["running"]):
            raise ApiError("conflict", "No model is paused")
        return self._launch(self.catalog.require(saved["profile_id"]), saved["mode"], {}, confirmed, saved)

    # ---- Helpers for jobs ----

    def _check_requests(self, job: Job, profile: Profile, was_up: bool, agreed: tuple[set[str], set[str]] | None) -> None:
        """
        The model is about to be replaced, maybe long after the user agreed to it. agreed: the requests they knew about when
        they agreed to cut requests off, or None if they didn't.
        """
        waited = job.phase != "checking"  # something was downloaded
        job.update(
            phase="checking", message="Checking for running requests", done_bytes=None, total_bytes=None, bytes_per_s=None, eta_s=None,
        )
        self.state.poll_status_once()
        if not was_up and self._is_up(max_age=0):
            raise JobFailed(f"{profile.name} is downloaded, but another model was started in the meantime. Start it again to switch.", "conflict")
        running = self._in_flight()
        if agreed is not None:
            ours, listed = self._requests()
            # The model server has IDs of its own, so its list can't be matched with ours; only a longer one says that
            # something reached it directly
            direct = listed - agreed[1] if len(listed) > len(ours) else set()
            if not waited or not (ours - agreed[0] or direct):
                return
        if running:
            raise JobFailed(
                f"{profile.name} is downloaded, but {count_requests(running)} running now and would be cut off. "
                "Start it again to switch anyway.", "requests_in_flight",
            )

    def _save_idle(self) -> None:
        held = self.system.vram_used_mib()
        if held is not None:
            self.store.set(last_idle={"held_mib": held, "at": tabby_telemetry.utc_now_iso()})

    def _wait_for_vram(self, timeout: float = 10.0) -> None:
        """The driver frees memory a little after the container is gone."""
        last, deadline = self.system.vram_used_mib(), time.monotonic() + timeout
        while last is not None and time.monotonic() < deadline:
            time.sleep(1.0)
            now = self.system.vram_used_mib()
            if now is None or abs(now - last) < 50:
                return
            last = now

    def _run_script(self, job: Job, subcommand: str | None, env: dict[str, str], profile: Profile, engine: str) -> None:
        """
        Run container/run.sh, turning what it prints into progress. Raises JobFailed or Cancelled.
        subcommand: download, or None to serve, which replaces the running model.
        """
        port = str(self.state.upstream_parsed.port or 80)
        folder = self.models_dir
        full_env = clean_env({
            **env, "CT": engine, "MODELS": str(folder), "PORT": port, "COMPANION_JOB": job.id,
            "NO_TRIAGE": "1", "ALLOW_NOT_STOCK": "1",  # it can't ask: the job's log has no keyboard, and start() asked already
        })
        # Keep the preset on the container even if loading fails before last_start is written.
        if subcommand is None and self._starting_mode in MODES:
            full_env["COMPANION_MODE"] = self._starting_mode
        argv = ["bash", str(self.recipe / "container/run.sh"), *([subcommand] if subcommand else [])]
        proc = subprocess.Popen(
            argv, env=full_env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            start_new_session=True, cwd=self.recipe,
        )
        assert proc.stdout is not None
        fd = proc.stdout.fileno()
        total = profile.total_bytes(env)
        speed: list[tuple[float, int]] = []
        loading_at: float | None = None
        measured = 0.0
        pending = b""
        failure = ""

        def handle(line: str) -> None:
            nonlocal loading_at, failure
            if PROGRESS_BAR.search(line):
                return
            job.log(line)
            if re.search(r"(^|; )pulling ", line):
                job.update(phase="pulling_image", message="Downloading the runtime", done_bytes=None, total_bytes=None)
            elif re.match(r"downloading .+ into ", line):
                job.update(phase="downloading_model", message=f"Downloading {profile.name}", total_bytes=total)
            elif line.startswith("verifying SHA-256 of "):
                job.update(phase="checking_weights", message="Verifying SHA-256", done_bytes=None, total_bytes=None, bytes_per_s=None, eta_s=None)
            elif line.startswith(f"starting {CONTAINER} "):
                job.update(
                    phase="starting", message=f"Starting {profile.name}",
                    done_bytes=None, total_bytes=None, bytes_per_s=None, eta_s=None,
                )
                loading_at = time.monotonic() + 2.0
            elif line.startswith("run.sh: "):
                failure = line.removeprefix("run.sh: ")

        try:
            while True:
                job.check_cancelled()
                if select.select([fd], [], [], 0.5)[0]:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    *lines, pending = re.split(rb"[\r\n]+", pending + chunk)
                    pending = pending[-8192:]
                    for raw in lines:
                        handle(raw.decode("utf-8", "replace"))
                now = time.monotonic()
                if loading_at is not None and now >= loading_at:
                    loading_at = None
                    job.update(phase="loading_model", message=f"Loading {profile.name}. This can take a few minutes.")
                if job.phase == "downloading_model" and now - measured >= 1.0:
                    measured = now
                    done = min(profile.disk_bytes(folder, env), total)
                    # Hugging Face's downloader keeps gigabytes in memory and writes them at once, so average over a while and
                    # say nothing until something has arrived
                    speed = [s for s in speed if now - s[0] <= SPEED_WINDOW_S] + [(now, done)]
                    span = now - speed[0][0]
                    rate = int((done - speed[0][1]) / span) if span >= SPEED_AFTER_S else 0
                    eta = int((total - done) / rate) if rate > 0 else None
                    job.update(done_bytes=done, bytes_per_s=rate if rate > 0 else None, eta_s=eta if eta and eta <= MAX_ETA_S else None)
            handle(pending.decode("utf-8", "replace"))
            code = proc.wait()
        except BaseException:
            self._abort(job, proc, engine)
            if subcommand is None:
                self._drop_unfinished(job, engine)
            raise
        finally:
            proc.stdout.close()
        job.check_cancelled()
        if code:
            raise self._explain(job, failure)

    def _drop_unfinished(self, job: Job, engine: str) -> None:
        """Remove the server that this job started but that never got ready. One that has exited stays, for its logs."""
        # A concurrent CLI launch could have reused the same container name.
        now = self._inspect()
        if now and now["launch"] == job.id and now["running"]:
            run([engine, "rm", "-f", now["id"]], timeout=60)
            self.state.poll_status_once()

    def _stop_download(self, job: Job, engine: str) -> None:
        """Stop the download container that this job's run.sh started, if there is one: never another, and never a model's."""
        code, out, _ = run([engine, "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}.job={job.id}"])
        for container_id in out.split() if code == 0 else ():
            if re.fullmatch(r"[0-9a-f]{12,64}", container_id):
                run([engine, "stop", "-t", "5", container_id], timeout=30)
                run([engine, "rm", "-f", container_id], timeout=30)

    def _abort(self, job: Job, proc: subprocess.Popen[bytes], engine: str) -> None:
        """Stop run.sh and its download, whatever it was doing. Partial downloads stay, so the next one resumes."""
        self._stop_download(job, engine)
        kill_group(proc)
        self._stop_download(job, engine)  # again: the engine may have been about to start it

    def _explain(self, job: Job, failure: str) -> JobFailed:
        log = "\n".join(job.lines()[-80:])
        if re.search(r"Insufficient VRAM|HIP out of memory|hipErrorOutOfMemory", log):
            return JobFailed("There isn't enough free graphics memory. Close apps that use the GPU, or choose a smaller model.", "insufficient_vram")
        if "EXL3_HOST_MEM_RESERVE_MB" in log:  # ExLlamaV3 stops before the computer runs out
            return JobFailed("There isn't enough free RAM. Close other apps or browser tabs, or choose a smaller model.", "insufficient_ram")
        if "no space left on device" in log.lower():
            return JobFailed("The disk is full", "disk_full", "Free some space or choose another folder")
        damaged = re.search(r".*(Required tensor .* not found|No such file.*safetensors|extends past end of file|Truncated safetensors|too small to be a safetensors|"
            r"Invalid safetensors header|Size mismatch for).*", log)
        if damaged:
            profile = self.catalog.get(job.target)
            # The drafter has a folder of its own, and may be the one that is damaged
            folder = next((self.models_dir / f["dir"] for f in (profile["files"] if profile else ()) if f"/{f['dir']}" in damaged[0]), None)
            fix = f"Delete {folder}, then start the model again to download it." if folder else "Open Logs to see which."
            return JobFailed(f"Some of the model's files are missing or damaged. {fix}", "model_damaged")
        if failure == "the server exited":
            c = self._inspect()
            if c and (c["oom"] or c["exit_code"] == KILLED):
                return JobFailed(OUT_OF_RAM, "insufficient_ram")
            return JobFailed("The model stopped while it was loading. Open Logs to see why.", "script_failed")
        message = re.sub(r"; see: .*$", "", failure) or "The launch script stopped without saying why"
        return JobFailed(message[:1].upper() + message[1:], "script_failed")
