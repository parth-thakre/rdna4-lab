"""
Agent loop protection for the proxy in tabby_telemetry.py. It stops a reply that repeats itself, and refuses the next
request of an agent that keeps making the same tool call or getting empty replies.

The rules come from the relay in notes/opencode-eval.md. Agents send the whole conversation with every request, so
repeated tool calls are read from the request itself. Only empty replies need a memory, since clients leave those out of
the history. It has at most MAX_CHAINS salted hashes for CHAIN_TTL_S, never any text, and is never written to disk.
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import re
import threading
import time
from typing import Any, Deque, Dict, List, Mapping, Optional, Tuple

# name: (default, lowest, highest). 0 turns a check off.
LIMITS: Dict[str, Tuple[int, int, int]] = {
    "repeated_output": (7, 4, 20),
    "identical_tool_calls": (6, 3, 100),
    "empty_replies": (4, 2, 100),
}
DEFAULTS = {name: spec[0] for name, spec in LIMITS.items()}

CHECK_EVERY = 768  # characters between two checks
MAX_BLOCK = 32_768
MIN_SPAN = 1_600  # shorter repetition, such as a row of dashes or zeros, is normal output
MAX_CANDIDATES = 512
MAX_CHAINS = 256
CHAIN_TTL_S = 60.0  # clients retry an empty reply within seconds
MAX_NUDGES = 8  # messages a client may have added after an empty reply
SHORT_REPLY_TOKENS = 1024  # a reply cut off by a smaller max_tokens isn't a runaway
VOLATILE = re.compile(r"0x[0-9a-fA-F]+|\b\d+(\.\d+)?\s?m?s\b")
SESSION_HEADERS = ("X-Session-Id", "X-Session-Affinity", "X-OpenCode-Session")


def check_limits(values: Any, current: Mapping[str, int] = DEFAULTS) -> Dict[str, int]:
    """current with values applied. ValueError says what is wrong with them."""
    if not isinstance(values, dict) or not values or set(values) - set(LIMITS):
        raise ValueError(f"Send one or more of {', '.join(LIMITS)}")
    for name, value in values.items():
        _, low, high = LIMITS[name]
        if type(value) is not int or not (value == 0 or low <= value <= high):
            raise ValueError(f"{name.replace('_', ' ').capitalize()} must be 0 (off) or a whole number from {low} to {high}")
    return {**current, **values}


def needed(limit: int, period: int) -> int:
    """Repeats that make a loop of a block this long."""
    return math.ceil(limit * (12 if period < 120 else 7 if period <= 4096 else 4) / 7)


def repeated_block(text: str, limit: int) -> Optional[Tuple[int, int]]:
    """
    (block length, repeats) if text ends in one block over and over. limit is for blocks of 120 to 4,096 characters;
    shorter ones need 12/7 of it and longer ones 4/7, so 7 gives the evaluation's 12, 7 and 4.
    """
    size = len(text)
    anchor = text[-32:]
    end = size - 40
    for _ in range(MAX_CANDIDATES):
        found = text.rfind(anchor, max(0, size - 32 - MAX_BLOCK), max(0, end))
        if found < 0:
            return None
        period = size - 32 - found
        end = found + 31
        span = max(needed(limit, period) * period, MIN_SPAN)
        if span <= size and text[-span:-period] == text[-span + period:]:
            return period, span // period
    return None


class OutputWatch:
    """Looks for repetition in one streamed reply. Reasoning and visible text are watched apart, for each choice."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.window = needed(limit, MAX_BLOCK) * MAX_BLOCK  # characters kept: 131,072 by default
        self._tails: Dict[Tuple[Any, str], str] = {}
        self._new: Dict[Tuple[Any, str], List[str]] = {}
        self._size: Dict[Tuple[Any, str], int] = {}

    def add(self, choice: Any, field: str, piece: str) -> Optional[str]:
        """The reason to stop, or None."""
        key = (choice, field)
        self._new.setdefault(key, []).append(piece)
        self._size[key] = self._size.get(key, 0) + len(piece)
        if self._size[key] < CHECK_EVERY:
            return None
        self._tails[key] = tail = (self._tails.get(key, "") + "".join(self._new.pop(key)))[-self.window:]
        self._size[key] = 0
        hit = repeated_block(tail, self.limit)
        return f"the same {hit[0]:,} characters repeated {hit[1]} times in a row" if hit else None


def _is_empty_assistant(message: Any) -> bool:
    return (isinstance(message, dict) and message.get("role") == "assistant" and not message.get("tool_calls")
            and not has_text(message.get("content")))


def has_text(content: Any) -> bool:
    return bool(content.strip()) if isinstance(content, str) else bool(content)


def _same_result(a: Any, b: Any) -> bool:
    """Memory addresses and durations change on every run of a command that fails the same way. Other numbers are progress."""
    return a == b or VOLATILE.sub("#", json.dumps(a)) == VOLATILE.sub("#", json.dumps(b))


