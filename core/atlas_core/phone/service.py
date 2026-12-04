"""Phone calls through Microsoft Phone Link: one state machine for calls you make and calls you get.

Outgoing call, step by step (each step is shown to the person exactly as it is):

    awaiting_approval  Atlas found the contact and the number and shows them on a card. Nothing is dialled.
    handing_off        The person pressed Call. Atlas gave the number to Phone Link (a tel: link).
    calling            Phone Link shows the call with an End call button: the phone is dialling or ringing.
    connected          Phone Link shows a running timer: the other side picked up.
    ended / failed     The call window closed (and why, as far as Atlas can tell), or Phone Link never showed it.

The approval is enforced here, not only in the app: a call can only be dialled through confirm() with the id
of a card the person saw, each card dials at most once, and only one call can be live at a time.

Incoming calls: ringing -> answered (the person said answer) -> connected -> ended, or declined, or
"stopped ringing" (missed, or answered on the phone itself; Phone Link doesn't say which).

Atlas never hears or speaks on these calls; see AUDIO.
"""

from __future__ import annotations

import secrets
import threading
import time
from functools import wraps
from dataclasses import dataclass, field
from typing import Any, Callable

from .driver import Driver, Snapshot
from .numbers import NumberError, normalise, pretty, same

AUDIO = {
    "atlas_can_hear": False,
    "atlas_can_speak": False,
    "why": ("Phone Link carries the call's sound over Bluetooth between your phone and this PC's speaker and microphone. "
            "It offers no way for another app to listen or talk on the call, so Atlas can't hear or speak on it. "
            "You talk yourself. While a call is on, Atlas stops listening and stays quiet so it doesn't talk over you "
            "or send your conversation anywhere."),
    "alternatives": ("To practise how Atlas would answer calls, use Call practice (simulated, nothing is dialled). "
                     "Having Atlas itself speak on real calls needs either a virtual audio cable on this PC (free, but untested and "
                     "it would carry your call audio) or a cloud phone number (paid, parked)."),
}

APPROVAL_TTL = 120.0
HANDOFF_TIMEOUT = 15.0
HANGUP_TIMEOUT = 6.0
QUICK_FAIL = 3.0
EMERGENCY_SHORT = {"911", "999", "112", "990", "811", "511", "211", "000", "110", "119", "100", "101", "102", "108"}


def locked(fn):
    """The watch thread and requests both move calls on; one at a time."""
    @wraps(fn)
    def run(self, *a, **k):
        with self._lock:
            return fn(self, *a, **k)
    return run


class PhoneError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Call:
    id: str
    direction: str  # "out" | "in"
    number: str
    name: str
    state: str
    created: float
    events: list[dict[str, Any]] = field(default_factory=list)
    reason: str = ""
    connected_at: float | None = None
    ended_at: float | None = None
    handed_at: float | None = None
    hangup_at: float | None = None
    pressed_call: bool = False
    known: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def live(self) -> bool:
        return self.state in ("handing_off", "calling", "connected", "ringing", "answering")

    def public(self, clock: float) -> dict[str, Any]:
        dur = None
        if self.connected_at:
            dur = round((self.ended_at or clock) - self.connected_at)
        return {"id": self.id, "direction": self.direction, "number": self.number, "display": pretty(self.number) or self.number,
                "name": self.name, "known": self.known, "state": self.state, "reason": self.reason, "live": self.live,
                "connected_seconds": dur, "warnings": self.warnings, "events": self.events[-20:],
                "expires_in": max(0, round(self.created + APPROVAL_TTL - clock)) if self.state == "awaiting_approval" else None}


