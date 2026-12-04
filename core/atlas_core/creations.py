"""Creations: small apps and games Atlas writes on request ("make me a snake game").

Each creation is one self-contained HTML file in <workspace>/Creations. It is shown in the app inside
a sandboxed frame served with a strict Content-Security-Policy, so the generated code cannot reach
Atlas, the network or the user's files."""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from .providers.base import Message

CREATOR_PROMPT = """You are CREATOR, Atlas's builder. Write ONE complete, self-contained HTML file that does what the
user asks: a game, a tool, a toy, a visual or a small app.

Rules:
- Everything inline in that one file: HTML, CSS and JavaScript. No external scripts, fonts, images or network calls
  (they are blocked). Draw graphics with canvas, SVG or CSS. Make sound with the Web Audio API if it helps.
- It must work at once when opened, at any window size, with keyboard and mouse (and touch where it makes sense).
- Make it look polished: a dark futuristic style with cyan accents fits Atlas unless the user asks otherwise.
- Games need a start screen or clear instructions, a score where it fits, and a restart.
- Do not use localStorage, cookies, alert(), confirm() or prompt() (they are blocked in the frame).
- Reply with the file only, inside one ```html code block. First line inside it: <!-- title: Short name -->"""

EDIT_NOTE = "Here is the current file. Change it as the user asks and reply with the whole updated file."
CSP = ("sandbox allow-scripts allow-pointer-lock; default-src 'none'; script-src 'unsafe-inline'; "
       "style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; connect-src 'none'; "
       "worker-src blob:; form-action 'none'; base-uri 'none'")
MAX_BYTES = 600_000
_ID = re.compile(r"^[a-z0-9-]{3,80}$")


class CreationError(RuntimeError):
    pass


def extract_html(text: str) -> str:
    m = re.search(r"```(?:html)?\s*\n(.*?)```", text, re.S | re.I)
    body = (m.group(1) if m else text).strip()
    start = re.search(r"<!--\s*title:|<!doctype html|<html", body, re.I)
    if not start or "</html>" not in body.lower():
        raise CreationError("The model did not send back a complete HTML file. Try asking again.")
    end = body.lower().rfind("</html>") + len("</html>")
    return body[start.start():end]


def title_of(html: str, fallback: str) -> str:
    m = re.search(r"<!--\s*title:\s*(.+?)\s*-->", html, re.I) or re.search(r"<title>(.*?)</title>", html, re.I | re.S)
    t = (m.group(1) if m else fallback).strip()
    return re.sub(r"\s+", " ", t)[:60] or "Creation"


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "creation"
    return f"{s}-{uuid.uuid4().hex[:6]}"


class Creations:
    def __init__(self, workspace: Path):
        self.dir = workspace / "Creations"

    def _index(self) -> Path:
        return self.dir / "creations.json"

    def _load(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self._index().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._index().write_text(json.dumps(items, indent=1), encoding="utf-8")

    def list(self) -> list[dict[str, Any]]:
        return [i for i in self._load() if (self.dir / f"{i['id']}.html").is_file()]

    def get(self, cid: str) -> dict[str, Any] | None:
        if not _ID.match(cid or ""):
            return None
        return next((i for i in self._load() if i["id"] == cid), None)

    def html(self, cid: str) -> str | None:
        if not self.get(cid):
            return None
        try:
            return (self.dir / f"{cid}.html").read_text(encoding="utf-8")
        except OSError:
            return None

    async def make(self, router: Any, prompt: str, base_id: str | None = None) -> dict[str, Any]:
        msgs = [Message("system", CREATOR_PROMPT)]
        base = self.get(base_id) if base_id else None
        if base_id and not base:
            raise CreationError("That creation no longer exists.")
        if base:
            msgs.append(Message("user", f"{EDIT_NOTE}\n\n```html\n{self.html(base_id)}\n```\n\nChange: {prompt}"))
        else:
            msgs.append(Message("user", prompt))
        started = time.time()
        resp = await router.complete("coding", msgs, purpose="creation", temperature=0.4)
        html = extract_html(resp.content)
        if len(html.encode()) > MAX_BYTES:
            raise CreationError("The file came back too large. Ask for something a little simpler.")
        item = {
            "id": base_id if base else slug(title_of(html, prompt)),
            "title": title_of(html, prompt),
            "prompt": prompt if not base else base["prompt"],
            "changes": (base.get("changes", []) + [prompt]) if base else [],
            "model": resp.model,
            "provider": resp.provider,
            "seconds": round(time.time() - started, 1),
            "created_at": base["created_at"] if base else time.time(),
            "updated_at": time.time(),
        }
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{item['id']}.html").write_text(html, encoding="utf-8")
        items = [i for i in self._load() if i["id"] != item["id"]]
        self._save([item] + items)
        return item

    def delete(self, cid: str) -> bool:
        if not self.get(cid):
            return False
        (self.dir / f"{cid}.html").unlink(missing_ok=True)
        self._save([i for i in self._load() if i["id"] != cid])
        return True
