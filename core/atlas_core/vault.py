"""Knowledge Vault: search your own documents and get answers that name the file and the line.

You choose the folders. Atlas reads the text of the documents in them (text, Markdown, Word, PDF, CSV, web pages and
code), splits it into passages of about 20 lines, and keeps a word index (SQLite FTS5) on this computer only. A search
returns the best passages with "file, lines 40-59" (or "page 3" for a PDF), so an answer can be checked.

- The same path rules as the file tools apply: only readable folders; secrets, key files and Atlas's own data are skipped.
- Updating is quick: only files whose size or date changed are read again; deleted files are dropped.
- Nothing leaves the computer. The index is in Atlas's private data folder.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .tools import SENSITIVE_NAMES, SENSITIVE_PARTS, PathGuard, Tool, ToolError, ToolResult, _document_text, _obj
from .security import Risk, wrap_untrusted

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".ini", ".log", ".rst",
            ".html", ".htm", ".py", ".js", ".ts", ".tsx", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".sql", ".xml"}
DOC_EXT = {".docx", ".pdf"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "AppData", "$Recycle.Bin", ".cache"}
MAX_FILE = 5_000_000
MAX_FILES = 20_000
CHUNK_LINES = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY, added REAL, updated REAL);
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, folder TEXT, size INTEGER, mtime REAL, chunks INTEGER);
CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(path UNINDEXED, place UNINDEXED, text, tokenize='porter unicode61');
"""


def _passages(text: str, suffix: str) -> list[tuple[str, str]]:
    """(place, text) pieces: 'page N, lines a-b' for PDFs (from the page markers), 'lines a-b' otherwise."""
    out: list[tuple[str, str]] = []
    if suffix == ".pdf":
        pages = re.split(r"^--- page (\d+) ---$", text, flags=re.M)
        # ['', '1', text1, '2', text2, ...]
        for i in range(1, len(pages) - 1, 2):
            for place, chunk in _passages(pages[i + 1].strip("\n"), ""):
                out.append((f"page {pages[i]}, {place}", chunk))
        return out
    lines = text.splitlines()
    for start in range(0, len(lines), CHUNK_LINES):
        chunk = "\n".join(lines[start:start + CHUNK_LINES]).strip()
        if chunk:
            out.append((f"lines {start + 1}-{min(start + CHUNK_LINES, len(lines))}", chunk))
    return out


def _query(q: str) -> str:
    """Plain words to an FTS5 query: every word may match (OR), each as a prefix, quotes kept as phrases."""
    phrases = re.findall(r'"([^"]+)"', q)
    rest = re.sub(r'"[^"]+"', " ", q)
    words = [w for w in re.findall(r"[\w']+", rest.lower()) if len(w) > 1]
    parts = [f'"{p}"' for p in phrases] + [f'"{w}"*' for w in words]
    return " OR ".join(parts)