def identical_calls(messages: Any) -> int:
    """How many times in a row the conversation ends in the same tool call with the same result, since the last user message."""
    if not isinstance(messages, list):
        return 0
    results: Dict[Any, Any] = {}
    last: Any = None
    count = 0
    for message in reversed(messages):
        if not isinstance(message, dict) or message.get("role") == "user":
            break
        if message.get("role") == "tool":
            results[str(message.get("tool_call_id"))] = message.get("content")
        calls = message.get("tool_calls")
        for call in reversed(calls if isinstance(calls, list) else []):
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                return count
            this = (function.get("name"), function.get("arguments"), results.get(str(call.get("id"))))
            if count and not (this[:2] == last[:2] and _same_result(this[2], last[2])):
                return count
            last = this
            count += 1
    return count


class EmptyReplies:
    """
    Counts empty replies in a row. A request continues a conversation if it is the one that got the empty reply, or adds
    only user messages or empty assistant messages to it. Starting a request takes its count out, so two sessions with
    the same prompt can't add up to one count.
    """

    def __init__(self) -> None:
        self._salt = os.urandom(32)
        self._lock = threading.Lock()
        self._chains: Deque[Tuple[bytes, int, float]] = collections.deque(maxlen=MAX_CHAINS)

    def _keys(self, scope: List[Any], messages: List[Any]) -> List[bytes]:
        """Of the conversation, then of the earlier ones it may continue."""
        digest = hashlib.blake2b(json.dumps(scope).encode(), key=self._salt, digest_size=32)
        keys = []
        for message in messages:
            digest.update(json.dumps(message, sort_keys=True).encode())
            digest.update(b"\n")
            keys.append(digest.digest())
        first = len(messages) - 1
        while first > 0 and len(messages) - first <= MAX_NUDGES and (
            _is_empty_assistant(messages[first]) or (isinstance(messages[first], dict) and messages[first].get("role") == "user")
        ):
            first -= 1
        return keys[first:][::-1]

    def start(self, scope: List[Any], messages: List[Any]) -> Tuple[bytes, int]:
        """The conversation's key, and how many empty replies in a row it had."""
        keys = self._keys(scope, messages)
        now = time.monotonic()
        with self._lock:
            live = [c for c in self._chains if c[2] > now]
            # The nearest earlier conversation. Of two sessions there, the one with fewer empty replies.
            mine = min((c for c in live if c[0] in keys), key=lambda c: (keys.index(c[0]), c[1]), default=None)
            if mine:
                live.remove(mine)
            self._chains = collections.deque(live, maxlen=MAX_CHAINS)
        return keys[0], mine[1] if mine else 0

    def empty(self, key: bytes, count: int) -> None:
        with self._lock:
            self._chains.append((key, count, time.monotonic() + CHAIN_TTL_S))


class Stopped(Exception):
    """A request that loop protection or the user ended. code goes to the client and into the request log."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"RDNA4 Lab stopped this request: {detail}")
        self.code = code

    def body(self) -> Dict[str, Any]:
        # Clients retry an error of an unknown type, which would start the loop again. This one they report.
        return {"error": {"message": str(self), "type": "invalid_request_error", "code": self.code}}


class RequestGuard:
    """What loop protection knows about one request."""

    def __init__(self, limits: Mapping[str, int], empties: EmptyReplies, path: str, body: Dict[str, Any], scope: List[Any]) -> None:
        """Raises Stopped if the conversation is already in a loop."""
        self.output = OutputWatch(limits["repeated_output"]) if limits["repeated_output"] else None
        self._empties = empties
        self._key: Optional[bytes] = None
        self._count = 0
        cap = body.get("max_tokens") or body.get("max_completion_tokens")
        self._short = isinstance(cap, int) and cap < SHORT_REPLY_TOKENS
        messages = body.get("messages")
        if path != "/v1/chat/completions" or not isinstance(messages, list) or not messages:
            return
        limit = limits["identical_tool_calls"]
        if limit and identical_calls(messages) >= limit:
            raise Stopped("identical_tool_calls", f"the last {limit} tool calls were the same and got the same result. Send a new message to continue.")
        limit = limits["empty_replies"]
        if limit:
            self._key, self._count = empties.start([*scope, body.get("model"), body.get("user")], messages)
            if self._count >= limit:
                raise Stopped("empty_replies", f"the last {self._count} replies had no text and no tool call. Send a new message to continue.")

    def finished(self, finish_reason: Optional[str], visible: bool) -> None:
        """The reply has ended by itself or was stopped for repetition. Call it before the client can know, as it may retry at once."""
        key, self._key = self._key, None
        if key and finish_reason and not visible and not (self._short and finish_reason == "length"):
            self._empties.empty(key, self._count + 1)
