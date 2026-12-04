"""Three small, read-only helpers that answer common "why" and "what changed" questions without a model call.

- network_check: is the internet working, and can Atlas reach each AI brain? DNS, a TCP connection and an HTTPS
  answer are tried for each host, with timings, so "couldn't reach Groq" becomes a specific cause.
- find_duplicates: identical files in a folder (same size, then same SHA-256). A preview only; nothing is deleted.
- compare_documents: what changed between two text, Word or PDF files, line by line.
- privacy_scan / privacy_redact_copy: find card numbers, bank accounts, ID numbers, emails, phone numbers and keys in a
  file or text, and write a copy with them removed (the original is never changed).

All but privacy_redact_copy only read; that one writes a new file beside the original, after approval. Paths go through the same folder rules as fs_read.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import os
import socket
import time
from pathlib import Path
from typing import Any

import httpx

from ..config import Settings
from ..security import Risk
from .. import privacy
from . import PathGuard, Tool, ToolError, ToolResult, _document_text, _obj

HOSTS = {"Internet (Google)": "www.google.com", "Groq": "api.groq.com", "OpenRouter": "openrouter.ai",
         "Gemini": "generativelanguage.googleapis.com", "Anthropic": "api.anthropic.com"}
TEXT = {".txt", ".md", ".csv", ".json", ".py", ".html", ".xml", ".log", ".ini", ".yaml", ".yml", ".env.example"}


async def probe(name: str, host: str, timeout: float = 5.0) -> dict[str, Any]:
    row: dict[str, Any] = {"name": name, "host": host}
    loop = asyncio.get_running_loop()
    t = time.monotonic()
    try:
        infos = await asyncio.wait_for(loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM), timeout)
        row["dns_ms"] = round((time.monotonic() - t) * 1000)
        row["ip"] = infos[0][4][0]
    except (OSError, asyncio.TimeoutError) as exc:
        row["problem"] = f"the name {host} could not be looked up (DNS: {type(exc).__name__})"
        return row
    t = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.head(f"https://{host}/")
        row["https_ms"] = round((time.monotonic() - t) * 1000)
        row["status"] = r.status_code
    except httpx.ProxyError:
        row["problem"] = "a proxy on this network refused the connection"
    except httpx.ConnectTimeout:
        row["problem"] = "the connection timed out (a firewall, or a very slow network)"
    except httpx.ConnectError as exc:
        row["problem"] = "the connection was refused or reset" + (" (certificate problem)" if "CERTIFICATE" in str(exc).upper() else "")
    except httpx.HTTPError as exc:
        row["problem"] = f"the secure connection failed ({type(exc).__name__})"
    return row


def explain_network(rows: list[dict[str, Any]], proxy: str | None) -> str:
    ok = [r for r in rows if "problem" not in r]
    lines = []
    if not ok:
        lines.append("Nothing could be reached: the internet connection itself looks down (or blocked on this network).")
    elif len(ok) < len(rows):
        lines.append("The internet works, but some services can't be reached:")
    else:
        lines.append("The internet works and every AI brain's address answers.")
    for r in rows:
        if "problem" in r:
            lines.append(f"- {r['name']}: {r['problem']}.")
        else:
            lines.append(f"- {r['name']}: reachable (name lookup {r['dns_ms']} ms, secure answer {r['https_ms']} ms).")
    slow = [r for r in ok if r.get("https_ms", 0) > 2500]
    if slow:
        lines.append("The connection is slow right now (over 2.5 s to answer), so replies will feel slow too.")
    if proxy:
        lines.append("Traffic goes through a proxy set on this computer, which can block some sites.")
    return "\n".join(lines)


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def find_duplicates(folder: Path, min_bytes: int = 1, limit_files: int = 20000) -> list[dict[str, Any]]:
    by_size: dict[int, list[Path]] = {}
    seen = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        for n in files:
            p = Path(root) / n
            try:
                if p.is_symlink():
                    continue
                size = p.stat().st_size
            except OSError:
                continue
            if size >= min_bytes:
                by_size.setdefault(size, []).append(p)
            seen += 1
            if seen >= limit_files:
                break
        if seen >= limit_files:
            break
    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for p in paths:
            try:
                by_hash.setdefault(_hash(p), []).append(p)
            except OSError:
                continue
        for digest, same in by_hash.items():
            if len(same) > 1:
                same.sort(key=lambda x: (x.stat().st_mtime, str(x)))
                groups.append({"bytes": size, "sha256": digest[:16], "keep": str(same[0]), "copies": [str(x) for x in same[1:]]})
    groups.sort(key=lambda g: -g["bytes"] * len(g["copies"]))
    return groups


def _size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def read_any(p: Path) -> str:
    if p.suffix.lower() in (".pdf", ".docx"):
        return _document_text(p)[0]
    if p.stat().st_size > 5_000_000:
        raise ToolError(f"{p.name} is over 5 MB; compare smaller files.")
    return p.read_text(encoding="utf-8", errors="replace")


def compare(a_text: str, b_text: str, a_name: str, b_name: str, max_changes: int = 40) -> tuple[str, dict[str, Any]]:
    a_lines = [x.rstrip() for x in a_text.splitlines() if x.strip()]
    b_lines = [x.rstrip() for x in b_text.splitlines() if x.strip()]
    sm = difflib.SequenceMatcher(None, a_lines, b_lines, autojunk=False)
    added = removed = changed = 0
    out: list[str] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        if op == "insert":
            added += j2 - j1
            out += [f"+ added: {x[:300]}" for x in b_lines[j1:j2]]
        elif op == "delete":
            removed += i2 - i1
            out += [f"- removed: {x[:300]}" for x in a_lines[i1:i2]]
        else:
            changed += max(i2 - i1, j2 - j1)
            for x, y in zip(a_lines[i1:i2], b_lines[j1:j2]):
                out.append(f"~ changed: \"{x[:200]}\" -> \"{y[:200]}\"")
            out += [f"- removed: {x[:300]}" for x in a_lines[i1 + (j2 - j1):i2]]
            out += [f"+ added: {y[:300]}" for y in b_lines[j1 + (i2 - i1):j2]]
    similarity = round(sm.ratio() * 100)
    if not out:
        return f"{a_name} and {b_name} have the same text (ignoring blank lines).", {"similarity": 100}
    head = (f"{b_name} compared with {a_name}: {similarity}% the same. {added} lines added, {removed} removed, "
            f"{changed} changed.")
    more = f"\n... and {len(out) - max_changes} more differences." if len(out) > max_changes else ""
    return head + "\n" + "\n".join(out[:max_changes]) + more, {"similarity": similarity, "added": added, "removed": removed, "changed": changed}


def build_insight_tools(settings: Settings) -> dict[str, Tool]:
    guard = PathGuard(settings)

    async def network_check(a: dict[str, Any]) -> ToolResult:
        rows = await asyncio.gather(*(probe(n, h) for n, h in HOSTS.items()))
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        return ToolResult(any("problem" not in r for r in rows), explain_network(list(rows), proxy), {"hosts": list(rows)})

    async def duplicates(a: dict[str, Any]) -> ToolResult:
        folder = guard.readable(a.get("folder") or str(settings.workspace))
        if not folder.is_dir():
            raise ToolError(f"{folder} is not a folder.")
        groups = await asyncio.to_thread(find_duplicates, folder, int(a.get("min_bytes") or 1))
        if not groups:
            return ToolResult(True, f"No duplicate files in {folder}.", {"groups": []})
        waste = sum(g["bytes"] * len(g["copies"]) for g in groups)
        lines = [f"PREVIEW, nothing deleted. {len(groups)} sets of identical files in {folder}; the extra copies use {_size(waste)}.",
                 "Oldest copy listed first (the one to keep):"]
        for g in groups[:15]:
            lines.append(f"- {_size(g['bytes'])}: keep {g['keep']}; copies: " + ", ".join(g["copies"][:4])
                         + (f" and {len(g['copies']) - 4} more" if len(g["copies"]) > 4 else ""))
        lines.append("To remove copies, ask for each one (fs_delete asks for approval first).")
        return ToolResult(True, "\n".join(lines), {"groups": groups[:50], "bytes_wasted": waste, "preview": True})

    async def compare_documents(a: dict[str, Any]) -> ToolResult:
        pa, pb = guard.readable(a["first"]), guard.readable(a["second"])
        for p in (pa, pb):
            if not p.is_file():
                raise ToolError(f"{p} is not a file.")
        ta, tb = await asyncio.to_thread(read_any, pa), await asyncio.to_thread(read_any, pb)
        text, data = compare(ta, tb, pa.name, pb.name)
        return ToolResult(True, text, data)

    async def privacy_scan(a: dict[str, Any]) -> ToolResult:
        if a.get("path"):
            p = guard.readable(a["path"])
            if not p.is_file():
                raise ToolError(f"{p} is not a file.")
            text, where = await asyncio.to_thread(read_any, p), p.name
        elif a.get("text"):
            text, where = a["text"], "that text"
        else:
            raise ToolError("Give a file path or some text to check.")
        hits = privacy.scan(text)
        lines = [f"{where}: " + privacy.summary(hits)]
        for h in hits[:20]:
            lines.append(f"- {h['what']} ending {h['preview']}")
        if hits:
            lines.append("Ask for a redacted copy to share it safely (privacy_redact_copy); the original is left as it is.")
        return ToolResult(True, "\n".join(lines), {"found": [{k: h[k] for k in ("kind", "what", "preview")} for h in hits]})

    async def redact_copy(a: dict[str, Any]) -> ToolResult:
        src = guard.readable(a["path"])
        if not src.is_file():
            raise ToolError(f"{src} is not a file.")
        text = await asyncio.to_thread(read_any, src)
        clean, hits = privacy.redact(text)
        dest = guard.writable(str(src.with_name(f"{src.stem} (redacted).txt")))
        if dest.exists():
            raise ToolError(f"{dest.name} already exists; move or rename it first so nothing is overwritten.")
        await asyncio.to_thread(dest.write_text, clean, "utf-8")
        left = privacy.scan(clean)
        note = " Check it by eye before sharing: automatic redaction can miss names and addresses."
        return ToolResult(True, f"Wrote {dest} with {len(hits)} private details removed. {privacy.summary(hits)}"
                          + (f" {len(left)} still found, look again." if left else "") + note,
                          {"path": str(dest), "removed": len(hits), "left": len(left)})

    s = {"type": "string"}
    return {
        "privacy_scan": Tool("privacy_scan", "Check a file or text for private details (card numbers, bank accounts, ID numbers, "
                             "emails, phone numbers, API keys) before sharing it. Only reads.",
                             _obj({"path": s, "text": s}, []), lambda a: Risk.READ, privacy_scan, "files"),
        "privacy_redact_copy": Tool("privacy_redact_copy", "Write a copy of a document (text, Word or PDF) as a .txt with private "
                                    "details removed. The original is not changed.", _obj({"path": s}, ["path"]),
                                    lambda a: Risk.WRITE, redact_copy, "files"),
        "network_check": Tool("network_check", "Check the internet connection and whether each AI brain's address can be reached, "
                              "with timings and the likely cause of a problem.", _obj({}, []), lambda a: Risk.READ, network_check, "system"),
        "find_duplicates": Tool("find_duplicates", "Find identical files in a folder (same content). Preview only: nothing is deleted.",
                                _obj({"folder": s, "min_bytes": {"type": "integer"}}, []), lambda a: Risk.READ, duplicates, "files"),
        "compare_documents": Tool("compare_documents", "Say exactly what changed between two files (text, Word .docx or PDF): "
                                  "lines added, removed and changed.", _obj({"first": s, "second": s}, ["first", "second"]),
                                  lambda a: Risk.READ, compare_documents, "files"),
    }
