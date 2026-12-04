"""Phone lines: what carries the call. The conversation engine never talks to a line directly; the desk does.

A real provider (for example a cloud number whose media stream reaches Atlas) implements the same four calls:
``say`` plays words to the caller, ``transfer`` rings the person's own phone and bridges the call, ``hang_up``
ends it, and ``describe`` says what kind of line it is. Speech recognition of the caller would run where the
audio arrives and feed ``CallDesk.turn`` exactly like the app does today.
"""

from __future__ import annotations

import time
from typing import Any, Protocol


class CallLine(Protocol):
    kind: str

    def say(self, text: str) -> None: ...
    def transfer(self) -> dict[str, Any]: ...
    def hang_up(self) -> None: ...
    def describe(self) -> dict[str, Any]: ...


class SimulatedLine:
    """A pretend phone line for practice. The app plays Atlas's words aloud and records the caller from the microphone,
    so nothing reaches a telephone network and nothing costs money beyond the speech and model calls Atlas already makes."""

    kind = "simulated"

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.open = True

    def say(self, text: str) -> None:
        self.events.append({"at": time.time(), "type": "say", "text": text})

    def transfer(self) -> dict[str, Any]:
        self.events.append({"at": time.time(), "type": "transfer"})
        return {"ok": True, "note": "In the simulation you are now on the line yourself. A real line would ring your phone here."}

    def hang_up(self) -> None:
        self.open = False
        self.events.append({"at": time.time(), "type": "hang_up"})

    def describe(self) -> dict[str, Any]:
        return {"kind": self.kind, "real": False, "label": "Practice call (no phone network)"}
