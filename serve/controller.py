#!/usr/bin/env python3
"""
RDNA4 Lab: a local web page that sets up and runs the models in this repo.

    python3 serve/controller.py [--listen 127.0.0.1:8097] [--upstream http://127.0.0.1:8096]
                                [--state-dir ~/.local/state/exl3-rdna4] [--models-dir DIR] [--no-browser]

Python 3.11+, standard library only. It is serve/tabby_telemetry.py (the logging proxy and GPU collector) plus the page
and the routes behind it:

  /  and /ui/*       RDNA4 Lab (dashboard/)
  /advanced/         legacy links to the same app
  GET /v1/models     one stable model name, exl3-local, so switching models never breaks an app that uses it
  /api/system/*      auth, launch-code, redeem, detect, onboarding, folders, storage, gpu-optimizations, exl3-settings
  POST /api/chat/pdf extract text from an in-memory PDF for desktop chat (token and application/pdf)
  /api/models        list, {id}/start (mode: desktop or full_gpu), {id}/download, stop
                     pause (when: finish or now), resume: free the card and bring back exactly what ran
  /api/game          start, end: for packaging/pause-for-game, whose token opens nothing else
  /api/jobs          list, {id}/events (SSE), {id}/logs, {id}/cancel
  /api/usage/bar     also sent every second as the event "bar" on /api/stream
  /api/diagnostics/* run, {report_id}
  /api/apps          list, {id}/install, start, stop, configure (?dry_run=1 only shows what would change), undo, acknowledge
  everything else    tabby_telemetry.py: its /api/* and /metrics, and the proxy to TabbyAPI

Security. These routes can start containers and write files, so:
  - It only listens on 127.0.0.1. Optional phone access uses a separate, restricted listener behind Tailscale Serve.
    The checks below describe the local controller. PhoneHandler authenticates the owner through Serve instead.
  - Host must be 127.0.0.1 or localhost with our port, which stops DNS rebinding, and Origin must match when a browser
    sends one. That goes for what is proxied to TabbyAPI too. No local route sends CORS headers, so other websites can't
    read anything.
  - Changes are POSTs with a JSON body and the X-EXL3-Token header. Our own programs read the token from control.token in
    the state directory (0600). The page gets one of its own: they ask /api/system/launch-code for a code that works
    once within 30 seconds and open /#c=<code>, and the page trades it at /api/system/redeem. So nothing that lasts is ever
    in a command line, where other users of this computer could read it.
"""

from __future__ import annotations

import argparse
import base64
import errno
import hashlib
import hmac
import http.client
import json
import os
import posixpath
import re
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tabby_telemetry  # noqa: E402
from companion import MODEL_ALIAS, ApiError  # noqa: E402
from companion.apps import Apps  # noqa: E402
from companion.desktop import PACKAGES, Desktop  # noqa: E402
from companion.detect import System, choose_models_dir, list_folder  # noqa: E402
from companion.diagnostics import Diagnostics  # noqa: E402
from companion.jobs import FINISHED, JobFailed, Jobs  # noqa: E402
from companion.models import MODEL_JOBS, Models  # noqa: E402
from companion.pause import GameHook  # noqa: E402
from companion.phone import PhoneAccess, root_peer  # noqa: E402
from companion.profiles import Catalog  # noqa: E402
from companion.state import EXL3_DEFAULTS, Sessions, Store  # noqa: E402
from companion.storage import Library  # noqa: E402
from companion.usage import usage_bar  # noqa: E402

RECIPE = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = RECIPE / "dashboard"
MAX_BODY = 64 * 1024
CHAT_FILE_LIMIT = 20_000_000
MODEL_TIMEOUT_S = 10.0
# A 1M-token prompt takes over 9 minutes to read, and a request that isn't streamed says nothing until it's done
UPSTREAM_TIMEOUT_S = 3600.0
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".ico": "image/x-icon", ".webp": "image/webp", ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
}
# What reaches 127.0.0.1, as /proc/net/tcp and tcp6 write it: 127.0.0.1, 0.0.0.0, ::ffff:127.0.0.1 and ::
LOCAL_ADDRESSES = ("0100007F", "00000000", "0000000000000000FFFF00000100007F", "0" * 32)
INLINE_SCRIPT = re.compile(rb"<script>(.*?)</script>", re.S)


