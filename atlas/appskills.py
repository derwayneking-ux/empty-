"""Ready-made skills for your main apps: fixed, reliable ways to do the common things, instead of Atlas searching the
screen each time.

- File Explorer: open a folder (Documents, Downloads, Desktop, Pictures, or one in Atlas's folder).
- Your own Edge or Chrome: go to an address, through the browser's address bar (Ctrl+L, as a person would).
- Word, Excel, PowerPoint: open a document from Atlas's folder in its app.
- Spotify: search for a song, artist or podcast in the Spotify app.

Each asks first (it opens or changes something on screen).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

KNOWN = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "pictures": "Pictures",
         "music": "Music", "videos": "Videos"}
OFFICE = {".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".pdf", ".txt", ".md", ".csv"}


def _start(target: str) -> None:
    """Open a file, folder or app link the way double-clicking it would."""
    if sys.platform == "win32":
        os.startfile(target)  # noqa: S606 - a path Atlas checked, or a fixed app link
    else:
        subprocess.Popen(["xdg-open" if sys.platform.startswith("linux") else "open", target],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def folder_for(name: str) -> Path:
    from . import builtin

    n = name.strip().strip("/\\")
    if not n:
        raise ToolError("Which folder?")
    known = KNOWN.get(n.lower())
    if known:
        if known == "Documents":
            from .builtin import documents_dir

            return documents_dir()
        return Path.home() / known
    p = builtin.inside(n)
    if not p.is_dir():
        raise builtin.missing(n, "folder")
    return p


def build_appskill_tools(open_target=_start, ui=None) -> dict[str, Tool]:
    async def explorer(a):
        p = folder_for(str(a.get("folder") or ""))
        if not p.is_dir():
            raise ToolError(f"There is no {p.name} folder on this computer.")
        open_target(str(p))
        return ToolResult(True, f"Opened {p} in File Explorer.")

    async def office(a):
        from . import builtin

        rel = str(a.get("file") or "").strip()
        p = builtin.inside(rel)
        if not p.is_file():
            raise builtin.missing(rel)
        if p.suffix.lower() not in OFFICE:
            raise ToolError("That is not a document Atlas opens this way (Word, Excel, PowerPoint, PDF or text).")
        open_target(str(p))
        return ToolResult(True, f"Opened {p.name} in its app.")

    async def go(a):
        import asyncio

        url = str(a.get("url") or "").strip()
        if not url or re.search(r"\s", url) and not url.startswith(("http://", "https://")):
            url = "https://www.bing.com/search?q=" + urllib.parse.quote(url) if url else ""
        if not url:
            raise ToolError("Which address?")
        which = str(a.get("browser") or "Edge").strip() or "Edge"
        try:  # what a person does: bring the window forward, go to the address bar, type, Enter
            if ui is not None:
                await asyncio.to_thread(ui, which, url)
            else:
                from . import computer

                await asyncio.to_thread(computer.focus_window, which)
                await asyncio.to_thread(computer.press_keys, "ctrl+l")
                await asyncio.to_thread(computer.type_text, url)
                await asyncio.to_thread(computer.press_keys, "enter")
        except ToolError as exc:
            raise ToolError(f"Could not reach the address bar of an open {which} window ({exc}). Open {which} "
                            "first, or use Atlas's own browser (browser_open).") from exc
        return ToolResult(True, f"Went to {url} in your {which} window.")

    async def spotify(a):
        q = str(a.get("query") or "").strip()
        if not q:
            raise ToolError("What should Spotify look for?")
        try:
            open_target("spotify:search:" + urllib.parse.quote(q))
        except OSError as exc:
            raise ToolError("Spotify is not installed on this computer.") from exc
        return ToolResult(True, f"Spotify is showing results for \"{q}\". Say play, pause or next to control it.")

    s = {"type": "string"}
    return {
        "explorer_open": Tool("explorer_open", "Open a folder in File Explorer: Documents, Downloads, Desktop, "
                              "Pictures, Music, Videos, or a folder in Atlas's folder.",
                              _obj({"folder": s}, ["folder"]), lambda a: Risk.CONTROL, explorer),
        "document_open": Tool("document_open", "Open a document from Atlas's folder in its app (Word, Excel, "
                              "PowerPoint, a PDF reader).", _obj({"file": s}, ["file"]), lambda a: Risk.CONTROL, office),
        "browser_go": Tool("browser_go", "Go to an address (or search for words) in the user's own open Edge or "
                           "Chrome window, through its address bar.",
                           _obj({"url": s, "browser": {"type": "string", "enum": ["Edge", "Chrome"]}}, ["url"]),
                           lambda a: Risk.CONTROL, go),
        "spotify_search": Tool("spotify_search", "Search Spotify (the app) for a song, artist, album or podcast.",
                               _obj({"query": s}, ["query"]), lambda a: Risk.CONTROL, spotify),
    }
