"""Memory of events, not just facts: "what did we do last Tuesday?" For any day, Atlas pulls together what happened
from what it keeps anyway: what you talked about (saved conversations), the tools it ran, the files it changed and the
missions it worked on. Nothing extra is recorded; a private conversation is not kept, so it is not here either.
"""

from __future__ import annotations

import gzip
import json
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def past_day(text: str, today: date | None = None) -> date:
    """The day meant, looking back: today, yesterday, (last) Tuesday, 3 days ago, last week, 8 Dec, 2026-12-08."""
    today = today or date.today()
    t = " ".join(text.lower().replace(",", " ").split())
    if t in ("", "today", "this morning", "earlier", "tonight"):
        return today
    if t in ("yesterday", "last night"):
        return today - timedelta(days=1)
    m = re.fullmatch(r"(\d+|a|one|two|three|four|five|six|seven) days? ago", t)
    if m:
        n = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}.get(m.group(1))
        return today - timedelta(days=n or int(m.group(1)))
    if t in ("last week", "a week ago"):
        return today - timedelta(days=7)
    m = re.fullmatch(r"(?:last |on |this past )?(" + "|".join(WEEKDAYS) + r")", t)
    if m:
        back = (today.weekday() - WEEKDAYS.index(m.group(1))) % 7 or 7  # the most recent one before today
        return today - timedelta(days=back)
    try:
        return date.fromisoformat(t)
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)? ([a-z]{3})[a-z]*(?: (\d{4}))?|([a-z]{3})[a-z]* (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?", t)
    if m:
        d, mon, y = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(4), m.group(6))
        if mon in MONTHS:
            day = date(int(y) if y else today.year, MONTHS.index(mon) + 1, int(d))
            return day if y or day <= today else day.replace(year=today.year - 1)
    raise ToolError("Which day? For example: yesterday, last Tuesday, 3 days ago, 8 December.")


def _conversations(folder: Path, current: list[dict[str, Any]], start: float, end: float) -> list[str]:
    said = []
    sources = [current]
    for p in sorted(folder.glob("*.json*")) if folder.is_dir() else []:
        try:
            raw = gzip.decompress(p.read_bytes()).decode("utf-8") if p.suffix == ".gz" else p.read_text(encoding="utf-8")
            sources.append(json.loads(raw))
        except (OSError, ValueError, EOFError):
            continue
    for msgs in sources:
        for m in msgs:
            if m.get("role") == "user" and start <= float(m.get("at") or 0) < end:
                said.append((float(m["at"]), " ".join(str(m.get("text", "")).split())[:120]))
    return [t for _, t in sorted(said)]


def episode(day: date, data: Path, activity: list[dict[str, Any]], current: list[dict[str, Any]]) -> dict[str, Any]:
    start = datetime.combine(day, datetime.min.time()).timestamp()
    end = start + 86400
    said = _conversations(data / "conversations", current, start, end)
    tools = Counter(e["detail"].get("tool") for e in activity
                    if e.get("action") == "tool.run" and start <= float(e.get("at") or 0) < end and e.get("detail"))
    refused = sum(1 for e in activity if e.get("action") == "approval.denied" and start <= float(e.get("at") or 0) < end)
    files = []
    try:
        for c in json.loads((data / "undo.json").read_text(encoding="utf-8")):
            if start <= float(c.get("at") or 0) < end:
                files.append(c.get("path") or f"{c.get('from')} → {c.get('to')}")
    except (OSError, ValueError):
        pass
    missions = []
    for p in (data / "missions").glob("*.json") if (data / "missions").is_dir() else []:
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if start <= float(m.get("created") or 0) < end:
            missions.append(f"{m.get('objective', '?')[:100]} ({m.get('status', '?')})")
    return {"day": day.isoformat(), "said": said, "tools": dict(tools.most_common()), "refused": refused,
            "files": list(dict.fromkeys(files)), "missions": missions}


def describe(ep: dict[str, Any]) -> str:
    day = date.fromisoformat(ep["day"]).strftime("%A %d %B %Y")
    if not (ep["said"] or ep["tools"] or ep["files"] or ep["missions"]):
        return f"Nothing is recorded for {day}: Atlas was not used, or only in a private conversation."
    lines = [f"{day}:"]
    if ep["said"]:
        lines.append(f"- You talked about: " + "; ".join(ep["said"][:12]) + (" …" if len(ep["said"]) > 12 else ""))
    if ep["tools"]:
        lines.append("- Atlas did: " + ", ".join(f"{t.replace('_', ' ')}" + (f" ×{n}" if n > 1 else "")
                                                for t, n in list(ep["tools"].items())[:12]))
    if ep["refused"]:
        lines.append(f"- You said no {ep['refused']} time(s).")
    if ep["files"]:
        lines.append("- Files changed: " + ", ".join(ep["files"][:12]))
    if ep["missions"]:
        lines.append("- Missions: " + "; ".join(ep["missions"]))
    return "\n".join(lines)


def build_episode_tools(data: Callable[[], Path], activity: Callable[[], list[dict[str, Any]]],
                        current: Callable[[], list[dict[str, Any]]]) -> dict[str, Tool]:
    async def day(a):
        d = past_day(str(a.get("day") or "today"))
        if d > date.today():
            raise ToolError("That day has not happened yet.")
        return ToolResult(True, describe(episode(d, data(), activity(), current())))

    return {
        "episode_day": Tool("episode_day", "What happened on a day: what the user talked about, what Atlas did, files "
                            "changed and missions (\"what did we do last Tuesday?\").",
                            _obj({"day": {"type": "string", "description": "yesterday, last Tuesday, 3 days ago, 8 Dec..."}},
                                 ["day"]), lambda a: Risk.PERSONAL, day),
    }
