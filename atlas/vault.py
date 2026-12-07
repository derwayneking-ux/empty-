"""Your notes app: a folder of Markdown notes, such as an Obsidian vault (Logseq, Joplin exports, Foam and plain
text folders work the same way). Choose the folder in Settings; Atlas then searches, reads and adds to your notes.

Atlas only adds: it appends to a note or starts a new one, and never replaces, renames or deletes a note. It stays
inside the folder you chose (no links or ".." lead it out), skips hidden folders (.obsidian, .trash, .git), and only
touches .md and .txt files.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

KINDS = (".md", ".markdown", ".txt")
MAX_NOTES = 20_000
MAX_BYTES = 2_000_000


def check_folder(folder: str) -> Path:
    """The notes folder, if it is a real folder Atlas may use (not a whole drive or the home folder itself)."""
    p = Path(folder).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise ToolError("Choose an existing folder (its full path), for example your Obsidian vault.")
    p = p.resolve()
    if p == Path(p.anchor) or p == Path.home().resolve():
        raise ToolError("Choose the notes folder itself, not a whole drive or your home folder.")
    return p


def notes(root: Path) -> list[Path]:
    """Every note in the folder, hidden folders left out, most recently changed first."""
    out = []
    for p in root.rglob("*"):
        rel = p.relative_to(root).parts
        if any(x.startswith(".") for x in rel) or p.suffix.lower() not in KINDS or not p.is_file():
            continue
        if p.is_symlink() or not p.resolve().is_relative_to(root):
            continue
        out.append(p)
        if len(out) >= MAX_NOTES:
            break
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)


def inside(root: Path, name: str) -> Path:
    """A note's path from its name or path in the folder; never outside it."""
    name = name.strip().replace("\\", "/").strip("/")
    if not name or ".." in name.split("/") or name.startswith("."):
        raise ToolError("Give the note's name, for example \"Ideas\" or \"Projects/Atlas\".")
    if not name.lower().endswith(KINDS):
        name += ".md"
    p = (root / name).resolve()
    if not p.is_relative_to(root) or any(x.startswith(".") for x in p.relative_to(root).parts):
        raise ToolError("That is outside your notes folder.")
    return p


def find(root: Path, name: str) -> Path | None:
    """The note a name means: an exact path, else a note with that title anywhere in the folder."""
    p = inside(root, name)
    if p.is_file():
        return p
    want = Path(name).stem.lower()
    for q in notes(root):
        if q.stem.lower() == want:
            return q
    return None


def search(root: Path, query: str, limit: int = 10) -> list[tuple[str, str]]:
    """(note, the matching line) for notes whose title or text has every word of the query (a #tag works too)."""
    words = [w for w in re.findall(r"#?[\w'-]+", query.lower()) if len(w) > 1]
    if not words:
        raise ToolError("Say what to look for in your notes.")
    hits = []
    for p in notes(root):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")[:MAX_BYTES]
        except OSError:
            continue
        low = (p.stem + "\n" + text).lower()
        if all(w in low for w in words):
            line = next((ln.strip() for ln in text.splitlines() if any(w in ln.lower() for w in words)), "")
            hits.append((p.relative_to(root).as_posix(), line[:200]))
            if len(hits) >= limit:
                break
    return hits


def build_vault_tools(folder: Callable[[], str]) -> dict[str, Tool]:
    def root() -> Path:
        f = folder()
        if not f:
            raise ToolError("No notes folder is chosen yet. Choose your Obsidian vault (or any folder of notes) in "
                            "Settings, Notes app.")
        return check_folder(f)

    async def do_search(a):
        r = root()
        hits = search(r, str(a.get("query") or ""))
        if not hits:
            return ToolResult(True, "No note matches that.")
        body = "\n".join(f"- {n}" + (f": {line}" if line else "") for n, line in hits)
        return ToolResult(True, wrap_untrusted("your notes", body).render())

    async def do_read(a):
        r = root()
        p = find(r, str(a.get("name") or ""))
        if p is None:
            raise ToolError("There is no note by that name. Search your notes to find it.")
        text = p.read_text(encoding="utf-8", errors="replace")[:MAX_BYTES]
        links = sorted(set(re.findall(r"\[\[([^\]|#]+)", text)))[:20]
        extra = f"\n(Links to: {', '.join(links)})" if links else ""
        return ToolResult(True, wrap_untrusted(f"note {p.relative_to(r).as_posix()}", text[:20_000]).render() + extra)

    async def do_add(a):
        r = root()
        name = str(a.get("name") or "").strip()
        if name.lower() in ("today", "daily", "daily note", "today's note"):
            name = time.strftime("%Y-%m-%d")
        text = str(a.get("text") or "").strip()
        if not text:
            raise ToolError("Say what to add to the note.")
        p = find(r, name) or inside(r, name)
        new = not p.exists()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8", newline="") as f:  # only ever adds to the end
            if not new and p.stat().st_size and not p.read_bytes().endswith(b"\n"):
                f.write("\n")
            f.write(text + "\n")
        rel = p.relative_to(r).as_posix()
        return ToolResult(True, f"{'Started' if new else 'Added to'} {rel} in your notes.")

    s = {"type": "string"}
    return {
        "notes_search": Tool("notes_search", "Search the user's notes app (their Obsidian vault or notes folder) by "
                             "words or #tag.", _obj({"query": s}, ["query"]), lambda a: Risk.PERSONAL, do_search),
        "notes_read": Tool("notes_read", "Read one note from the user's notes app by its name or path.",
                           _obj({"name": s}, ["name"]), lambda a: Risk.PERSONAL, do_read),
        "notes_add": Tool("notes_add", "Add text to the end of a note in the user's notes app, or start a new note "
                          "(name \"today\" means today's daily note). Never replaces anything.",
                          _obj({"name": s, "text": s}, ["name", "text"]), lambda a: Risk.WRITE, do_add),
    }
