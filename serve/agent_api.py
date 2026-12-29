"""Local Responses and Messages over Chat Completions."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

if __package__:
    from . import agent_schema, agent_search
else:
    import agent_schema
    import agent_search

InvalidRequest = agent_schema.InvalidRequest
InvalidOutput = agent_schema.InvalidOutput
RESPONSES = "/v1/responses"
MESSAGES = "/v1/messages"
COUNTS = (RESPONSES + "/input_tokens", MESSAGES + "/count_tokens")
PATHS = (RESPONSES, MESSAGES, *COUNTS)
MAX_HISTORY = 8 * 1024**2


class History:
    """Per-server, bounded RAM only. No transcript or credentials on disk."""
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}

    def expire(self):
        with self.lock:
            now = time.monotonic()
            while self.entries and next(iter(self.entries.values()))[0] <= now:
                self.entries.pop(next(iter(self.entries)))
            if self.entries:
                self._schedule()

    def _schedule(self):
        timer = threading.Timer(30, self.expire)
        timer.daemon = True
        timer.start()

    def save(self, key, items):
        data = json.dumps(items).encode()
        if len(data) > MAX_HISTORY:
            raise InvalidOutput("Response history exceeded 8 MiB. Send full input with store=false.")
        with self.lock:
            if not self.entries:
                self._schedule()
            self.entries[key] = (time.monotonic() + 600, data)
            while len(self.entries) > 128 or sum(len(v[1]) for v in self.entries.values()) > 32 * 1024**2:
                self.entries.pop(next(iter(self.entries)))

    def read(self, key):
        with self.lock:
            expiry, data = self.entries.get(key, (0, None))
        if expiry <= time.monotonic():
            raise InvalidRequest("Unknown or expired previous_response_id for this model and caller. Send full input.")
        return json.loads(data)


@dataclass
class Options:
    body: dict
    namespaces: dict = field(default_factory=dict)
    strict: dict = field(default_factory=dict)
    schema: dict | None = None
    thinking: bool = False
    search: agent_search.Search | None = None
    store: Callable | None = None
    images: bool = False


def error(path: str, status: int, message: str) -> dict:
    kind = {401: "authentication_error", 403: "permission_error", 404: "not_found_error",
            429: "rate_limit_error"}.get(status, "invalid_request_error" if status < 500 else "api_error")
    body = {"error": {"type": kind, "message": message}}
    if path.startswith(MESSAGES):
        body["type"] = "error"
    return body


def _string(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise InvalidRequest("Expected a non-empty string.")
    return value


def _image(part):
    if part["type"] == "image":
        source = part["source"]
        if source["type"] != "base64":
            raise InvalidRequest("Use an inline base64 image. The proxy never fetches remote images or files.")
        url = "data:" + _string(source["media_type"]) + ";base64," + _string(source["data"])
    else:
        if part.get("file_id") or not part.get("image_url"):
            raise InvalidRequest("Use input_image with an inline data URL. File IDs are unavailable.")
        url = _string(part["image_url"])
    header, _, data = url.partition(",")
    signatures = {"png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff", "webp": b"RIFF", "gif": b"GIF8"}
    for fmt, prefix in signatures.items():
        if header == f"data:image/{fmt};base64" and 0 < len(data) <= 28_000_000:
            try:
                decoded = base64.b64decode(data, validate=True)
                if decoded.startswith(prefix) and (fmt != "webp" or decoded[8:12] == b"WEBP"):
                    return {"type": "image_url", "image_url": {"url": url}}
            except ValueError:
                pass
    raise InvalidRequest("Use inline base64 PNG, JPEG, GIF or WebP data up to 28 MB encoded. URLs and files are disabled.")


def _content(content, images=False, prefix=""):
    if isinstance(content, str):
        return prefix + content
    if not isinstance(content, list):
        raise InvalidRequest("Expected text or a list of content blocks.")
    parts = []
    for part in content:
        if part["type"] in ("text", "input_text", "output_text") and isinstance(part["text"], str):
            parts.append(dict(type="text", text=part["text"]))
        elif images and part["type"] in ("image", "input_image"):
            parts.append(_image(part))
        else:
            raise InvalidRequest("Expected text, or an inline image in user content or a tool result.")
    if any(p["type"] == "image_url" for p in parts):
        return ([dict(type="text", text=prefix)] if prefix else []) + parts
    return prefix + "\n".join(p["text"] for p in parts)


def _call(call_id: str, name: str, arguments: str) -> dict:
    if not isinstance(arguments, str) or not isinstance(agent_schema.loads(arguments), dict):
        raise InvalidRequest("Expected a JSON object for tool arguments.")
    return {"id": _string(call_id), "type": "function",
            "function": {"name": _string(name), "arguments": arguments}}


def _responses(body, options, history, scope):
    if body.get("conversation") or body.get("background"):
        raise InvalidRequest("Use previous_response_id or send full input. Background jobs and conversations are unavailable.")
    items = body["input"]
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    if not isinstance(items, list) or not items:
        raise InvalidRequest("Expected text or a non-empty list of input items.")
    if body.get("previous_response_id"):
        if history is None:
            raise InvalidRequest("Response history is unavailable.")
        items = history.read((scope, _string(body["previous_response_id"]))) + items
    if body.get("store") is True:
        if history is None:
            raise InvalidRequest("Response history is unavailable.")
        if len(json.dumps(items)) > MAX_HISTORY:
            raise InvalidRequest("Response history exceeds 8 MiB. Send full input with store=false.")
        options.store = lambda response: history.save((scope, response["id"]), items + response["output"])
    messages = []
    if body.get("instructions"):
        messages.append({"role": "system", "content": _content(body["instructions"])})
    for item in items:
        kind = item.get("type", "message")
        if kind == "message":
            role = item["role"]
            if role not in ("system", "developer", "user", "assistant"):
                raise InvalidRequest("Unsupported input role.")
            text = _content(item["content"], role == "user")
            if role == "assistant" and messages and messages[-1]["role"] == "assistant":
                messages[-1]["content"] += text
            else:
                messages.append({"role": "system" if role == "developer" else role, "content": text})
        elif kind == "reasoning":
            text = "".join(_string(p["text"]) for p in item.get("content") or [] if p["type"] == "reasoning_text")
            if text:
                messages.append(dict(role="assistant", content="", reasoning_content=text))
        elif kind == "function_call":
            name = _string(item["name"])
            if item.get("namespace"):
                name = _string(item["namespace"]) + "__" + name
            if not messages or messages[-1]["role"] != "assistant":
                messages.append({"role": "assistant", "content": ""})
            messages[-1].setdefault("tool_calls", []).append(_call(item["call_id"], name, item["arguments"]))
        elif kind == "function_call_output":
            messages.append(dict(role="tool", tool_call_id=_string(item["call_id"]), content=_content(item["output"], True)))
        elif kind == "web_search_call":
            action = item["action"]
            query = action.get("query") or (action.get("queries") or [None])[0]
            assistant, result = agent_search.replay(_string(item["id"]), _string(query), item.get("results") or [])
            if messages and messages[-1]["role"] == "assistant":
                messages[-1].setdefault("tool_calls", []).extend(assistant["tool_calls"])
            else:
                messages.append(assistant)
            messages.append(result)
        else:
            raise InvalidRequest("Unsupported Responses input item. Send messages or local tool and reasoning items.")
    return messages


def _messages(body):
    messages = []
    if not isinstance(body["messages"], list) or not body["messages"]:
        raise InvalidRequest("Expected a non-empty list of messages.")
    if body.get("system"):
        messages.append({"role": "system", "content": _content(body["system"])})
    for item in body["messages"]:
        role, content = item["role"], item["content"]
        if role not in ("user", "assistant", "system"):
            raise InvalidRequest("Unsupported message role.")
        if isinstance(content, str):
            messages.append({"role": role, "content": content})
            continue
        text, calls, reasoning = [], [], []
        searches = {}
        for part in content:
            kind = part["type"]
            if role == "assistant" and kind == "tool_use":
                calls.append(_call(part["id"], part["name"], json.dumps(part["input"])))
            elif role == "assistant" and kind == "thinking":
                reasoning.append(part["thinking"])
            elif role == "assistant" and kind == "redacted_thinking":
                continue  # opaque provider state
            elif role == "assistant" and kind == "server_tool_use" and part["name"] == agent_search.NAME:
                searches[_string(part["id"])] = _string(part["input"]["query"])
            elif role == "assistant" and kind == "web_search_tool_result":
                key = part["tool_use_id"]
                assistant, result = agent_search.replay(key, searches.pop(key), part["content"])
                assistant["content"] = _content(text)
                if reasoning:
                    assistant["reasoning_content"] = "".join(reasoning)
                messages.extend([assistant, result])
                text, reasoning = [], []
            elif role == "user" and kind == "tool_result":
                value = part.get("content")
                result = _content("" if value is None else value, True, "Error: " if part.get("is_error") else "")
                messages.append(dict(role="tool", tool_call_id=_string(part["tool_use_id"]), content=result))
            else:
                text.append(part)
        if searches:
            raise InvalidRequest("Missing web search result in assistant history.")
        if text or calls or reasoning:
            message = {"role": role, "content": _content(text, role == "user")}
            if calls:
                message["tool_calls"] = calls
            if reasoning:
                message["reasoning_content"] = "".join(reasoning)
            messages.append(message)
    return messages


def _generation(body, chat, options, anthropic, counting):
    config = body.get("output_config" if anthropic else "text") or {}
    fmt = config.get("format") or (body.get("output_format") if anthropic else None) or {"type": "text"}
    if fmt["type"] == "json_schema":
        options.schema = fmt["schema"]
        agent_schema.check(options.schema)
        spec = dict(name=_string(fmt.get("name", "output")), schema=options.schema, strict=True)
        chat["response_format"] = dict(type="json_schema", json_schema=spec)
    elif fmt["type"] == "json_object":
        chat["response_format"] = dict(type="json_object")
        options.schema = {"type": "object"}
    elif fmt["type"] != "text":
        raise InvalidRequest("Expected text, json_object or json_schema output.")
    if counting and body.get("stream"):
        raise InvalidRequest("Token counts do not stream.")
    limit = body.get("max_tokens" if anthropic else "max_output_tokens")
    if (anthropic and not counting) or limit is not None:
        if type(limit) is not int or limit < 1:
            raise InvalidRequest("Expected a positive output token limit.")
        chat["max_tokens"] = limit
    if anthropic:
        stops = body.get("stop_sequences")
        if stops is not None:
            if not isinstance(stops, list) or any(not isinstance(s, str) or not s for s in stops):
                raise InvalidRequest("Expected stop_sequences to be a list of non-empty strings.")
            if stops:
                chat["stop"] = stops
        effort = config.get("effort")
        thinking = body.get("thinking") or {}
        kind = thinking.get("type")
        if kind not in (None, "disabled", "adaptive", "enabled"):
            raise InvalidRequest("Expected enabled, adaptive or disabled thinking.")
        if kind == "enabled":
            budget = thinking.get("budget_tokens")
            if type(budget) is not int or budget < 1024 or (limit and budget >= limit):
                raise InvalidRequest("thinking.budget_tokens must be at least 1024 and less than max_tokens.")
            chat["reasoning_budget_tokens"] = budget
        if kind:
            chat["enable_thinking"] = kind != "disabled"
            options.thinking = kind != "disabled" and thinking.get("display") != "omitted"
            if kind == "disabled":
                chat["reasoning_budget_tokens"] = 0
                effort = None
    else:
        reasoning = body.get("reasoning") or {}
        effort = reasoning.get("effort")
        options.thinking = bool(reasoning) and effort not in ("none", "off")
        if effort in ("none", "off"):
            chat.update(enable_thinking=False, reasoning_budget_tokens=0)
        if body.get("parallel_tool_calls") is not None:
            chat["parallel_tool_calls"] = body["parallel_tool_calls"]
    if effort:
        chat["reasoning_effort"] = _string(effort)
    for key in ("temperature", "top_p", "top_k"):
        if body.get(key) is not None:
            chat[key] = body[key]


def _tools(body, chat, options, anthropic, search_url):
    tools = {}
    for group in body.get("tools") or []:
        namespace = None
        if not anthropic and group["type"] == "namespace":
            namespace = _string(group["name"])
        for tool in group["tools"] if namespace else [group]:
            kind = tool.get("type") or ("custom" if anthropic else None)
            if not namespace and kind in (agent_search.MESSAGES if anthropic else agent_search.RESPONSES):
                if agent_search.NAME in tools:
                    raise InvalidRequest("Duplicate or conflicting web_search tool.")
                options.search = agent_search.Search(tool, search_url, body.get("max_tool_calls"))
                tools[agent_search.NAME] = agent_search.FUNCTION
                continue
            if kind != ("custom" if anthropic else "function"):
                raise InvalidRequest("Unsupported tool. Declare a client function or enable the local web_search server tool.")
            name = _string(tool["name"])
            if namespace:
                alias = namespace + "__" + name
                options.namespaces[alias] = {"namespace": namespace, "name": name}
                name = alias
            params = tool.get("input_schema" if anthropic else "parameters", {"type": "object", "properties": {}})
            if name in tools or not isinstance(params, dict) or (anthropic and "input_schema" not in tool):
                raise InvalidRequest("Expected unique function names and JSON schemas.")
            if tool.get("strict"):
                agent_schema.check(params)
                options.strict[name] = params
            tools[name] = {"type": "function", "function": {
                "name": name, "description": tool.get("description") or "", "parameters": params}}
    if tools:
        chat["tools"] = list(tools.values())
    choice = body.get("tool_choice")
    if isinstance(choice, dict):
        if choice.get("disable_parallel_tool_use"):
            chat["parallel_tool_calls"] = False
        kind = _string(choice["type"])
        if kind in ("tool", "function") or kind in agent_search.RESPONSES:
            if kind in agent_search.RESPONSES and not options.search:
                raise InvalidRequest("Declare the web_search server tool before selecting it.")
            name = agent_search.NAME if kind in agent_search.RESPONSES else _string(choice["name"])
            if name not in tools:
                raise InvalidRequest("tool_choice must name a declared tool.")
            choice = {"type": "function", "function": {"name": name}}
        else:
            choice = "required" if kind == "any" else kind
    if choice is not None:
        if not isinstance(choice, dict) and choice not in ("auto", "none", "required"):
            raise InvalidRequest("Unsupported tool_choice.")
        chat["tool_choice"] = choice
    if choice == "required" and not tools:
        raise InvalidRequest("tool_choice requires at least one tool.")
    if options.search:
        # Server and client tools have different owners. Ask for one call at a time.
        chat["parallel_tool_calls"] = False


def translate(path, raw, *, auth=None, history=None, search_url=None):
    try:
        body = agent_schema.loads(raw)
        options = Options(body)
        anthropic = path.startswith(MESSAGES)
        model = _string(body["model"])
        caller = hashlib.sha256(json.dumps(auth or {}, sort_keys=True).encode()).hexdigest()
        messages = _messages(body) if anthropic else _responses(body, options, history, (caller, model))
        # Qwen3.8 accepts one system slot. Both CLIs can send several.
        system = [m["content"] for m in messages if m["role"] == "system"]
        if system:
            messages = [{"role": "system", "content": "\n\n".join(system)}] + [
                m for m in messages if m["role"] != "system"]
        if not messages or not isinstance(body.get("stream", False), bool):
            raise InvalidRequest("Expected messages and an optional boolean stream flag.")
        options.images = any(isinstance(m["content"], list) for m in messages)
        chat = {"model": model, "messages": messages, "stream": body.get("stream", False)}
        _generation(body, chat, options, anthropic, path in COUNTS)
        _tools(body, chat, options, anthropic, search_url)
        if body.get("prompt_cache_retention") not in (None, "in_memory"):
            raise InvalidRequest("Only model-managed in-memory prompt caching is available.")
        if body.get("prompt_cache_key"):
            chat["cache_salt"] = hashlib.sha256((caller + _string(body["prompt_cache_key"])).encode()).hexdigest()
        return chat, options
    except InvalidRequest:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise InvalidRequest("Invalid agent request. Check model, input or messages, token limit and tool schemas.") from None


def prepare(path, chat, options, card):
    """Check features against the loaded model and select its tokenizer."""
    radiance = card.get("backend") == "radiance"
    caps = card.get("capabilities") or {}
    if options.images and (card.get("parameters") or {}).get("use_vision") is not True:
        raise InvalidRequest("This model has no active vision tower. Load a vision profile before sending images.")
    if options.schema is not None and caps.get("grammar") is False:
        raise InvalidRequest("Structured decoding is unavailable for this model.")
    if options.thinking and caps.get("reasoning") is False:
        raise InvalidRequest("This model does not expose reasoning.")
    if chat.get("tools") and caps.get("tools") is False:
        raise InvalidRequest("This model does not support tools.")
    if radiance:
        chat.pop("cache_salt", None)
    if path in COUNTS:
        fields = {k: chat[k] for k in ("tools", "reasoning_effort", "enable_thinking") if k in chat}
        if radiance:
            return "/tokenize", dict(model=chat["model"], messages=chat["messages"], **fields)
        return "/v1/token/encode", dict(text=chat["messages"], template_vars=fields)
    return "/v1/chat/completions", chat


def token_count(path, data):
    count = data.get("length")
    if count is None and isinstance(data.get("tokens"), list):
        count = len(data["tokens"])
    if type(count) is not int or count < 0:
        raise ValueError("Invalid count")
    result = {"input_tokens": count}
    if path.startswith(RESPONSES):
        result["object"] = "response.input_tokens"
    return result


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex[:24]


class Reply:
    """One output sequence across streamed deltas, JSON answers and hosted tool turns."""

    def __init__(self, path: str, chat: dict, options: Options, write: Callable[[bytes], Any] | None = None):
        self.anthropic = path == MESSAGES
        self.chat = chat
        self.options = options
        self.write = write
        self.sequence = 0
        self.output: list[dict] = []
        self.calls: dict[int, dict] = {}
        self.text: list[str] = []
        self.thought: list[str] = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self.cached = self.reasoning_tokens = 0
        body = options.body
        model = chat["model"]
        if self.anthropic:
            self.result = dict(id=_id("msg"), type="message", role="assistant", model=model, content=self.output,
                               stop_reason=None, stop_sequence=None, usage=self.usage)
            self.emit("message_start", message=self.result)
        else:
            self.result = dict(id=_id("resp"), object="response", created_at=int(time.time()), model=model,
                               output=self.output, status="in_progress", error=None, incomplete_details=None, usage=None,
                               parallel_tool_calls=chat.get("parallel_tool_calls", True), tools=body.get("tools") or [],
                               tool_choice=body.get("tool_choice") or "auto", store=bool(options.store))
            self.emit("response.created", response=self.result)
            self.emit("response.in_progress", response=self.result)

    def emit(self, event: str, **fields: Any) -> None:
        if self.write:
            if not self.anthropic:
                fields["sequence_number"] = self.sequence
                self.sequence += 1
            payload = json.dumps({"type": event, **fields})
            self.write(f"event: {event}\ndata: {payload}\n\n".encode())
            self.last_event = time.monotonic()

    def keep_alive(self):
        # Codex ignores SSE comments. While the server is generating buffered
        # arguments, JSON or hidden reasoning, send a real lifecycle event.
        if self.write and time.monotonic() - self.last_event >= 2:
            if self.anthropic:
                self.emit("ping")
            else:
                self.emit("response.in_progress", response=self.result)

    def fail(self, message: str, *, stopped: bool = False) -> None:
        if self.anthropic:
            self.emit("error", error={"type": "invalid_request_error" if stopped else "api_error", "message": message})
        else:
            self.result.update(status="failed", error={"code": "invalid_prompt" if stopped else "server_error", "message": message})
            self.emit("response.failed", response=self.result)

    def _start(self, item: dict) -> None:
        index = len(self.output)
        self.output.append(item)
        if self.anthropic:
            self.emit("content_block_start", index=index, content_block=item)
        else:
            self.emit("response.output_item.added", output_index=index, item=item)
            if item["type"] in ("message", "reasoning"):
                part = (dict(type="reasoning_text", text="") if item["type"] == "reasoning" else
                        dict(type="output_text", text="", annotations=[]))
                item["content"].append(part)
                self.emit("response.content_part.added", output_index=index, item_id=item["id"], content_index=0, part=part)

    def _stop(self, status="completed"):
        index = len(self.output) - 1
        if self.anthropic:
            self.emit("content_block_stop", index=index)
        else:
            item = self.output[index]
            item["status"] = status
            self.emit("response.output_item.done", output_index=index, item=item)

    def _delta(self, piece, kind):
        index = len(self.output) - 1
        if self.anthropic:
            field = {"thinking": "thinking", "text": "text", "input_json": "partial_json"}[kind]
            self.emit("content_block_delta", index=index, delta={"type": kind + "_delta", field: piece})
        else:
            event = {"thinking": "reasoning_text", "text": "output_text", "input_json": "function_call_arguments"}[kind]
            fields = {} if kind == "input_json" else {"content_index": 0}
            if kind == "text":
                fields["logprobs"] = []
            self.emit(f"response.{event}.delta", output_index=index, item_id=self.output[index]["id"], delta=piece, **fields)

    def _start_text(self, thinking=False):
        if self.anthropic:
            # Empty means unsigned. Only the local model's own text is available for replay.
            self._start(dict(type="thinking", thinking="", signature="") if thinking else dict(type="text", text=""))
        elif thinking:
            self._start(dict(type="reasoning", id=_id("rs"), summary=[], content=[], status="in_progress"))
        else:
            self._start(dict(type="message", id=_id("msg"), role="assistant", content=[], status="in_progress"))

    def _close_text(self, thinking=False, status="completed"):
        parts = self.thought if thinking else self.text
        if not parts:
            return
        text = "".join(parts)
        parts.clear()
        item = self.output[-1]
        if self.anthropic:
            item["thinking" if thinking else "text"] = text
        else:
            part = item["content"][0]
            part["text"] = text
            fields = dict(output_index=len(self.output) - 1, item_id=item["id"], content_index=0)
            if thinking:
                self.emit("response.reasoning_text.done", **fields, text=text)
            else:
                self.emit("response.output_text.done", **fields, text=text, logprobs=[])
            self.emit("response.content_part.done", **fields, part=part)
        self._stop(status)

    def _start_call(self, call):
        name, cid = call["name"], call["id"]
        if self.anthropic:
            self._start(dict(type="tool_use", id=cid, name=name, input={}))
        else:
            self._start(dict(type="function_call", id=_id("fc"), call_id=cid, arguments="", status="in_progress",
                             **self.options.namespaces.get(name, {"name": name})))

    def _complete_call(self, call):
        arguments = "".join(call["parts"]) or "{}"
        schema = self.options.strict.get(call["name"], {"type": "object"})
        value = agent_schema.validate(schema, arguments)
        if not isinstance(value, dict):
            raise ValueError("Invalid arguments")
        self._start_call(call)
        for piece in call["parts"] or [arguments]:
            self._delta(piece, "input_json")
        item = self.output[-1]
        if self.anthropic:
            item["input"] = value
        else:
            item["arguments"] = arguments
            self.emit("response.function_call_arguments.done", output_index=len(self.output) - 1, item_id=item["id"],
                      name=item["name"], arguments=arguments)
        self._stop()

    def feed(self, delta: dict) -> None:
        thought = delta.get("reasoning_content") or delta.get("reasoning") or delta.get("thinking")
        if thought and self.options.thinking:
            if not isinstance(thought, str) or self.calls or self.text:
                raise ValueError("Unexpected reasoning delta")
            if not self.thought:
                self._start_text(True)
            self.thought.append(thought)
            self._delta(thought, "thinking")
        text = delta.get("content")
        if text or delta.get("tool_calls"):
            self._close_text(True)
        if text:
            if not isinstance(text, str):
                raise ValueError("Unexpected content")
            if not self.calls and self.options.schema is None:
                if not self.text:
                    self._start_text()
                self._delta(text, "text")
            self.text.append(text)
        for pos, tc in enumerate(delta.get("tool_calls") or []):
            if self.text and not self.calls and self.options.schema is None:
                self._close_text()
            index = tc.get("index", pos)
            fn = tc["function"]
            if index not in self.calls:
                name = _string(fn["name"])
                choice = self.chat.get("tool_choice")
                if (choice == "none" or name not in {t["function"]["name"] for t in self.chat.get("tools", [])}
                        or (isinstance(choice, dict) and name != choice["function"]["name"])):
                    raise InvalidOutput("The model requested a tool outside the declared tool choice.")
                # Don't open an executable client block until the complete arguments
                # and finish reason are known. Both protocols can stop mid-call.
                self.calls[index] = dict(name=name, id=tc.get("id") or _id("call"), parts=[])
            piece = fn.get("arguments")
            if piece:
                self.calls[index]["parts"].append(piece)

    def _search(self, search, query):
        index = len(self.output)
        if self.anthropic:
            cid = _id("srvtoolu")
            self._start(dict(type="server_tool_use", name=agent_search.NAME, id=cid, input={}))
            self._delta(json.dumps({"query": query}), "input_json")
            self.output[-1]["input"] = {"query": query}
            self._stop()
        else:
            cid = _id("ws")
            action = dict(type="search", query=query, queries=[query])
            self._start(dict(type="web_search_call", id=cid, action=action, status="in_progress"))
            self.emit("response.web_search_call.in_progress", output_index=index, item_id=cid)
            self.emit("response.web_search_call.searching", output_index=index, item_id=cid)
        try:
            rows = search.run(query)
        except Exception:
            raise InvalidOutput("SearXNG search failed. Check the configured service and its JSON API.") from None
        if self.anthropic:
            results = [dict(type="web_search_result", encrypted_content="", **r) for r in rows]
            self._start(dict(type="web_search_tool_result", tool_use_id=cid, content=results))
        else:
            action["sources"] = [dict(type="url", url=r["url"]) for r in rows]
            self.output[-1]["results"] = [dict(type="text_result", **r) for r in rows]
            self.emit("response.web_search_call.completed", output_index=index, item_id=cid)
        self._stop()
        return agent_search.replay(cid, query, rows)

    def advance(self, reason, usage):
        """Return the next Chat request only for a declared, complete server call."""
        if reason not in ("stop", "tool_calls", "length") or (reason == "tool_calls" and not self.calls):
            raise ValueError("Missing or unsupported finish reason")
        choice = self.chat.get("tool_choice")
        if reason != "length" and not self.calls and (choice == "required" or isinstance(choice, dict)):
            raise InvalidOutput("The model did not make the required tool call.")
        if reason == "length" and self.calls:
            self.calls.clear()
            self.text.clear()  # buffered commentary after a partial call
        if len(self.calls) > 1 and self.chat.get("parallel_tool_calls") is False:
            raise InvalidOutput("The model returned parallel calls when only one tool was permitted.")
        self.usage["input_tokens"] += usage.get("prompt_tokens") or 0
        self.usage["output_tokens"] += usage.get("completion_tokens") or 0
        self.cached += (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        self.reasoning_tokens += (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        search = self.options.search
        if not search or not any(c["name"] == agent_search.NAME for c in self.calls.values()):
            return None
        if len(self.calls) != 1 or not search.remaining:
            raise InvalidOutput("Local web search requires one call per turn within the search limit.")
        call = next(iter(self.calls.values()))
        args = agent_schema.loads("".join(call["parts"]))
        query = args["query"]
        if len(args) != 1 or not isinstance(query, str) or not 0 < len(query.strip()) <= 512:
            raise InvalidOutput("Expected one web_search query of 1 to 512 characters.")
        chat = {**self.chat, "tool_choice": "auto"}
        if "max_tokens" in chat:
            spent = usage.get("completion_tokens")
            if type(spent) is not int or spent <= 0 or spent >= chat["max_tokens"]:
                raise InvalidOutput("No output budget available for the search follow-up.")
            chat["max_tokens"] -= spent
            if "reasoning_budget_tokens" in chat:
                # Some servers don't break out reasoning tokens. Charge the
                # full turn in that case to avoid granting a fresh budget.
                used = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
                remaining = chat["reasoning_budget_tokens"] - (spent if used is None else used)
                chat["reasoning_budget_tokens"] = max(0, min(remaining, chat["max_tokens"] - 1))
        exchange = self._search(search, query)
        chat["messages"] = self.chat["messages"] + exchange
        if not search.remaining:
            chat["tools"] = [t for t in chat["tools"] if t["function"]["name"] != agent_search.NAME]
            if not chat["tools"]:
                del chat["tools"], chat["tool_choice"]
        self.chat = chat
        self.calls.clear()
        self.text.clear()
        return chat

    def answer_text(self):
        return "".join(item["text"] if item["type"] == "text" else item["content"][0]["text"]
                       for item in self.output if item["type"] in ("text", "message"))

    def finish(self, reason: str, stop_str=None) -> dict:
        status = "incomplete" if reason == "length" else "completed"
        self._close_text(True, status)
        # Parallel calls may interleave. Messages requires ordered, contiguous blocks.
        for call in self.calls.values():
            self._complete_call(call)
        # Buffer constrained text until validated. Never release malformed JSON as a successful result.
        if self.options.schema is not None and not self.calls and reason != "length":
            agent_schema.validate(self.options.schema, "".join(self.text))
        if self.calls and self.options.schema is not None:
            self.text.clear()  # Tool commentary is not a final structured answer.
        if self.calls or self.options.schema is not None:
            trailing = "".join(self.text)
            if trailing.strip():
                self._start_text()
                self._delta(trailing, "text")
            else:
                self.text.clear()
        self._close_text(status=status)
        if self.anthropic:
            reason = "max_tokens" if reason == "length" else "tool_use" if self.calls else "end_turn"
            if reason == "end_turn" and stop_str and stop_str in self.chat.get("stop", []):
                reason = "stop_sequence"
                self.result["stop_sequence"] = stop_str
            self.result["stop_reason"] = reason
            if self.cached:
                self.usage["cache_read_input_tokens"] = self.cached
                self.usage["input_tokens"] = max(0, self.usage["input_tokens"] - self.cached)
            if self.options.search:
                self.usage["server_tool_use"] = dict(web_search_requests=self.options.search.count, web_fetch_requests=0)
            self.emit("message_delta", delta={"stop_reason": reason, "stop_sequence": self.result["stop_sequence"]}, usage=self.usage)
            self.emit("message_stop")
        else:
            self.usage["total_tokens"] = self.usage["input_tokens"] + self.usage["output_tokens"]
            self.usage["input_tokens_details"] = dict(cached_tokens=self.cached, cache_write_tokens=0)
            self.usage["output_tokens_details"] = dict(reasoning_tokens=self.reasoning_tokens)
            self.result.update(status=status, usage=self.usage)
            if status == "incomplete":
                self.result["incomplete_details"] = {"reason": "max_output_tokens"}
            if self.options.store:
                self.options.store(self.result)
            self.emit("response." + status, response=self.result)
        return self.result
