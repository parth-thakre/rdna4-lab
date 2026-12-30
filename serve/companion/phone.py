"""A temporary Tailscale Serve session for the dashboard. No persistent Serve configuration."""

from __future__ import annotations

import getpass
import os
import re
import select
import shlex
import socket
import subprocess
import threading
import time
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import ApiError
from .app_adapters.base import port_free
from .jobs import JobFailed
from .proc import clean_env


def root_peer(client_port: int, server_port: int) -> bool:
    """Trust Serve's identity headers only on a connection from the system daemon.

    Other local users can connect to loopback and supply the same headers. Look up
    the client end of this exact, established IPv4 connection, once per connection.
    """
    client = f"0100007F:{client_port:04X}"
    server = f"0100007F:{server_port:04X}"
    with suppress(OSError):
        for line in Path("/proc/net/tcp").read_text().splitlines():
            fields = line.split()
            if fields[1:4] == [client, server, "01"]:
                return fields[7] == "0"
    return False


class PhoneServer(ThreadingHTTPServer):
    """Turning off the listener must also disconnect existing streams and keep-alive clients."""

    def __init__(self, handler, host: str, login: str):
        super().__init__(("127.0.0.1", 0), handler)
        self.host, self.login = host, login
        self.timeout = 0.2
        self.connections = set()
        self.lock = threading.Lock()

    def process_request_thread(self, request, address):
        with self.lock:
            if not self.login:
                return self.shutdown_request(request)
            self.connections.add(request)
        try:
            super().process_request_thread(request, address)
        finally:
            with self.lock:
                self.connections.discard(request)

    def disconnect(self):
        with self.lock:
            self.login = None
            for conn in self.connections:
                with suppress(OSError):
                    conn.shutdown(socket.SHUT_RDWR)


class PhoneAccess:
    def __init__(self, state, handler):
        self.state = state
        self.handler = type("BoundPhoneHandler", (handler,), {"state": state})
        self.url = None
        self.lock = threading.Lock()
        self.off = threading.Event()
        self.thread = None

    def change(self, enabled: bool):
        with self.lock:
            if not enabled:
                self.off.set()
                if self.thread:
                    self.thread.join()
                return
            if self.url:
                return
            if self.state.stop_event.is_set():
                raise ApiError("unavailable", "RDNA4 Lab is stopping")
            host, port, login = self._address()
            self.off.clear()
            ready = threading.Event()
            self.error = ApiError("unavailable", "Check that HTTPS and Serve are enabled for your Tailscale account.")
            self.thread = threading.Thread(target=self._serve, args=(host, port, login, ready), name="phone", daemon=True)
            self.thread.start()
            ready.wait()
            if not self.url:
                raise self.error

    def _address(self) -> tuple[str, int, str]:
        chat = self.state.apps.chat
        try:
            status = chat._tailscale("status")
            node = status.get("Self") or {}
            host = (node.get("DNSName") or "").rstrip(".")
            login = ((status.get("User") or {}).get(str(node.get("UserID"))) or {}).get("LoginName")
            if status.get("BackendState") != "Running" or not host or not login or node.get("Tags"):
                raise ApiError("unavailable", "Sign in to Tailscale on this PC with your personal account first.")
            used, _ = chat._shared(host)
        except JobFailed as exc:
            raise ApiError("unavailable", str(exc)) from exc
        port = next((p for p in range(8098, 65536) if p not in used and port_free(p)), None)
        if not port:
            raise ApiError("conflict", "No Tailscale port is free for the dashboard.")
        return host, port, login

    def _wait_for_serve(self, proc, url: str) -> bool:
        # The foreground command prints its URL once the daemon accepts the configuration.
        deadline = time.monotonic() + 15
        output = b""
        while not self.state.stop_event.is_set() and time.monotonic() < deadline:
            if not select.select([proc.stdout], [], [], 0.2)[0]:
                continue
            chunk = os.read(proc.stdout.fileno(), 4096)
            output += chunk or b"\n"  # EOF also ends a final line without a newline
            if url.encode() in output.splitlines() and proc.poll() is None:
                return True
            visit = re.search(rb"https://login\.tailscale\.com/\S+(?=\s)", output)
            if visit:
                self.error = ApiError("unavailable", "Enable Serve, then try again.", "Open this link", visit[0].decode())
                break
            if re.search(rb"access denied|operator|permission", output, re.I):
                self.error = ApiError(
                    "unavailable", "To let your Linux account manage Tailscale on this PC, run this once and try again.",
                    "Run this in a terminal", f"sudo tailscale set --operator={shlex.quote(getpass.getuser())}",
                )
                break
            if not chunk:
                if output.strip():
                    reason = output.decode(errors="replace").strip().splitlines()[-1][:200]
                    self.error = ApiError("unavailable", f"Tailscale couldn't share the dashboard: {reason}")
                break
        return False

    def _serve(self, host: str, port: int, login: str, ready: threading.Event):
        # Foreground Serve owns just this route. setpriv ties its lifetime to this
        # thread even if Lab crashes, so the port can't later expose another app.
        try:
            with PhoneServer(self.handler, f"{host}:{port}", login) as server:
                target = f"http://127.0.0.1:{server.server_port}"
                cmd = ["setpriv", "--pdeathsig", "TERM", "tailscale", "serve", f"--https={port}", target]
                with subprocess.Popen(cmd, env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT) as proc:
                    try:
                        url = f"https://{server.host}/"
                        if not self._wait_for_serve(proc, url):
                            return
                        self.url = url
                        ready.set()
                        while not self.off.is_set() and proc.poll() is None:
                            server.handle_request()
                    finally:
                        self.url = None
                        server.disconnect()
                        proc.kill()
        except OSError as exc:
            self.error = ApiError("unavailable", f"Couldn't start phone access: {exc}")
        finally:
            ready.set()
