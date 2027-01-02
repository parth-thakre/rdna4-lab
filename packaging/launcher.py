"""
The commands behind exl3-companion (the script next to this file starts it with a clean environment).

  open     start the background service if it isn't running, open the page, and show the tray icon where there is one
  daemon   run the service (serve/controller.py) in the foreground
  tray     run the tray icon in the foreground
  stop     stop the service and the tray icon; the model keeps running. --all stops the model and chat first
  status   say what is running
  boot     start the service and the model that was running when the computer starts, with a systemd user unit
  game-hook  make the script that Steam can run a game with, to pause the model while you play

Standard library only, Python 3.11+.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import grp
import hashlib
import http.client
import json
import os
import pwd
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator, NoReturn

HERE = Path(__file__).resolve().parent
RECIPE = next(p for p in (HERE.parent / "recipe", HERE.parent) if (p / "serve/controller.py").is_file())
CONTROLLER = RECIPE / "serve/controller.py"
# Apps are set up to use this port, so it never moves. The variable is for tests.
PORT = int(os.environ.get("EXL3_COMPANION_TEST_PORT") or 8097)
URL = f"http://127.0.0.1:{PORT}"
STATE = Path.home() / ".local/state/exl3-rdna4"  # serve/controller.py's default
HOOK_TOKEN = STATE / "hook.token"  # serve/companion/pause.py reads it
FLATPAK_STEAM = Path.home() / ".var/app/com.valvesoftware.Steam"
# Steam as a Flatpak can't see the home folder, only its own
HOOKS = {
    "Steam": Path.home() / ".local/share/exl3-rdna4/pause-for-game",
    "Steam (Flatpak)": FLATPAK_STEAM / ".local/share/exl3-rdna4/pause-for-game",
}
PROC = Path("/proc")
UNIT = "exl3-companion"
BOOT_UNIT = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / f"systemd/user/{UNIT}-boot.service"
# What a shell or a desktop login may set and systemd doesn't know: where the engine, weights and settings are
BOOT_ENV = re.compile(r"PATH|XDG_(CACHE|CONFIG|DATA)_HOME|DOCKER_HOST|DOCKER_CONTEXT|DOCKER_CONFIG|CONTAINER_HOST|(HTTP|HTTPS|NO)_PROXY|(http|https|no)_proxy")
START_S = 30.0
STOP_S = 25.0  # the service gives its tasks 15 s to stop
JOB_S = 180.0
# What the service passes on to containers and apps (companion/proc.py), and the key of a host-installed TabbyAPI
SERVICE_ENV = re.compile(
    r"HOME|PATH|USER|DBUS_SESSION_BUS_ADDRESS|XDG_\w+|LANG|LC_\w+|TABBY_API_KEY|EXL3_COMPANION_TEST_PORT|SSL_CERT_FILE"
    r"|DOCKER_HOST|DOCKER_CONTEXT|DOCKER_CONFIG|CONTAINER_HOST|(HTTP|HTTPS|NO)_PROXY|(http|https|no)_proxy"
)
# What a connection to 127.0.0.1 can reach, as /proc/net/tcp and tcp6 write it, the most specific first: 127.0.0.1,
# 0.0.0.0, ::ffff:127.0.0.1, :: and ::1
LOCAL_ADDRESSES = ("0100007F", "00000000", "0000000000000000FFFF00000100007F", "0" * 32, "0" * 24 + "01000000")
CA_FILES = (
    "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem",
)


class Failed(Exception):
    """Something the user has to know about; the message says what to do."""


class Refused(Failed):
    """The service answered with an error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---- This program ----


def own_command() -> str:
    """How to run this program again later. The AppImage's own path: its mount disappears when this process ends."""
    return os.environ.get("APPIMAGE") or str(HERE / "exl3-companion")


def own_version() -> str:
    """The version the service in this package reports in /api/status."""
    found = re.search(r'^VERSION = "([^"]+)"', (RECIPE / "serve/tabby_telemetry.py").read_text(encoding="utf-8"), re.M)
    if not found:
        raise Failed("This copy of RDNA4 Lab is incomplete. Install it again.")
    return found[1]


