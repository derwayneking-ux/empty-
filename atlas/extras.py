"""More of the capability list: file versions and undo, comparing documents, searching past conversations, opening
Windows Settings pages, and the Guardian (a background health watch).
"""

from __future__ import annotations

import difflib
import gzip
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import builtin
from .computer import WINDOWS, diagnose
from .config import data_dir, write_private
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

# --------------------------------------------------------------------------- conversations archive


def archive_dir() -> Path:
    d = data_dir() / "conversations"
    d.mkdir(parents=True, exist_ok=True)
    return d


def archive(transcript: list[dict[str, Any]]) -> str | None:
    """Keep a finished conversation so it can be searched later (New conversation calls this)."""
    if not transcript:
        return None
    name = time.strftime("%Y%m%d-%H%M%S") + ".json"
    write_private(archive_dir() / name, json.dumps(transcript))
    return name


def search_conversations(query: str, current: list[dict[str, Any]], limit: int = 12) -> list[dict[str, str]]:
    words = [w for w in query.lower().split() if len(w) > 1]
    if not words:
        raise ToolError("What should I look for?")
    convs = [("this conversation", current)]
    for p in sorted(archive_dir().glob("*.json*"), key=lambda p: p.name, reverse=True)[:1000]:
        try:  # old conversations are kept compressed ("cold"), and searched all the same
            raw = gzip.decompress(p.read_bytes()).decode("utf-8") if p.suffix == ".gz" else p.read_text(encoding="utf-8")
            convs.append((p.name.split(".")[0], json.loads(raw)))
        except (OSError, ValueError, EOFError):
            continue
    hits = []
    for name, msgs in convs:
        for m in msgs:
            text = str(m.get("text", ""))
            score = sum(text.lower().count(w) for w in words)
            if score:
                when = time.strftime("%d %b %Y %H:%M", time.localtime(m.get("at", 0)))
                hits.append({"score": score, "where": name, "when": when, "role": m.get("role", ""), "text": text[:400]})
    return sorted(hits, key=lambda h: -h["score"])[:limit]


# --------------------------------------------------------------------------- comparing documents


def compare_documents(a: str, b: str, max_lines: int = 300) -> str:
    from .productivity import read_document

    ta, tb = read_document(a).splitlines(), read_document(b).splitlines()
    diff = list(difflib.unified_diff(ta, tb, fromfile=a, tofile=b, lineterm="", n=1))
    if not diff:
        return "The two documents have the same text."
    added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
    removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
    body = "\n".join(diff[:max_lines]) + ("\n[cut: more differences]" if len(diff) > max_lines else "")
    return f"{added} line(s) added and {removed} removed.\n{body}"


# --------------------------------------------------------------------------- Windows Settings pages

SETTINGS_PAGES = {
    "display": "ms-settings:display", "sound": "ms-settings:sound", "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi", "network": "ms-settings:network", "windows update": "ms-settings:windowsupdate",
    "update": "ms-settings:windowsupdate", "apps": "ms-settings:appsfeatures", "storage": "ms-settings:storagesense",
    "power": "ms-settings:powersleep", "battery": "ms-settings:batterysaver", "notifications": "ms-settings:notifications",
    "privacy": "ms-settings:privacy", "microphone": "ms-settings:privacy-microphone", "camera": "ms-settings:privacy-webcam",
    "default apps": "ms-settings:defaultapps", "mouse": "ms-settings:mousetouchpad", "date and time": "ms-settings:dateandtime",
    "language": "ms-settings:regionlanguage", "themes": "ms-settings:themes", "background": "ms-settings:personalization-background",
    "about": "ms-settings:about", "printers": "ms-settings:printers", "vpn": "ms-settings:network-vpn",
}


def open_settings(page: str) -> str:
    key = page.strip().lower()
    uri = SETTINGS_PAGES.get(key)
    if not uri:
        raise ToolError("Known Settings pages: " + ", ".join(sorted(SETTINGS_PAGES)))
    if not WINDOWS:
        raise ToolError("Windows Settings pages open on Windows only.")
    import os

    os.startfile(uri)  # noqa: S606 - a fixed ms-settings: address from the list above
    return uri


# --------------------------------------------------------------------------- the Guardian