class Vault:
    def __init__(self, path: Path, guard: PathGuard):
        self.path = path
        self.guard = guard
        self._lock = threading.Lock()
        self._ready = False

    @contextmanager
    def _db(self):
        """A short-lived connection per operation: nothing stays open (Windows can't delete an open file)."""
        if not self._ready:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(self.path), timeout=10)
        try:
            if not self._ready:
                con.executescript(SCHEMA)
                self._ready = True
            yield con
            con.commit()
        finally:
            con.close()

    def folders(self) -> list[dict[str, Any]]:
        with self._db() as con:
            rows = con.execute("SELECT f.path, f.updated, COUNT(x.path), COALESCE(SUM(x.chunks),0) FROM folders f "
                               "LEFT JOIN files x ON x.folder=f.path GROUP BY f.path ORDER BY f.path").fetchall()
        return [{"folder": r[0], "updated": r[1], "files": r[2], "passages": r[3]} for r in rows]

    def add_folder(self, raw: str) -> Path:
        p = self.guard.readable(raw)
        if not p.is_dir():
            raise ToolError(f"{p} is not a folder.")
        with self._lock, self._db() as con:
            con.execute("INSERT OR IGNORE INTO folders VALUES(?,?,NULL)", (str(p), time.time()))
        return p

    def remove_folder(self, raw: str) -> int:
        p = str(self.guard.resolve(raw))
        with self._lock, self._db() as con:
            n = con.execute("SELECT COUNT(*) FROM files WHERE folder=?", (p,)).fetchone()[0]
            con.execute("DELETE FROM passages WHERE path IN (SELECT path FROM files WHERE folder=?)", (p,))
            con.execute("DELETE FROM files WHERE folder=?", (p,))
            con.execute("DELETE FROM folders WHERE path=?", (p,))
        return n

    def _candidates(self, folder: Path) -> list[Path]:
        found: list[Path] = []
        stack = [folder]
        while stack and len(found) < MAX_FILES:
            d = stack.pop()
            try:
                entries = list(d.iterdir())
            except OSError:
                continue
            for e in entries:
                if e.name in SKIP_DIRS or e.name.startswith(".") or e.name in SENSITIVE_PARTS:
                    continue
                try:
                    if e.is_dir() and not e.is_symlink():
                        stack.append(e)
                    elif e.is_file() and e.suffix.lower() in TEXT_EXT | DOC_EXT and not SENSITIVE_NAMES.match(e.name):
                        found.append(e)
                except OSError:
                    continue
        return found

    def update(self) -> dict[str, int]:
        """Bring the index up to date for every folder. Returns counts of files read, unchanged, dropped and skipped."""
        stats = {"read": 0, "unchanged": 0, "dropped": 0, "skipped": 0}
        for f in self.folders():
            folder = Path(f["folder"])
            try:
                self.guard.readable(str(folder))
            except ToolError:
                stats["skipped"] += 1
                continue
            with self._db() as con:
                known = {r[0]: (r[1], r[2]) for r in con.execute("SELECT path,size,mtime FROM files WHERE folder=?", (str(folder),))}
            seen: set[str] = set()
            for fp in self._candidates(folder):
                try:
                    st = fp.stat()
                    self.guard.readable(str(fp))
                except (OSError, ToolError):
                    stats["skipped"] += 1
                    continue
                key = str(fp)
                seen.add(key)
                if known.get(key) == (st.st_size, st.st_mtime):
                    stats["unchanged"] += 1
                    continue
                if st.st_size > MAX_FILE:
                    stats["skipped"] += 1
                    continue
                try:
                    if fp.suffix.lower() in DOC_EXT:
                        text, _ = _document_text(fp)
                    else:
                        text = fp.read_text(encoding="utf-8", errors="replace")
                except (ToolError, OSError):
                    stats["skipped"] += 1
                    continue
                parts = _passages(text, fp.suffix.lower())
                with self._lock, self._db() as con:
                    con.execute("DELETE FROM passages WHERE path=?", (key,))
                    con.executemany("INSERT INTO passages(path,place,text) VALUES(?,?,?)", [(key, pl, tx) for pl, tx in parts])
                    con.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)", (key, str(folder), st.st_size, st.st_mtime, len(parts)))
                stats["read"] += 1
            gone = [p for p in known if p not in seen]
            with self._lock, self._db() as con:
                for p in gone:
                    con.execute("DELETE FROM passages WHERE path=?", (p,))
                    con.execute("DELETE FROM files WHERE path=?", (p,))
                con.execute("UPDATE folders SET updated=? WHERE path=?", (time.time(), str(folder)))
            stats["dropped"] += len(gone)
        return stats

    def search(self, q: str, limit: int = 6) -> list[dict[str, Any]]:
        fq = _query(q)
        if not fq:
            return []
        try:
            with self._db() as con:
                rows = con.execute(
                    "SELECT path, place, snippet(passages, 2, '[', ']', ' ... ', 40), bm25(passages) FROM passages "
                    "WHERE passages MATCH ? ORDER BY bm25(passages) LIMIT ?", (fq, limit)).fetchall()
        except sqlite3.OperationalError:
            return []
        return [{"file": r[0], "place": r[1], "snippet": r[2], "score": round(-r[3], 3)} for r in rows]