class PhoneService:
    def __init__(self, driver: Driver | None, contacts: Any, settings: Any, *, clock: Callable[[], float] = time.time,
                 on_event: Callable[[str, dict[str, Any]], Any] | None = None, emergency: Callable[[], list[str]] | None = None):
        self.driver = driver
        self.contacts = contacts
        self.s = settings
        self.clock = clock
        self.on_event = on_event
        self.emergency = emergency or (lambda: [])
        self.calls: dict[str, Call] = {}
        self.order: list[str] = []
        self.last: Snapshot = Snapshot("none")
        self.error = ""
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ status
    @property
    def available(self) -> bool:
        return self.driver is not None

    @property
    def simulated(self) -> bool:
        return bool(self.driver and getattr(self.driver, "simulated", False))

    def status(self) -> dict[str, Any]:
        if not self.driver:
            return {"available": False, "simulated": False, "route": "Microsoft Phone Link",
                    "why": "Phone calls go through Phone Link, which needs Windows. Nothing here can dial.", "audio": AUDIO}
        try:
            probe = self.driver.probe()
        except Exception as exc:  # noqa: BLE001
            probe = {"error": f"{type(exc).__name__}: {exc}"[:200]}
        checks = []
        if probe.get("installed") is False:
            checks.append("Phone Link isn't installed. Get it from the Microsoft Store, open it and link your phone.")
        if probe.get("bluetooth") == "off":
            checks.append("Bluetooth is off on this PC. Phone Link calls need it on, on the PC and on the phone.")
        if probe.get("bluetooth") == "none":
            checks.append("This PC has no Bluetooth radio, so Phone Link can't carry calls.")
        th = probe.get("tel_handler") or {}
        if th.get("note"):
            checks.append(th["note"])
        if probe.get("running") is False:
            checks.append("Phone Link isn't running. Atlas opens it when you call, but incoming calls only show while it runs.")
        live = self.live_call()
        return {"available": True, "simulated": self.simulated, "route": "Microsoft Phone Link", "probe": probe,
                "checks": checks, "ready": not [c for c in checks if "isn't installed" in c or "Bluetooth is off" in c or "no Bluetooth" in c],
                "linked": "unknown until a call is tried: Phone Link doesn't tell other apps whether a phone is linked",
                "phone_link_shows": self.last.public(), "live": live.public(self.clock()) if live else None,
                "error": self.error, "audio": AUDIO, "country": getattr(self.s, "country", "")}

    def live_call(self) -> Call | None:
        return next((self.calls[i] for i in reversed(self.order) if self.calls[i].live), None)

    def history(self, n: int = 20) -> list[dict[str, Any]]:
        now = self.clock()
        return [self.calls[i].public(now) for i in reversed(self.order[-n:])]

    def get(self, cid: str) -> Call:
        c = self.calls.get(cid)
        if not c:
            raise PhoneError("No such call.", 404)
        return c

    # ------------------------------------------------------------------ helpers
    def _add(self, c: Call) -> Call:
        self.calls[c.id] = c
        self.order.append(c.id)
        if len(self.order) > 100:
            old = self.order.pop(0)
            self.calls.pop(old, None)
        return c

    def _event(self, c: Call, state: str, note: str = "") -> None:
        if c.state == state and not note:
            return
        c.state = state
        c.events.append({"at": self.clock(), "state": state, "note": note})
        if note:
            c.reason = note
        if state in ("ended", "failed", "declined", "stopped_ringing", "cancelled", "expired"):
            c.ended_at = c.ended_at or self.clock()
        if self.on_event:
            try:
                self.on_event(state, c.public(self.clock()))
            except Exception:  # noqa: BLE001 - a notice failing must never break the call
                pass

    def _number(self, raw: str) -> str:
        country = getattr(self.s, "country", "")
        override = getattr(self.s, "call_country_code", "")
        digits = "".join(ch for ch in raw or "" if ch.isdigit())
        if digits in EMERGENCY_SHORT or digits in {"".join(x for x in n if x.isdigit()) for n in self.emergency()}:
            raise PhoneError("That's an emergency number. Atlas never dials emergency services, and Phone Link isn't meant for "
                             "emergency calls: dial it on your phone directly.", 400)
        try:
            return normalise(raw, country, override)
        except NumberError as exc:
            raise PhoneError(str(exc)) from exc

    def recognise(self, caller: str, number: str = "") -> dict[str, Any] | None:
        """A Phone Link caller (a name, or a number) matched to the phone book."""
        for r in self.contacts.all():
            if (caller and r["name"].lower() == caller.lower()) or any(n and same(n, r["number"]) for n in (number, caller)):
                return r
        return None

    # ------------------------------------------------------------------ outgoing
    @locked
    def prepare(self, *, contact: str = "", number: str = "") -> dict[str, Any]:
        """Step 1: find who and which number. Nothing is dialled."""
        who: dict[str, Any] | None = None
        warnings: list[str] = []
        if contact and not number:
            m = self.contacts.match(contact)
            if m["status"] == "none":
                raise PhoneError(f"There's no contact called {contact!r}. Say \"save {contact} as\" and the number first.", 404)
            if m["status"] == "ambiguous":
                names = ", ".join(f"{r['name']} ({pretty(r['number']) or r['number']})" for r in m["candidates"][:5])
                raise PhoneError(f"More than one contact matches {contact!r}: {names}. Say the full name.", 409)
            who = m["contact"]
            if not who.get("number"):
                raise PhoneError(f"{who['name']} has no phone number saved.", 400)
            number = who["number"]
        e164 = self._number(number)
        if not who:
            who = self.recognise("", e164)
            if not who:
                warnings.append("This number isn't in your contacts.")
        if not self.driver:
            raise PhoneError("Phone calls go through Microsoft Phone Link on Windows, which isn't available here.", 409)
        now = self.clock()
        for c in self.calls.values():
            if c.state == "awaiting_approval" and now - c.created > APPROVAL_TTL:
                self._event(c, "expired", "Not confirmed within 2 minutes, so nothing was dialled.")
        c = self._add(Call(f"pc_{secrets.token_hex(6)}", "out", e164, (who or {}).get("name", ""), "awaiting_approval", now,
                           known=bool(who), warnings=warnings))
        c.events.append({"at": now, "state": "awaiting_approval", "note": ""})
        return c.public(now)

    @locked
    def confirm(self, cid: str) -> dict[str, Any]:
        """Step 2, only from the person's press on the card: hand the number to Phone Link. Each card dials once."""
        c = self.get(cid)
        now = self.clock()
        if c.direction != "out":
            raise PhoneError("That isn't a call you're making.", 409)
        if c.state != "awaiting_approval":
            return c.public(now)  # a second press (or a retried request) never dials again
        if now - c.created > APPROVAL_TTL:
            self._event(c, "expired", "Not confirmed within 2 minutes, so nothing was dialled. Start the call again.")
            raise PhoneError(c.reason, 410)
        other = self.live_call()
        if other and other.id != c.id:
            raise PhoneError(f"A call is already on ({other.name or pretty(other.number)}). End it before starting another.", 409)
        self.tick()
        if self.last.kind in ("outgoing", "active", "incoming"):
            raise PhoneError("Phone Link already shows a call. Finish it first.", 409)
        self._event(c, "handing_off", "Handed to Phone Link.")
        c.handed_at = now
        try:
            self.driver.open_number(c.number)  # type: ignore[union-attr]
        except OSError as exc:
            self._event(c, "failed", f"Windows couldn't open Phone Link for the number: {exc}.")
            raise PhoneError(c.reason, 502) from exc
        self.tick()
        if c.pressed_call:
            self.tick()  # Atlas pressed Phone Link's Call button: look again
        return c.public(self.clock())

    @locked
    def cancel(self, cid: str) -> dict[str, Any]:
        c = self.get(cid)
        if c.state == "awaiting_approval":
            self._event(c, "cancelled", "Cancelled before dialling.")
        return c.public(self.clock())

    @locked
    def hang_up(self, cid: str) -> dict[str, Any]:
        c = self.get(cid)
        if not c.live:
            return c.public(self.clock())
        snap = self.tick()
        press = snap.buttons.get("end") if snap.kind in ("outgoing", "active") else None
        if not press:
            raise PhoneError("Phone Link isn't showing an End call button right now, so Atlas didn't press anything. "
                             "End the call on Phone Link or on your phone.", 409)
        press()
        c.hangup_at = self.clock()
        c.events.append({"at": c.hangup_at, "state": c.state, "note": "You pressed End."})
        self.tick()
        return c.public(self.clock())

    # ------------------------------------------------------------------ incoming
    @locked
    def answer(self, action: str) -> dict[str, Any]:
        """Press Phone Link's Accept or Decline. Only when the person pressed the button or said so."""
        snap = self.tick()
        if snap.kind != "incoming":
            raise PhoneError("No call is ringing in Phone Link right now.", 409)
        role = "accept" if action == "answer" else "decline"
        press = snap.buttons.get(role)
        c = self._ringing_call()
        if press is None:
            raise PhoneError(f"Phone Link's {'Accept' if role == 'accept' else 'Decline'} button wasn't found, so Atlas didn't press anything.", 409)
        press()
        if c:
            if role == "accept":
                self._event(c, "answering", "You answered on the PC.")
            else:
                self._event(c, "declined", "You declined.")
        self.tick()
        return (c.public(self.clock()) if c else {"state": "unknown"}) | {"caller": snap.caller}

    def _ringing_call(self) -> Call | None:
        return next((self.calls[i] for i in reversed(self.order) if self.calls[i].direction == "in" and self.calls[i].state == "ringing"), None)

    # ------------------------------------------------------------------ the watch
    @locked
    def tick(self) -> Snapshot:
        """One look at Phone Link, and every live call moves on from what it shows. Safe to call any time."""
        if not self.driver:
            return Snapshot("none")
        try:
            snap = self.driver.snapshot()
            self.error = ""
        except Exception as exc:  # noqa: BLE001 - Phone Link windows can vanish mid-read
            self.error = f"{type(exc).__name__}: {exc}"[:200]
            return self.last
        self.last = snap
        now = self.clock()
        for cid in list(self.order):
            c = self.calls[cid]
            if c.direction == "out":
                self._step_out(c, snap, now)
            else:
                self._step_in(c, snap, now)
        if snap.kind == "incoming" and not self._ringing_call() and not any(
                self.calls[i].direction == "in" and self.calls[i].state in ("answering", "connected") for i in self.order):
            who = self.recognise(snap.caller, snap.number)
            c = self._add(Call(f"pc_{secrets.token_hex(6)}", "in", snap.number or (who or {}).get("number", ""),
                               (who or {}).get("name") or snap.caller, "", now, known=bool(who)))
            self._event(c, "ringing", "")
        return snap

    def _step_out(self, c: Call, snap: Snapshot, now: float) -> None:
        if c.state == "awaiting_approval" and now - c.created > APPROVAL_TTL:
            self._event(c, "expired", "Not confirmed within 2 minutes, so nothing was dialled.")
            return
        if c.state == "handing_off":
            if snap.kind == "dialer" and same(snap.number, c.number) and not c.pressed_call:
                c.pressed_call = True
                snap.buttons["call"]()
                c.events.append({"at": now, "state": c.state, "note": "Phone Link filled in the number; Atlas pressed its Call button."})
            elif snap.kind in ("outgoing", "active"):
                self._event(c, "connected" if snap.kind == "active" else "calling", "")
                if snap.kind == "active":
                    c.connected_at = now
            elif now - (c.handed_at or now) > HANDOFF_TIMEOUT:
                self._event(c, "failed", self._why_no_call())
        elif c.state == "calling":
            if snap.kind == "active":
                c.connected_at = now
                self._event(c, "connected", "")
            elif snap.kind not in ("outgoing",):
                quick = now - (c.handed_at or now) < QUICK_FAIL + 2
                if c.hangup_at:
                    self._event(c, "ended", "You ended it before it was answered.")
                elif quick:
                    self._event(c, "failed", "The call ended at once: the line may be busy, the number refused, or the phone has no signal.")
                else:
                    self._event(c, "ended", "It stopped before anyone answered (no answer, declined, or moved to your phone). Atlas can't tell which.")
        elif c.state == "connected":
            if snap.kind not in ("active", "outgoing"):
                self._event(c, "ended", "You ended the call." if c.hangup_at else
                            "The call ended (they hung up, the line dropped, or it moved to your phone).")
        if c.live and c.hangup_at and now - c.hangup_at > HANGUP_TIMEOUT and snap.kind in ("outgoing", "active"):
            c.events.append({"at": now, "state": c.state, "note": "Atlas pressed End, but Phone Link still shows the call. End it on the phone."})
            c.hangup_at = now  # say it once per timeout

    def _step_in(self, c: Call, snap: Snapshot, now: float) -> None:
        if c.state == "ringing" and snap.kind != "incoming":
            self._event(c, "stopped_ringing", "It stopped ringing: missed, or answered on the phone itself.")
        elif c.state == "answering":
            if snap.kind == "active":
                c.connected_at = now
                self._event(c, "connected", "")
            elif snap.kind not in ("outgoing", "incoming") and c.events and now - c.events[-1]["at"] > HANDOFF_TIMEOUT:
                self._event(c, "ended", "Phone Link never showed the call as connected.")
        elif c.state == "connected" and snap.kind not in ("active", "outgoing"):
            self._event(c, "ended", "You ended the call." if c.hangup_at else "The call ended.")

    def _why_no_call(self) -> str:
        base = "Phone Link didn't show a call within 15 seconds, so nothing was dialled (as far as Atlas can see)."
        try:
            p = self.driver.probe() if self.driver else {}
        except Exception:  # noqa: BLE001
            p = {}
        hints = []
        th = p.get("tel_handler") or {}
        if th.get("note"):
            hints.append(th["note"])
        if p.get("bluetooth") in ("off", "none"):
            hints.append("Bluetooth is off.")
        hints.append("Check that Phone Link shows your phone as connected, and that Calls is set up there.")
        return base + " " + " ".join(hints)
