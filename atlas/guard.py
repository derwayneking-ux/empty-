"""The independent watchdog: a separate small process that reads Atlas's activity log as it is written and stops
everything (the same Stop everything as the button) when the AI does something no person would want done in bulk:

- tools running in a runaway loop (40 in a minute);
- several messages sent in a short time (5 emails or calls in 10 minutes);
- many files moved or changed back (25 in 5 minutes);
- the AI pushing on after you said no (5 refusals in 2 minutes);
- program installs piling up (3 in an hour).

It runs outside Atlas, so a confused or manipulated AI cannot stop it or talk it round: no tool reaches it, it reads
only the log Atlas itself writes, and it stops Atlas with a key only the two of them know. It ends when Atlas ends.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

SENDING = {"email_send", "call_start"}
CHANGING = {"files_move", "undo_last", "calendar_remove", "trigger_remove", "local_model_remove"}


@dataclass
class Rule:
    why: str
    limit: int
    seconds: float
    match: Callable[[str, dict], bool]
    seen: deque = field(default_factory=deque)

    def feed(self, at: float, action: str, detail: dict) -> bool:
        if not self.match(action, detail):
            return False
        self.seen.append(at)
        while self.seen and at - self.seen[0] > self.seconds:
            self.seen.popleft()
        return len(self.seen) >= self.limit


def _tool(names: set[str] | None = None):
    return lambda action, d: action == "tool.run" and (names is None or d.get("tool") in names)


def rules() -> list[Rule]:
    return [
        Rule("tools ran in a runaway loop (40 in a minute)", 40, 60, _tool()),
        Rule("several messages were being sent at once (5 in 10 minutes)", 5, 600, _tool(SENDING)),
        Rule("many files were being moved or changed back (25 in 5 minutes)", 25, 300, _tool(CHANGING)),
        Rule("the AI kept asking after you said no (5 refusals in 2 minutes)", 5, 120,
             lambda action, d: action == "approval.denied"),
        Rule("program installs were piling up (3 in an hour)", 3, 3600, _tool({"software_install"})),
    ]


class Guard:
    def __init__(self, log: Path, stop: Callable[[str], None]):
        self.log, self.stop, self.pos, self.rules = log, stop, 0, rules()
        try:
            self.pos = log.stat().st_size  # only what happens from now on
        except OSError:
            self.pos = 0

    def check(self) -> str | None:
        """Read what was added to the log; the reason when a rule is broken (and Atlas was told to stop)."""
        try:
            size = self.log.stat().st_size
        except OSError:
            return None
        if size < self.pos:  # Atlas trimmed its log: start again from the top
            self.pos = 0
        if size == self.pos:
            return None
        with open(self.log, "rb") as f:
            f.seek(self.pos)
            chunk = f.read(size - self.pos)
        self.pos += chunk.rfind(b"\n") + 1  # a half-written line is read next time
        for raw in chunk[: chunk.rfind(b"\n") + 1].splitlines():
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            action, detail, at = e.get("action", ""), e.get("detail") or {}, float(e.get("at") or time.time())
            if action == "stop.unlocked":  # the person looked and unlocked: start counting afresh
                self.rules = rules()
                continue
            for r in self.rules:
                if r.feed(at, action, detail):
                    self.rules = rules()
                    self.stop(r.why)
                    return r.why
        return None


def stop_through_atlas(port: int, token: str) -> Callable[[str], None]:
    def stop(why: str) -> None:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/guard/stop", data=json.dumps({"why": why}).encode(),
                                     method="POST", headers={"content-type": "application/json",
                                                             "x-atlas-client": "1", "x-atlas-guard": token})
        try:
            urllib.request.urlopen(req, timeout=10).close()
        except OSError:
            pass
    return stop


def run(parent: int, port: int, log: Path, token: str, every: float = 1.0) -> None:
    """The watchdog's own loop, in its own process; it ends when Atlas (the parent) ends."""
    import psutil

    g = Guard(log, stop_through_atlas(port, token))
    while psutil.pid_exists(parent):
        g.check()
        time.sleep(every)


def start(port: int, data: Path) -> str:
    """Start the watchdog next to Atlas; returns the key it stops Atlas with."""
    import secrets
    import subprocess
    import sys

    token = secrets.token_urlsafe(24)
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "atlas"]
    subprocess.Popen(me + ["--guard", str(os.getpid()), str(port)], env={**os.environ, "ATLAS_GUARD_TOKEN": token},
                     close_fds=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return token
