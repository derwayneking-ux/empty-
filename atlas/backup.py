"""Backups of what Atlas knows, a to-do list, and moving Atlas to a new computer.

- A backup a day (kept for 7 days) of memory, calendar, contacts, conversations, missions, reminders, to-dos, watches,
  workflows and settings, in Atlas's own data folder. Logs, camera pictures and screenshots are left out.
- Export: the same, as one file to carry to a new computer, without the AI keys and mail password (they are protected
  for this computer only, so they are entered again there).
- Import: reads such a file back. It first backs up what is here, accepts only Atlas's own files (no other paths),
  and keeps this computer's keys.
"""

from __future__ import annotations

import gzip
import io
import json
import re
import time
import uuid
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

from .config import data_dir, write_private
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

FILES = ["settings.json", "memory.json", "calendar.json", "contacts.json", "conversation.json", "decisions.json",
         "mcp_servers.json", "reminders.json", "todos.json", "tool_record.json", "watches.json", "workflows.json",
         "undo.json", "benchmark.json", "spending.json", "habits.json", "ideas.json", "journal.json", "goals.json", "feedback.json",
         "story.json", "usage.json", "style.json", "trust.json", "triggers.json", "pictures.json"]
FOLDERS = ["missions", "conversations", "library"]
KEEP_DAYS = 7
MAX_IMPORT = 60 * 1024 * 1024
SECRET_SETTINGS = ("keys", "mail_password", "home_token", "telegram_token", "github_token", "api_keys")


def _members(root: Path) -> list[tuple[Path, str]]:
    out = [(root / f, f) for f in FILES if (root / f).is_file()]
    for d in FOLDERS:
        if (root / d).is_dir():
            out += [(p, f"{d}/{p.name}") for p in sorted((root / d).iterdir())
                    if p.is_file() and (p.suffix == ".json" or p.name.endswith(".json.gz"))]
    return out


