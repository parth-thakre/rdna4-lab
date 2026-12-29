"""Stateless, text and function-tool subset of Responses and Messages over Chat Completions."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Callable

RESPONSES = "/v1/responses"
MESSAGES = "/v1/messages"
PATHS = (RESPONSES, MESSAGES)


def error(path: str, status: int, message: str) -> dict:
    kind = {401: "authentication_error", 403: "permission_error", 429: "rate_limit_error"}.get(
        status, "invalid_request_error" if status < 500 else "api_error")
    body = {"error": {"type": kind, "message": message}}
    if path == MESSAGES:
        body["type"] = "error"
    return body


class InvalidRequest(ValueError):
    """Only static, safe-to-display messages. Never include the input in an error."""


def _string(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise InvalidRequest("Expected a non-empty model, tool name or call ID.")
    return value


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or any(
        part["type"] not in ("text", "input_text", "output_text") or not isinstance(part["text"], str)
        for part in content
    ):
        raise InvalidRequest("Only text content and function tools are supported.")
    return "\n".join(part["text"] for part in content)


def _call(call_id: str, name: str, arguments: str) -> dict:
    if not isinstance(arguments, str) or not isinstance(json.loads(arguments), dict):
        raise InvalidRequest("Expected a JSON object for tool arguments.")
    return {"id": _string(call_id), "type": "function",
            "function": {"name": _string(name), "arguments": arguments}}


def _responses(body: dict) -> list[dict]:
    if body.get("previous_response_id") or body.get("conversation") or body.get("store") or body.get("background"):
        raise InvalidRequest("Send full history in input with store=false. Server-side state is unavailable.")
    items = body["input"]
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    if not isinstance(items, list) or not items:
        raise InvalidRequest("Expected text or a non-empty list of input items.")
    messages = []
    if body.get("instructions"):
        messages.append({"role": "system", "content": _text(body["instructions"])})
    for item in items:
        kind = item.get("type", "message")
        if kind == "message":
            role = item["role"]
            if role not in ("system", "developer", "user", "assistant"):
                raise InvalidRequest("Unsupported input role.")
            text = _text(item["content"])
            if role == "assistant" and messages and messages[-1].get("tool_calls"):
                # Replayed text following a call belongs to the same Chat assistant turn.
                messages[-1]["content"] += text
            else:
                messages.append({"role": "system" if role == "developer" else role, "content": text})
        elif kind == "function_call":
            name = _string(item["name"])
            if item.get("namespace"):
                name = _string(item["namespace"]) + "__" + name
            if not messages or messages[-1]["role"] != "assistant":
                messages.append({"role": "assistant", "content": ""})
            messages[-1].setdefault("tool_calls", []).append(_call(item["call_id"], name, item["arguments"]))
        elif kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": _string(item["call_id"]), "content": _text(item["output"])})
        elif kind != "reasoning":
            raise InvalidRequest("Unsupported Responses input item. Send messages and function calls with their outputs.")
    return messages


def _messages(body: dict) -> list[dict]:
    messages = []
    if not isinstance(body["messages"], list) or not body["messages"]:
        raise InvalidRequest("Expected a non-empty list of messages.")
    if body.get("system"):
        messages.append({"role": "system", "content": _text(body["system"])})
    for item in body["messages"]:
        role, content = item["role"], item["content"]
        if role not in ("user", "assistant", "system"):
            raise InvalidRequest("Unsupported message role.")
        if isinstance(content, str):
            messages.append({"role": role, "content": content})
            continue
        text, calls = [], []
        for part in content:
            kind = part["type"]
            if role == "assistant" and kind == "tool_use":
                calls.append(_call(part["id"], part["name"], json.dumps(part["input"])))
            elif role == "user" and kind == "tool_result":
                result = "" if part.get("content") is None else _text(part["content"])
                messages.append({"role": "tool", "tool_call_id": _string(part["tool_use_id"]),
                                 "content": ("Error: " if part.get("is_error") else "") + result})
            elif role != "assistant" or kind not in ("thinking", "redacted_thinking"):
                text.append(part)
        if text or calls:
            message = {"role": role, "content": _text(text)}
            if calls:
                message["tool_calls"] = calls
            messages.append(message)
    return messages


def translate(path: str, raw: bytes) -> tuple[dict, dict]:
    """Return a fresh Chat request and a reverse map for Codex's namespaced functions."""
    try:
        body = json.loads(raw)
        anthropic = path == MESSAGES
        options = body.get("output_config" if anthropic else "text") or {}
        if (options.get("format") or {}).get("type", "text") != "text":
            raise InvalidRequest("Structured output formats are unavailable.")
        messages = _messages(body) if anthropic else _responses(body)
        # Qwen3.8 accepts exactly one system slot. Codex sends several developer
        # items and Claude Code can put environment instructions after the user.
        system = [m["content"] for m in messages if m["role"] == "system"]
        if system:
            messages = [{"role": "system", "content": "\n\n".join(system)}] + [
                m for m in messages if m["role"] != "system"]
        if not messages or not isinstance(body.get("stream", False), bool):
            raise InvalidRequest("Expected messages and an optional boolean stream flag.")
        chat = {"model": _string(body["model"]), "messages": messages, "stream": body.get("stream", False)}
        for key in ("temperature", "top_p"):
            if body.get(key) is not None:
                chat[key] = body[key]
        limit = body["max_tokens"] if anthropic else body.get("max_output_tokens")
        if anthropic or limit is not None:
            if type(limit) is not int or limit < 1:
                raise InvalidRequest("Expected a positive output token limit.")
            chat["max_tokens"] = limit
        if anthropic and body.get("stop_sequences"):
            chat["stop"] = body["stop_sequences"]
        if not anthropic:
            effort = (body.get("reasoning") or {}).get("effort")
            if effort:
                chat["reasoning_effort"] = _string(effort)
            if body.get("parallel_tool_calls") is not None:
                chat["parallel_tool_calls"] = body["parallel_tool_calls"]

        tools, namespaces = {}, {}
        for group in body.get("tools") or []:
            namespace = None
            if not anthropic and group["type"] == "namespace":
                namespace = _string(group["name"])
            for tool in group["tools"] if namespace else [group]:
                if not anthropic and tool["type"] != "function":
                    raise InvalidRequest("Only function tools are available. Disable hosted search in the client.")
                name = _string(tool["name"])
                if namespace:
                    alias = namespace + "__" + name
                    namespaces[alias] = {"namespace": namespace, "name": name}
                    name = alias
                params = tool.get("input_schema" if anthropic else "parameters", {"type": "object", "properties": {}})
                if name in tools or not isinstance(params, dict) or (anthropic and "input_schema" not in tool):
                    raise InvalidRequest("Expected unique function names and JSON schemas.")
                tools[name] = {"type": "function", "function": {
                    "name": name, "description": tool.get("description") or "", "parameters": params}}
        if tools:
            chat["tools"] = list(tools.values())
        choice = body.get("tool_choice")
        if isinstance(choice, dict):
            if choice.get("disable_parallel_tool_use"):
                chat["parallel_tool_calls"] = False
            kind = _string(choice["type"])
            if kind in ("tool", "function"):
                choice = {"type": "function", "function": {"name": _string(choice["name"])}}
            else:
                choice = "required" if kind == "any" else kind
        if choice is not None:
            if not isinstance(choice, dict) and choice not in ("auto", "none", "required"):
                raise InvalidRequest("Unsupported tool_choice.")
            chat["tool_choice"] = choice
        return chat, namespaces
    except InvalidRequest:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise InvalidRequest("Invalid agent request. Check model, input or messages, token limit and tool schemas.") from None


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex[:24]


