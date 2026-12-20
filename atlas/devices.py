"""Your phone and other devices (ideas 41-49, A183): pairing, one login per device, and what each may do.

A device pairs with a 6-digit code shown in Atlas's window on this computer (valid for 5 minutes, used once; five
wrong tries void it). It then gets its own long random key; Atlas keeps only a hash of it. Each device can be removed
on its own, and starts with the least it needs: chat and files. Approving Atlas's requests and seeing the screen are
off until you turn them on for that device in Settings.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from pathlib import Path
from typing import Any

from .config import write_private
from .tools import ToolError

CODE_SECONDS = 300
MAX_TRIES = 5
KINDS = ("phone", "tablet", "computer")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Devices:
    def __init__(self, path: Path):
        self.path = path
        self.code: str | None = None
        self.code_until = 0.0
        self.tries = 0

    def _load(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_private(self.path, json.dumps(items, indent=1))

    @staticmethod
    def public(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k != "token_hash"}

    def all(self) -> list[dict[str, Any]]:
        return [self.public(d) for d in self._load()]

    def new_code(self) -> dict[str, Any]:
        self.code, self.code_until, self.tries = f"{secrets.randbelow(10**6):06d}", time.time() + CODE_SECONDS, 0
        return {"code": self.code, "until": self.code_until}

    def pair(self, code: str, name: str, kind: str = "phone") -> tuple[dict[str, Any], str]:
        if not self.code or time.time() > self.code_until:
            self.code = None
            raise ToolError("There is no pairing code right now. In Atlas on your computer, open Settings → Phone and "
                            "devices and press Pair a device.")
        if not hmac.compare_digest(str(code).strip(), self.code):
            self.tries += 1
            if self.tries >= MAX_TRIES:
                self.code = None
                raise ToolError("Too many wrong codes: that code no longer works. Make a new one on your computer.")
            raise ToolError("That code is not right.")
        self.code = None  # used once
        token = secrets.token_urlsafe(32)
        d = {"id": uuid.uuid4().hex[:12], "name": " ".join(str(name).split())[:60] or "My phone",
             "kind": kind if kind in KINDS else "phone", "created": time.time(), "last_seen": time.time(),
             "can_approve": False, "can_view_screen": False, "token_hash": _hash(token)}
        items = self._load()
        items.append(d)
        self._save(items)
        return self.public(d), token

    def check(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        h = _hash(token)
        items = self._load()
        for d in items:
            if hmac.compare_digest(d["token_hash"], h):
                if time.time() - d.get("last_seen", 0) > 60:  # not a write on every request
                    d["last_seen"] = time.time()
                    self._save(items)
                return self.public(d)
        return None

    def update(self, did: str, **flags: bool) -> dict[str, Any]:
        items = self._load()
        for d in items:
            if d["id"] == did:
                for k in ("can_approve", "can_view_screen"):
                    if k in flags and flags[k] is not None:
                        d[k] = bool(flags[k])
                self._save(items)
                return self.public(d)
        raise KeyError(did)

    def remove(self, did: str) -> None:
        items = self._load()
        left = [d for d in items if d["id"] != did]
        if len(left) == len(items):
            raise KeyError(did)
        self._save(left)
