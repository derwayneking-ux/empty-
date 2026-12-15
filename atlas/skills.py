"""Skills you can keep, share and teach.

- Share and back up skills: a workflow (a saved, reusable mission) becomes a small file in Studio/Skills that you can
  keep, send to someone or copy to another computer; a skill file can be brought back in. A skill from someone else
  is only text: it is shown to you before it is saved, and running it still asks before anything sensitive.
- Turn a demonstration into a skill: after you have done something with Atlas ("save what we just did as a skill"),
  Atlas reads the steps it really took from its activity log and asks the AI to turn them into a reusable skill with
  blanks (a file name, a recipient) to fill in on each run.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Awaitable, Callable

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

FORMAT = "atlas-skill"
GENERALISE = (
    "You turn a demonstration into a reusable skill for a personal assistant. You get the steps the assistant really "
    "took (tool names and what they were given). Write a skill that does the same job next time with different "
    "details: replace the specific details that will change (file names, people, places, dates, amounts) with blanks "
    "in curly braces, like {file name} or {recipient}. Reply with JSON only: {\"name\": \"short name\", \"objective\": "
    "\"what the skill achieves, with the blanks\", \"steps\": [\"step 1\", \"step 2\"], \"blanks\": [\"file name\"]}. "
    "At most 8 steps. Never include passwords, keys or anything secret.")
SKILL_TOOLS = {"skill_export", "skill_import", "skill_from_demo", "workflow_save", "workflow_run"}


def to_file(w: dict[str, Any]) -> dict[str, Any]:
    return {"format": FORMAT, "version": 1, "name": w["name"], "objective": w["objective"], "steps": w.get("steps", []),
            "blanks": sorted(set(re.findall(r"\{([^{}]{1,40})\}", w["objective"] + " ".join(w.get("steps", []))))),
            "made": time.strftime("%Y-%m-%d")}


def from_file(raw: str) -> dict[str, Any]:
    """A skill file, checked: the right format, plain text of sensible length, nothing else."""
    try:
        d = json.loads(raw)
    except ValueError as exc:
        raise ToolError("That is not a skill file (it is not JSON).") from exc
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ToolError("That is not an Atlas skill file.")
    name, objective, steps = d.get("name"), d.get("objective"), d.get("steps") or []
    if not isinstance(name, str) or not isinstance(objective, str) or not isinstance(steps, list) \
            or not all(isinstance(s, str) for s in steps):
        raise ToolError("That skill file is damaged.")
    if not name.strip() or not objective.strip() or len(objective) > 2000 or len(steps) > 8:
        raise ToolError("That skill file is not one Atlas can use (empty, or too long).")
    return {"name": " ".join(name.split())[:80], "objective": objective.strip(), "steps": [s[:300] for s in steps]}


def demonstration(events: list[dict[str, Any]], since: float, limit: int = 20) -> list[str]:
    """The steps Atlas really took since a moment, from its activity log (newest last), skills themselves left out."""
    out = []
    for e in sorted((e for e in events if e.get("at", 0) >= since and e.get("action") == "tool.run"),
                    key=lambda e: e["at"]):
        d = e.get("detail") or {}
        if d.get("tool") in SKILL_TOOLS:
            continue
        args = {k: (str(v)[:80] + "…" if len(str(v)) > 80 else v) for k, v in (d.get("arguments") or {}).items()}
        out.append(f"{d.get('tool')}({json.dumps(args, ensure_ascii=False)})")
    return out[-limit:]


def build_skill_tools(workflows, ask_ai: Callable[[str, str], Awaitable[str]],
                      activity: Callable[[], list[dict[str, Any]]]) -> dict[str, Tool]:
    async def export(a):
        from . import builtin

        w = workflows.get(str(a.get("name") or ""))
        safe = re.sub(r"[^\w -]", "", w["name"])[:60].strip() or "skill"
        out = builtin.inside(f"Studio/Skills/{safe}.atlas-skill.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        builtin.before_write(out)
        out.write_text(json.dumps(to_file(w), indent=1, ensure_ascii=False), encoding="utf-8")
        return ToolResult(True, f"Saved the skill as {out.relative_to(builtin.workspace()).as_posix()}: keep it, send it, "
                          "or bring it back in on another computer with skill_import.")

    async def import_(a):
        from . import builtin

        rel = str(a.get("file") or "").strip()
        p = builtin.inside(rel)
        if not p.is_file():
            raise builtin.missing(rel)
        d = from_file(p.read_text(encoding="utf-8", errors="replace")[:100_000])
        w = workflows.save(d["name"], d["objective"], d["steps"])
        shown = f"Objective: {w['objective']}\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(w["steps"], 1))
        return ToolResult(True, f"Added the skill \"{w['name']}\" (as a workflow). What it says, as written by whoever made "
                          "it:\n" + wrap_untrusted("the skill file", shown).render())

    async def from_demo(a):
        minutes = min(240, max(1, int(a.get("minutes") or 30)))
        steps = demonstration(activity(), time.time() - minutes * 60)
        if not steps:
            raise ToolError(f"Atlas took no steps in the last {minutes} minutes, so there is nothing to learn from.")
        raw = await ask_ai(GENERALISE, "The steps, in order:\n" + "\n".join(steps)
                           + (f"\n\nThe person calls it: {a['name']}" if a.get("name") else ""))
        try:
            m = re.search(r"\{.*\}", raw, re.S)
            d = json.loads(m.group(0)) if m else {}
            name = str(a.get("name") or d.get("name") or "").strip()
            objective = str(d.get("objective") or "").strip()
            plan = [str(s) for s in d.get("steps") or [] if str(s).strip()][:8]
        except (ValueError, AttributeError):
            name, objective, plan = "", "", []
        if not name or not objective:
            raise ToolError("The AI could not turn those steps into a skill; try again, or save it as a workflow by hand.")
        w = workflows.save(name, objective, plan)
        blanks = sorted(set(re.findall(r"\{([^{}]{1,40})\}", objective + " ".join(plan))))
        return ToolResult(True, f"Learned the skill \"{w['name']}\" from {len(steps)} step(s): {objective}"
                          + (f" Blanks to fill in each time: {', '.join(blanks)}." if blanks else "")
                          + " Run it with workflow_run.")

    s = {"type": "string"}
    return {
        "skill_export": Tool("skill_export", "Save a workflow as a skill file in Studio/Skills, to keep, share or copy "
                             "to another computer.", _obj({"name": s}, ["name"]), lambda a: Risk.WRITE, export),
        "skill_import": Tool("skill_import", "Bring in a skill file (.atlas-skill.json) from Atlas's folder as a workflow. "
                             "Its text is shown; running it still asks before anything sensitive.",
                             _obj({"file": s}, ["file"]), lambda a: Risk.WRITE, import_),
        "skill_from_demo": Tool("skill_from_demo", "Turn what Atlas just did (its real steps in the last minutes) into a "
                                "reusable skill with blanks to fill in each time.",
                                _obj({"name": s, "minutes": {"type": "integer"}}, []), lambda a: Risk.WRITE, from_demo),
    }