class Reply:
    """Build the same output for JSON and SSE. Emit text and the first tool's arguments as they arrive."""

    def __init__(self, path: str, model: str, namespaces: dict, write: Callable[[bytes], Any] | None = None):
        self.anthropic = path == MESSAGES
        self.namespaces = namespaces
        self.write = write
        self.sequence = 0
        self.output: list[dict] = []
        self.calls: dict[int, dict] = {}
        self.text: list[str] = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        if self.anthropic:
            self.result = dict(id=_id("msg"), type="message", role="assistant", model=model, content=self.output,
                               stop_reason=None, stop_sequence=None, usage=self.usage)
            self.emit("message_start", message=self.result)
        else:
            self.result = dict(id=_id("resp"), object="response", created_at=int(time.time()), model=model,
                               output=self.output, status="in_progress", error=None, incomplete_details=None, usage=None)
            self.emit("response.created", response=self.result)
            self.emit("response.in_progress", response=self.result)

    def emit(self, event: str, **fields: Any) -> None:
        if self.write:
            if not self.anthropic:
                fields["sequence_number"] = self.sequence
                self.sequence += 1
            payload = json.dumps({"type": event, **fields})
            self.write(f"event: {event}\ndata: {payload}\n\n".encode())

    def fail(self) -> None:
        message = "The model server returned an invalid or interrupted completion."
        if self.anthropic:
            self.emit("error", error={"type": "api_error", "message": message})
        else:
            self.result.update(status="failed", error={"code": "server_error", "message": message})
            self.emit("response.failed", response=self.result)

    def _start(self, item: dict) -> None:
        index = len(self.output)
        self.output.append(item)
        if self.anthropic:
            self.emit("content_block_start", index=index, content_block=item)
        else:
            self.emit("response.output_item.added", output_index=index, item=item)
            if item["type"] == "message":
                part = {"type": "output_text", "text": "", "annotations": []}
                item["content"].append(part)
                self.emit("response.content_part.added", output_index=index, item_id=item["id"], content_index=0, part=part)

    def _delta(self, piece: str, tool: bool) -> None:
        index = len(self.output) - 1
        if self.anthropic:
            delta = dict(type="input_json_delta", partial_json=piece) if tool else dict(type="text_delta", text=piece)
            self.emit("content_block_delta", index=index, delta=delta)
        else:
            fields = {} if tool else {"content_index": 0, "logprobs": []}
            event = "response.function_call_arguments.delta" if tool else "response.output_text.delta"
            self.emit(event, output_index=index, item_id=self.output[index]["id"], delta=piece, **fields)

    def _close(self, call: dict | None = None) -> None:
        index = len(self.output) - 1
        item = self.output[index]
        if call:
            arguments = "".join(call["parts"]) or "{}"
            value = json.loads(arguments)
            if not isinstance(value, dict):
                raise ValueError("Invalid arguments")
            if not call["parts"]:
                self._delta(arguments, True)
            if self.anthropic:
                item["input"] = value
            else:
                item["arguments"] = arguments
                self.emit("response.function_call_arguments.done", output_index=index, item_id=item["id"],
                          name=item["name"], arguments=arguments)
        else:
            text = "".join(self.text)
            self.text.clear()
            if self.anthropic:
                item["text"] = text
            else:
                part = item["content"][0]
                part["text"] = text
                fields = dict(output_index=index, item_id=item["id"], content_index=0)
                self.emit("response.output_text.done", **fields, text=text, logprobs=[])
                self.emit("response.content_part.done", **fields, part=part)
        if self.anthropic:
            self.emit("content_block_stop", index=index)
        else:
            item["status"] = "completed"
            self.emit("response.output_item.done", output_index=index, item=item)

    def _start_call(self, call: dict) -> None:
        name = _string(call["name"])
        cid = call["id"] or _id("call")
        if self.anthropic:
            self._start(dict(type="tool_use", id=cid, name=name, input={}))
        else:
            self._start(dict(type="function_call", id=_id("fc"), call_id=cid, arguments="", status="in_progress",
                             **self.namespaces.get(name, {"name": name})))

    def _start_text(self) -> None:
        self._start(dict(type="text", text="") if self.anthropic else
                    dict(type="message", id=_id("msg"), role="assistant", content=[], status="in_progress"))

    def feed(self, delta: dict) -> None:
        text = delta.get("content")
        if text:
            if not isinstance(text, str):
                raise ValueError("Unexpected content")
            if not self.calls:
                if not self.text:
                    self._start_text()
                self._delta(text, False)
            self.text.append(text)
        for pos, tc in enumerate(delta.get("tool_calls") or []):
            if self.text and not self.calls:
                self._close()
            index = tc.get("index", pos)
            fn = tc["function"]
            if index not in self.calls:
                self.calls[index] = dict(name=fn["name"], id=tc.get("id"), parts=[])
                if len(self.calls) == 1:
                    self._start_call(self.calls[index])
            piece = fn.get("arguments")
            if piece:
                self.calls[index]["parts"].append(piece)
                if index == next(iter(self.calls)):
                    self._delta(piece, True)

    def finish(self, reason: str, usage: dict | None) -> dict:
        if reason not in ("stop", "tool_calls", "length") or (reason == "tool_calls" and not self.calls):
            raise ValueError("Missing or unsupported finish reason")
        if reason == "length" and self.calls:
            raise ValueError("Truncated tool call")
        # Parallel deltas may interleave. Messages requires contiguous blocks and ordered stops.
        for i, call in enumerate(self.calls.values()):
            if i:
                self._start_call(call)
                for piece in call["parts"]:
                    self._delta(piece, True)
            self._close(call)
        # Qwen can stream separators or commentary between calls. Keep the tool
        # blocks contiguous and emit any substantive text once they are closed.
        if self.calls and self.text:
            trailing = "".join(self.text)
            if trailing.strip():
                self._start_text()
                self._delta(trailing, False)
            else:
                self.text.clear()
        if self.text:
            self._close()
        usage = usage or {}
        self.usage.update(input_tokens=usage.get("prompt_tokens") or 0, output_tokens=usage.get("completion_tokens") or 0)
        if self.anthropic:
            reason = "max_tokens" if reason == "length" else "tool_use" if self.calls else "end_turn"
            self.result["stop_reason"] = reason
            self.emit("message_delta", delta={"stop_reason": reason, "stop_sequence": None}, usage=self.usage)
            self.emit("message_stop")
        else:
            self.usage["total_tokens"] = self.usage["input_tokens"] + self.usage["output_tokens"]
            status = "incomplete" if reason == "length" else "completed"
            self.result.update(status=status, usage=self.usage)
            if status == "incomplete":
                self.result["incomplete_details"] = {"reason": "max_output_tokens"}
            self.emit("response." + status, response=self.result)
        return self.result
