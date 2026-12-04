"""A simulated Phone Link, for tests and for trying the call flow without a phone. Never used for real calls.

It produces the same kind of window contents (buttons and texts) the real Phone Link shows, so the real
classify() code and the real call state machine run against it. The far end is scripted per number:

    answer:3     answers after 3 seconds, then stays on until someone hangs up
    answer:2:6   answers after 2 seconds, hangs up 6 seconds later
    busy         rings, then the call fails at once (Phone Link closes the call window)
    noanswer:20  rings for 20 seconds, then gives up
    decline:2    the other side declines after 2 seconds

Faults can be switched on to test recovery: "unlinked" (Phone Link never shows the call), "fill_only"
(a tel: link only fills the dialer, Atlas must press Call), "renamed" (the End button has an unknown name).
"""

from __future__ import annotations

import time
from typing import Any, Callable

from .driver import Control, Snapshot, classify


class SimPhoneLink:
    simulated = True

    def __init__(self, clock: Callable[[], float] = time.monotonic, behaviour: dict[str, str] | None = None,
                 default: str = "answer:2", faults: set[str] | None = None):
        self.clock = clock
        self.behaviour = behaviour or {}
        self.default = default
        self.faults = set(faults or ())
        self.opened: list[str] = []
        self.pressed: list[str] = []
        self.call: dict[str, Any] | None = None  # the call in the simulated call window
        self.dialer: str | None = None
        self.incoming: str | None = None

    # -- what the person or the far end does ---------------------------------------
    def ring(self, caller: str) -> None:
        self.incoming = caller

    def stop_ringing(self) -> None:
        self.incoming = None

    def far_end_hangs_up(self) -> None:
        self.call = None

    # -- the driver interface --------------------------------------------------------
    def open_number(self, e164: str) -> None:
        self.opened.append(e164)
        if "unlinked" in self.faults:
            return
        if "fill_only" in self.faults:
            self.dialer = e164
            return
        self._start(e164)

    def _start(self, e164: str) -> None:
        script = self.behaviour.get(e164, self.default).split(":")
        self.call = {"number": e164, "script": script, "start": self.clock(), "answered_at": None}
        self.dialer = None

    def _advance(self) -> None:
        c = self.call
        if not c:
            return
        kind, *args = c["script"]
        t = self.clock() - c["start"]
        if kind == "answer":
            after = float(args[0]) if args else 2
            if c["answered_at"] is None and t >= after:
                c["answered_at"] = c["start"] + after
            if len(args) > 1 and c["answered_at"] is not None and self.clock() - c["answered_at"] >= float(args[1]):
                self.call = None
        elif kind == "busy" and t >= 0.5:
            self.call = None
        elif kind == "noanswer" and t >= float(args[0] if args else 30):
            self.call = None
        elif kind == "decline" and t >= float(args[0] if args else 2):
            self.call = None

    def _press(self, what: str) -> None:
        self.pressed.append(what)
        if what == "call" and self.dialer:
            self._start(self.dialer)
        elif what == "end":
            self.call = None
        elif what in ("accept", "decline") and self.incoming:
            caller, self.incoming = self.incoming, None
            if what == "accept":
                self.call = {"number": caller, "script": ["answer", "0"], "start": self.clock(), "answered_at": self.clock(), "caller": caller}

    def windows(self) -> list[list[Control]]:
        self._advance()
        wins: list[list[Control]] = [[Control("text", "Phone Link"), Control("button", "Calls"), Control("button", "Messages")]]
        if self.dialer:
            wins[0] += [Control("edit", self.dialer), Control("button", "Call", lambda: self._press("call"))]
        if self.call:
            c = self.call
            end_name = "Finish" if "renamed" in self.faults else "End call"
            w = [Control("text", c.get("caller") or c["number"]), Control("button", "Mute"), Control("button", "Keypad"),
                 Control("button", end_name, lambda: self._press("end"))]
            if c["answered_at"] is not None:
                secs = int(self.clock() - c["answered_at"])
                w.append(Control("text", f"{secs // 60:02d}:{secs % 60:02d}"))
            else:
                w.append(Control("text", "Calling…"))
            wins.append(w)
        if self.incoming:
            wins.append([Control("text", "Incoming call"), Control("text", self.incoming),
                         Control("button", "Accept", lambda: self._press("accept")),
                         Control("button", "Decline", lambda: self._press("decline"))])
        return wins

    def snapshot(self) -> Snapshot:
        return classify(self.windows())

    def dump(self) -> list[list[dict[str, str]]]:
        return [[{"kind": c.kind, "name": c.name} for c in w] for w in self.windows()]

    def probe(self) -> dict[str, Any]:
        return {"platform": "simulated", "installed": True, "running": True,
                "tel_handler": {"progid": "sim", "app": "Phone Link (simulated)", "phone_link": True, "note": ""},
                "bluetooth": "off" if "bluetooth_off" in self.faults else "on"}
