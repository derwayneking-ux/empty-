"""Remembering pictures: what Atlas saw in a camera picture or on the screen, kept with the picture's name and date,
so "the photo of the receipt" or "the error on my screen yesterday" can be found again by its description.

Only pictures the user showed Atlas (the camera button) or asked it to look at (the screen) are remembered. The
descriptions stay in Atlas's data folder; pictures themselves are removed after 30 days by the tidy-up, and the
description says so then.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolResult, _obj

KEEP = 500


class Pictures:
    def __init__(self, path: Path, folders: dict[str, Path]):
        self.path, self.folders = path, folders

    def all(self) -> list[dict[str, Any]]:
        try:
            items = json.loads(self.path.read_text(encoding="utf-8"))
            return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
        except (OSError, ValueError):
            return []

    def add(self, kind: str, name: str, question: str, answer: str) -> dict[str, Any]:
        from .config import write_private

        item = {"kind": kind, "name": name, "question": question[:300], "seen": answer[:2000], "at": time.time()}
        write_private(self.path, json.dumps((self.all() + [item])[-KEEP:], indent=1, ensure_ascii=False))
        return item

    def find(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        words = [w[:6] for w in re.findall(r"[a-z0-9]{3,}", query.lower())]
        scored = []
        for i in self.all():
            text = f"{i['question']} {i['seen']}".lower()
            score = sum(1 for w in words if w in text)
            if score or not words:
                scored.append((score, i["at"], i))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return [i for _, _, i in scored[:limit]]

    def exists(self, item: dict[str, Any]) -> bool:
        folder = self.folders.get(item["kind"])
        return bool(folder and (folder / item["name"]).is_file())


def build_picture_tools(pics: Pictures) -> dict[str, Tool]:
    async def find(a):
        hits = pics.find(str(a.get("query") or ""))
        if not hits:
            return ToolResult(True, "No remembered picture matches. Atlas remembers camera pictures you show it and "
                              "screens it looks at for you.")
        lines = []
        for i in hits:
            when = time.strftime("%a %d %b %Y %H:%M", time.localtime(i["at"]))
            where = (f"{i['kind']}/{i['name']}" if pics.exists(i) else "the picture itself was removed after 30 days")
            lines.append(f"- {when}, {'camera' if i['kind'] == 'camera' else 'screen'} ({where}): {i['seen'][:400]}")
        return ToolResult(True, wrap_untrusted("remembered pictures", "\n".join(lines)).render())

    return {
        "pictures_find": Tool("pictures_find", "Find a picture Atlas saw before (camera pictures the user showed it, "
                              "screens it looked at) by what was in it.", _obj({"query": {"type": "string"}}, ["query"]),
                              lambda a: Risk.READ, find),
    }
