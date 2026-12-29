#!/usr/bin/env python3
"""
Agent loop protection, through the real proxy and a model server that can run away.
Standard library only; no GPU or network needed.

    python3 serve/test_loop_protection.py
"""

from __future__ import annotations

import http.client
import http.server
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import loop_protection as lp  # noqa: E402
import tabby_telemetry as tt  # noqa: E402
from test_helpers import http_req, parse_sse_data_frames  # noqa: E402

SECRET = "zebra-secret"
BLOCK = f"Wait, let me check the {SECRET} plan again before I write any of the code for this task. "


def chunk(delta: dict[str, Any], finish: str | None = None) -> bytes:
    return b"data: " + json.dumps({"model": "m", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}).encode() + b"\r\n\r\n"


HEALTHY = [chunk({"content": f"word {i} "}) for i in range(40)] + [chunk({}, "stop"), b"data: [DONE]\r\n\r\n"]


class Upstream(http.server.BaseHTTPRequestHandler):
    """The last message says what to do. `gone` gets each request's text once its connection was dropped."""

    gone: list[str]
    seen: list[str]

    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = next(m["content"] for m in body["messages"] if m["role"] == "user")
        self.seen.append(text)
        try:
            self.answer(text.split()[0], bool(body.get("stream")))
        except OSError:
            self.gone.append(text)

    def answer(self, kind: str, stream: bool) -> None:
        if kind == "prefill":  # says nothing until the client is gone
            self.connection.settimeout(10)
            if self.connection.recv(1) == b"":
                raise ConnectionResetError
        if not stream:
            message = {"role": "assistant", "content": None if kind == "empty" else "fine", "reasoning_content": "hm"}
            data = json.dumps({"model": "m", "choices": [{"message": message, "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if kind == "empty":
            self.wfile.write(chunk({"reasoning_content": "hm"}) + chunk({}, "stop") + b"data: [DONE]\r\n\r\n")
            time.sleep(0.3)  # clients retry before the connection closes
        elif kind == "healthy":
            for part in HEALTHY:
                self.wfile.write(part)
                time.sleep(0.01)
        elif kind == "choices":  # nothing in the first, a tool call in the second
            both = [{"index": 0, "delta": {}, "finish_reason": "stop"},
                    {"index": 1, "delta": {"tool_calls": [{"index": 0, "function": {"name": "f"}}]}, "finish_reason": "tool_calls"}]
            self.wfile.write(b"data: " + json.dumps({"choices": both}).encode() + b"\n\n")
        elif kind == "two":  # the first choice ends, the second loops, in events of two lines
            self.wfile.write(chunk({"content": "fine"}, "stop"))
            while True:
                self.wfile.write(b'data: {"choices": [{"index": 1, "delta":\ndata: {"content": ' + json.dumps(BLOCK).encode() + b"}}]}\n\n")
        else:  # runaway: a new number each time unless it loops, and pieces that end in the middle of an event
            n = 0
            while True:
                n += 1
                if kind == "flood":
                    self.wfile.write(chunk({"content": " ".join(map(str, range(n * 20_000, (n + 1) * 20_000)))}))
                    continue
                data = chunk({"reasoning_content": BLOCK if kind == "loop" else f"step {n} of the plan. "})
                self.wfile.write(data + data[:9])
                time.sleep(0.002)
                self.wfile.write(data[9:])


class ProxyTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="exl3-loop-test-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.gone: list[str] = []
        self.seen: list[str] = []
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("U", (Upstream,), {"gone": self.gone, "seen": self.seen}))
        self.serve(upstream)
        self.upstream = f"http://127.0.0.1:{upstream.server_address[1]}"
        self.state = tt.TelemetryState("127.0.0.1:0", self.upstream, str(self.dir), drm_root=str(self.dir / "none"))
        server = tt.make_server(self.state)
        self.serve(server)
        self.port = server.server_address[1]

    def serve(self, server: Any) -> None:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def chat(self, text: str, stream: bool = True, more: Any = (), session: str = "a") -> tuple[int, bytes]:
        body = {"model": "m", "stream": stream, "messages": [{"role": "user", "content": text}, *more]}
        code, _, raw = http_req(self.port, "POST", "/v1/chat/completions", {"X-Session-Id": session, "X-Run-Id": text.replace(" ", "-")}, body)
        return code, raw

    def background(self, *args: Any, **kw: Any) -> tuple[threading.Thread, list[Any]]:
        out: list[Any] = []
        thread = threading.Thread(target=lambda: out.append(self.chat(*args, **kw)), daemon=True)
        thread.start()
        return thread, out

    def wait(self, what: Any) -> Any:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if got := what():
                return got
            time.sleep(0.01)
        self.fail("timed out")

    def error(self, raw: bytes) -> dict[str, Any]:
        """Of a reply that was cut off: every event before it is whole, and [DONE] follows."""
        *events, last, done = parse_sse_data_frames(raw)
        self.assertEqual(done, "[DONE]")
        for event in events:
            json.loads(event)
        return json.loads(last)["error"]

    def log(self) -> dict[str, dict[str, Any]]:
        return {r["stopped"]: r for r in self.state.req_ring}

    def test_repeated_output_ends_only_that_reply(self) -> None:
        healthy, out = self.background("healthy one")
        code, raw = self.chat("loop")
        error = self.error(raw)
        self.assertEqual((code, error["type"], error["code"]), (200, "invalid_request_error", "repeated_output"))
        self.wait(lambda: self.gone == ["loop"])  # the model server was told to stop
        healthy.join(5)
        self.assertEqual(out, [(200, b"".join(HEALTHY))])
        self.assertEqual(self.chat("healthy two"), (200, b"".join(HEALTHY)))
        self.assertEqual(self.log()["repeated_output"]["error"], error["message"])
        self.assertEqual(self.state.running_requests(), [])
        self.assertEqual([p.name for p in self.dir.iterdir() if p.is_file() and SECRET in p.read_text()], [])

    def test_native_requests_use_the_same_guards(self) -> None:
        self.state.set_limits({"empty_replies": 2, "identical_tool_calls": 3})
        for path, key, terminal in (("/v1/responses", "input", "response.failed"), ("/v1/messages", "messages", "error")):
            def ask(prompt, stream=True):
                body = {"model": "m", key: [{"role": "user", "content": prompt}], "stream": stream}
                if key == "messages":
                    body["max_tokens"] = 4096
                return http_req(self.port, "POST", path, body=body, timeout=4)

            code, _, raw = ask("loop " + key)
            event = json.loads(parse_sse_data_frames(raw)[-1])
            self.assertEqual((code, event["type"]), (200, terminal))
            self.assertIn("repeated", event.get("response", event)["error"]["message"])
            self.wait(lambda: "loop " + key in self.gone)
            self.assertEqual([ask("empty", stream)[0] for stream in (True, False, True)], [200, 200, 400])
            self.assertEqual(self.state.req_ring[-1]["stopped"], "empty_replies")
            self.assertEqual(ask("healthy", False)[0], 200)

        items = [{"role": "user", "content": "healthy"}]
        for i in range(3):
            items.extend([dict(type="function_call", call_id=str(i), name="read", arguments="{}"),
                          dict(type="function_call_output", call_id=str(i), output="unchanged")])
        before = len(self.seen)
        status, _, raw = http_req(self.port, "POST", "/v1/responses", body=dict(model="m", input=items))
        self.assertEqual(status, 400)
        self.assertIn(b"tool calls", raw)
        self.assertEqual(len(self.seen), before)

    def test_stop_native_request_during_prefill(self) -> None:
        body = dict(model="m", input="prefill", stream=True)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        self.addCleanup(conn.close)
        conn.request("POST", "/v1/responses", json.dumps(body), {"Content-Type": "application/json"})
        self.wait(lambda: "prefill" in self.seen)
        request_id = self.state.running_requests()[0]["id"]
        self.assertTrue(self.state.stop_request(request_id))
        response = conn.getresponse()
        self.assertEqual(response.status, 400)
        self.assertIn(b"stopped by hand", response.read())
        self.wait(lambda: "prefill" in self.gone)
        self.assertEqual(self.state.running_requests(), [])

    def test_a_finished_choice_does_not_hide_a_loop_in_another(self) -> None:
        body = {"n": 2, "stream": True, "messages": [{"role": "user", "content": "two"}]}
        self.assertEqual(self.error(http_req(self.port, "POST", "/v1/chat/completions", body=body)[2])["code"], "repeated_output")

    def test_a_tool_call_in_any_choice_is_a_reply(self) -> None:
        for _ in range(6):
            body = {"n": 2, "stream": True, "messages": [{"role": "user", "content": "choices"}]}
            self.assertEqual(http_req(self.port, "POST", "/v1/chat/completions", body=body)[0], 200)

    def test_half_a_surrogate_pair(self) -> None:
        self.state.set_limits({"empty_replies": 2})
        body = {"model": ["bad\ud800"], "stream": True, "messages": [{"role": "user", "content": "empty \ud800"}]}
        self.assertEqual([http_req(self.port, "POST", "/v1/chat/completions", body=body)[0] for _ in range(3)], [200, 200, 400])
        self.assertEqual(len(json.loads(http_req(self.port, "GET", "/api/logs")[2])["requests"]), 3)

    def test_retry_before_the_connection_closes(self) -> None:
        for want in (200, 200, 200, 200, 400):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            self.addCleanup(conn.close)
            conn.request("POST", "/v1/chat/completions", json.dumps({"stream": True, "messages": [{"role": "user", "content": "empty"}]}))
            resp = conn.getresponse()
            self.assertEqual(resp.status, want)
            while want == 200 and b"[DONE]" not in (line := resp.readline()):
                self.assertTrue(line)

    def test_stop_when_the_client_no_longer_reads(self) -> None:
        with mock.patch.object(tt, "STOP_GRACE_S", 0.2):
            sock = socket.create_connection(("127.0.0.1", self.port))
            self.addCleanup(sock.close)
            body = json.dumps({"stream": True, "messages": [{"role": "user", "content": "flood"}]})
            sock.sendall(f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
            running = self.wait(self.state.running_requests)
            time.sleep(0.5)  # until the buffers are full
            self.assertTrue(self.state.stop_request(running[0]["id"]))
            self.wait(lambda: self.gone and not self.state.running_requests())
        self.assertIn("user", self.log())

    def test_stop_one_request(self) -> None:
        for text, stream in (("runaway", True), ("prefill streamed", True), ("prefill whole", False)):
            with self.subTest(text):
                kept, kept_out = self.background("healthy")
                stuck, out = self.background(text, stream=stream)
                self.wait(lambda: text in self.seen and len(self.state.running_requests()) == 2)
                req_id = next(r["id"] for r in self.state.running_requests() if r["run_id"] == text.replace(" ", "-"))
                self.assertEqual(http_req(self.port, "POST", f"/api/requests/{req_id}/stop", body={})[0], 200)
                stuck.join(5)
                code, raw = out[0]
                error = self.error(raw) if text == "runaway" else json.loads(raw)["error"]
                self.assertEqual((code, error["code"]), (200 if text == "runaway" else 400, "user"))
                self.wait(lambda: text in self.gone)
                kept.join(5)
                self.assertEqual(kept_out, [(200, b"".join(HEALTHY))])
                self.assertEqual(http_req(self.port, "POST", f"/api/requests/{req_id}/stop", body={})[0], 404)
        self.assertEqual((self.state._open_requests, self.state._sockets, self.state._user_stopped), ({}, {}, set()))

    def test_empty_replies(self) -> None:
        nudge = {"role": "user", "content": "No visible output. Continue."}
        # As OpenCode does: the same request again, or one more message without the empty reply
        for more, stream in ((), True), ((), False), ([nudge], True), ([nudge, nudge], True):
            self.assertEqual(self.chat("empty", stream, more)[0], 200)
        self.assertEqual(self.chat("empty", session="b")[0], 200)
        self.assertEqual(len(self.seen), 5)
        code, raw = self.chat("empty", more=[nudge, nudge])
        self.assertEqual((code, json.loads(raw)["error"]["code"]), (400, "empty_replies"))
        self.assertEqual(len(self.seen), 5)  # it never got to the model
        self.assertEqual(self.chat("empty", more=[nudge, nudge])[0], 200)  # the user tries again

    def test_limits_change_while_serving(self) -> None:
        def change(body: Any) -> tuple[int, Any]:
            code, _, raw = http_req(self.port, "POST", "/api/protection", body=body)
            return code, json.loads(raw)

        for bad in ({}, {"other": 1}, {"repeated_output": 1}, {"repeated_output": True}, {"empty_replies": "4"}, {"empty_replies": 101}):
            self.assertEqual(change(bad)[0], 400, bad)
        self.assertEqual(self.state.limits(), lp.DEFAULTS)
        self.assertEqual(change({"empty_replies": 2, "repeated_output": 0})[1]["limits"], {**lp.DEFAULTS, "empty_replies": 2, "repeated_output": 0})
        self.assertEqual([self.chat("empty")[0] for _ in range(3)], [200, 200, 400])
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", "/v1/chat/completions", json.dumps({"stream": True, "messages": [{"role": "user", "content": "loop"}]}))
        self.assertGreater(len(conn.getresponse().read(60_000)), 59_999)  # nothing stops it now
        conn.sock and conn.sock.close()
        conn.close()
        file = self.dir / "loop-protection.json"
        self.assertEqual(stat.S_IMODE(os.stat(file).st_mode), 0o600)
        again = tt.TelemetryState("127.0.0.1:0", self.upstream, str(self.dir), drm_root=str(self.dir / "none"))
        self.assertEqual(again.limits()["empty_replies"], 2)
        file.write_text("[broken")
        self.assertEqual(again._load_limits(), lp.DEFAULTS)


class RulesTest(unittest.TestCase):
    def test_repeated_block(self) -> None:
        def block(size: int) -> str:
            return "".join(chr(0x4E00 + i) for i in range(size))

        for size, repeats in ((1024, 7), (4096, 7), (4097, 4), (32_768, 4)):
            self.assertEqual(lp.repeated_block("before" + block(size) * repeats + block(size)[:9], 7), (size, repeats))
            self.assertIsNone(lp.repeated_block(block(size) * (repeats - 1), 7))
        for limit in (4, 11, 20):
            watch, piece = lp.OutputWatch(limit), block(lp.MAX_BLOCK)
            self.assertTrue(any(watch.add(0, "content", piece) for _ in range(limit)), limit)
        self.assertIsNone(lp.repeated_block("-" * 1000, 7))  # a separator
        self.assertIsNone(lp.repeated_block("".join(f"| row {i} | 0 | 0 | 0 |\n" for i in range(2000)), 7))
        self.assertIsNotNone(lp.repeated_block("\n" * 2000, 7))

    def test_identical_calls(self) -> None:
        def turn(i: int, args: str = "{}", result: str = "failed at 0x7f01 in 0.31s") -> list[dict[str, Any]]:
            return [{"role": "assistant", "tool_calls": [{"id": str(i), "function": {"name": "shell", "arguments": args}}]},
                    {"role": "tool", "tool_call_id": str(i), "content": result}]

        def count(*turns: Any) -> int:
            return lp.identical_calls([m for t in turns for m in t])

        user = [{"role": "user", "content": "go"}]
        self.assertEqual(count(user, *(turn(i, result=f"failed at 0x7f{i:02} in 0.{i}s") for i in range(6))), 6)
        self.assertEqual(count(user, *(turn(i, result=f"{i}0% done") for i in range(6))), 1)  # polling
        self.assertEqual(count(user, turn(1), turn(2, "{1}"), turn(3), turn(4)), 2)
        self.assertEqual(count(turn(1), turn(2), user, turn(3)), 1)  # a new message starts again
        self.assertEqual([lp.identical_calls(m) for m in (None, [], [None], [{"role": "assistant", "tool_calls": [None]}])], [0] * 4)

    def test_sessions_with_the_same_prompt_do_not_add_up(self) -> None:
        empties, messages = lp.EmptyReplies(), [{"role": "user", "content": "hi"}]
        for turn in range(3):
            started = [empties.start(["same client"], messages) for _ in range(3)]
            self.assertEqual([count for _, count in started], [turn] * 3)
            for key, count in started:
                empties.empty(key, count + 1)
        began, further = (empties.start([], messages * n)[0] for n in (1, 2))
        empties.empty(began, 1)
        empties.empty(further, 3)
        self.assertEqual(empties.start([], messages * 3)[1], 3)
        for i in range(lp.MAX_CHAINS * 2):
            empties.empty(bytes([i % 256]), 1)
        self.assertEqual(len(empties._chains), lp.MAX_CHAINS)

    def test_short_replies_are_not_runaways(self) -> None:
        empties = lp.EmptyReplies()
        body = {"messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}
        for _ in range(6):
            lp.RequestGuard(lp.DEFAULTS, empties, "/v1/chat/completions", body, []).finished("length", False)


if __name__ == "__main__":
    unittest.main()
