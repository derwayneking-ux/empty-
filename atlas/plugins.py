"""The plugin folder: put a .py file in Atlas's plugins folder to add tools of your own.

A plugin is Python code, so it is treated like installing a program: a new plugin stays off until you approve it in
Settings, the approval is for that exact file (if the file changes, it is off again until you approve it again), and
the folder is in Atlas's own data folder, which Atlas's file tools cannot write to, so the AI can never add or change
a plugin. Each tool says how risky it is; anything it does not say asks every time.

A plugin declares its tools in a list called TOOLS:

    TOOLS = [{"name": "greet", "description": "Say hello to someone.",
              "parameters": {"type": "object", "properties": {"who": {"type": "string"}}, "required": ["who"]},
              "risk": "read",                      # read, personal, write, control, external or execute
              "run": lambda args: f"Hello, {args['who']}!"}]   # may also be an async function
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import re
from pathlib import Path
from typing import Any

from .security import Risk
from .tools import Tool, ToolError, ToolResult

RISKS = {"read": Risk.READ, "personal": Risk.PERSONAL, "write": Risk.WRITE, "control": Risk.CONTROL,
         "external": Risk.EXTERNAL, "execute": Risk.EXECUTE}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Plugins:
    def __init__(self, data: Path):
        self.folder, self.record = data / "plugins", data / "plugins.json"
        self.folder.mkdir(parents=True, exist_ok=True)

    def approved(self) -> dict[str, str]:
        try:
            d = json.loads(self.record.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict[str, str]) -> None:
        from .config import write_private

        write_private(self.record, json.dumps(d))

    def all(self) -> list[dict[str, Any]]:
        ok = self.approved()
        out = []
        for p in sorted(self.folder.glob("*.py")):
            sha = _sha(p)
            state = "on" if ok.get(p.stem) == sha else "changed" if p.stem in ok else "new"
            out.append({"name": p.stem, "file": p.name, "sha256": sha, "state": state})
        return out

    def approve(self, name: str) -> None:
        p = self.folder / f"{name}.py"
        if not re.fullmatch(r"[A-Za-z0-9_]{1,40}", name) or not p.is_file():
            raise ToolError("No such plugin.")
        self._save({**self.approved(), name: _sha(p)})

    def turn_off(self, name: str) -> None:
        self._save({k: v for k, v in self.approved().items() if k != name})

    def load(self, name: str) -> dict[str, Tool]:
        """The tools of one approved, unchanged plugin."""
        p = self.folder / f"{name}.py"
        if self.approved().get(name) != _sha(p):
            raise ToolError(f"The plugin {name} is not approved in this version.")
        spec = importlib.util.spec_from_file_location(f"atlas_plugin_{name}", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # approved by the person, for this exact file
        out = {}
        for t in getattr(mod, "TOOLS", [])[:30]:
            if not isinstance(t, dict) or not callable(t.get("run")) or not re.fullmatch(r"[a-z0-9_]{1,40}", str(t.get("name", ""))):
                continue
            risk = RISKS.get(str(t.get("risk", "")).lower(), Risk.EXECUTE)  # not said: asks every time

            async def run(a, fn=t["run"]):
                r = fn(a)
                if inspect.isawaitable(r):
                    r = await r
                return r if isinstance(r, ToolResult) else ToolResult(True, str(r)[:20000])

            tool_name = f"plugin_{name}_{t['name']}"[:64]
            params = t.get("parameters") if isinstance(t.get("parameters"), dict) else {"type": "object", "properties": {}}
            out[tool_name] = Tool(tool_name, f"(plugin {name}) {str(t.get('description', ''))[:300]}", params,
                                  lambda a, r=risk: r, run)
        return out


def register(plugins: Plugins, tools: dict[str, Tool]) -> list[str]:
    """Load every approved plugin's tools (replacing what was there); returns problems, one line each."""
    for t in [t for t in tools if t.startswith("plugin_")]:
        tools.pop(t)
    problems = []
    for p in plugins.all():
        if p["state"] != "on":
            continue
        try:
            tools.update(plugins.load(p["name"]))
        except Exception as exc:  # noqa: BLE001 - a broken plugin must never stop Atlas
            problems.append(f"{p['name']}: {type(exc).__name__}: {exc}")
    return problems