def version_key(version: str) -> tuple[tuple[int, ...], bool, tuple]:
    # A stable release replaces its previews. Compare numbered previews numerically.
    core, separator, preview = version.split("+", 1)[0].partition("-")
    parts = tuple((0, int(n)) if n.isdecimal() else (1, n) for n in preview.split("."))
    return tuple(map(int, re.findall(r"\d+", core))), not separator, parts


def tray_binary() -> Path | None:
    places = (HERE / "exl3-tray", HERE / "tray/target/release/exl3-tray")
    return next((p for p in places if os.access(p, os.X_OK)), None)


# ---- Talking to the service ----


def request(method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 10.0) -> Any:
    """JSON from the service. Refused if it says no, OSError or ValueError if it isn't there or isn't ours."""
    headers = {"Accept": "application/json"}
    if body is not None:
        if listener() is None:  # never show our token to a program of another user of this computer
            raise ValueError(f"port {PORT} isn't used by a program of yours")
        headers |= {"Content-Type": "application/json", "X-EXL3-Token": token()}
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    try:
        conn.request(method, path, None if body is None else json.dumps(body), headers)
        resp = conn.getresponse()
        data = json.loads(resp.read())
    except http.client.HTTPException as exc:
        raise ValueError(str(exc)) from None
    finally:
        conn.close()
    if resp.status >= 400:
        error = data.get("error") if isinstance(data, dict) else None
        error = error if isinstance(error, dict) else {}
        raise Refused(str(error.get("code", resp.status)), str(error.get("message", f"HTTP {resp.status}")))
    return data


def token() -> str:
    try:
        return (STATE / "control.token").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        raise Failed(f"Can't read {STATE / 'control.token'}. Run exl3-companion stop, then open RDNA4 Lab again.") from None


# ---- Who has the port ----


def port_free() -> bool:
    """The same bind as serve/controller.py's."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", PORT))
        except OSError:
            return False
    return True


def command_line(pid: int) -> list[str]:
    """Empty once the process has ended."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return raw.decode(errors="replace").rstrip("\0").split("\0") if raw else []


def listener() -> int | None:
    """The process that answers on 127.0.0.1 at the port, if it is one of this user's."""
    found: dict[str, str] = {}  # address: socket
    for table in ("tcp", "tcp6"):
        with contextlib.suppress(OSError):
            for line in (PROC / "net" / table).read_text().splitlines()[1:]:
                fields = line.split()
                address, _, port = fields[1].rpartition(":")
                if fields[3] != "0A" or int(port, 16) != PORT or address not in LOCAL_ADDRESSES:
                    continue
                if int(fields[7]) != os.getuid():
                    return None  # another user's, even if one of ours listens next to it
                found[address] = f"socket:[{fields[9]}]"
    if not found:
        return None
    wanted = found[min(found, key=LOCAL_ADDRESSES.index)]
    for folder in PROC.glob("[0-9]*/fd"):
        with contextlib.suppress(OSError):
            for fd in folder.iterdir():
                with contextlib.suppress(OSError):
                    if os.readlink(fd) == wanted:
                        return int(folder.parent.name)
    return None


class Holder:
    """What is on the port: nothing, our service, the plain collector (serve/tabby_telemetry.py), or something else."""

    def __init__(self) -> None:
        self.kind, self.version, self.pid = "free", "", None
        if port_free():
            return
        self.pid = listener()
        args = {Path(a).name for a in command_line(self.pid)} if self.pid else set()
        self.kind = "other"
        if self.pid is None:  # another user's: never send it our token
            return
        for _ in range(3):  # it may have only just started
            with contextlib.suppress(OSError, ValueError, Refused):
                status = request("GET", "/api/status")
                if isinstance(status, dict) and "version" in status:
                    self.version = str(status["version"])
                    if status.get("companion") is True:
                        self.kind = "service"
                    elif "tabby_telemetry.py" in args:
                        self.kind = "collector"
                return
            time.sleep(0.5)
        if "controller.py" in args:
            self.kind = "stuck"

    def describe(self) -> str:
        args = command_line(self.pid) if self.pid else []
        return f"{Path(args[0]).name} (process {self.pid})" if args else "another program"


