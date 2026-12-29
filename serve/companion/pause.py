"""Pausing the model while something else needs the graphics card: the proxy's gate, and the hook that games run."""

from __future__ import annotations

import html
import secrets
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from . import ApiError
from .jobs import Job
from .proc import clean_env

if TYPE_CHECKING:
    from .models import Models

HOOK_TOKEN = "hook.token"  # exl3-companion game-hook writes it to the state directory


class Gate:
    """Counts the requests that go to the model, and turns new ones away while it is closed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reason: str | None = None
        self._count = 0
        self._cuts = 0  # how often requests were cut off: one that began before mustn't reach the next model

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    def enter(self) -> int | None:
        """A ticket for the request, which counts until leave(ticket). None while the gate is closed."""
        with self._lock:
            if self._reason is not None:
                return None
            self._count += 1
            return self._cuts

    def leave(self, ticket: int) -> None:
        with self._lock:
            if ticket == self._cuts:
                self._count -= 1

    def valid(self, ticket: int) -> bool:
        with self._lock:
            return ticket == self._cuts

    def cut(self, reason: str) -> None:
        """The model goes away now, with whatever still ran."""
        with self._lock:
            self._reason, self._count = reason, 0
            self._cuts += 1

    def close(self, reason: str) -> None:
        with self._lock:
            self._reason = reason

    def open(self) -> None:
        with self._lock:
            self._reason = None

    @property
    def reason(self) -> str | None:
        with self._lock:
            return self._reason


class GameHook:
    """
    What packaging/pause-for-game asks for before and after a game. The game waits for start(). end() never loads a model
    by itself: it offers to, in a desktop notification.
    """

    def __init__(self, models: Models, state_dir: Path) -> None:
        self.models = models
        self.token_file = state_dir / HOOK_TOKEN
        self._lock = threading.Lock()
        self._notice: subprocess.Popen[str] | None = None

    def token(self) -> str | None:
        """Read each time, so that adding or removing the hook works at once. It can do nothing but call this class."""
        try:
            token = self.token_file.read_text(encoding="ascii").strip()
        except (OSError, ValueError):
            return None
        return token if len(token) >= 32 else None

    def allows(self, token: bytes) -> bool:
        own = self.token()
        return own is not None and secrets.compare_digest(own.encode(), token)

    # ---- Before and after a game ----

    def start(self, still_there: Callable[[], bool]) -> dict[str, Any]:
        """Pause and wait for it. Running requests finish first. still_there: False once the game was cancelled."""
        self._close_notice()
        earlier = self.models.jobs.active(("pause_model",))
        try:
            job = self.models.pause({"when": "finish"})
        except ApiError as exc:
            if exc.code != "conflict" or self.models.state.usage.ready:  # else there is nothing to pause
                self._tell("The model wasn't paused", str(exc))
            return {"paused": self.models.paused() is not None}
        offered = False
        while not job.finished:
            if not offered and job.waiting:
                offered = True
                threading.Thread(target=self._offer_choice, args=(job,), name="game-choice", daemon=True).start()
            if not still_there() and job is not earlier:
                job.cancel()  # nothing happens if it is too late for that
            time.sleep(0.1)
        if job.state == "failed":
            self._tell("The model wasn't paused", job.message)
        return {"paused": job.state == "succeeded"}

    def end(self) -> dict[str, Any]:
        threading.Thread(target=self._offer_resume, name="game-resume", daemon=True).start()
        return {}

    def _offer_choice(self, job: Job) -> None:
        name = self.models.name_of(job.target)
        choice = self._ask(
            f"Finishing requests on {name}", "Your game starts once they are done and the graphics card is free.",
            {"now": "Pause now", "keep": "Keep running"}, lambda: job.cancellable and not job.finished and not job.hurry.is_set(),
        )
        if choice == "now":
            job.hurry.set()
        elif choice == "keep":
            try:
                self.models.jobs.cancel(job.id)
            except ApiError:
                pass  # too late

    def _offer_resume(self) -> None:
        pausing = self.models.jobs.active(("pause_model",))
        while pausing and not pausing.cancellable and not pausing.finished:  # the game ended before the pause did
            time.sleep(0.2)
        saved = self.models.paused()
        if not saved:
            return
        name = saved["name"]
        title, text, label = f"{name} is paused", saved["summary"], "Resume"
        confirmed: list[str] = []

        def relevant() -> bool:  # not once it was resumed in the tray or the page
            return self.models.paused() == saved and not self.models.jobs.active(("start_model",))

        while self._ask(title, text, {"resume": label, "dismiss": "Dismiss"}, relevant) == "resume":
            try:
                job = self.models.resume({"confirm": confirmed})
            except ApiError as exc:
                error = exc.body["error"]
                if exc.code != "needs_confirm":
                    return self._tell(f"{name} is still paused", str(exc))
                confirmed.append(error["confirm_code"])
                title, text, label = f"Resume {name}?", str(exc), error["action"]["label"]
                continue
            while not job.finished:
                time.sleep(0.2)
            if job.state == "succeeded":
                self._tell(job.message, saved["summary"])
            elif job.state == "failed":
                self._tell(f"{name} is still paused", job.message)
            return

    # ---- Desktop notifications ----

    def _ask(self, title: str, text: str, actions: dict[str, str], relevant: Callable[[], bool]) -> str | None:
        """The name of the button that was clicked. The notification stays until then, or until it isn't relevant."""
        argv = self._argv(title, text, "--expire-time=0", *(f"--action={name}={label}" for name, label in actions.items()))
        with self._lock:
            self._close_locked()
            try:
                proc = self._notice = subprocess.Popen(
                    argv, env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                )
            except OSError:
                return None  # no notify-send: the tray icon and the page still offer it
        while True:
            try:
                out, _ = proc.communicate(timeout=0.5)
                return out.strip() if out.strip() in actions and relevant() else None
            except subprocess.TimeoutExpired:
                with self._lock:
                    replaced = self._notice is not proc
                    if not replaced and (not relevant() or self.models.state.stop_event.is_set()):
                        self._close_locked()
                        replaced = True
                if replaced:
                    try:
                        proc.communicate(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.communicate()
                    return None

    def _tell(self, title: str, text: str) -> None:
        try:
            subprocess.run(
                self._argv(title, text), env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass

    @staticmethod
    def _argv(title: str, text: str, *options: str) -> list[str]:
        own = ("--app-name=RDNA4 Lab", "--icon=exl3-companion")
        return ["notify-send", *own, *options, "--", title, html.escape(text, quote=False)]

    def _close_notice(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._notice is not None and self._notice.poll() is None:
            self._notice.send_signal(signal.SIGINT)  # makes notify-send take its notification down
        self._notice = None
