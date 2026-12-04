"""Phone link: open Atlas on a phone or tablet on the same Wi-Fi (or over Tailscale) by scanning a QR code.

Off until the person turns it on in Settings. When on, Atlas listens on a second port (8766 by default). Every request on
that port must carry a device token that the phone got by scanning a one-time pairing code shown on the PC. Phones can
chat, approve, stop, see today and manage to-dos; they can never change settings, keys, updates, pairing or the screen.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import re
import secrets
import socket
import time
from typing import Any

from .db import Database

COOKIE = "atlas_device"
PAIR_TTL = 600.0

# (method, path regex) a paired phone may use. Everything else on the phone port is refused.
REMOTE_ALLOW: list[tuple[str, re.Pattern[str]]] = [
    (m, re.compile(p)) for m, p in [
        ("GET", r"/api/(health|modes|features|runs|approvals|conversations|events|agenda|reminders/due|todos|memories|briefing|"
                r"email/drafts|email/status|creations|listening|calls/status|geo/search|computer/status|browser/status|telemetry|"
                r"prompts)"),
        ("GET", r"/api/runs/[\w-]+"),
        ("GET", r"/api/conversations/[\w-]+/messages"),
        ("GET", r"/api/(calls|reports)/[\w-]+"),
        ("GET", r"/api/creations/[\w-]+/view"),
        ("POST", r"/api/(runs|todos|memories|calendar|calls|creations|emergency-stop|voice/tts|voice/stt|briefing/run|listening)"),
        ("POST", r"/api/runs/[\w-]+/(pause|resume|cancel)"),
        ("GET", r"/api/(phone/status|calls/incoming|phone/calls/[\w-]+)"),
        ("POST", r"/api/phone/calls(/[\w-]+/(confirm|cancel|hangup))?"),
        ("POST", r"/api/calls/incoming/(answer|decline)"),
        ("POST", r"/api/approvals/[\w-]+"),
        ("POST", r"/api/email/drafts/[\w-]+/send"),
        ("POST", r"/api/reports/[\w-]+"),
        ("PATCH", r"/api/todos/[\w-]+"),
        ("DELETE", r"/api/(todos|calendar|memories|email/drafts)/[\w-]+"),
    ]
]


def remote_allowed(method: str, path: str) -> bool:
    if not path.startswith("/api/"):
        return method in ("GET", "HEAD")  # the app's own pages and files
    return any(m == method and rx.fullmatch(path) for m, rx in REMOTE_ALLOW)


def host_ok(host: str) -> bool:
    """The phone reaches Atlas by IP address (or a .local / Tailscale name), never through some other website's name."""
    h = host.strip("[]")
    if h.endswith(".local") or h.endswith(".ts.net") or h in ("localhost",):
        return True
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def lan_ip() -> str | None:
    """The address other devices on this network use for this PC. No packet is sent (UDP connect only picks a route)."""
    with contextlib.suppress(OSError):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1: routing lookup only
            ip = s.getsockname()[0]
            if not ip.startswith("127."):
                return ip
    return None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class PhoneLink:
    def __init__(self, db: Database, settings: Any):
        self.db = db
        self.s = settings
        self.db.execute("""CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, created_at REAL NOT NULL, last_seen REAL)""")
        self._codes: dict[str, float] = {}
        self._server: Any = None
        self._task: asyncio.Task | None = None
        self.error: str | None = None

    # -- pairing ---------------------------------------------------------------
    def new_code(self) -> tuple[str, float]:
        now = time.time()
        self._codes = {c: t for c, t in self._codes.items() if t > now}
        code = secrets.token_urlsafe(12)
        self._codes[code] = now + PAIR_TTL
        return code, now + PAIR_TTL

    def claim(self, code: str, user_agent: str = "") -> str | None:
        exp = self._codes.pop(code or "", None)
        if not exp or exp < time.time():
            return None
        token = secrets.token_urlsafe(32)
        ua = user_agent or ""
        name = "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android phone" if "Android" in ua else "Phone or tablet"
        did = f"dev_{secrets.token_hex(5)}"
        self.db.execute("INSERT INTO devices(id,name,token_hash,created_at,last_seen) VALUES(?,?,?,?,?)",
                        (did, name, _hash(token), time.time(), time.time()))
        return token

    def check(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        d = self.db.query_one("SELECT id, name FROM devices WHERE token_hash=?", (_hash(token),))
        if d:
            self.db.execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), d["id"]))
        return d

    def devices(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT id, name, created_at, last_seen FROM devices ORDER BY created_at DESC")

    def revoke(self, did: str) -> bool:
        return self.db.execute("DELETE FROM devices WHERE id=?", (did,)).rowcount > 0

    def revoke_all(self) -> None:
        self.db.execute("DELETE FROM devices")
        self._codes.clear()

    # -- the second port ---------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def address(self) -> str | None:
        ip = lan_ip()
        return f"http://{ip}:{self.s.phone_port}" if ip else None

    async def start(self, app: Any) -> None:
        if self.running:
            return
        import uvicorn

        class _Quiet(uvicorn.Server):  # the main server owns Ctrl+C; this one must not take the signal handlers
            @contextlib.contextmanager
            def capture_signals(self):  # type: ignore[override]
                yield

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no other program may share the port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", self.s.phone_port))  # noqa: S104 - every request needs a paired device token
        except OSError as exc:
            sock.close()
            self.error = f"Port {self.s.phone_port} is busy ({exc.strerror}). Set ATLAS_PHONE_PORT to another number."
            raise RuntimeError(self.error) from exc
        sock.listen(64)
        sock.setblocking(False)
        self.error = None
        self._server = _Quiet(uvicorn.Config(app, lifespan="off", log_level="warning", log_config=None))
        self._task = asyncio.get_running_loop().create_task(self._server.serve(sockets=[sock]))

    async def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(self._task, 5)
        self._server = self._task = None


UNPAIRED_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pair with {name}</title></head><body style="background:#030914;color:#cfefff;font:17px system-ui;padding:28px;line-height:1.5">
<h2 style="color:#5fe0ff">{name} is not paired with this phone yet</h2>
<p>On your PC, open {name}, go to <b>Settings, Phone link</b>, press <b>Pair a phone</b> and scan the QR code with this phone's camera.</p>
<p style="opacity:.7">{why}</p></body></html>"""
