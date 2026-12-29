"""The local JSON Schema contract. Check both the request and the model's answer.

The model server applies its grammar during decoding. Independently check the
result before releasing it, including when a server ignores response_format.
Never load references from files or the network.
"""

from __future__ import annotations

import json
import math


class InvalidRequest(ValueError):
    """Only static, safe-to-display messages. Never include the input in an error."""


class InvalidOutput(ValueError):
    """The model didn't satisfy a requested output constraint."""


def loads(raw):
    def finite(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Expected a finite number")
        return number

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj

    return json.loads(raw, parse_float=finite, parse_constant=finite, object_pairs_hook=unique)


_TYPES = {
    "null": lambda x: x is None, "boolean": lambda x: isinstance(x, bool),
    "integer": lambda x: type(x) is int or (isinstance(x, float) and x.is_integer()),
    "number": lambda x: type(x) in (int, float), "string": lambda x: isinstance(x, str),
    "object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
}
_ANNOTATIONS = {"description", "title", "default", "examples", "$schema", "$comment"}
_LIMITS = {"minItems", "maxItems", "minLength", "maxLength"}
_BOUNDS = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"}
_KEYS = _ANNOTATIONS | _LIMITS | _BOUNDS | {
    "type", "properties", "required", "additionalProperties", "items",
    "enum", "const", "anyOf", "allOf", "oneOf", "$defs", "$ref",
}


def _types(s):
    value = s.get("type", [])
    return [value] if isinstance(value, str) else value


def _ref(root, ref):
    if not isinstance(ref, str) or not ref.startswith("#/$defs/") or ref[8:] not in root.get("$defs", {}):
        raise InvalidRequest("Only references to local $defs are supported.")
    return root["$defs"][ref[8:]]


def check(schema):
    budget = 2048

    def visit(s, depth):
        nonlocal budget
        budget -= 1
        if budget < 0 or depth > 32:
            raise InvalidRequest("Output schema is too complex or recursive.")
        if not isinstance(s, dict) or s.keys() - _KEYS:
            raise InvalidRequest("Unsupported JSON Schema keyword or invalid schema. See the local schema guide.")
        types = _types(s)
        required = s.get("required", [])
        if (not isinstance(types, list) or ("type" in s and not types) or any(t not in _TYPES for t in types)
                or not isinstance(required, list) or any(not isinstance(k, str) for k in required)
                or ("enum" in s and (not isinstance(s["enum"], list) or not s["enum"]))
                or any(type(s[k]) is not int or s[k] < 0 for k in _LIMITS & s.keys())
                or any(not _TYPES["number"](s[k]) for k in _BOUNDS & s.keys())):
            raise InvalidRequest("Invalid JSON Schema type, required, enum or bound.")
        for key in ("properties", "$defs"):
            for child in s.get(key, {}).values():
                visit(child, depth + 1)
        if "$ref" in s:
            visit(_ref(schema, s["$ref"]), depth + 1)
        if "items" in s:
            visit(s["items"], depth + 1)
        if not isinstance(s.get("additionalProperties", True), bool):
            visit(s["additionalProperties"], depth + 1)
        for key in ("anyOf", "allOf", "oneOf"):
            if key in s:
                if not isinstance(s[key], list) or not s[key]:
                    raise InvalidRequest("Expected a non-empty list of schemas.")
                for child in s[key]:
                    visit(child, depth + 1)

    visit(schema, 0)


def _equal(a, b):
    # In JSON true and 1 are distinct, including inside nested enum values.
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(_equal, a, b))
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def validate(schema, raw):
    budget = 100000

    def matches(s, x):
        nonlocal budget
        budget -= 1
        if budget < 0:
            raise InvalidOutput("The structured result is too complex to validate.")
        if isinstance(s, bool):
            return s
        if "type" in s and not any(_TYPES[t](x) for t in _types(s)):
            return False
        if "const" in s and not _equal(x, s["const"]):
            return False
        if "enum" in s and not any(_equal(x, v) for v in s["enum"]):
            return False
        if "$ref" in s and not matches(_ref(schema, s["$ref"]), x):
            return False
        if "anyOf" in s and not any(matches(c, x) for c in s["anyOf"]):
            return False
        if "oneOf" in s and sum(matches(c, x) for c in s["oneOf"]) != 1:
            return False
        if not all(matches(c, x) for c in s.get("allOf", [])):
            return False
        if isinstance(x, dict):
            props = s.get("properties", {})
            return all(k in x for k in s.get("required", [])) and all(
                matches(props.get(k, s.get("additionalProperties", True)), v) for k, v in x.items())
        if isinstance(x, list):
            return (s.get("minItems", 0) <= len(x) <= s.get("maxItems", math.inf)
                    and ("items" not in s or all(matches(s["items"], v) for v in x)))
        if isinstance(x, str):
            return s.get("minLength", 0) <= len(x) <= s.get("maxLength", math.inf)
        if _TYPES["number"](x):
            return (s.get("minimum", -math.inf) <= x <= s.get("maximum", math.inf)
                    and s.get("exclusiveMinimum", -math.inf) < x < s.get("exclusiveMaximum", math.inf))
        return True

    try:
        value = loads(raw)
        if matches(schema, value):
            return value
    except (ValueError, RecursionError):
        pass
    raise InvalidOutput("The model output did not match the requested JSON schema.")
