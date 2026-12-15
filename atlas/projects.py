"""Project memory: each of your projects gets its own notes, files and to-dos. Switch to a project ("we're working on
the carnival costumes now") and Atlas keeps that project in mind: its notes come first, new notes and to-dos are
filed under it, and its files live in Projects/<name> in Atlas's folder. Leave it to go back to everything.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj


def clean(name: str) -> str:
    n = re.sub(r"[^\w '&-]", "", " ".join(str(name).split()))[:60].strip()
    if not n or n.startswith("."):
        raise ToolError("Give the project a name, for example \"Carnival costumes\".")
    return n


def memory_prompt(prompt: Callable[..., str], project: Callable[[], str]) -> Callable[..., str]:
    """The memory note for a message, with the current project's notes first and the AI told which project it is."""
    def note(text: str = "", related=()) -> str:
        p = project()
        base = prompt(f"{text} {p}".strip() if p else text, related)
        if not p:
            return base
        return base + (f"\nCurrent project: {p}. Its files are in Projects/{p} in Atlas's folder; file new notes and "
                       "to-dos under it unless the user says otherwise.")
    return note


def build_project_tools(settings: Callable[[], Any], save: Callable[[Any], Any], memory) -> dict[str, Tool]:
    async def switch(a):
        from . import builtin

        name = clean(a.get("name", ""))
        folder = builtin.inside(f"Projects/{name}")
        new = not folder.is_dir()
        folder.mkdir(parents=True, exist_ok=True)
        s = settings()
        s.active_project = name
        save(s)
        notes = [i for i in memory.all() if i.get("category", "").lower() == name.lower()]
        return ToolResult(True, f"{'Started' if new else 'Switched to'} the project \"{name}\" ({len(notes)} note(s); files "
                          f"in Projects/{name}). New notes and to-dos go under it until you leave it.")

    async def leave(a):
        s = settings()
        was = s.active_project
        s.active_project = ""
        save(s)
        return ToolResult(True, f"Left \"{was}\": back to everything." if was else "No project was open.")

    async def lst(a):
        from . import builtin

        root = builtin.workspace() / "Projects"
        names = {p.name for p in root.iterdir() if p.is_dir()} if root.is_dir() else set()
        cur = settings().active_project
        if not names:
            return ToolResult(True, "No projects yet. Say which one you are working on to start one.")
        lines = []
        for n in sorted(names, key=str.lower):
            notes = sum(1 for i in memory.all() if i.get("category", "").lower() == n.lower())
            files = sum(1 for p in (root / n).rglob("*") if p.is_file())
            lines.append(f"- {n}: {notes} note(s), {files} file(s)" + (" (current)" if n == cur else ""))
        return ToolResult(True, "\n".join(lines))

    s = {"type": "string"}
    return {
        "project_switch": Tool("project_switch", "Work on a project (starting it if new): its notes come first, new notes "
                               "and to-dos are filed under it, its files are in Projects/<name>.",
                               _obj({"name": s}, ["name"]), lambda a: Risk.PERSONAL, switch),
        "project_leave": Tool("project_leave", "Stop working on the current project (back to everything).",
                              _obj({}, []), lambda a: Risk.PERSONAL, leave),
        "project_list": Tool("project_list", "The user's projects, with how many notes and files each has.",
                             _obj({}, []), lambda a: Risk.PERSONAL, lst),
    }
