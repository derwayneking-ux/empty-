"""Predictable tool output: the tools that hand back data say what shape it has, so other tools, agents, missions and
workflows can rely on it. Atlas checks each result against its promised shape as it runs and notes any mismatch in
the activity log (the answer still reaches you); the tests check every promised shape."""

from __future__ import annotations

from typing import Any

S, I, N, B = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}

OUTPUTS: dict[str, dict[str, Any]] = {
    "calculate": {"type": "object", "required": ["expression", "value"], "properties": {"expression": S, "value": N}},
    "time_now": {"type": "object", "required": ["iso", "zone", "weekday"], "properties": {"iso": S, "zone": S, "weekday": S}},
    "files_list": {"type": "object", "required": ["folder", "items"], "properties": {
        "folder": S, "items": {"type": "array", "items": {"type": "object", "required": ["name", "folder", "bytes"],
                                                           "properties": {"name": S, "folder": B, "bytes": I}}}}},
    "system_status": {"type": "object", "required": ["os", "cpu_percent", "memory_percent", "disk_percent"],
                      "properties": {"os": S, "cpu_percent": N, "memory_percent": N, "disk_percent": N}},
    "video_info": {"type": "object", "required": ["seconds", "width", "height", "audio"],
                   "properties": {"seconds": N, "width": I, "height": I, "audio": B}},
    "receipt_scan": {"type": "object", "required": ["shop", "date", "total"],
                     "properties": {"shop": S, "date": {"type": ["string", "null"]}, "total": {"type": ["number", "null"]}}},
    "form_read": {"type": "object"},
    "mcp_list": {"type": "object", "required": ["servers"], "properties": {"servers": {"type": "array", "items": {"type": "object"}}}},
}


def apply(tools: dict[str, Any]) -> int:
    n = 0
    for name, schema in OUTPUTS.items():
        if name in tools:
            tools[name].output = schema
            n += 1
    return n
