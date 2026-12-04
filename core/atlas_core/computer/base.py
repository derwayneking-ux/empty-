"""Platform-neutral types for computer control.

Coordinates: every x/y in this package is in *desktop* coordinates (the virtual desktop
spanning all monitors, as the OS input APIs use them). Screenshots record the region they
cover and the scale between image pixels and desktop units, so a point found in an image
is converted with `Screenshot.to_desktop()` rather than assumed to be identical.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


class ComputerError(Exception):
    """An action could not be performed. The message is shown to the model and the user."""


class Unsupported(ComputerError):
    """The current platform or session has no adapter for this capability."""


@dataclass
class Monitor:
    index: int
    x: int
    y: int
    width: int
    height: int
    primary: bool = False
    scale: float = 1.0


@dataclass
class Window:
    id: str
    title: str
    pid: int | None
    app: str  # process name, e.g. "gedit"
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0
    focused: bool = False

    def contains(self, x: int, y: int) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Element:
    """One accessible UI element. `ref` is stable only until the UI changes."""

    ref: str
    role: str
    name: str
    depth: int = 0
    states: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    text: str | None = None
    value: Any = None
    bounds: list[int] | None = None  # desktop x, y, w, h

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Element":
        return cls(
            ref=d["ref"], role=d.get("role", ""), name=d.get("name", ""), depth=d.get("depth", 0),
            states=d.get("states") or [], actions=d.get("actions") or [], text=d.get("text"),
            value=d.get("value"), bounds=d.get("bounds"),
        )

    @property
    def pid(self) -> int:
        return int(self.ref.split(":", 1)[0])

    def center(self) -> tuple[int, int] | None:
        if not self.bounds or self.bounds[2] <= 0 or self.bounds[3] <= 0:
            return None
        x, y, w, h = self.bounds
        return x + w // 2, y + h // 2

    def line(self) -> str:
        bits = [f"[{self.ref}]", self.role]
        if self.name:
            bits.append(repr(self.name))
        if self.text and self.text != self.name:
            bits.append(f"text={self.text[:80]!r}")
        if self.value is not None:
            bits.append(f"value={self.value}")
        st = [s for s in self.states if s in ("focused", "checked", "selected", "pressed", "editable")]
        if st:
            bits.append("(" + ",".join(st) + ")")
        if "enabled" not in self.states and "sensitive" not in self.states and self.states:
            bits.append("(disabled)")
        return "  " * self.depth + " ".join(bits)


@dataclass
class Screenshot:
    png: bytes
    region: tuple[int, int, int, int]  # desktop x, y, w, h covered
    width: int  # image pixels
    height: int

    def to_desktop(self, px: float, py: float) -> tuple[int, int]:
        """Convert an image pixel to desktop coordinates (handles HiDPI scaling)."""
        rx, ry, rw, rh = self.region
        return round(rx + px * rw / self.width), round(ry + py * rh / self.height)


@dataclass
class Capabilities:
    platform: str
    backend: str
    display: bool = False
    accessibility: bool = False
    input: bool = False
    screenshots: bool = False
    windows: bool = False
    clipboard: bool = False
    problems: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Backend(Protocol):
    """Low-level, synchronous platform adapter. The controller adds verification on top."""

    name: str

    def capabilities(self) -> Capabilities: ...
    def monitors(self) -> list[Monitor]: ...
    def windows(self) -> list[Window]: ...
    def focused_window(self) -> Window | None: ...
    def focus_window(self, window_id: str) -> None: ...
    def launch(self, argv: list[str]) -> int: ...
    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> Screenshot: ...
    def cursor(self) -> tuple[int, int]: ...
    # accessibility
    def ax_tree(self, pid: int | None = None, max_nodes: int = 300) -> tuple[list[Element], bool]: ...
    def ax_read(self, ref: str) -> Element: ...
    def ax_action(self, ref: str, action: str | None, expect_role: str | None, expect_name: str | None) -> str: ...
    def ax_set_text(self, ref: str, text: str, expect_role: str | None, expect_name: str | None) -> None: ...
    def ax_focus(self, ref: str) -> None: ...
    # raw input
    def move(self, x: int, y: int) -> None: ...
    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None: ...
    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None: ...
    def scroll(self, x: int, y: int, dx: int, dy: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def key(self, combo: str) -> None: ...
    def clipboard_get(self) -> str: ...
    def clipboard_set(self, text: str) -> None: ...
    def window_state(self, window_id: str, state: str) -> None: ...  # minimize | maximize | restore | close
    def window_move(self, window_id: str, x: int, y: int, width: int, height: int) -> None: ...
    def open_path(self, target: str) -> int | None: ...  # a file, folder or web link, with its default app