class CompanionState(tabby_telemetry.TelemetryState):
    def __init__(self, args: argparse.Namespace, system: System | None = None) -> None:
        self.store = Store(args.state_dir)
        self.sessions = Sessions()
        self.system = system or System()
        self.jobs = Jobs(self.store.root / "jobs", self._secret_values)
        super().__init__(
            listen=args.listen, upstream=args.upstream, log_dir=str(self.store.root), upstream_key=args.upstream_key,
            upstream_timeout=UPSTREAM_TIMEOUT_S, drm_root=self.system.gpu_reader.drm_root,
        )
        self.gpu_reader = self.system.gpu_reader  # one for both: it may find the card later
        self.models = Models(self, self.store, self.jobs, self.system, Catalog(), args.recipe, args.models_dir)
        self.apps = Apps(self.store, self.models)
        self.phone = PhoneAccess(self, PhoneHandler)
        self.desktop = Desktop(self.store, args.desktop_command, args.package)
        self.login, self.boot = args.login, args.boot
        self.jobs.on_finish = self.desktop.finished
        self.games = GameHook(self.models, self.store.root)
        self.diagnostics = Diagnostics(self.models, self.apps, 0)  # the port is known once the server listens
        self._bar_thread: threading.Thread | None = None

    def search_endpoint(self):
        search = self.apps.searxng
        if search.external_url:
            return search.external_url
        try:
            if search.rec.get("port") and search.is_running():
                return search.url
        except (ApiError, JobFailed):
            pass
        return None

    def _secret_values(self) -> list[str]:
        """What to keep out of job logs and reports."""
        hook = self.games.token()
        return [*self.store.secret_values(), *self.sessions.values(), *self.apps.executor.secrets(), *([hook] if hook else [])]

    def bind(self, port: int) -> None:
        self.listen = f"127.0.0.1:{port}"
        self.diagnostics.port = port
        self.hosts = (f"127.0.0.1:{port}", f"localhost:{port}")

    def session_hint(self) -> tuple[str, int | None] | None:
        return self.models.session_hint()

    def start(self) -> None:
        super().start()
        self._bar_thread = threading.Thread(target=self._bar_loop, name="usage-bar", daemon=True)
        self._bar_thread.start()
        threading.Thread(target=self._idle_loop, name="idle-model", daemon=True).start()
        if self.desktop.package in PACKAGES:
            threading.Thread(target=self.desktop.watch, args=(self,), name="updates", daemon=True).start()
        if self.boot:
            threading.Thread(target=self.models.restore_at_boot, name="restore-model", daemon=True).start()
        elif self.login and self.desktop.login_enabled() and self.store.get("restore"):
            threading.Thread(target=self.models.restore, name="restore-model", daemon=True).start()
        threading.Thread(target=self.apps.resume, name="resume-apps", daemon=True).start()

    def stop(self) -> None:
        self.stop_event.set()
        self.phone.change(False)
        super().stop()

    def _idle_loop(self) -> None:
        while not self.stop_event.wait(1.0):
            try:
                self.models.check_idle()
            except (ApiError, OSError):
                self.models.last_activity = time.monotonic()

    def _bar_loop(self) -> None:
        while not self.stop_event.wait(1.0):
            if self.has_subscribers():
                try:
                    self.broadcast("bar", usage_bar(self, self.models))
                except Exception:
                    pass  # the next second tries again


Route = tuple[str, re.Pattern[str], Callable[..., Any]]


class CutOff(Exception):
    """The model was paused at once while a request was still arriving."""