class Guardian:
    """Checks the computer's health every few minutes and raises an alert when something turns bad (only once per
    problem, until it is fine again)."""

    def __init__(self, notify: Callable[[str], None], interval: float = 300.0, check: Callable[[], list] = diagnose):
        self.notify, self.interval, self.check = notify, interval, check
        self.active: set[str] = set()
        self.last: list[dict[str, str]] = []
        self.last_at = 0.0

    def run_once(self) -> list[str]:
        self.last, self.last_at = self.check(), time.time()
        raised = []
        bad = {f["check"]: f for f in self.last if f["level"] in ("warning", "problem")}
        for name, f in bad.items():
            if name not in self.active:
                msg = f"{f['check']}: {f['found']}" + (f" {f['fix']}" if f["fix"] else "")
                self.notify(msg)
                raised.append(msg)
        self.active = set(bad)
        return raised

    async def loop(self) -> None:
        import asyncio

        while True:
            try:
                await asyncio.to_thread(self.run_once)
            except Exception:  # noqa: BLE001 - the watch must never stop Atlas
                pass
            await asyncio.sleep(self.interval)


# --------------------------------------------------------------------------- tools


def build_extra_tools(transcript: Callable[[], list[dict[str, Any]]]) -> dict[str, Tool]:
    s = {"type": "string"}

    async def vers(a):
        p = builtin.inside(str(a.get("path", "")))
        vs = builtin.versions(p)
        return ToolResult(True, "\n".join(f"- {v['id']} ({v['bytes']} bytes)" for v in vs) or "No earlier versions.",
                          {"versions": vs})

    async def restore(a):
        p = builtin.inside(str(a.get("path", "")))
        vid = builtin.restore_version(p, str(a.get("version", "")))
        return ToolResult(True, f"Restored {p.name} to version {vid}; the replaced content was kept as a version too.")

    async def cmp(a):
        return ToolResult(True, wrap_untrusted("comparison", compare_documents(str(a.get("first", "")),
                                                                            str(a.get("second", "")))).render())

    async def convs(a):
        hits = search_conversations(str(a.get("query", "")), transcript())
        text = "\n".join(f"- [{h['when']}, {h['where']}] {h['role']}: {h['text']}" for h in hits) or "Nothing found."
        return ToolResult(True, wrap_untrusted("conversations", text).render())

    async def undo_list(a):
        items = builtin.changes()
        return ToolResult(True, "\n".join(f"- {datetime.fromtimestamp(c['at']):%d %b %H:%M}: {c['what']}" for c in items)
                          or "No changes to undo.")

    async def undo(a):
        return ToolResult(True, builtin.undo_last())

    async def settings_page(a):
        return ToolResult(True, f"Opened Windows Settings: {open_settings(str(a.get('page', '')))}.")

    return {
        "files_versions": Tool("files_versions", "List earlier versions Atlas kept of a file in its folder.",
                               _obj({"path": s}, ["path"]), lambda a: Risk.READ, vers),
        "files_restore": Tool("files_restore", "Undo: put an earlier version of a file back (from files_versions).",
                              _obj({"path": s, "version": s}, ["path", "version"]), lambda a: Risk.WRITE, restore),
        "undo_list": Tool("undo_list", "The recent changes Atlas made to files (newest first), which undo_last can "
                          "reverse one by one.", _obj({}, []), lambda a: Risk.READ, undo_list),
        "undo_last": Tool("undo_last", "Undo the newest change Atlas made to files: put back the earlier version, "
                          "remove a file it created, or move a file back. Never overwrites. The user approves it.",
                          _obj({}, []), lambda a: Risk.WRITE, undo),
        "files_compare": Tool("files_compare", "Compare two documents in Atlas's folder (Word, PDF, Excel, PowerPoint or "
                              "text) and show what changed.", _obj({"first": s, "second": s}, ["first", "second"]),
                              lambda a: Risk.READ, cmp),
        "conversations_search": Tool("conversations_search", "Search earlier conversations with the user for words.",
                                     _obj({"query": s}, ["query"]), lambda a: Risk.READ, convs),
        "settings_open": Tool("settings_open", "Open a Windows Settings page: " + ", ".join(sorted(SETTINGS_PAGES)) + ".",
                              _obj({"page": s}, ["page"]), lambda a: Risk.EXECUTE, settings_page),
    }
