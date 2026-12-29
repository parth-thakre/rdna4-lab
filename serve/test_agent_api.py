"""Exercise the real controller and both agent protocols against a local Chat Completions server."""

import contextlib
import http.client
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path

import controller
from test_helpers import http_req, parse_sse_data_frames, serve_http


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.cancelled = threading.Event()
        self.answer = "tools"
        test = self

        class Chat(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.sent.append((self.path, self.headers, body))
                if not (self.headers.get("Authorization") or self.headers.get("X-Api-Key")):
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"detail":"secret prompt"}')
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream" if body["stream"] else "application/json")
                self.end_headers()
                usage = {"prompt_tokens": 42, "completion_tokens": 8}
                if not body["stream"]:
                    choice = {"message": {"content": "answer"}, "finish_reason": "stop"}
                    self.wfile.write(json.dumps({"choices": [choice], "usage": usage}).encode())
                    return

                def send(delta, reason=None):
                    data = {"choices": [{"delta": delta, "finish_reason": reason}]}
                    self.wfile.write(b"data: " + json.dumps(data).encode() + b"\r\n\r\n")

                send({"reasoning_content": "hidden"})
                send({"content": "checking"})
                if test.answer == "wait":
                    self.connection.settimeout(5)
                    if not self.connection.recv(1):
                        test.cancelled.set()
                    return
                if test.answer == "cut":
                    return
                if test.answer == "tools":
                    send({"tool_calls": [{"index": i, "id": f"call{i}", "function": {
                        "name": t["function"]["name"], "arguments": '{"n":'}} for i, t in enumerate(body["tools"])]})
                    for i in (1, 0):
                        send({"tool_calls": [{"index": i, "function": {"arguments": str(i) + "}"}}]})
                        send({"content": "\n"})  # Qwen emits text separators between calls
                    send({}, "tool_calls")
                else:
                    send({}, "length")
                self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": usage}).encode() + b"\n\ndata: [DONE]\n\n")

        port = self.enterContext(serve_http(Chat, threaded=True))
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        args = controller.parse_args(["--listen", "127.0.0.1:0", "--state-dir", tmp, "--upstream-key", "collector-key",
                                      "--upstream", f"http://127.0.0.1:{port}"])
        self.state, server = controller.make_companion(args)
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def post(self, path, body, **headers):
        status, _, raw = http_req(self.port, "POST", "/run/test" + path, headers=headers, body=body)
        self.assertEqual(status, 200, raw)
        self.assertNotIn(b"hidden", raw)
        if body.get("stream"):
            return [json.loads(s) for s in parse_sse_data_frames(raw)]
        return json.loads(raw)

    def test_codex(self):
        body = dict(model="exl3-local", stream=True, instructions="secret prompt", max_output_tokens=50,
                    input=[{"role": "developer", "content": [{"type": "input_text", "text": "rules"}]},
                           {"role": "user", "content": "read"}],
                    tools=[dict(type="function", name="read"), dict(type="namespace", name="files",
                           tools=[dict(type="function", name="list")])], metadata={"secret": "client"})
        headers = {"Authorization": "Bearer caller", "X-EXL3-Token": "control", "User-Agent": "codex_exec/0.180"}
        events = self.post("/v1/responses", body, **headers)
        path, sent, chat = self.sent[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(sent["Authorization"], "Bearer caller")
        self.assertIsNone(sent.get("X-EXL3-Token"))
        self.assertNotIn("metadata", chat)
        self.assertEqual(chat["messages"], [dict(role="system", content="secret prompt\n\nrules"),
                                            dict(role="user", content="read")])
        self.assertTrue(chat["stream_options"]["include_usage"])
        self.assertEqual([e["sequence_number"] for e in events], list(range(len(events))))
        self.assertEqual(events[-1]["type"], "response.completed")
        reply = events[-1]["response"]
        self.assertEqual(reply["usage"]["total_tokens"], 50)
        msg, first, second = reply["output"]
        self.assertEqual(msg["content"][0]["text"], "checking")
        self.assertEqual((second["namespace"], second["name"], json.loads(second["arguments"])), ("files", "list", {"n": 1}))
        self.assertEqual([e["item"] for e in events if e["type"] == "response.output_item.done"], reply["output"])
        record = self.state.req_ring[-1]
        self.assertEqual((record["client"], record["path"], record["run_id"], record["tool_calls"],
                          record["completion_tokens"], record["max_tokens"]), ("codex", "/v1/responses", "test", 2, 8, 50))
        body["stream"] = False
        body["input"] += [msg, first, second] + [
            dict(type="function_call_output", call_id=c["call_id"], output="secret result") for c in (first, second)]
        self.assertEqual(self.post("/v1/responses", body, **headers)["output"][0]["content"][0]["text"], "answer")
        messages = self.sent[-1][2]["messages"]
        self.assertEqual(messages[-3]["tool_calls"][1]["function"]["name"], "files__list")
        self.assertEqual([m["tool_call_id"] for m in messages[-2:]], ["call0", "call1"])
        self.assertNotRegex(Path(self.state.log_file).read_text(), "secret|checking|caller|control")

    def test_claude(self):
        path = "/v1/messages?beta=true"
        body = dict(model="exl3-local", stream=True, system=[dict(type="text", text="rules")], max_tokens=80,
                    messages=[dict(role="user", content="read"), dict(role="system", content="environment")],
                    tool_choice={"type": "any"},
                    tools=[dict(name=name, input_schema={"type": "object"}) for name in ("Read", "List")])
        headers = {"X-Api-Key": "caller", "User-Agent": "claude-cli/2.1.358"}
        events = self.post(path, body, **headers)
        target, sent, chat = self.sent[0]
        self.assertEqual((target, sent["X-Api-Key"], chat["tool_choice"]), ("/v1/chat/completions", "caller", "required"))
        self.assertEqual(chat["messages"][0], dict(role="system", content="rules\n\nenvironment"))
        self.assertEqual(self.state.req_ring[-1]["client"], "claude-code")
        self.assertEqual((events[0]["type"], events[-1]["type"]), ("message_start", "message_stop"))
        self.assertEqual(events[-2]["delta"]["stop_reason"], "tool_use")
        self.assertEqual(events[-2]["usage"], {"input_tokens": 42, "output_tokens": 8})
        blocks = []
        for e in events:
            if e["type"] == "content_block_start":
                blocks.append(e["content_block"])
            if "index" in e:
                self.assertEqual(e["index"], len(blocks) - 1)
        for i in (1, 2):
            blocks[i]["input"] = json.loads("".join(e["delta"]["partial_json"] for e in events
                                                   if e["type"] == "content_block_delta" and e["index"] == i))
            self.assertEqual(blocks[i]["input"], {"n": i - 1})
        body["messages"] += [dict(role="assistant", content=blocks), dict(role="user", content=[
            dict(type="tool_result", tool_use_id="call0", content=[dict(type="text", text="result")]),
            dict(type="tool_result", tool_use_id="call1", content="failure", is_error=True),
            dict(type="text", text="continue")])]
        body["stream"] = False
        self.assertEqual(self.post(path, body, **headers)["stop_reason"], "end_turn")
        messages = self.sent[-1][2]["messages"]
        self.assertEqual([m["content"] for m in messages[-3:]], ["result", "Error: failure", "continue"])
        self.assertEqual(messages[-2]["tool_call_id"], "call1")

    def test_failures(self):
        body = dict(model="exl3-local", input="secret prompt", stream=True)
        path = "/v1/responses"
        self.assertEqual(http_req(self.port, "POST", path, {"Origin": "https://other.example"}, body)[0], 403)
        self.assertEqual(http_req(self.port, "POST", path, {"Content-Type": "text/plain"}, body)[0], 415)
        self.assertEqual(http_req(self.port, "POST", path, body={**body, "previous_response_id": "r"})[0], 400)
        self.assertFalse(self.sent)
        code, _, raw = http_req(self.port, "POST", path, body=body)
        self.assertEqual(code, 401)  # never supply the collector's upstream key
        self.assertNotIn(b"secret", raw)
        self.assertNotIn("secret", Path(self.state.log_file).read_text())
        self.answer = "cut"
        events = self.post(path, body, Authorization="Bearer caller")
        self.assertEqual(events[-1]["type"], "response.failed")
        self.assertTrue(self.state.req_ring[-1]["error"])
        self.answer = "length"
        self.assertEqual(self.post(path, body, Authorization="Bearer caller")[-1]["type"], "response.incomplete")

    def test_live_delta_and_cancellation(self):
        self.answer = "wait"
        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)) as conn:
            conn.request("POST", "/v1/responses", json.dumps(dict(model="exl3-local", input="hello", stream=True)),
                         {"Authorization": "Bearer caller", "Content-Type": "application/json"})
            with conn.getresponse() as response:
                self.assertTrue(any(b"response.output_text.delta" in line for line in response))
        self.assertTrue(self.cancelled.wait(3))


if __name__ == "__main__":
    unittest.main()
