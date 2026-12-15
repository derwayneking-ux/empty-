"""Watching web pages and files for changes. Each watch is checked on its own schedule; a change raises an alert with
a short summary of what changed. Adding a web watch asks once (the page will be fetched again and again); file
watches cover files in Atlas's folder and never ask.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import builtin
from .config import write_private
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj


async def _read(target: str) -> str:
    if target.startswith(("http://", "https://")):
        _url, _title, text = await builtin.read_page(target)
        return text
    from .productivity import read_document

    return read_document(target, limit=500_000)


def _summary(old: str, new: str) -> str:
    added = [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
             if ln.startswith("+") and not ln.startswith("+++")]
    removed = [ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
               if ln.startswith("-") and not ln.startswith("---")]
    sample = "; ".join(x[1:].strip()[:120] for x in added[:3] if x[1:].strip())
    return f"{len(added)} line(s) added, {len(removed)} removed" + (f". New: {sample}" if sample else "")


class Watches:
    def __init__(self, path: Path, notify: Callable[[str], None], reader: Callable[[str], Awaitable[str]] = _read):
        self.path, self.notify, self.reader = path, notify, reader

    def all(self) -> list[dict[str, Any]]:
        try:
            return [w for w in json.loads(self.path.read_text(encoding="utf-8")) if isinstance(w, dict)]
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        write_private(self.path, json.dumps(items, indent=1))

    async def add(self, target: str, every_minutes: float = 60, note: str = "") -> dict[str, Any]:
        target = target.strip()
        if not target:
            raise ToolError("What should I watch? A web address or a file in Atlas's folder.")
        if not target.startswith(("http://", "https://")):
            builtin.inside(target)  # files must be in Atlas's folder
        every = max(5.0, min(float(every_minutes or 60), 7 * 24 * 60))
        text = await self.reader(target)  # also proves it can be read
        w = {"id": uuid.uuid4().hex[:8], "target": target, "every_minutes": every, "note": note[:200],
             "hash": hashlib.sha256(text.encode()).hexdigest(), "text": text[-50000:], "checked": time.time(),
             "changes": 0, "last_change": None, "error": None}
        self._save([x for x in self.all() if x["target"] != target] + [w])
        return w

    def remove(self, wid: str) -> bool:
        items = self.all()
        kept = [w for w in items if w["id"] != wid]
        self._save(kept)
        return len(kept) != len(items)

    async def check_due(self, now: float | None = None) -> list[str]:
        now = now or time.time()
        items, alerts = self.all(), []
        for w in items:
            if now - w["checked"] < w["every_minutes"] * 60:
                continue
            w["checked"] = now
            try:
                text = await self.reader(w["target"])
                w["error"] = None
            except ToolError as exc:
                w["error"] = str(exc)[:300]
                continue
            h = hashlib.sha256(text.encode()).hexdigest()
            if h != w["hash"]:
                msg = f"{w['target']} changed: {_summary(w['text'], text)}"
                w.update(hash=h, text=text[-50000:], changes=w["changes"] + 1, last_change=msg)
                self.notify(msg)
                alerts.append(msg)
        self._save(items)
        return alerts

    async def loop(self, tick: float = 60.0, paused=lambda: False) -> None:
        import asyncio

        while True:
            try:
                if not paused():  # Stop everything pauses watching too
                    await self.check_due()
            except Exception:  # noqa: BLE001 - watching must never stop Atlas
                pass
            await asyncio.sleep(tick)


def build_watch_tools(watches: Watches) -> dict[str, Tool]:
    s = {"type": "string"}

    async def add(a):
        w = await watches.add(str(a.get("target", "")), a.get("every_minutes") or 60, str(a.get("note") or ""))
        return ToolResult(True, f"Watching {w['target']} every {w['every_minutes']:g} minutes (id {w['id']}). "
                          "You will get an alert when it changes.")

    async def lst(a):
        ws = watches.all()
        return ToolResult(True, "\n".join(f"- [{w['id']}] {w['target']} every {w['every_minutes']:g} min, "
                                          f"{w['changes']} change(s)" + (f", error: {w['error']}" if w["error"] else "")
                                          for w in ws) or "Nothing is being watched.")

    async def rm(a):
        said = builtin.USER_TEXT.get().lower()
        if said and not re.search(r"\b(stop|remove|cancel|delete|end|unwatch|no longer|don'?t|quit|clear)\b", said):
            raise ToolError("Not removed: the user did not ask to stop watching anything. Leave the watch in place.")
        return ToolResult(True, "Stopped watching." if watches.remove(str(a.get("id", ""))) else "No watch with that id.")

    def add_risk(a):
        return Risk.EXTERNAL if str(a.get("target", "")).startswith(("http://", "https://")) else Risk.READ

    return {
        "watch_add": Tool("watch_add", "Watch a web page or a file in Atlas's folder and alert the user when it changes. "
                          "Web watches are approved once.", _obj({"target": s, "every_minutes": {"type": "number"},
                                                                  "note": s}, ["target"]), add_risk, add),
        "watch_list": Tool("watch_list", "List what Atlas is watching.", _obj({}, []), lambda a: Risk.READ, lst),
        "watch_remove": Tool("watch_remove", "Stop watching something, by id.", _obj({"id": s}, ["id"]),
                             lambda a: Risk.PERSONAL, rm),
    }
