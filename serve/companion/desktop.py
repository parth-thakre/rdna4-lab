"""Linux desktop preferences and stable companion releases."""

from __future__ import annotations

import http.client
import json
import os
import re
import tempfile
import threading
import urllib.request
from pathlib import Path
from typing import Any

from tabby_telemetry import VERSION

from . import ApiError
from .jobs import Job
from .pause import GameHook
from .state import Store

REPO = "parth-thakre/rdna4-lab"
PACKAGES = {"rpm": "RDNA4-Lab-x86_64.rpm", "deb": "RDNA4-Lab-amd64.deb", "AppImage": "RDNA4-Lab-x86_64.AppImage"}


def release(data: dict, package: str, current: str = VERSION) -> dict:
    tag = data.get("tag_name")
    if data.get("draft") is not False or data.get("prerelease") is not False or not isinstance(tag, str):
        raise ValueError
    match = re.fullmatch(r"companion-v(\d+\.\d+\.\d+)", tag, re.ASCII)
    if not match:
        raise ValueError
    version = match[1]
    installed = current.split("+")[0].split("-")[0]
    def key(v):
        return tuple(map(int, v.split(".")))
    if key(version) < key(installed) or (key(version) == key(installed) and "-" not in current.split("+")[0]):
        return {"status": "current"}
    base = f"https://github.com/{REPO}/releases"
    url = f"{base}/tag/{tag}"
    asset = PACKAGES.get(package)
    if asset and any(a.get("name") == asset for a in data.get("assets", [])):
        url = f"{base}/download/{tag}/{asset}"
    else:
        package = "release"
    return {"status": "available", "version": version, "url": url, "package": package}


class Desktop:
    def __init__(self, store: Store, command: str | None, package: str) -> None:
        self.store, self.command, self.package = store, command, package
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.entry = config / "autostart/exl3-companion.desktop"
        self._lock = threading.Lock()
        self.update = {"status": "checking" if package in PACKAGES else "manual"}

    def view(self) -> dict:
        return {"installed": VERSION, "update": self.update, "login_supported": bool(self.command),
                "login": self.login_enabled(), "restore": bool(self.store.get("restore")),
                "idle": bool(self.store.get("idle"))}

    def login_enabled(self) -> bool:
        try:
            return bool(self.command and not self.entry.is_symlink() and self.entry.is_file()
                        and self.entry.read_text() == self.store.get("login_entry"))
        except (OSError, ValueError):
            return False

    def preference(self, body: dict[str, Any]) -> dict:
        key, enabled = body.get("name"), body.get("enabled")
        if key not in ("login", "restore", "idle") or not isinstance(enabled, bool):
            raise ApiError("bad_request", "Choose a desktop setting to turn on or off.")
        with self._lock:
            if key == "login":
                self._login(enabled)
            elif key == "restore" and enabled and not self.login_enabled():
                raise ApiError("conflict", "Turn on Start at login first.")
            else:
                self.store.set(**{key: enabled})
        return self.view()

    def _login(self, enabled: bool) -> None:
        if not self.command or not Path(self.command).is_absolute() or re.search(r'[\x00-\x1f=]', self.command):
            raise ApiError("conflict", "Open RDNA4 Lab from its launcher to set up login.")
        owned = self.login_enabled()
        if os.path.lexists(self.entry) and not owned:
            raise ApiError("conflict", f"An existing login entry was left untouched at {self.entry}.")
        if not enabled:
            if owned:
                self.entry.unlink()
            self.store.set(login_entry=None, restore=False)
        elif not owned:
            # Exec quoting is parsed after desktop entry string escapes. Never run a shell.
            escaped = re.sub(r'(["`$\\])', r'\\\1', self.command).replace('\\', '\\\\').replace('%', '%%')
            text = f'[Desktop Entry]\nType=Application\nName=RDNA4 Lab\nExec="{escaped}" login\nTerminal=false\n'
            self.entry.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.entry.parent, mode="w", encoding="utf-8") as file:
                file.write(text)
                file.flush()
                os.fsync(file.fileno())
                os.link(file.name, self.entry)  # publish atomically without replacing another entry
                try:
                    self.store.set(login_entry=text, restore=False)
                except OSError:
                    if self.entry.samefile(file.name):
                        self.entry.unlink()
                    raise

    def check(self) -> dict:
        try:
            with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=8) as response:
                result = release(json.loads(response.read(512 * 1024)), self.package)
        except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError):
            result = {"status": "offline"}
        self.update = result
        return result

    def watch(self, state) -> None:
        while not state.stop_event.is_set():
            update = self.check()
            state.broadcast("update", update)
            if update["status"] == "available" and update["version"] != self.store.get("notified"):
                GameHook.tell(f"RDNA4 Lab {update['version']} is available", "Open Settings to update.")
                self.store.set(notified=update["version"])
            state.stop_event.wait(24 * 3600 if update["status"] != "offline" else 3600)

    @staticmethod
    def finished(job: Job) -> None:
        if job.kind == "start_model" and job.state == "failed":
            GameHook.tell("Model start failed", job.message)
        elif job.kind in ("download_model", "start_model") and job.state == "succeeded":
            GameHook.tell(job.message, "RDNA4 Lab")
