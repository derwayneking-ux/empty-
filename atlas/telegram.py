"""Chat with Atlas on Telegram, from your phone.

You make your own bot with Telegram's @BotFather and give Atlas its token (kept protected like the AI keys). Atlas
then shows a pairing code; send "/pair <code>" to your bot and that one chat becomes yours. Messages from any other
chat are ignored.

From the phone, a waiting permission can be refused with "no", and a lookup that only reads public information can
be allowed with "yes"; anything that saves, changes, sends or controls something still needs your OK on the computer.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

API = "https://api.telegram.org"
MAX_TEXT = 4000  # Telegram allows 4096 characters a message


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=40.0)


class Telegram:
    def __init__(self, state_path: Path, token: Callable[[], str]):
        self.path, self.token = state_path, token
        self.offset = 0

    def _state(self) -> dict[str, Any]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict[str, Any]) -> None:
        from .config import write_private

        write_private(self.path, json.dumps(d))

    def pairing_code(self) -> str:
        d = self._state()
        if not d.get("code") or time.time() - d.get("code_at", 0) > 600:
            d.update(code=f"{secrets.randbelow(10**6):06d}", code_at=time.time())
            self._save(d)
        return d["code"]

    def paired(self) -> int | None:
        return self._state().get("chat")

    def unpair(self) -> None:
        self._save({})

    async def _call(self, method: str, **params) -> Any:
        async with _client() as c:
            r = await c.post(f"{API}/bot{self.token()}/{method}", json=params)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description') or r.status_code}")
        return data["result"]

    async def send(self, chat: int, text: str) -> None:
        for i in range(0, max(1, len(text)), MAX_TEXT):
            await self._call("sendMessage", chat_id=chat, text=text[i:i + MAX_TEXT] or "(empty)")

    async def handle(self, update: dict[str, Any], chat_fn: Callable[[str], Awaitable[str]],
                     decide: Callable[[str], str | None]) -> str | None:
        """One update: pairing, a spoken-style yes/no to a waiting permission, or a message for Atlas. Returns the
        reply sent, or None when the update was ignored."""
        msg = update.get("message") or {}
        chat, text = (msg.get("chat") or {}).get("id"), str(msg.get("text") or "").strip()
        if not chat or not text:
            return None
        mine = self.paired()
        if mine is None:
            m = re.fullmatch(r"/pair\s+(\d{6})", text)
            d = self._state()
            if m and d.get("code") and secrets.compare_digest(m.group(1), d["code"]) and time.time() - d.get("code_at", 0) <= 600:
                self._save({"chat": chat, "since": time.time()})
                reply = "Paired. This chat now talks to your Atlas. (Send /unpair to stop.)"
            else:
                return None  # not paired, and not the right code: say nothing
            await self.send(chat, reply)
            return reply
        if chat != mine:
            return None  # someone else's chat: ignored
        if text == "/unpair":
            self.unpair()
            reply = "Unpaired. Atlas no longer answers here."
        elif (answer := decide(text)) is not None:
            reply = answer
        else:
            reply = await chat_fn(text)
        await self.send(chat, reply)
        return reply

    async def poll_once(self, chat_fn, decide) -> int:
        """Fetch new messages (long polling) and handle each in its own task, so a "no" can answer a permission
        while the message that asked for it is still waiting; returns how many."""
        import asyncio

        updates = await self._call("getUpdates", offset=self.offset, timeout=25, allowed_updates=["message"])
        self.tasks = {t for t in getattr(self, "tasks", set()) if not t.done()}
        for u in updates:
            self.offset = max(self.offset, int(u.get("update_id", 0)) + 1)
            self.tasks.add(asyncio.get_running_loop().create_task(self.handle(u, chat_fn, decide)))
        return len(updates)