class CompanionHandler(tabby_telemetry.TelemetryProxyHandler):
    state: CompanionState
    runtime = b"local"
    server_version = "EXL3Companion"
    sys_version = ""
    _answered = False
    _ticket: int | None = None  # from the gate, while it lets this request through

    # ---- Dispatch ----

    def handle_local(self, method: str, path: str, query: dict[str, list[str]]) -> bool:
        self._answered = False
        reads = method in ("GET", "HEAD")
        api = path.startswith("/api/") or path == "/metrics"
        file = self._static_file(path) if reads and not api else None
        try:
            try:
                self._check_origin(page=file is not None)
                if api:
                    return self._api(method, path, query)
                if file is not None:
                    self._send_static(path, file)
                    return True
                # Check the effective upstream route, including requests with a run ID.
                run = tabby_telemetry.RUN_PATH_RE.match(path)
                route = urllib.parse.unquote(run[2] if run else path)
                route = posixpath.normpath("/" + route.lstrip("/"))
                if reads and route == "/v1/models":
                    return self._models_alias()
                if route == "/admin" or route.startswith("/admin/"):
                    raise ApiError("not_found", "Server administration is not exposed here")
                return False  # model server routes
            except ApiError as exc:
                self._refuse(exc)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True  # the browser went away
        return True

    def send_response(self, code: int, message: str | None = None) -> None:
        self._answered = True
        super().send_response(code, message)

    def _run(self, action: Callable[..., Any], *args: Any) -> Any:
        """What an action can't read or write, as on a full disk, is an answer for the user and not a lost connection."""
        try:
            return action(self, *args)
        except OSError as exc:
            if self._answered:  # it was sending its answer
                raise
            where = f" ({exc.filename})" if exc.filename else ""
            raise ApiError("internal", f"RDNA4 Lab couldn't do that: {exc.strerror or exc}{where}") from exc

    def _check_origin(self, page: bool) -> None:
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in self.state.hosts:
            raise ApiError("forbidden_origin", f"Open RDNA4 Lab at http://{self.state.hosts[0]}")
        origins = self.headers.get_all("Origin") or []
        if any(o.lower() not in {f"http://{h}" for h in self.state.hosts} for o in origins):
            raise ApiError("forbidden_origin", "Other websites can't use RDNA4 Lab")
        # Browsers leave Origin out of some requests, such as an image that points here. A link to the page is fine.
        if not page and self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
            raise ApiError("forbidden_origin", "Other websites can't use RDNA4 Lab")

    def _sent_token(self) -> bytes:
        return (self.headers.get("X-EXL3-Token") or "").encode("utf-8", "replace")

    def _has_token(self) -> bool:
        token = self._sent_token()
        return hmac.compare_digest(token, self.state.store.token.encode()) or self.state.sessions.valid(token)

    def _require_token(self) -> None:
        if not self._has_token():
            raise ApiError("token_required", "Open RDNA4 Lab from your app menu to make changes")

    def _check_json(self) -> int:
        """The length of the JSON in the request's body."""
        if (self.headers.get_content_type() if self.headers.get("Content-Type") else "") != "application/json":
            raise ApiError("bad_request", "Send JSON, with Content-Type: application/json")
        length = self.headers.get("Content-Length") or ""
        if not (length.isascii() and length.isdigit()) or int(length) > MAX_BODY or self.headers.get("Transfer-Encoding"):
            raise ApiError("bad_request", "The request body is missing or too large")
        return int(length)

    def _json_body(self) -> dict[str, Any]:
        length = self._check_json()
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, RecursionError):
            raise ApiError("bad_request", "The request body isn't valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError("bad_request", "The request body must be an object")
        return body

    def _api(self, method: str, path: str, query: dict[str, list[str]]) -> bool:
        if path == "/api/chat/pdf":
            if method != "POST":
                raise ApiError("bad_request", "Send a PDF with POST")
            self._require_token()
            self._send_json(200, self._run(CompanionHandler.post_pdf), {"Cache-Control": "no-store"})
            return True
        known = False
        for verb, pattern, action in ROUTES:
            m = pattern.fullmatch(path)
            if not m:
                continue
            known = True
            if verb != method and not (verb == "GET" and method == "HEAD"):
                continue
            if verb == "POST":
                hook = action is CompanionHandler.post_game and self.state.games.allows(self._sent_token())
                if action is not CompanionHandler.post_redeem and not hook:  # its code stands in for the token
                    self._require_token()
                result = self._run(action, self._json_body(), query, *m.groups())
            else:
                result = self._run(action, query, *m.groups())
            if result is not None:
                status, payload = result if isinstance(result, tuple) else (200, result)
                self._send_json(status, payload, {"Cache-Control": "no-store"})
            return True
        if known or method not in ("GET", "HEAD", "POST"):
            raise ApiError("bad_request", f"{method} isn't supported here")
        if method == "POST":
            self._require_token()
            self._check_json()
        return False  # tabby_telemetry.py's own routes, now behind the checks above

    # ---- Responses ----

    def _add_api_cors(self, preflight: bool = False) -> None:
        """Called for every local response. The page is served from here, so it needs no CORS."""
        self.send_header("X-Content-Type-Options", "nosniff")

    def _refuse(self, exc: ApiError) -> None:
        self.close_connection = True  # the body may be unread, and mustn't be taken for the next request
        self._send_json(exc.status, exc.body, {"Cache-Control": "no-store", "Connection": "close"})

    def _static_file(self, path: str) -> Path | None:
        for prefix, root in (("/advanced/", DASHBOARD_DIR), ("/", DASHBOARD_DIR)):
            if path.startswith(prefix):
                name = path.removeprefix(prefix) or "index.html"
                break
        else:
            return None
        if path in ("/advanced", "/ui", "/ui/", "/ui/index.html"):
            return DASHBOARD_DIR / "index.html"
        if not re.fullmatch(r"[\w.-]+(/[\w.-]+)*", name, re.A) or ".." in name:
            return None
        file = (root / name).resolve()
        if file.is_relative_to(root.resolve()) and file.suffix in CONTENT_TYPES and file.is_file():
            return file
        # A missing page is ours to explain; any other path belongs to TabbyAPI
        return root / name if name == "index.html" or prefix != "/" else None

    def _send_static(self, path: str, file: Path) -> None:
        if path in ("/advanced", "/ui", "/ui/", "/ui/index.html"):
            self.send_response(301)
            self.send_header("Location", "/advanced/" if path == "/advanced" else "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            data = file.read_bytes() if file.suffix in CONTENT_TYPES else None
        except OSError:
            data = None
        if data is None:
            raise ApiError("not_found", f"{path} doesn't exist")
        if file == DASHBOARD_DIR / "index.html":
            # A static checkout offers the same navigation, with manual server connection.
            data = data.replace(b'data-runtime="standalone"', b'data-runtime="' + self.runtime + b'"', 1)
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES[file.suffix])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if file.suffix == ".html":
            hashes = (base64.b64encode(hashlib.sha256(s).digest()).decode() for s in INLINE_SCRIPT.findall(data))
            scripts = " ".join(["'self'", *(f"'sha256-{h}'" for h in hashes)])
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; script-src {scripts}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                f"font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; "
                "frame-ancestors 'none'",
            )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _models_alias(self) -> bool:
        """TabbyAPI accepts any model name. The Radiance config declares the same public alias."""
        code, data, err, _ = self.state.fetch_model(self._extract_caller_upstream_auth(), timeout=MODEL_TIMEOUT_S)
        if code in (401, 403):
            return False  # let TabbyAPI ask for its key
        row = {"id": MODEL_ALIAS, "object": "model", "created": 0, "owned_by": "exl3", "max_model_len": None}
        rows = []
        if code == 200 and isinstance(data, dict) and data.get("id"):
            params = data.get("parameters") if isinstance(data.get("parameters"), dict) else {}
            context = params.get("max_seq_len") or data.get("max_model_len")
            rows.append({**row, "created": data.get("created") or 0, "max_model_len": context})
            if data.get("backend") == "radiance" and data.get("edited_model"):
                rows.append({**rows[0], "id": data["edited_model"], "owned_by": "radiance"})
        elif code is None and "timed out" in (err or "") and self.state.usage.ready:
            # It answers nothing while it reads a long prompt. An app that saw an empty list would drop the model.
            rows.append({**row, "max_model_len": self.state.models.limits(ask=False)[0]})
        elif paused := self.state.models.paused():  # keep it too: a chat request then says why there is no answer
            rows.append({**row, "max_model_len": paused["context"], "status": "sleeping" if self.state.models.sleeping(paused) else "paused"})
        self._send_json(200, {"object": "list", "data": rows})
        return True

    # ---- Overrides of tabby_telemetry.py ----

    def _proxy_request(self) -> None:
        if self.command in ("GET", "HEAD", "OPTIONS"):
            return super()._proxy_request()
        path = urllib.parse.urlsplit(self.path).path
        run = tabby_telemetry.RUN_PATH_RE.match(path)
        infer = self.command == "POST" and (self._agent_route() or (run[2] if run else path) in tabby_telemetry.COMPLETION_PATHS)
        self._ticket, reason = self.state.models.admit(infer)
        if self._ticket is not None:
            try:
                return super()._proxy_request()
            except CutOff:
                return self._send_paused("The model was paused while this request was being sent. Try again.")
            finally:
                self.state.models.last_activity = time.monotonic()
                self.state.models.gate.leave(self._ticket)
                self._ticket = None  # the connection may bring more requests
        try:
            super()._read_request_body(64 * 1024**2 if self._agent_route() else None)
        except tabby_telemetry.BadRequestBody:
            self.close_connection = True
        self._send_paused(reason)

    def _read_request_body(self, limit: int | None = None) -> bytes:
        body = super()._read_request_body(limit)
        if self._ticket is not None and not self.state.models.gate.valid(self._ticket):  # it was meant for a model that is gone
            raise CutOff
        return body

    def _agent_paused(self) -> str | None:
        if self._ticket is not None and not self.state.models.gate.valid(self._ticket):
            return self.state.models.refusal() or "The model was paused during this request. Try again."
        return None

    def _send_paused(self, reason: str) -> None:
        # OpenAI's and Anthropic's clients would try again by themselves, which can't help
        body = self._paused_error(reason)
        if self._agent_route():
            path = urllib.parse.urlsplit(self.path).path
            run = tabby_telemetry.RUN_PATH_RE.match(path)
            body = tabby_telemetry.agent_api.error(run[2] if run else path, 503, reason)
            body["error"]["code"] = "model_paused"
        self._send_json(503, body, {"X-Should-Retry": "false", "Cache-Control": "no-store"})

    @staticmethod
    def _paused_error(reason: str) -> dict[str, Any]:
        return {"error": {"message": reason, "type": "service_unavailable", "code": "model_paused"}}

    def _fail_upstream(self, err_msg: str) -> None:
        reason = self.state.models.refusal()
        if reason is None or self._client_gone():
            return super()._fail_upstream(err_msg)
        self._record_bad_gateway("model paused", status=503)
        self._send_paused(reason)

    def _stream_upstream_sse(self, *, resp: Any, is_completion: bool, **kwargs: Any) -> None:
        """An answer that pausing cuts off ends with an error, so that it doesn't look complete."""
        tail, read = b"", resp.read1

        def read_and_remember(size: int) -> bytes:
            nonlocal tail
            chunk = read(size)
            tail = (tail + chunk)[-64:]
            return chunk

        resp.read1 = read_and_remember
        super()._stream_upstream_sse(resp=resp, is_completion=is_completion, **kwargs)
        reason = self.state.models.refusal() if is_completion and b"[DONE]" not in tail else None
        if reason and not self._client_gone():
            try:
                self.wfile.write(b"\n\ndata: " + json.dumps(self._paused_error(reason)).encode() + b"\n\n")
                self.wfile.flush()
            except OSError:
                pass

    def status_payload(self) -> dict[str, Any]:
        return {**super().status_payload(), "companion": True}

    def initial_stream_events(self) -> list[tuple[str, Any]]:
        return [*super().initial_stream_events(), ("bar", usage_bar(self.state, self.state.models))]

    # ---- GET routes ----

    def get_auth(self, query: dict[str, list[str]]) -> Any:
        auth: dict[str, Any] = {"writable": self._has_token()}
        if auth["writable"] and self.state.phone.url and self.runtime == b"local":
            auth["phone_url"] = self.state.phone.url
        return auth

    def get_detect(self, query: dict[str, list[str]]) -> Any:
        models = self.state.models
        system = models.detect(refresh=query.get("refresh") == ["1"])
        if self.runtime == b"local":
            system["desktop"] = self.state.desktop.view()
            system["storage"].update(Library(models.models_dir, models.catalog).view())
        return system

    def post_desktop(self, body, query):
        with self.state.models.transition:
            if body.get("name") == "idle":
                self.state.models.last_activity = time.monotonic()
                saved = self.state.models.paused()
                if body.get("enabled") is False and saved and saved.get("idle"):
                    self.state.store.set(paused={**saved, "idle": False}, restore_allowed=False)
            return self.state.desktop.preference(body)

    def post_updates(self, body, query):
        return self.state.desktop.check()

    def get_folders(self, query: dict[str, list[str]]) -> Any:
        # It lists folder names from the whole disk, which other local users and containers shouldn't get from us
        self._require_token()
        return list_folder(self.state.system, query.get("path", [None])[0], self.state.models.models_dir)

    def get_models(self, query: dict[str, list[str]]) -> Any:
        return self.state.models.list()

    def get_bar(self, query: dict[str, list[str]]) -> Any:
        return usage_bar(self.state, self.state.models)

    def get_apps(self, query: dict[str, list[str]]) -> Any:
        data = self.state.apps.list(trusted=self._has_token())  # it may hold a password
        for app in data["apps"]:
            if app["id"] == "searxng":
                app["agent_search"] = bool(self.state.agent_search)
        return data

    def post_agent_search(self, body, query):
        if type(body.get("enabled")) is not bool:
            raise ApiError("bad_request", "Set enabled to true or false.")
        if body["enabled"]:
            url = self.state.search_endpoint()
            if not url or body.get("url") != url:
                raise ApiError("conflict", "Start or connect SearXNG and check its address before enabling search.")
            # Permission is for this service and this run of the companion only.
            self.state.agent_search = lambda: url if self.state.search_endpoint() == url else None
        else:
            self.state.agent_search = None
        return {"enabled": bool(self.state.agent_search)}

    def get_jobs(self, query: dict[str, list[str]]) -> Any:
        return {"jobs": self.state.jobs.list()}

    def get_job(self, query: dict[str, list[str]], job_id: str) -> Any:
        return self.state.jobs.require_view(job_id)

    def get_job_logs(self, query: dict[str, list[str]], job_id: str) -> Any:
        return {"job_id": job_id, "lines": self.state.jobs.lines(job_id)}

    def get_report(self, query: dict[str, list[str]], report_id: str) -> None:
        self._require_token()  # it runs triage.sh, and says a lot about this computer
        self._send_text(200, self.state.diagnostics.report_text(report_id), extra_headers={"Cache-Control": "no-store"})

    def get_job_events(self, query: dict[str, list[str]], job_id: str) -> None:
        view = self.state.jobs.require_view(job_id)
        job = self.state.jobs.find(job_id)
        raw = self.headers.get("Last-Event-ID") or ""
        last_id = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 16 else None
        self.close_connection = True
        if last_id is not None and view["state"] in FINISHED and (job is None or last_id >= job.last_event_id):
            self.send_response(204)  # tells EventSource to stop reconnecting
            self.send_header("Connection", "close")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command == "HEAD":
            return
        events = job.events(last_id) if job else iter([(1, "snapshot", view), (1, "done", view)])
        for item in events:
            if self.state.stop_event.is_set():
                return
            if item is None:
                self.wfile.write(b": ping\n\n")
            else:
                number, name, data = item
                head = f"id: {number}\n" if number is not None else ""
                self.wfile.write(f"{head}event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

    # ---- POST routes ----

    def post_pdf(self) -> dict[str, str]:
        """The browser sends bytes only. Never accept a path or persist the document."""
        lengths = self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type() != "application/pdf" or self.headers.get_all("Transfer-Encoding")
                or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0])
                or not 0 < int(lengths[0]) < CHAT_FILE_LIMIT):
            raise ApiError("bad_request", "Choose a PDF under 20 MB.")
        data = self.rfile.read(int(lengths[0]))
        if len(data) != int(lengths[0]) or b"%PDF-" not in data[:1024]:
            raise ApiError("bad_request", "This file is not a valid PDF.")
        # Limit Poppler's memory, runtime and expanded output, including for compressed PDFs.
        with os.fdopen(os.memfd_create("chat-pdf"), "w+b") as output:
            try:
                result = subprocess.run(
                    ["prlimit", "--as=536870912", "--cpu=10:11", "--core=0", f"--fsize={CHAT_FILE_LIMIT}",
                     "--", "pdftotext", "-enc", "UTF-8", "-nopgbrk", "-", "-"],
                    env={"PATH": os.defpath}, input=data, stdout=output, stderr=subprocess.DEVNULL, timeout=15,
                )
            except FileNotFoundError:
                raise ApiError("unavailable", "Install util-linux and poppler-utils to read PDFs.") from None
            except subprocess.TimeoutExpired:
                raise ApiError("bad_request", "Reading this PDF timed out. Try a smaller document.") from None
            if result.returncode == -signal.SIGXCPU:
                raise ApiError("bad_request", "Reading this PDF timed out. Try a smaller document.")
            if result.returncode == 127:
                raise ApiError("unavailable", "Install poppler-utils to read PDFs.")
            if output.tell() >= CHAT_FILE_LIMIT:
                raise ApiError("bad_request", "This PDF contains too much text. Try fewer pages.")
            if result.returncode:
                raise ApiError("bad_request", "Could not read this PDF. Check that it opens without a password.")
            output.seek(0)
            text = output.read().decode("utf-8", "replace").strip()
        if not text:
            raise ApiError("bad_request", "No text found in this PDF. Attach a page as an image to a vision model.")
        return {"text": text}

    def post_launch_code(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        return {"code": self.state.sessions.new_code()}

    def post_redeem(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        code = body.get("code")
        token = self.state.sessions.redeem(code) if isinstance(code, str) else None
        if token is None:
            raise ApiError("token_required", "This link was used already or is too old. Open RDNA4 Lab from your app menu again.")
        return {"token": token}

    def post_phone(self, body, query):
        if not isinstance(body.get("enabled"), bool):
            raise ApiError("bad_request", "enabled must be true or false")
        self.state.phone.change(body["enabled"])
        return {"url": self.state.phone.url}

    def post_onboarding(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        if not isinstance(body.get("complete"), bool):
            raise ApiError("bad_request", "complete must be true or false")
        self.state.store.set(onboarding_complete=body["complete"])
        return {"onboarding_complete": body["complete"]}

    def post_gpu_optimizations(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        if not isinstance(body.get("enabled"), bool):
            raise ApiError("bad_request", "enabled must be true or false")
        self.state.store.set(gpu_optimizations=body["enabled"])
        return {"gpu_optimizations": body["enabled"]}

    def post_exl3_settings(self, body, query):
        if not body or body.keys() - EXL3_DEFAULTS.keys() or not all(isinstance(v, bool) for v in body.values()):
            raise ApiError("bad_request", "Choose an EXL3 setting and set it to true or false.")
        self.state.store.set(**body)
        return self.state.store.exl3_settings()

    def post_storage(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        with self.state.models.transition:
            self.state.models.set_models_dir(choose_models_dir(body.get("models_dir")))
        return self.state.system.storage(self.state.models.models_dir)

    def post_manage(self, body, query, model_id=None):
        with self.state.models.transition:
            return 202, {"job_id": self.state.models.manage(body, model_id).id}

    def post_start(self, body: dict[str, Any], query: dict[str, list[str]], model_id: str) -> Any:
        with self.state.models.transition:
            return 202, {"job_id": self.state.models.start(model_id, body).id}

    def post_ablation(self, body: dict[str, Any], query: dict[str, list[str]], model_id: str) -> Any:
        return self.state.models.set_ablation(model_id, body.get("enabled"))

    def post_download(self, body: dict[str, Any], query: dict[str, list[str]], model_id: str) -> Any:
        with self.state.models.transition:
            return 202, {"job_id": self.state.models.download(model_id).id}

    def post_stop(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        return 202, {"job_id": self.state.models.stop(body).id}

    def post_pause(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        return 202, {"job_id": self.state.models.pause(body).id}

    def post_resume(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        return 202, {"job_id": self.state.models.resume(body).id}

    def post_game(self, body: dict[str, Any], query: dict[str, list[str]], event: str) -> Any:
        if event == "end":
            return self.state.games.end()
        # The game waits for this. A byte now and then tells it that we are still at it.
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        last = time.monotonic()

        def still_there() -> bool:
            nonlocal last
            try:
                if select.select([self.connection], [], [], 0)[0] and not self.connection.recv(1, socket.MSG_PEEK):
                    return False
                if time.monotonic() - last >= 1.0:
                    last = time.monotonic()
                    self.wfile.write(b"  ")
                    self.wfile.flush()
            except OSError:
                return False
            return True

        self.wfile.write(json.dumps(self.state.games.start(still_there)).encode())
        return None

    def post_cancel(self, body: dict[str, Any], query: dict[str, list[str]], job_id: str) -> Any:
        return 202, self.state.jobs.cancel(job_id)

    def post_diagnostics(self, body: dict[str, Any], query: dict[str, list[str]]) -> Any:
        if not body.get("deep"):
            return self.state.diagnostics.run_basic()
        job = self.state.jobs.start(
            "diagnostics", None, self.state.diagnostics.run_deep, ("diagnostics",), "Checks finished"
        )
        return 202, {"job_id": job.id}

    def post_app(self, body: dict[str, Any], query: dict[str, list[str]], app_id: str, action: str) -> Any:
        result = self.state.apps.act(app_id, action, body, dry_run=query.get("dry_run") == ["1"])
        if app_id == "searxng" and action in ("stop", "connect", "disconnect"):
            self.state.agent_search = None
        return result


class PhoneHandler(CompanionHandler):
    """Only the dashboard's model and activity routes. Never fall through to the upstream proxy."""

    runtime = b"phone"
    reads = {
        "/api/system/auth", "/api/system/detect", "/api/models", "/api/usage/bar", "/api/stream",
        "/api/metrics/summary", "/api/metrics/series", "/api/logs", "/api/health", "/api/status",
    }
    writes = re.compile(r"/api/models/(stop|pause|resume|[\w.-]+/(start|download|ablation))")
    assets = {"/", "/app.js", "/styles.css", "/data/recipes.json"}

    def setup(self):
        super().setup()
        self.trusted = self.client_address[0] == "127.0.0.1" and root_peer(self.client_address[1], self.server.server_port)

    def _has_token(self):
        return bool(self.trusted and self.server.login
                    and self.headers.get_all("Tailscale-User-Login") == [self.server.login]
                    and self.headers.get_all("X-Forwarded-Proto") == ["https"]
                    and "Tailscale-Funnel-Request" not in self.headers)

    def _check_origin(self, page):
        origins = self.headers.get_all("Origin") or []
        if (not self._has_token() or self.headers.get_all("Host") != [self.server.host]
                or (origins or self.command == "POST") and origins != ["https://" + self.server.host]
                or not page and self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none")):
            raise ApiError("forbidden_origin", "Open the private link with the same Tailscale account as your PC.")

    def _json_body(self):
        body = super()._json_body()
        self._require_token()  # access may have been turned off while reading the body
        return body

    def handle_local(self, method, path, query):
        self._answered = False
        try:
            read = method == "GET"
            asset = read and (path in self.assets or path.startswith("/ui/"))
            self._check_origin(page=asset)
            if asset:
                file = self._static_file(path)
                if file:
                    self._send_static(path, file)
                    return True
            job = re.fullmatch(r"/api/jobs/([0-9a-f]{32})/(events|logs|cancel)", path)
            if job and self.state.jobs.require_view(job[1])["kind"] not in MODEL_JOBS:
                raise ApiError("not_found", "No such model task")
            if read and path == "/api/jobs":
                jobs = [j for j in self.state.jobs.list() if j["kind"] in MODEL_JOBS]
                self._send_json(200, {"jobs": jobs}, {"Cache-Control": "no-store"})
                return True
            if read and (path in self.reads or job and job[2] != "cancel"):
                return self._api(method, path, query)
            if method == "POST" and (self.writes.fullmatch(path) or tabby_telemetry.STOP_PATH_RE.fullmatch(path)
                                     or job and job[2] == "cancel"):
                return self._api(method, path, query)
            raise ApiError("not_found", "This feature is only available on the PC")
        except ApiError as exc:
            self._refuse(exc)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        return True


H = CompanionHandler
ROUTES: list[Route] = [
    (verb, re.compile(pattern), action)
    for verb, pattern, action in (
        ("GET", r"/api/system/auth", H.get_auth),
        ("POST", r"/api/system/launch-code", H.post_launch_code),
        ("POST", r"/api/system/redeem", H.post_redeem),
        ("GET", r"/api/system/detect", H.get_detect),
        ("POST", r"/api/system/desktop", H.post_desktop),
        ("POST", r"/api/system/updates", H.post_updates),
        ("GET", r"/api/system/folders", H.get_folders),
        ("POST", r"/api/system/phone", H.post_phone),
        ("POST", r"/api/system/onboarding", H.post_onboarding),
        ("POST", r"/api/system/gpu-optimizations", H.post_gpu_optimizations),
        ("POST", r"/api/system/exl3-settings", H.post_exl3_settings),
        ("POST", r"/api/system/storage", H.post_storage),
        ("POST", r"/api/system/storage/move", H.post_manage),
        ("POST", r"/api/models/([\w.-]+)/delete", H.post_manage),
        ("GET", r"/api/models", H.get_models),
        ("POST", r"/api/models/stop", H.post_stop),
        ("POST", r"/api/models/pause", H.post_pause),
        ("POST", r"/api/models/resume", H.post_resume),
        ("POST", r"/api/game/(start|end)", H.post_game),
        ("POST", r"/api/models/([\w.-]+)/start", H.post_start),
        ("POST", r"/api/models/([\w.-]+)/ablation", H.post_ablation),
        ("POST", r"/api/models/([\w.-]+)/download", H.post_download),
        ("GET", r"/api/jobs", H.get_jobs),
        ("GET", r"/api/jobs/([0-9a-f]{32})", H.get_job),
        ("GET", r"/api/jobs/([0-9a-f]{32})/events", H.get_job_events),
        ("GET", r"/api/jobs/([0-9a-f]{32})/logs", H.get_job_logs),
        ("POST", r"/api/jobs/([0-9a-f]{32})/cancel", H.post_cancel),
        ("GET", r"/api/usage/bar", H.get_bar),
        ("POST", r"/api/diagnostics/run", H.post_diagnostics),
        ("GET", r"/api/diagnostics/([0-9a-f]{32})", H.get_report),
        ("GET", r"/api/apps", H.get_apps),
        ("POST", r"/api/apps/searxng/agent_search", H.post_agent_search),
        ("POST", r"/api/apps/([\w-]+)/(\w+)", H.post_app),
    )
]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="controller.py", description="RDNA4 Lab: run this repo's models from a local web page.")
    p.add_argument("--listen", default=tabby_telemetry.DEFAULT_LISTEN, help="127.0.0.1 and a port (default: %(default)s)")
    p.add_argument("--upstream", default=tabby_telemetry.DEFAULT_UPSTREAM, help="where models are served (default: %(default)s)")
    p.add_argument("--upstream-key", default=None, help="API key of a host-installed TabbyAPI (or env TABBY_API_KEY)")
    p.add_argument("--state-dir", default=tabby_telemetry.DEFAULT_LOG_DIR, help="settings and logs (default: %(default)s)")
    p.add_argument("--models-dir", default=None, help="where models are stored (default: the one chosen in the page)")
    p.add_argument("--no-browser", action="store_true", help="don't open the page")
    p.add_argument("--desktop-command", help=argparse.SUPPRESS)
    p.add_argument("--login", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--boot", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--package", choices=["source", *PACKAGES], default="source", help=argparse.SUPPRESS)
    p.add_argument("--recipe", type=Path, default=RECIPE, help=argparse.SUPPRESS)  # for tests
    args = p.parse_args(argv)
    try:
        host, port = tabby_telemetry.parse_host_port(args.listen)
    except ValueError:
        p.error(f"--listen should look like 127.0.0.1:8097, not {args.listen}")
    if host not in ("127.0.0.1", "localhost"):
        p.error("--listen must be on 127.0.0.1: use Health to enable private phone access")
    args.listen = f"127.0.0.1:{port}"
    return args


def make_companion(args: argparse.Namespace, system: System | None = None) -> tuple[CompanionState, tabby_telemetry.ThreadingTelemetryServer]:
    """Bind the port first, so a second copy fails before it touches the state directory."""
    host, port = tabby_telemetry.parse_host_port(args.listen)
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((host, port))
    state = CompanionState(args, system)
    server = tabby_telemetry.make_server(state, CompanionHandler)
    state.bind(server.server_address[1])
    return state, server


def page_url(port: int, code: str) -> str:
    return f"http://127.0.0.1:{port}/#c={code}"


def ask_launch_code(port: int, token: str) -> str:
    """From a controller that is already running. OSError, ValueError or KeyError if it doesn't give one."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10.0)
    try:
        conn.request("POST", "/api/system/launch-code", "{}", {"Content-Type": "application/json", "X-EXL3-Token": token})
        return str(json.loads(conn.getresponse().read())["code"])
    except http.client.HTTPException as exc:
        raise ValueError(str(exc)) from None
    finally:
        conn.close()


def listener_is_ours(port: int, proc: Path = Path("/proc")) -> bool:
    """
    Whether this user runs what answers on 127.0.0.1:port. Anyone on this computer can listen there while we don't, and
    our token mustn't go to them.
    """
    owners = set()
    for table in ("tcp", "tcp6"):
        try:
            lines = (proc / "net" / table).read_text().splitlines()[1:]
        except OSError:
            continue
        for fields in map(str.split, lines):
            address, _, number = fields[1].rpartition(":")
            if fields[3] == "0A" and int(number, 16) == port and address in LOCAL_ADDRESSES:
                owners.add(int(fields[7]))
    return owners == {os.getuid()}


def already_running(listen: str) -> bool:
    try:
        code, raw, _ = tabby_telemetry._collector_request(f"http://{listen}", "GET", "/api/status", timeout=3.0)
        return code == 200 and json.loads(raw).get("companion") is True
    except Exception:
        return False


def show_page(port: int, code: str, no_browser: bool) -> None:
    if not no_browser and webbrowser.open(page_url(port, code)):
        return
    if sys.stdout.isatty():  # not into a log file or the system journal
        print(f"To make changes, open this within 30 seconds: {page_url(port, code)}", flush=True)
        print("After that, run this command again in another terminal for a new link.", flush=True)
    else:
        print("For a link that can make changes, run this command again in a terminal.", flush=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    port = tabby_telemetry.parse_host_port(args.listen)[1]
    try:
        state, server = make_companion(args)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        if not listener_is_ours(port) or not already_running(args.listen):
            print(f"controller.py: something else is using {args.listen}. Stop it first; apps are set up to use this port.", file=sys.stderr)
            return 1
        print(f"RDNA4 Lab is already running at http://{args.listen}")
        try:
            show_page(port, ask_launch_code(port, Store(args.state_dir).token), args.no_browser)
        except (OSError, ValueError, KeyError):
            print("It didn't accept this state directory's token, so it was started with another --state-dir.", file=sys.stderr)
            return 1
        return 0

    state.start()
    port = server.server_address[1]
    print(f"RDNA4 Lab: http://127.0.0.1:{port} (state in {state.store.root})", flush=True)
    show_page(port, state.sessions.new_code(), args.no_browser)

    def stop(*_: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        state.jobs.stop_all()  # a running model stays up; an unfinished download resumes next time
        state.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