def build_vault_tools(v: Vault) -> dict[str, Tool]:
    s = {"type": "string"}

    async def add(a: dict[str, Any]) -> ToolResult:
        p = v.add_folder(a["folder"])
        stats = await asyncio.to_thread(v.update)
        f = next((x for x in v.folders() if x["folder"] == str(p)), {"files": 0, "passages": 0})
        return ToolResult(True, f"Added {p} to the Knowledge Vault: {f['files']} documents, {f['passages']} passages indexed "
                                f"({stats['skipped']} skipped: too big, unreadable or private). Kept on this computer only.",
                          {"folder": str(p), **f, **stats})

    async def search(a: dict[str, Any]) -> ToolResult:
        if not v.folders():
            return ToolResult(False, "The Knowledge Vault is empty. Ask the user which folders to add (vault_add_folder).", {"hits": []})
        if a.get("refresh"):
            await asyncio.to_thread(v.update)
        hits = v.search(a["query"], int(a.get("limit") or 6))
        if not hits:
            return ToolResult(True, f"Nothing in the vault matches \"{a['query']}\". Try other words.", {"hits": []})
        body = "\n\n".join(f"[{i}] {h['file']} ({h['place']}):\n{h['snippet']}" for i, h in enumerate(hits, 1))
        u = wrap_untrusted("knowledge vault", body)
        return ToolResult(True, "Passages from the user's own documents. Answer from them and cite each fact as [n] with "
                                "its file and place; say so if they don't answer the question.\n" + u.render(),
                          {"hits": hits, "untrusted": True, "suspicious": u.suspicious})

    async def status(a: dict[str, Any]) -> ToolResult:
        fs = v.folders()
        if not fs:
            return ToolResult(True, "The Knowledge Vault has no folders yet.", {"folders": []})
        lines = [f"- {f['folder']}: {f['files']} documents, {f['passages']} passages, updated "
                 f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(f['updated'])) if f['updated'] else 'never'}" for f in fs]
        return ToolResult(True, "\n".join(lines), {"folders": fs})

    async def update(a: dict[str, Any]) -> ToolResult:
        st = await asyncio.to_thread(v.update)
        return ToolResult(True, f"Vault updated: {st['read']} documents read, {st['unchanged']} unchanged, {st['dropped']} "
                                f"removed because they were deleted, {st['skipped']} skipped.", st)

    async def remove(a: dict[str, Any]) -> ToolResult:
        n = v.remove_folder(a["folder"])
        return ToolResult(True, f"Removed the folder from the vault ({n} documents forgotten). The files themselves are untouched.", {"files": n})

    return {
        "vault_add_folder": Tool("vault_add_folder", "Add a folder to the Knowledge Vault so its documents (text, Word, PDF, "
                                 "notes, code) can be searched. Indexed on this computer only.", _obj({"folder": s}, ["folder"]),
                                 lambda a: Risk.WRITE, add, "files"),
        "vault_search": Tool("vault_search", "Search the user's own documents in the Knowledge Vault. Returns passages with file "
                             "and line or page so answers can cite them. Use for questions about the user's notes, papers or files.",
                             _obj({"query": s, "limit": {"type": "integer"}, "refresh": {"type": "boolean"}}, ["query"]),
                             lambda a: Risk.READ, search, "files"),
        "vault_status": Tool("vault_status", "List the folders in the Knowledge Vault and how much is indexed.", _obj({}, []),
                             lambda a: Risk.READ, status, "files"),
        "vault_update": Tool("vault_update", "Re-read changed documents in the Knowledge Vault folders.", _obj({}, []),
                             lambda a: Risk.READ, update, "files"),
        "vault_remove_folder": Tool("vault_remove_folder", "Stop searching a folder in the Knowledge Vault (files are not touched).",
                                    _obj({"folder": s}, ["folder"]), lambda a: Risk.WRITE, remove, "files"),
    }
