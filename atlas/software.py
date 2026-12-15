"""Finding and installing programs with Windows Package Manager (winget).

- Searching asks nothing: it only lists packages.
- Installing always asks the user first (it runs an installer), names the exact package id, and accepts only ids
  that look like winget ids, so nothing else can be slipped into the command. No shell is used.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import sys
from typing import Any

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

WINDOWS = sys.platform == "win32"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{1,127}")
ALREADY_INSTALLED = {0x8A15002B, 0x8A15002B - (1 << 32), 0x8A150061, 0x8A150061 - (1 << 32)}
_FLAGS = ["--accept-source-agreements", "--disable-interactivity"]


def winget() -> str:
    exe = shutil.which("winget") if WINDOWS else None
    if not exe:
        raise ToolError("Installing programs needs Windows Package Manager (winget), which comes with Windows 10 and 11 "
                        "as 'App Installer' from the Microsoft Store." if WINDOWS else
                        "Installing programs works on Windows only.")
    return exe


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"winget did not finish within {int(timeout)} seconds.") from exc


def parse_table(out: str) -> list[dict[str, str]]:
    """winget prints a fixed-width table: a header line, a line of dashes, then rows."""
    lines = [ln.rstrip() for ln in out.replace("\r", "\n").split("\n")]
    for i, ln in enumerate(lines[1:], 1):
        if re.fullmatch(r"-{10,}", ln.strip()):
            header = lines[i - 1]
            break
    else:
        return []
    cols = [(m.group(0).lower(), m.start()) for m in re.finditer(r"\S+", header)]
    rows = []
    for ln in lines[i + 1:]:
        if not ln.strip():
            continue
        row = {}
        for n, (name, start) in enumerate(cols):
            end = cols[n + 1][1] if n + 1 < len(cols) else None
            row[name] = ln[start:end].strip()
        if row.get("id"):
            rows.append(row)
    return rows


def search(query: str, limit: int = 10) -> list[dict[str, str]]:
    query = " ".join(query.split())[:100]
    if not query:
        raise ToolError("What program should I look for?")
    r = _run([winget(), "search", query, "--count", str(limit), *_FLAGS], 120)
    rows = parse_table(r.stdout)
    if not rows and r.returncode not in (0, 0x8A150014, 0x8A150014 - (1 << 32)):  # 0x8A150014: nothing found
        raise ToolError(f"winget search failed (code {r.returncode}): {r.stdout.strip()[-300:]}")
    return rows[:limit]


def install(package_id: str) -> str:
    package_id = package_id.strip()
    if not _ID.fullmatch(package_id):
        raise ToolError("That is not a winget package id (for example Mozilla.Firefox). Search first to find it.")
    r = _run([winget(), "install", "--id", package_id, "--exact", "--silent", "--accept-package-agreements", *_FLAGS], 1800)
    if r.returncode == 0:
        return f"Installed {package_id}."
    if r.returncode in ALREADY_INSTALLED:
        return f"{package_id} is already installed and up to date."
    raise ToolError(f"Installing {package_id} failed (winget code {r.returncode:#x}): {r.stdout.strip()[-400:]}")


def build_software_tools(before_install=lambda what: "") -> dict[str, Tool]:
    s = {"type": "string"}

    async def find(a: dict[str, Any]) -> ToolResult:
        rows = await asyncio.to_thread(search, str(a.get("query", "")))
        return ToolResult(True, "\n".join(f"- {r.get('name', '?')} — id {r['id']}, version {r.get('version', '?')}"
                                          for r in rows) or "No package found.")

    async def inst(a: dict[str, Any]) -> ToolResult:
        pid = str(a.get("id", ""))
        note = await asyncio.to_thread(before_install, f"installing {pid}")  # a restore point, at most one a day
        done = await asyncio.to_thread(install, pid)
        return ToolResult(True, done + (f" ({note})" if note else ""))

    return {
        "software_search": Tool("software_search", "Search Windows Package Manager for a program to install. Gives "
                                "package ids.", _obj({"query": s}, ["query"]), lambda a: Risk.EXECUTE_SAFE, find),
        "software_install": Tool("software_install", "Install a program by its exact winget package id (search first). "
                                 "The user approves it.", _obj({"id": s}, ["id"]), lambda a: Risk.EXECUTE, inst),
    }