def terminate(pid: int) -> None:
    """Ask the process on the port to stop, and wait until the port is free."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_S
    while command_line(pid) or not port_free():
        if time.monotonic() > deadline:
            raise Failed(f"Process {pid} is still using port {PORT}. Stop it, then try again.")
        time.sleep(0.1)


# ---- Talking to the user ----


def dialog(*kdialog: str, zenity: tuple[str, ...]) -> int | None:
    """Show a dialog. Its exit code, or None if there is no way to show one."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    for tool, args in (("kdialog", kdialog), ("zenity", zenity)):
        if shutil.which(tool):
            return subprocess.run([tool, *args], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    return None


def ask(question: str) -> bool | None:
    """Yes or no, or None if there is nobody to ask."""
    if sys.stdin.isatty() and sys.stderr.isatty():
        print(f"{question} [y/N] ", end="", file=sys.stderr, flush=True)
        return sys.stdin.readline().strip().lower() in ("y", "yes")
    title = ("--title", "RDNA4 Lab")
    code = dialog(*title, "--yesno", question, zenity=("--question", *title, "--no-markup", "--text", question))
    return None if code is None else code == 0


def report(message: str) -> None:
    """An error, also for someone who clicked an icon and has no terminal."""
    print(f"exl3-companion: {message}", file=sys.stderr)
    if sys.stderr.isatty():
        return
    title = ("--title", "RDNA4 Lab")
    shown = dialog(*title, "--error", message, zenity=("--error", *title, "--no-markup", "--text", message))
    if shown is None and shutil.which("notify-send"):
        subprocess.run(["notify-send", "RDNA4 Lab", message], stderr=subprocess.DEVNULL)


# ---- Starting and stopping ----


@contextlib.contextmanager
def one_at_a_time() -> Iterator[None]:
    """A double click shouldn't start two services."""
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    STATE.chmod(0o700)  # it has the token, and may be older than this rule
    with open(STATE / "launcher.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def detach(command: str, log: Path) -> None:
    """Run `exl3-companion <command>` so that it outlives this process."""
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        subprocess.Popen(
            [own_command(), command], stdin=subprocess.DEVNULL, stdout=fd, stderr=fd, start_new_session=True, cwd="/"
        )
    finally:
        os.close(fd)


def run_unit(argv: list[str]) -> bool | None:
    """False if systemd can't run it, as on a distribution without it. None if the unit's name stays in use."""
    for _ in range(5):
        try:
            result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode == 0:
            return True
        if "already" not in result.stderr:
            return False
        time.sleep(0.5)  # systemd is still clearing away the one that just stopped
    return None


def start_service(login: bool = False) -> None:
    command = "login-daemon" if login else "daemon"
    names = sorted(k for k in os.environ if SERVICE_ENV.fullmatch(k))
    # KillMode=process: stopping the service mustn't take Podman's network helpers, and so the containers, with it
    argv = [
        "--collect", "--quiet", "--description=RDNA4 Lab",
        "-p", "KillMode=process", "-p", "Type=exec", *(f"--setenv={k}" for k in names), "--", own_command(), command,
    ]
    log = STATE / "companion.log"
    where = str(log)
    # Those helpers and apps also keep the stopped service's name in use, so the next one may need another
    unit = UNIT
    started = run_unit(["systemd-run", "--user", f"--unit={unit}", *argv])
    if started is None:
        unit = f"{UNIT}-{int(time.time())}"
        started = run_unit(["systemd-run", "--user", f"--unit={unit}", *argv])
    if started:
        where = f"journalctl --user -u {unit}"
    else:
        detach(command, log)
    deadline = time.monotonic() + START_S
    while time.monotonic() < deadline:
        with contextlib.suppress(OSError, ValueError, Refused):
            if request("GET", "/api/status", timeout=2.0).get("companion") is True:
                return
        time.sleep(0.2)
    raise Failed(f"RDNA4 Lab didn't start. The reason is in: {where}")


def busy() -> bool | None:
    """
    Whether restarting the service now would cut something off: a task, or a request that goes through it. None if it
    doesn't say, as when it is too busy to answer.
    """
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, Refused):
        jobs = request("GET", "/api/jobs")["jobs"]
        return any(j["state"] in ("queued", "running") for j in jobs) or (
            request("GET", "/api/usage/bar")["state"] in ("reading", "generating", "loading", "draining")
        )
    return None


def ensure_service(replace: bool = False, login: bool = False) -> None:
    with one_at_a_time():
        on_port = Holder()
        if on_port.kind == "service":
            if login or version_key(on_port.version) >= version_key(own_version()):
                return
            working = busy()
            if working:
                print(f"Version {own_version()} takes over from {on_port.version} once the model is idle and you open this again.")
                return
            if working is None:
                print(
                    f"Version {on_port.version} doesn't say whether it is busy, so it keeps running. To change to {own_version()} "
                    "anyway, run exl3-companion stop and open this again."
                )
                return
            print(f"Restarting the service: {on_port.version} is older than {own_version()}. The model keeps running.")
            stop_tray()  # it is the older version's too
            terminate(on_port.pid)
        elif on_port.kind == "collector":
            if login:
                raise Failed("The telemetry collector is running. Open RDNA4 Lab to switch.")
            question = (
                f"Port {PORT} is used by the plain telemetry collector (tabby_telemetry.py, process {on_port.pid}). "
                "RDNA4 Lab includes it. Stop it and start RDNA4 Lab instead?"
            )
            answer = True if replace else ask(question)
            if not answer:
                how = "" if answer is False else " Run exl3-companion open --replace to stop it and start RDNA4 Lab."
                raise Failed(f"The telemetry collector (process {on_port.pid}) still has port {PORT}, which RDNA4 Lab needs.{how}")
            terminate(on_port.pid)
        elif on_port.kind == "stuck":
            raise Failed(f"RDNA4 Lab (process {on_port.pid}) isn't answering. Run exl3-companion stop, then try again.")
        elif on_port.kind == "other":
            raise Failed(
                f"Port {PORT} is used by {on_port.describe()}. Stop it, then open RDNA4 Lab again. "
                "Your apps are set up for this port, so RDNA4 Lab doesn't use another."
            )
        start_service(login)


def tray_pid() -> int | None:
    """From the lock file the tray writes its process ID to."""
    with contextlib.suppress(OSError, ValueError):
        pid = int((STATE / "tray.lock").read_text())
        if any(Path(arg).name == "exl3-tray" for arg in command_line(pid)[:1]):  # else an old file
            return pid
    return None


def stop_tray() -> None:
    pid = tray_pid()
    if pid:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)


