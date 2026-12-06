"""Triggers: when something happens, run one of your saved workflows.

Atlas already writes down everything that happens (the activity log); that stream is its event bus. A trigger
listens for one kind of event, optionally only when its text contains some words, and starts a saved workflow as a
mission, with what happened as the details. The mission asks your permission for every step that needs it, as any
mission does.

Events: a watched page or file changed ("watch"), a mission finished ("mission"), a reminder came due ("reminder"),
a new file arrived in Atlas's Inbox folder ("inbox").

Guards: a mission started by a trigger never fires a trigger itself (no chains or loops); each trigger fires at most
FIRES_PER_HOUR times an hour; nothing fires while Atlas is stopped or in safe mode.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

EVENTS = {"watch": "a watched page or file changes", "mission": "a mission finishes",
          "reminder": "a reminder comes due", "inbox": "a new file arrives in Atlas's Inbox folder"}
FIRES_PER_HOUR = 6


class Triggers:
    def __init__(self, path: Path):
        self.path = path

    def _load(self) -> dict[str, Any]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict[str, Any]) -> None:
        from .config import write_private

        write_private(self.path, json.dumps(d, indent=1))

    def all(self) -> list[dict[str, Any]]:
        return self._load().get("triggers", [])

    def add(self, event: str, workflow: str, match: str = "") -> dict[str, Any]:
        event = event.strip().lower()
        if event not in EVENTS:
            raise ToolError("Triggers can start on: " + "; ".join(f"{k} ({v})" for k, v in EVENTS.items()) + ".")
        if not workflow.strip():
            raise ToolError("Which saved workflow should run?")
        t = {"id": uuid.uuid4().hex[:8], "event": event, "match": " ".join(match.split())[:200],
             "workflow": workflow.strip()[:120], "created": time.time(), "fired": []}
        d = self._load()
        d["triggers"] = d.get("triggers", []) + [t]
        self._save(d)
        return t

    def remove(self, tid: str) -> bool:
        d = self._load()
        before = len(d.get("triggers", []))
        d["triggers"] = [t for t in d.get("triggers", []) if t["id"] != tid]
        self._save(d)
        return len(d["triggers"]) != before

    def matching(self, event: str, text: str, now: float | None = None) -> list[dict[str, Any]]:
        """The triggers this event sets off (and notes that they fired)."""
        now = time.time() if now is None else now
        d = self._load()
        hits = []
        for t in d.get("triggers", []):
            if t["event"] != event:
                continue
            if t["match"] and not all(w in text.lower() for w in t["match"].lower().split()):
                continue
            recent = [x for x in t.get("fired", []) if now - x < 3600]
            if len(recent) >= FIRES_PER_HOUR:
                continue
            t["fired"] = recent + [now]
            hits.append(t)
        if hits:
            self._save(d)
        return hits

    def new_inbox_files(self, folder: Path) -> list[str]:
        """Files that arrived in the Inbox since the last look (the first look only notes what is there)."""
        d = self._load()
        names = sorted(p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")) if folder.is_dir() else []
        seen = d.get("inbox_seen")
        d["inbox_seen"] = names[-2000:]
        self._save(d)
        return [] if seen is None else [n for n in names if n not in set(seen)]


def event_of(action: str, detail: dict[str, Any]) -> tuple[str, str] | None:
    """An activity-log line as a trigger event, or None."""
    if action == "guardian.alert" and detail.get("kind") == "watch":
        return "watch", str(detail.get("text", ""))
    if action == "mission.finished":
        return "mission", f"{detail.get('status', '')} {detail.get('objective', '')}"
    if action == "reminder.due":
        return "reminder", str(detail.get("text", ""))
    if action == "inbox.arrived":
        return "inbox", f"Inbox/{detail.get('name', '')}"
    return None


def build_trigger_tools(triggers: Triggers, workflow_names: Callable[[], list[str]]) -> dict[str, Tool]:
    s = {"type": "string"}

    async def add(a):
        name = str(a.get("workflow") or "")
        known = workflow_names()
        hit = next((w for w in known if w.lower() == name.strip().lower()), None)
        if hit is None:
            raise ToolError("There is no saved workflow called that. Saved: " + (", ".join(known) or "none yet") + ".")
        t = triggers.add(str(a.get("event") or ""), hit, str(a.get("match") or ""))
        return ToolResult(True, f"From now on, when {EVENTS[t['event']]}" + (f" (with \"{t['match']}\")" if t["match"] else "")
                          + f", Atlas runs the workflow \"{hit}\" (id {t['id']}). Its steps still ask you as usual.")

    async def lst(a):
        ts = triggers.all()
        return ToolResult(True, "\n".join(f"- [{t['id']}] when {EVENTS[t['event']]}" + (f" with \"{t['match']}\"" if t["match"] else "")
                                          + f": run \"{t['workflow']}\"" for t in ts) or "No triggers yet.")

    async def rm(a):
        return ToolResult(True, "Trigger removed." if triggers.remove(str(a.get("id") or "")) else "No trigger with that id.")

    return {
        "trigger_add": Tool("trigger_add", "When something happens (event: watch, mission, reminder or inbox), run a "
                            "saved workflow. Optional match: words the event's text must contain.",
                            _obj({"event": {"type": "string", "enum": list(EVENTS)}, "workflow": s, "match": s},
                                 ["event", "workflow"]), lambda a: Risk.WRITE, add),
        "trigger_list": Tool("trigger_list", "The user's triggers.", _obj({}, []), lambda a: Risk.READ, lst),
        "trigger_remove": Tool("trigger_remove", "Remove a trigger by its id.", _obj({"id": s}, ["id"]),
                               lambda a: Risk.PERSONAL, rm),
    }
