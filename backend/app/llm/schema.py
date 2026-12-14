"""Convert Pydantic models into JSON schemas accepted by structured outputs.

Structured outputs require ``additionalProperties: false`` on every object and
do not support numeric or string-length constraints. Pydantic still validates
the full model client-side after the response arrives.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

_UNSUPPORTED_KEYS = {
    "default",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "pattern",
    "minItems",
    "maxItems",
    "uniqueItems",
    "examples",
}


def _strictify(node: Any) -> Any:
    if isinstance(node, dict):
        cleaned = {k: _strictify(v) for k, v in node.items() if k not in _UNSUPPORTED_KEYS}
        if cleaned.get("type") == "object" or "properties" in cleaned:
            props = cleaned.get("properties", {})
            cleaned["additionalProperties"] = False
            cleaned["required"] = list(props.keys())
        return cleaned
    if isinstance(node, list):
        return [_strictify(item) for item in node]
    return node


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    return _strictify(model.model_json_schema())
