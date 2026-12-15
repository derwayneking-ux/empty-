"""What a tool is: a name, a description, its input schema, how risky a call is, and how to run it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .security import Risk


@dataclass
class ToolResult:
    ok: bool
    output: str
    data: dict[str, Any] = field(default_factory=dict)


class ToolError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    risk: Callable[[dict[str, Any]], Risk]
    run: Callable[[dict[str, Any]], Awaitable[ToolResult]]
    category: str = "general"

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


NULLS = {"null", "none", "undefined", "n/a", ""}


def yes(v) -> bool:
    """A yes/no argument, as a brain may send it: true, "true", "yes", 1 are yes; "false", "no", 0, "" are no."""
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "y", "1", "on")
    return bool(v)


def repair_args(parameters: dict, args: dict, tool_names: set[str] | frozenset[str] = frozenset()) -> dict:
    """Small AI brains often wrap or misname arguments: {"contact": {"name": ...}}, {"parameters": {...}},
    "first_name" + "last_name", or "null" for a value they do not have. Bring them back to the tool's own names. Only
    names the tool knows are filled in, and nothing the brain gave under a right name is replaced."""
    if not isinstance(args, dict):
        return {}
    props = (parameters or {}).get("properties") or {}
    out = {k: v for k, v in args.items() if not (isinstance(v, str) and v.strip().lower() in NULLS and k in props)}
    for _ in range(2):  # nested one or two levels deep
        for k, v in list(out.items()):
            if isinstance(v, dict) and k not in props or (isinstance(v, dict) and props.get(k, {}).get("type") == "string"):
                out.pop(k)
                for kk, vv in v.items():
                    out.setdefault(kk, vv)
    for k, v in list(out.items()):  # a tool's name where a value should be ({"contact": "contact_find", "query": ...})
        if k in props and isinstance(v, str) and v in tool_names:
            stray = next((out[x] for x in ("query", "name", "person", "who", "target", "text", "value")
                          if x not in props and isinstance(out.get(x), str) and out[x].strip()), None)
            if stray is not None:
                out[k] = stray
            else:
                out.pop(k)
    if "name" in props and not out.get("name"):
        first = out.get("first_name") or out.get("firstName") or out.get("given_name") or ""
        last = out.get("last_name") or out.get("lastName") or out.get("family_name") or out.get("surname") or ""
        if first or last:
            out["name"] = f"{first} {last}".strip()
    return out