def finish_job(job_id: str) -> None:
    deadline = time.monotonic() + JOB_S
    while time.monotonic() < deadline:
        job = request("GET", f"/api/jobs/{job_id}")
        if job["state"] == "failed":
            raise Failed(job["message"])
        if job["state"] in ("succeeded", "cancelled"):
            return
        time.sleep(0.3)
    raise Failed("Stopping took too long. Open RDNA4 Lab to see what is still running.")


def stop_containers() -> None:
    """The model and chat, through the service. Chat has no use for a service that is gone."""
    for job in request("GET", "/api/jobs")["jobs"]:
        if job["state"] in ("queued", "running"):
            try:
                request("POST", f"/api/jobs/{job['id']}/cancel", {})
                finish_job(job["id"])
            except Refused:  # it just finished, or it is a pause that is too late to cancel
                with contextlib.suppress(Failed):
                    finish_job(job["id"])
    chat = next((a for a in request("GET", "/api/apps", timeout=60)["apps"] if a["id"] == "open-webui"), {})
    if chat.get("owned") and "stop" in chat.get("actions", ()):
        print("Stopping chat")
        finish_job(request("POST", "/api/apps/open-webui/stop", {}, timeout=60)["job_id"])
    active = request("GET", "/api/models", timeout=60)["active"]
    if active["state"] in ("starting", "ready") or active.get("auto_resume"):
        print("Stopping the model")
        try:
            finish_job(request("POST", "/api/models/stop", {"confirm": ["requests_in_flight"]}, timeout=60)["job_id"])
        except Refused as exc:
            if exc.code != "conflict":
                raise
            print(exc)  # it isn't running after all, or RDNA4 Lab didn't start it


# ---- Commands ----


def page() -> str:
    """
    The page's address with a code that lets it make changes. It works once, within 30 seconds: the address ends up in
    the browser's command line, where every user of this computer can read it.
    """
    try:
        return f"{URL}/#c={request('POST', '/api/system/launch-code', {})['code']}"
    except (KeyError, TypeError, Refused):
        print("This version of the service can't let the page make changes. Run exl3-companion stop, then open it again.", file=sys.stderr)
        return URL


