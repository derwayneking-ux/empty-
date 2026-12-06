"""Tool contracts: after a tool says it saved something, Atlas looks for it.

A tool's own word is not enough: a file "saved as" must be there and not empty, an event "added (id …)" must be in
the calendar, a contact saved must be in the contacts, a fact "remembered (id …)" must be in memory. When the check
fails, the tool counts as failed and the AI is told plainly, so nothing is reported as done that was not.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import builtin
from .config import data_dir

SAVED = re.compile(r"(?:[Ss]aved (?:as|in|to)|[Ss]aved:|[Ww]rote|[Cc]reated) [\"'`]?([\w ./\\()&,'-]+?\.(?:md|docx|xlsx|pptx|txt|"
                   r"csv|ics|pdf|json|html))[\"'`]?(?=[\s;,.)]|$)")


def _ids(name: str, key: str = "id") -> set[str]:
    try:
        items = json.loads((data_dir() / name).read_text(encoding="utf-8"))
        return {str(i.get(key, "")).lower() for i in items if isinstance(i, dict)}
    except (OSError, ValueError, AttributeError):
        return set()


def check(tool: str, args: dict[str, Any], output: str) -> str:
    """What does not hold after this tool said it worked, or ""."""
    if tool == "files_write":
        try:
            p = builtin.inside(str(args.get("path", "")))
        except Exception:  # noqa: BLE001 - the tool itself refused the path
            return ""
        if not p.is_file():
            return f"{args.get('path')} is not there after saving"
        if (args.get("content") or args.get("lines")) and p.stat().st_size == 0:
            return f"{args.get('path')} is empty after saving"
        return ""
    if tool == "calendar_add":
        m = re.search(r"\(id (\w+)\)", output)
        if m and m.group(1).lower() not in _ids("calendar.json"):
            return "the event is not in the calendar"
        return ""
    if tool == "memory_save":
        m = re.search(r"\(id (\w+)\)", output)
        if m and m.group(1).lower() not in _ids("memory.json"):
            return "the fact is not in memory"
        return ""
    if tool == "contact_save":
        m = re.search(r"Saved contact (.+?)\.(?:\s|$)", output.strip() + " ")
        if m and m.group(1).strip().lower() not in _ids("contacts.json", "name"):
            return f"{m.group(1)} is not in the contacts"
        return ""
    if tool.startswith("mcp"):  # another app's files are its own business: only Atlas's own tools are checked
        return ""
    missing = []
    for rel in dict.fromkeys(SAVED.findall(output)):
        rel = rel.strip().replace("\\", "/")
        if ":" in rel or rel.startswith(("/", "~")):  # not a path in Atlas's folder
            continue
        try:
            p = builtin.inside(rel)
        except Exception:  # noqa: BLE001 - not a path in Atlas's folder (e.g. text that only looks like one)
            continue
        if not p.is_file() or p.stat().st_size == 0:
            missing.append(rel)
    return f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not there (or empty)" if missing else ""