def make_zip(without_secrets: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, name in _members(data_dir()):
            data = path.read_bytes()
            if without_secrets and name == "settings.json":
                try:
                    s = json.loads(data)
                    for k in SECRET_SETTINGS:
                        s.pop(k, None)
                    data = json.dumps(s, indent=1).encode()
                except ValueError:
                    continue
            z.writestr(name, data)
        z.writestr("atlas-backup.json", json.dumps({"made": time.time(), "secrets": not without_secrets}))
    return buf.getvalue()


SYNC_FILE = "Atlas-sync.zip"


def sync_push(folder: Path) -> dict[str, Any]:
    """Put a copy of what Atlas knows (no keys or passwords) in a folder another computer also sees (OneDrive,
    Dropbox, a USB stick)."""
    import platform

    folder.mkdir(parents=True, exist_ok=True)
    data = make_zip(without_secrets=True)
    tmp = folder / (SYNC_FILE + ".part")
    tmp.write_bytes(data)
    tmp.replace(folder / SYNC_FILE)  # all at once: the other computer never reads half a file
    note = {"from": platform.node(), "at": time.time(), "bytes": len(data)}
    (folder / "Atlas-sync.json").write_text(json.dumps(note), encoding="utf-8")
    return note


def sync_pull(folder: Path) -> dict[str, Any]:
    """Take what another computer put in the sync folder; what is here now is backed up first."""
    f = folder / SYNC_FILE
    if not f.is_file():
        raise ToolError("There is no Atlas copy in that folder yet. On the other computer, press Send to sync folder.")
    try:
        note = json.loads((folder / "Atlas-sync.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        note = {}
    return import_zip(f.read_bytes()) | {"from": note.get("from", "another computer"), "made": note.get("at")}


def backups_dir() -> Path:
    d = data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def daily_backup(today: date | None = None) -> Path | None:
    """Today's backup, if there is none yet; older ones beyond a week are removed."""
    day = (today or date.today()).isoformat()
    target = backups_dir() / f"atlas-{day}.zip"
    made = None
    if not target.exists():
        write_private(target, make_zip())
        made = target
    for old in sorted(backups_dir().glob("atlas-????-??-??.zip"))[:-KEEP_DAYS]:
        old.unlink(missing_ok=True)
    return made


def list_backups() -> list[dict[str, Any]]:
    return [{"name": p.name, "size_kb": round(p.stat().st_size / 1024, 1)}
            for p in sorted(backups_dir().glob("*.zip"), reverse=True)]


_SAFE = re.compile(r"(?:%s)|(?:%s)/[\w.-]{1,120}\.json(?:\.gz)?" % ("|".join(map(re.escape, FILES)), "|".join(FOLDERS)))


def import_zip(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_IMPORT:
        raise ToolError("That file is too big to be an Atlas export.")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = z.namelist()
    except zipfile.BadZipFile as exc:
        raise ToolError("That is not an Atlas export (not a zip file).") from exc
    if "atlas-backup.json" not in names:
        raise ToolError("That is not an Atlas export.")
    wanted = [n for n in names if _SAFE.fullmatch(n)]
    skipped = [n for n in names if n not in wanted and n != "atlas-backup.json"]
    if sum(z.getinfo(n).file_size for n in wanted) > 4 * MAX_IMPORT:
        raise ToolError("That export unpacks to too much data.")
    before = backups_dir() / f"before-import-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.zip"
    write_private(before, make_zip())  # what was here, in case the import was a mistake
    root = data_dir()
    for n in wanted:
        data = z.read(n)
        if n == "settings.json":  # keep this computer's keys and mail password
            try:
                new = json.loads(data)
                here = json.loads((root / n).read_text(encoding="utf-8")) if (root / n).exists() else {}
            except ValueError:
                continue
            for k in SECRET_SETTINGS:
                new.pop(k, None)
                if k in here:
                    new[k] = here[k]
            data = json.dumps(new, indent=1).encode()
        else:
            try:
                json.loads(gzip.decompress(data) if n.endswith(".gz") else data)
            except (ValueError, OSError, EOFError):
                skipped.append(n)
                continue
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        write_private(root / n, data)
    return {"imported": [n for n in wanted if n not in skipped], "skipped": skipped, "backup_before": before.name}


# --------------------------------------------------------------------------- to-dos


class Todos:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        write_private(self.path, json.dumps(items, indent=1))

    def add(self, text: str) -> dict[str, Any]:
        text = " ".join(str(text).split())[:300]
        if not text:
            raise ToolError("What should go on the to-do list?")
        item = {"id": uuid.uuid4().hex[:8], "text": text, "done": False, "added": time.time()}
        self._save(self.all() + [item])
        return item

    def open(self) -> list[dict[str, Any]]:
        return [t for t in self.all() if not t["done"]]

    def done(self, ref: str) -> dict[str, Any]:
        items = self.all()
        ref = str(ref).strip().lower()
        hit = next((t for t in items if not t["done"] and (t["id"] == ref or ref and ref in t["text"].lower())), None)
        if hit is None:
            raise ToolError("Nothing open on the to-do list matches that.")
        hit["done"], hit["finished"] = True, time.time()
        self._save(items)
        return hit


def build_todo_tools(todos: Todos) -> dict[str, Tool]:
    s = {"type": "string"}

    async def add(a):
        from .builtin import ACTIVE_PROJECT

        text, proj = str(a.get("text", "")), ACTIVE_PROJECT()
        if proj and not text.startswith(f"[{proj}]"):  # filed under the project being worked on
            text = f"[{proj}] {text}"
        t = todos.add(text)
        return ToolResult(True, f"Added to your to-do list: {t['text']}")

    async def lst(a):
        items = todos.open()
        return ToolResult(True, "\n".join(f"- {t['text']}" for t in items) or "Your to-do list is empty.")

    async def done(a):
        t = todos.done(a.get("item", ""))
        return ToolResult(True, f"Done: {t['text']}")

    return {
        "todo_add": Tool("todo_add", "Add something to the user's to-do list (no time; for a time, use a reminder).",
                         _obj({"text": s}, ["text"]), lambda a: Risk.PERSONAL, add),
        "todo_list": Tool("todo_list", "The user's open to-dos.", _obj({}, []), lambda a: Risk.READ, lst),
        "todo_done": Tool("todo_done", "Tick off a to-do, by a word from it.", _obj({"item": s}, ["item"]),
                          lambda a: Risk.PERSONAL, done),
    }