def cmd_open(args: argparse.Namespace) -> int:
    login = args.command == "login"
    ensure_service(args.replace, login)
    if tray_binary() and not tray_pid():
        detach("tray", STATE / "tray.log")  # it exits by itself where there is no tray, such as stock GNOME
    if login:
        return 0
    address = page()  # last: the code doesn't work for long
    # Over SSH, xdg-open would start a text browser there
    headless = sys.stderr.isatty() and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    try:
        opened = not headless and subprocess.run(["xdg-open", address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        opened = False
    if not opened:
        raise Failed(f"Couldn't open a browser. Go to {address} within 30 seconds" if sys.stderr.isatty() else f"Couldn't open a browser. Go to {URL}")
    return 0


def cmd_daemon(args: argparse.Namespace) -> NoReturn:
    if "SSL_CERT_FILE" not in os.environ and Path(sys.prefix).is_relative_to(HERE.parent):
        # The bundled Python doesn't know where this distribution keeps its certificates
        ca = next((f for f in CA_FILES if os.path.isfile(f)), None)
        if ca:
            os.environ["SSL_CERT_FILE"] = ca
    command = own_command()
    marker = HERE.parent / "package-type"
    package = "AppImage" if os.environ.pop("APPIMAGE", None) else marker.read_text().strip() if marker.is_file() else "source"
    argv = [sys.executable, "-I", "-B", str(CONTROLLER), "--listen", f"127.0.0.1:{PORT}", "--no-browser"]
    argv.extend(["--desktop-command", command, "--package", package])
    if args.command in ("login-daemon", "boot-daemon"):
        argv.append("--" + args.command.removesuffix("-daemon"))
    os.execv(sys.executable, argv)


def cmd_tray(args: argparse.Namespace) -> NoReturn:
    binary = tray_binary()
    if binary is None:
        raise Failed("This copy has no tray icon. In a checkout, build it: cargo build --release in packaging/tray")
    env = {**os.environ, "EXL3_COMPANION_COMMAND": own_command()}
    os.execve(binary, [str(binary)], env)


def cmd_stop(args: argparse.Namespace) -> int:
    with one_at_a_time():
        on_port = Holder()
        if on_port.kind in ("service", "stuck"):
            if args.all:
                if on_port.kind == "stuck":
                    raise Failed("The service isn't answering, so it can't stop the model. Run exl3-companion stop, then open it again.")
                stop_containers()
            terminate(on_port.pid)
            print("RDNA4 Lab is stopped" + ("" if args.all else ". A running model stays up; --all stops it too."))
        elif args.all:
            raise Failed("The service isn't running, and only it can stop the model and chat. Open RDNA4 Lab first.")
        else:
            print("RDNA4 Lab isn't running")
        stop_tray()  # last: its Quit runs this command
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    on_port = Holder()

    def row(name: str, value: str) -> None:
        print(f"{name + ':':<9}{value}")

    if on_port.kind != "service":
        row("Service", {
            "free": "not running", "stuck": f"not answering (process {on_port.pid})",
            "collector": f"not running; the plain telemetry collector has port {PORT}",
            "other": f"not running; port {PORT} is used by {on_port.describe()}",
        }[on_port.kind])
        row("Tray", "running" if tray_pid() else "not running")
        row("At boot", boot_state())
        return 3
    row("Service", f"running, version {on_port.version}")
    row("Page", URL)
    bar = request("GET", "/api/usage/bar", timeout=60)
    state = {"off": "stopped", "error": "failed", "loading": "starting or stopping", "idle": "ready", "draining": "finishing requests before it is paused"}.get(bar["state"], bar["state"])
    speed = bar["speed"]["now_tps"]
    row("Model", (f"{bar['model']['name']}, " if bar["model"] else "") + state + (f" at {speed:.0f} tok/s" if speed else ""))
    chat = next((a for a in request("GET", "/api/apps", timeout=60)["apps"] if a["id"] == "open-webui"), {})
    where = f" at {chat['url']}" if chat.get("url") and chat["state"] != "stopped" else ""
    row("Chat", chat.get("state", "unknown").replace("_", " ") + where)
    row("Tray", "running" if tray_pid() else "not running")
    row("At boot", boot_state())
    return 0


def systemctl(*args: str) -> None:
    try:
        result = subprocess.run(["systemctl", "--user", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failed(f"Starting with the computer needs systemd: {exc}") from None
    if result.returncode:
        raise Failed(f"systemd didn't accept the change: {result.stderr.strip()}")


def boot_unit() -> str:
    """The first line has a hash of the rest, so that a unit somebody wrote or changed is never replaced."""
    def escape(text: str) -> str:
        if re.search(r"[\x00-\x1f\x7f]", text):
            raise Failed("A path or variable has a control character, which a systemd unit can't hold")
        return text.replace("%", "%%")

    def quote(text: str) -> str:
        return '"' + escape(text).replace("\\", "\\\\").replace('"', '\\"') + '"'

    command = own_command()
    env = "".join(f"Environment={quote(f'{k}={v}')}\n" for k, v in sorted(os.environ.items()) if BOOT_ENV.fullmatch(k))
    # KillMode as in start_service. The colon: a $ in the path is no variable.
    return sign(f"""\
[Unit]
Description=RDNA4 Lab, started with the computer
ConditionFileIsExecutable={escape(command)}
StartLimitIntervalSec=600
StartLimitBurst=3

[Service]
Type=exec
KillMode=process
Restart=on-failure
RestartSec=10
{env}ExecStart=:{quote(command)} boot-daemon

[Install]
WantedBy=default.target
""")


def sign(body: str) -> str:
    return f"# Written by exl3-companion boot, {hashlib.sha256(body.encode()).hexdigest()[:16]}. Undo: exl3-companion boot --remove\n{body}"


def boot_unit_is_ours() -> bool:
    try:
        text = BOOT_UNIT.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    return not BOOT_UNIT.is_symlink() and text == sign(text.partition("\n")[2])


def answer(*argv: str) -> str:
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10).stdout.strip()
    return ""


def lingering() -> bool:
    """Whether systemd starts this user's units at boot, not only once they log in."""
    return answer("loginctl", "show-user", str(os.getuid()), "--property=Linger", "--value") == "yes"


def boot_state() -> str:
    if not os.path.lexists(BOOT_UNIT):
        return "off"
    if not boot_unit_is_ours():
        return f"set up by you in {BOOT_UNIT}"
    if BOOT_UNIT.read_text(encoding="utf-8").partition("\nExecStart=")[2] != boot_unit().partition("\nExecStart=")[2]:
        return "starts another copy of RDNA4 Lab. Run exl3-companion boot to change it to this one"
    if answer("systemctl", "--user", "is-enabled", BOOT_UNIT.name) == "disabled":
        return "off. The unit is still there, but disabled"
    return "on" if lingering() else "waits until you log in. Run exl3-companion boot to finish setting it up"


def card_groups() -> list[str]:
    """Groups this user needs to use the card before anyone logs in at the desktop, which gives access by itself."""
    me = pwd.getpwuid(os.getuid())
    mine = os.getgrouplist(me.pw_name, me.pw_gid)
    needed = set()
    for device in (Path("/dev/kfd"), *Path("/dev/dri").glob("renderD*")):
        with contextlib.suppress(OSError, KeyError):
            info = device.stat()
            if info.st_mode & 0o066 == 0o060 and info.st_gid and info.st_gid not in mine:
                needed.add(grp.getgrgid(info.st_gid).gr_name)
    return sorted(needed)


def cmd_boot(args: argparse.Namespace) -> int:
    ours = boot_unit_is_ours()
    if os.path.lexists(BOOT_UNIT) and not ours:
        raise Failed(f"{BOOT_UNIT} was written or changed by someone else, so it was left alone. Move it away, then try again.")
    if args.remove:
        if ours:
            systemctl("disable", BOOT_UNIT.name)
            BOOT_UNIT.unlink()
            systemctl("daemon-reload")
        print("RDNA4 Lab doesn't start with the computer. What is running now stays up.")
        if lingering():
            print("Lingering stays on for your account, because other services may need it. To turn it off: loginctl disable-linger")
        return 0
    text = boot_unit()
    BOOT_UNIT.parent.mkdir(parents=True, exist_ok=True)
    write_private(BOOT_UNIT, text, 0o600)  # a proxy address can hold a password
    try:
        systemctl("daemon-reload")
        systemctl("enable", BOOT_UNIT.name)
    except Failed:
        if not ours:
            BOOT_UNIT.unlink()
        raise
    print(f"Unit: {BOOT_UNIT}\nLog:  journalctl --user -u {BOOT_UNIT.stem}\nUndo: exl3-companion boot --remove")
    groups = card_groups()
    if groups:
        print(
            "\nYour account can use the graphics card only while you are logged in at the desktop. Unless you use Docker with its "
            f"system service, run this once, then restart the computer:\n  sudo usermod -aG {','.join(groups)} $USER"
        )
    if not lingering():
        answer("loginctl", "--no-ask-password", "enable-linger")
        if not lingering():
            raise Failed("One step needs root. Until you run it, RDNA4 Lab waits for you to log in:\n  sudo loginctl enable-linger $USER")
        print("\nTurned on lingering for your account: your systemd user services now start at boot and keep running after you log out.")
    print("\nRDNA4 Lab starts with the computer from the next boot, and brings back the model you left running.")
    return 0


def cmd_game_hook(args: argparse.Namespace) -> int:
    if args.remove:
        for path in (HOOK_TOKEN, *HOOKS.values()):
            path.unlink(missing_ok=True)
        print("Removed. Take pause-for-game out of your games' launch options too, or they won't start.")
        return 0
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        key = HOOK_TOKEN.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        key = ""
    if not re.fullmatch(r"[\w-]{32,}", key, re.A):
        key = secrets.token_urlsafe(32)
        write_private(HOOK_TOKEN, key + "\n", 0o600)
    script = (HERE / "pause-for-game").read_text(encoding="utf-8")
    script = script.replace("\nport=\ntoken=\n", f"\nport={PORT}\ntoken={key}\n", 1)
    for steam, path in HOOKS.items():
        if steam == "Steam (Flatpak)" and not FLATPAK_STEAM.is_dir():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        write_private(path, script, 0o700)
        print(f"{steam}: open a game's Properties, and under General set its launch options to\n  {shlex.quote(str(path))} %command%")
    print("Nothing else was changed. exl3-companion game-hook --remove undoes this.")
    return 0


def write_private(path: Path, text: str, mode: int) -> None:
    """Replace it in one step. Only the owner can read it, from the first byte."""
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.unlink(missing_ok=True)
    try:
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as file:
            file.write(text)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="exl3-companion", description="Run local models on an RX 9070, RX 9070 XT or 16 GB RX 9060 XT.")
    p.add_argument("--version", action="version", version=own_version())
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    c = sub.add_parser("open", help="start RDNA4 Lab if needed and open its page")
    c.add_argument("--replace", action="store_true", help=f"stop a plain telemetry collector on port {PORT} without asking")
    c.set_defaults(run=cmd_open)
    sub.add_parser("login", help="start in the background at login").set_defaults(run=cmd_open, replace=False)
    sub.add_parser("login-daemon").set_defaults(run=cmd_daemon)
    sub.add_parser("boot-daemon").set_defaults(run=cmd_daemon)
    sub.add_parser("daemon", help="run the service in the foreground").set_defaults(run=cmd_daemon)
    sub.add_parser("tray", help="run the tray icon in the foreground").set_defaults(run=cmd_tray)
    c = sub.add_parser("stop", help="stop the service and the tray icon")
    c.add_argument("--all", action="store_true", help="stop the model and chat too")
    c.set_defaults(run=cmd_stop)
    sub.add_parser("status", help="say what is running").set_defaults(run=cmd_status)
    c = sub.add_parser("boot", help="start with the computer, before anyone logs in, and bring back the last model")
    c.add_argument("--remove", action="store_true", help="don't start with the computer any more")
    c.set_defaults(run=cmd_boot)
    c = sub.add_parser("game-hook", help="make a script for Steam's launch options that pauses the model while you play")
    c.add_argument("--remove", action="store_true", help="delete it again")
    c.set_defaults(run=cmd_game_hook)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except Failed as exc:
        report(str(exc))
    except (OSError, ValueError) as exc:
        report(f"The service stopped answering: {exc}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
