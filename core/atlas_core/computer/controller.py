"""Computer controller: perception plus actions that are always followed by observation.

Every action follows act -> observe -> verify:
- before acting, the target is pinned (a window id or an accessibility ref) and focus is
  checked so input can't land in the wrong app;
- after acting, the controller re-reads the accessibility tree, the window list and (when
  there is no tree) the pixels, and reports what actually changed, including any new dialog;
- `verified` is True only when the expected state was observed, False when the opposite was
  observed, and None when nothing conclusive could be seen. Nothing is reported as done on
  the strength of the input command returning.
"""

from __future__ import annotations

import asyncio
import re
import os
import hashlib
import platform
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psutil

from ..config import Settings
from .atspi_helper import ROLE_ALIASES
from .apps import AppEntry, AppRegistry, split_command
from .base import Backend, Capabilities, ComputerError, Element, Screenshot, Unsupported, Window

DIALOG_ROLES = {"dialog", "alert", "file chooser", "color chooser", "font chooser"}
MAX_SCREENSHOTS = 200


@dataclass
class ActionResult:
    ok: bool
    verified: bool | None
    summary: str
    changes: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)

    def render(self) -> str:
        v = {True: "VERIFIED", False: "NOT VERIFIED (the expected result was not observed)", None: "UNCONFIRMED (no conclusive change observed)"}[self.verified]
        lines = [f"{self.summary}", f"Verification: {v}"]
        if self.changes:
            lines.append("Observed changes:\n" + "\n".join(f"- {c}" for c in self.changes[:25]))
        return "\n".join(lines)


class UnsupportedBackend:
    """Placeholder for platforms whose adapter hasn't been written. Every call says so."""

    def __init__(self, system: str):
        self.system = system
        self.name = f"{system.lower() or 'unknown'}-unsupported"

    def capabilities(self) -> Capabilities:
        planned = {
            "Darwin": "The macOS adapter (Accessibility API + Quartz events) is not built yet.",
        }.get(self.system, f"No computer-control adapter exists for {self.system}.")
        return Capabilities(platform=self.system.lower(), backend=self.name, problems=[planned])

    def __getattr__(self, item):
        def fail(*a, **k):
            raise Unsupported(self.capabilities().problems[0])
        return fail


def default_backend(settings: Settings) -> Backend:
    system = platform.system()
    if system == "Linux":
        from .linux import LinuxBackend

        return LinuxBackend(settings.atspi_python)
    if system == "Windows":
        from .windows import WindowsBackend

        return WindowsBackend()  # type: ignore[return-value]
    return UnsupportedBackend(system)  # type: ignore[return-value]


def _snapshot(elements: list[Element]) -> dict[str, tuple]:
    return {e.ref: (e.role, e.name, e.text, e.value, tuple(sorted(s for s in e.states if s in ("checked", "selected", "pressed", "focused", "enabled", "sensitive")))) for e in elements}


def _label(t: tuple) -> str:
    role, name, text, value, _ = t
    return f"{role} {name!r}" if name else f"{role} {text[:40]!r}" if text else role


def diff_elements(before: list[Element], after: list[Element]) -> list[str]:
    b, a = _snapshot(before), _snapshot(after)
    changes: list[str] = []
    for ref, t in a.items():
        if ref not in b:
            if t[0] in DIALOG_ROLES:
                changes.append(f"NEW DIALOG appeared: {_label(t)} [{ref}]")
            elif t[1] or t[2]:
                changes.append(f"appeared: {_label(t)} [{ref}]")
            continue
        o = b[ref]
        if o == t:
            continue
        if o[1] != t[1]:
            changes.append(f"{t[0]} name changed {o[1]!r} -> {t[1]!r} [{ref}]")
        if o[2] != t[2]:
            changes.append(f"{_label(t)} text changed {(o[2] or '')[:60]!r} -> {(t[2] or '')[:60]!r} [{ref}]")
        if o[3] != t[3]:
            changes.append(f"{_label(t)} value {o[3]} -> {t[3]} [{ref}]")
        if o[4] != t[4]:
            gained = set(t[4]) - set(o[4])
            lost = set(o[4]) - set(t[4])
            changes.append(f"{_label(t)} state {'+' + ','.join(sorted(gained)) if gained else ''}{' -' + ','.join(sorted(lost)) if lost else ''} [{ref}]")
    gone = [b[r] for r in b if r not in a and (b[r][1] or b[r][2])]
    for t in gone[:5]:
        changes.append(f"disappeared: {_label(t)}")
    return changes


def _window_changes(before: list[Window], after: list[Window]) -> list[str]:
    bids = {w.id: w for w in before}
    aids = {w.id: w for w in after}
    out = [f"NEW WINDOW: {w.title!r} ({w.app}, id {w.id})" for wid, w in aids.items() if wid not in bids]
    out += [f"window closed: {w.title!r} ({w.app})" for wid, w in bids.items() if wid not in aids]
    for wid, w in aids.items():
        if wid in bids and bids[wid].title != w.title:
            out.append(f"window title changed {bids[wid].title!r} -> {w.title!r}")
    bf = next((w for w in before if w.focused), None)
    af = next((w for w in after if w.focused), None)
    if (bf and bf.id) != (af and af.id):
        out.append(f"focus moved to {af.title!r} ({af.app})" if af else "no window has focus now")
    return out


class ComputerController:
    def __init__(self, settings: Settings, backend: Backend | None = None, registry: AppRegistry | None = None):
        self.s = settings
        self.backend: Backend = backend or default_backend(settings)
        self.registry = registry or AppRegistry(settings.app_allowlist)
        self.screens_dir = settings.data_dir / "screens"
        self._caps: Capabilities | None = None
        self.recent: list[dict[str, Any]] = []  # last actions, for the monitoring UI
        self._seen: dict[str, tuple[str, str, tuple[int, ...] | None]] = {}  # ref -> (role, name) when Atlas last looked

    # ------------------------------------------------------------------ plumbing
    async def _call(self, fn, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)

    def capabilities(self, refresh: bool = False) -> Capabilities:
        if self._caps is None or refresh:
            self._caps = self.backend.capabilities()
        return self._caps

    def _record(self, kind: str, summary: str, ok: bool, verified: bool | None) -> None:
        self.recent.append({"ts": time.time(), "kind": kind, "summary": summary, "ok": ok, "verified": verified})
        del self.recent[:-50]

    def save_screenshot(self, shot: Screenshot) -> str:
        self.screens_dir.mkdir(parents=True, exist_ok=True)
        sid = uuid.uuid4().hex
        (self.screens_dir / f"{sid}.png").write_bytes(shot.png)
        files = sorted(self.screens_dir.glob("*.png"), key=lambda p: p.stat().st_mtime)
        for old in files[:-MAX_SCREENSHOTS]:
            old.unlink(missing_ok=True)
        return sid

    def screenshot_path(self, sid: str) -> Path | None:
        if not sid.isalnum() or len(sid) != 32:
            return None
        p = self.screens_dir / f"{sid}.png"
        return p if p.exists() else None

    # ------------------------------------------------------------------ perception
    async def windows(self) -> list[Window]:
        return await self._call(self.backend.windows)

    async def window(self, window_id: str) -> Window:
        for w in await self.windows():
            if w.id == str(window_id):
                return w
        raise ComputerError(f"There is no visible window with id {window_id}. Call computer_observe to list windows.")

    def process_name(self, pid: int | None) -> str:
        own = getattr(self.backend, "process_name", None)  # backends may know better (and test doubles must)
        if own:
            return own(pid)
        try:
            return psutil.Process(pid).name() if pid else ""
        except psutil.Error:
            return ""

    def target_category(self, target: str) -> str:
        """Category of the app a target (window id or element ref) belongs to. Sync: used by risk rules."""
        try:
            if ":" in target:
                pid = int(target.split(":", 1)[0])
            else:
                w = next((w for w in self.backend.windows() if w.id == str(target)), None)
                pid = w.pid if w else None
            return self.registry.category_of_process(self.process_name(pid))
        except Exception:  # noqa: BLE001 — unknown target: treat as unknown, never as safe
            return "unknown"

    def element_role(self, ref: str) -> str | None:
        try:
            return self.backend.ax_read(ref).role
        except Exception:  # noqa: BLE001
            return None

    async def tree(self, pid: int | None, max_nodes: int = 300) -> tuple[list[Element], bool]:
        if not self.capabilities().accessibility:
            return [], False
        try:
            els, trunc = await self._call(self.backend.ax_tree, pid, max_nodes)
        except ComputerError:
            return [], False
        origins = await self._origins()
        if len(self._seen) > 20000:
            self._seen = {}
        for e in els:
            self._seen[e.ref] = _fingerprint(e, origins)
        return els, trunc

    async def observe(self, window_id: str | None = None, screenshot: bool = False, max_nodes: int = 250) -> dict[str, Any]:
        caps = self.capabilities()
        if not caps.display:
            raise Unsupported("; ".join(caps.problems) or "No display.")
        wins = await self.windows()
        focused = next((w for w in wins if w.focused), None) or await self._call(self.backend.focused_window)
        target = next((w for w in wins if w.id == str(window_id)), None) if window_id else focused
        if window_id and not target:
            raise ComputerError(f"No visible window with id {window_id}.")
        elements, truncated = await self.tree(target.pid if target else None, max_nodes) if target else ([], False)
        out: dict[str, Any] = {
            "windows": [w.to_dict() for w in wins],
            "focused": focused.to_dict() if focused else None,
            "target": target.to_dict() if target else None,
            "elements": [e.__dict__ for e in elements],
            "truncated": truncated,
            "monitors": [m.__dict__ for m in await self._call(self.backend.monitors)],
            "cursor": await self._call(self.backend.cursor) if caps.input else None,
        }
        dialogs = [e for e in elements if e.role in DIALOG_ROLES]
        out["dialogs"] = [e.name or e.role for e in dialogs]
        if screenshot:
            region = (target.x, target.y, target.width, target.height) if target else None
            shot = await self._call(self.backend.screenshot, region)
            out["screenshot"] = {"id": self.save_screenshot(shot), "region": shot.region, "width": shot.width, "height": shot.height}
        return out

    async def find(self, query: str = "", role: str | None = None, window_id: str | None = None) -> list[Element]:
        pid = (await self.window(window_id)).pid if window_id else None
        elements, _ = await self.tree(pid, 600)
        q = query.lower()
        role = ROLE_ALIASES.get(role, role) if role else role
        return [e for e in elements if (not role or e.role == role) and (not q or q in e.name.lower() or q in (e.text or "").lower())][:40]

    async def screenshot(self, window_id: str | None = None, monitor: int | None = None, region: list[int] | None = None) -> dict[str, Any]:
        reg: tuple[int, int, int, int] | None = None
        if window_id:
            w = await self.window(window_id)
            reg = (w.x, w.y, w.width, w.height)
        elif monitor is not None:
            mons = await self._call(self.backend.monitors)
            if not 0 <= monitor < len(mons):
                raise ComputerError(f"There is no monitor {monitor}; there are {len(mons)}.")
            m = mons[monitor]
            reg = (m.x, m.y, m.width, m.height)
        elif region:
            if len(region) != 4 or region[2] <= 0 or region[3] <= 0:
                raise ComputerError("region must be [x, y, width, height] with a positive size.")
            reg = tuple(int(v) for v in region)  # type: ignore[assignment]
        shot = await self._call(self.backend.screenshot, reg)
        sid = self.save_screenshot(shot)
        return {"id": sid, "region": list(shot.region), "width": shot.width, "height": shot.height,
                "scale_x": shot.region[2] / shot.width, "scale_y": shot.region[3] / shot.height, "png": shot.png}

    async def ocr(self, window_id: str | None = None) -> dict[str, Any]:
        """Read visible text with Tesseract and return words with *desktop* coordinates."""
        shot_info = await self.screenshot(window_id=window_id)
        try:
            r = await self._call(subprocess.run, ["tesseract", "stdin", "stdout", "tsv"], input=shot_info["png"], capture_output=True, timeout=60)
        except FileNotFoundError:
            raise Unsupported("OCR needs Tesseract (sudo apt install tesseract-ocr).")
        if r.returncode != 0:
            raise ComputerError("OCR failed: " + r.stderr.decode(errors="replace")[:200])
        shot = Screenshot(b"", tuple(shot_info["region"]), shot_info["width"], shot_info["height"])  # type: ignore[arg-type]
        words = []
        for line in r.stdout.decode(errors="replace").splitlines()[1:]:
            cols = line.split("\t")
            if len(cols) < 12 or not cols[11].strip():
                continue
            try:
                conf = float(cols[10])
                left, top, w, h = (int(c) for c in cols[6:10])
            except ValueError:
                continue
            if conf < 40:
                continue
            cx, cy = shot.to_desktop(left + w / 2, top + h / 2)
            words.append({"text": cols[11], "x": cx, "y": cy, "line": f"{cols[2]}.{cols[3]}.{cols[4]}", "conf": round(conf)})
        lines: dict[str, list[str]] = {}
        for wd in words:
            lines.setdefault(wd["line"], []).append(wd["text"])
        return {"screenshot_id": shot_info["id"], "words": words, "text": "\n".join(" ".join(v) for v in lines.values())}

    # ------------------------------------------------------------------ verification helpers
    async def _state(self, pid: int | None, with_pixels: bool, window: Window | None) -> dict[str, Any]:
        elements, _ = await self.tree(pid, 400) if pid else ([], False)
        st: dict[str, Any] = {"elements": elements, "windows": await self.windows()}
        if with_pixels and window:
            try:
                shot = await self._call(self.backend.screenshot, (window.x, window.y, window.width, window.height))
                st["pixels"] = hashlib.sha256(shot.png).hexdigest()
            except ComputerError:
                pass
        return st

    async def _changes(self, before: dict[str, Any], pid: int | None, window: Window | None, settle: float = 1.5) -> tuple[list[str], dict[str, Any]]:
        """Poll until something changes or `settle` seconds pass. UIs update asynchronously."""
        deadline = time.monotonic() + settle
        seen_change = False
        while True:
            await asyncio.sleep(0.15)
            after = await self._state(pid, "pixels" in before, window)
            changes = diff_elements(before["elements"], after["elements"]) + _window_changes(before["windows"], after["windows"])
            if "pixels" in before and "pixels" in after and before["pixels"] != after["pixels"] and not changes:
                changes.append("the window's pixels changed (no accessibility detail available)")
            if changes and not seen_change:
                # Something started to change; give the UI a moment to finish (dialogs close, titles update).
                seen_change = True
                deadline = min(deadline, time.monotonic() + 0.6)
                continue
            if time.monotonic() >= deadline:
                return changes, after

    async def _has_focus(self, window: Window) -> bool:
        f = await self._call(self.backend.focused_window)
        if not f:
            return False
        if f.id == window.id:
            return True
        # Focus can sit on a child X window of the same app. Accept a pid match only when the
        # app has a single window, otherwise a dialog and its parent could be confused.
        same_app = [w for w in await self.windows() if w.pid and w.pid == window.pid]
        return bool(f.pid and f.pid == window.pid and len(same_app) <= 1)

    async def _ensure_focus(self, window: Window) -> None:
        if await self._has_focus(window):
            return
        await self._call(self.backend.focus_window, window.id)
        await asyncio.sleep(0.1)
        if not await self._has_focus(window):
            raise ComputerError(f"Could not give focus to {window.title!r}; input was NOT sent, so it can't land in the wrong app.")

    async def _element(self, ref: str) -> Element:
        """Read the element behind a ref and make sure it is still the one Atlas saw.

        Refs are positions in the tree, so after the app changes its layout the same ref can point at a different
        control. Acting on that would be a silent mis-click, so a changed element is refused and Atlas must look again."""
        if not self.capabilities().accessibility:
            raise Unsupported("Accessibility is unavailable, so element refs can't be used. Use window coordinates instead.")
        el = await self._call(self.backend.ax_read, ref)
        seen = self._seen.get(ref)
        if seen is None:
            raise ComputerError(f"Element {ref} wasn't in the last observation. Observe the window (or use computer_find) first.")
        now = _fingerprint(el, await self._origins())
        if now[:2] != seen[:2]:
            raise ComputerError(f"The UI changed: {ref} was {seen[0]} {seen[1]!r} when observed but is now {el.role} {el.name!r}. "
                                "Nothing was done. Observe again and pick the element afresh.")
        if seen[2] is not None and now[2] is not None and now[2] != seen[2]:
            # Same kind of control, but somewhere else: in a list with several "Delete" buttons, the rows may have
            # shifted and this ref now belongs to another row. Refusing costs one more look; guessing could cost data.
            raise ComputerError(f"The UI changed: {el.role} {el.name!r} at {ref} has moved since Atlas looked "
                                "in its window. Nothing was done. Observe again and pick the element afresh.")
        return el

    async def _origins(self) -> dict[int, tuple[int, int]]:
        """Top-left corner of each app's main window, so moving a whole window doesn't count as its controls moving."""
        out: dict[int, tuple[int, int]] = {}
        try:
            for w in sorted(await self.windows(), key=lambda w: -(w.width * w.height)):
                if w.pid is not None:
                    out.setdefault(w.pid, (w.x, w.y))
        except ComputerError:
            pass
        return out

    async def _window_for_pid(self, pid: int) -> Window | None:
        wins = await self.windows()
        return next((w for w in wins if w.pid == pid and w.focused), None) or next((w for w in wins if w.pid == pid), None)

    def _finish(self, kind: str, res: ActionResult) -> ActionResult:
        self._record(kind, res.summary, res.ok, res.verified)
        return res

    # ------------------------------------------------------------------ actions
    async def launch(self, app: str, args: list[str] | None = None, timeout: float = 12.0) -> ActionResult:
        entry = self.registry.resolve(app)
        if entry is None:
            sugg = self.registry.suggestions(app)
            raise ComputerError(f"No installed application matches {app!r}. Installed apps that might fit: {', '.join(sugg) or 'none found'}.")
        argv = split_command(entry.executable or "") + list(args or [])
        before = await self.windows()
        before_ids = {w.id for w in before}
        started = time.monotonic()
        pid = await self._call(self.backend.launch, argv)
        new: Window | None = None
        while time.monotonic() - started < timeout:
            await asyncio.sleep(0.25)
            wins = await self.windows()
            family = _family(pid)
            cand = [w for w in wins if w.id not in before_ids]
            # Prefer the launched process's own window; a helper window (a console host, a
            # splash) may appear first. Accept a relative's or any new window after a grace period.
            new = next((w for w in cand if w.pid == pid), None)
            if not new and time.monotonic() - started > min(4.0, timeout / 2):
                new = next((w for w in cand if w.pid in family), None) or (cand[0] if cand else None)
            if new:
                break
        if not new:
            alive = _alive(pid)
            msg = (f"Started {entry.name} ({' '.join(argv)}, pid {pid}) but no new window appeared within {timeout:.0f}s."
                   + (" The process is still running; it may be slow or may have reused an existing window." if alive else " The process has exited, so the launch failed."))
            return self._finish("launch", ActionResult(alive, None if alive else False, msg, data={"pid": pid, "app": entry.id}))
        return self._finish("launch", ActionResult(True, True, f"Opened {entry.name}: window {new.title!r} (id {new.id}, pid {new.pid}).",
                                                    [f"NEW WINDOW: {new.title!r}"], {"window": new.to_dict(), "app": entry.id, "pid": pid}))

    async def focus(self, window_id: str) -> ActionResult:
        w = await self.window(window_id)
        await self._call(self.backend.focus_window, w.id)
        await asyncio.sleep(0.1)
        ok = await self._has_focus(w)
        f = await self._call(self.backend.focused_window)
        return self._finish("focus", ActionResult(ok, ok, f"Switched to {w.title!r}." if ok else f"Asked to focus {w.title!r}, but focus is on {f.title if f else 'nothing'!r}.",
                                                   data={"window": w.to_dict()}))

    async def press(self, ref: str, action: str | None = None, expect_name: str | None = None) -> ActionResult:
        el = await self._element(ref)
        if expect_name is not None and el.name != expect_name:
            raise ComputerError(f"Element {ref} is now {el.role} {el.name!r}, not {expect_name!r}. Observe again.")
        win = await self._window_for_pid(el.pid)
        before = await self._state(el.pid, True, win)
        done = await self._call(self.backend.ax_action, ref, action, el.role, el.name)
        changes, _ = await self._changes(before, el.pid, win)
        return self._finish("press", ActionResult(True, True if changes else None, f"Performed '{done}' on {el.role} {el.name!r}.", changes))

    async def set_text(self, ref: str, text: str) -> ActionResult:
        el = await self._element(ref)
        try:
            await self._call(self.backend.ax_set_text, ref, text, el.role, el.name)
        except ComputerError as exc:
            if "not an editable" not in str(exc):
                raise
            win = await self._window_for_pid(el.pid)
            if not win:
                raise
            await self._ensure_focus(win)
            await self._call(self.backend.ax_focus, ref)
            await self._call(self.backend.key, "ctrl+a")
            await self._call(self.backend.type_text, text)
        await asyncio.sleep(0.15)
        after = await self._call(self.backend.ax_read, ref)
        got = after.text if after.text is not None else after.name
        ok = got == text or (got or "").endswith(text) if len(text) < 400 else (got or "").startswith(text[:300])
        return self._finish("set_text", ActionResult(ok, ok, f"Set the text of {el.role} {el.name!r}. Read back {len(got or '')} chars; {'matches' if ok else 'does NOT match'} what was requested.",
                                                      data={"read_back": (got or "")[:300]}))

    async def _point(self, window: Window, x: int | None, y: int | None, ref: str | None) -> tuple[int, int, str]:
        if ref:
            el = await self._element(ref)
            c = el.center()
            if not c:
                raise ComputerError(f"{el.role} {el.name!r} has no on-screen position.")
            return c[0], c[1], f"{el.role} {el.name!r}"
        if x is None or y is None:
            raise ComputerError("Give x and y (relative to the window's top-left corner) or an element ref.")
        ax, ay = window.x + int(x), window.y + int(y)
        if not window.contains(ax, ay):
            raise ComputerError(f"Point ({x}, {y}) is outside {window.title!r} ({window.width}x{window.height}). Coordinates are relative to the window.")
        return ax, ay, f"({x}, {y}) in {window.title!r}"

    async def click(self, window_id: str, x: int | None = None, y: int | None = None, ref: str | None = None,
                    button: str = "left", count: int = 1) -> ActionResult:
        w = await self.window(window_id)
        px, py, what = await self._point(w, x, y, ref)
        await self._ensure_focus(w)
        before = await self._state(w.pid, True, w)
        await self._call(self.backend.click, px, py, button, max(1, min(int(count), 3)))
        changes, _ = await self._changes(before, w.pid, w)
        kind = {1: "Clicked", 2: "Double-clicked", 3: "Triple-clicked"}[max(1, min(int(count), 3))]
        if button == "right":
            kind = "Right-clicked"
        return self._finish("click", ActionResult(True, True if changes else None, f"{kind} {what} at desktop ({px}, {py}).", changes))

    async def drag(self, window_id: str, x1: int, y1: int, x2: int, y2: int) -> ActionResult:
        w = await self.window(window_id)
        a = await self._point(w, x1, y1, None)
        b = await self._point(w, x2, y2, None)
        await self._ensure_focus(w)
        before = await self._state(w.pid, True, w)
        await self._call(self.backend.drag, a[0], a[1], b[0], b[1])
        changes, _ = await self._changes(before, w.pid, w)
        return self._finish("drag", ActionResult(True, True if changes else None, f"Dragged from {a[2]} to ({x2}, {y2}).", changes))

    async def scroll(self, window_id: str, dy: int, dx: int = 0, x: int | None = None, y: int | None = None) -> ActionResult:
        w = await self.window(window_id)
        px, py, _ = await self._point(w, x if x is not None else w.width // 2, y if y is not None else w.height // 2, None)
        await self._ensure_focus(w)
        before = await self._state(w.pid, True, w)
        await self._call(self.backend.scroll, px, py, int(dx), int(dy))
        changes, _ = await self._changes(before, w.pid, w, settle=1.0)
        return self._finish("scroll", ActionResult(True, True if changes else None, f"Scrolled {dy} down / {dx} right in {w.title!r}.", changes))

    async def type_text(self, target: str, text: str) -> ActionResult:
        if ":" in target:  # element ref: focus it first
            el = await self._element(target)
            w = await self._window_for_pid(el.pid)
            if not w:
                raise ComputerError("The element's window is not visible.")
            await self._ensure_focus(w)
            await self._call(self.backend.ax_focus, target)
        else:
            w = await self.window(target)
            await self._ensure_focus(w)
        before = await self._state(w.pid, True, w)
        await self._call(self.backend.type_text, text)
        changes, after = await self._changes(before, w.pid, w)
        seen = any(text[-20:] in (e.text or "") for e in after["elements"]) if text.strip() else None
        verified = True if seen else (None if not after["elements"] else False)
        return self._finish("type", ActionResult(True, verified, f"Typed {len(text)} characters into {w.title!r}." +
                                                 ("" if seen or not after["elements"] else " The typed text was not found in any field afterwards."), changes))

    async def key(self, target: str, combo: str) -> ActionResult:
        w = await self.window(target) if ":" not in target else await self._window_for_pid(int(target.split(":")[0]))
        if not w:
            raise ComputerError("Target window is not visible.")
        await self._ensure_focus(w)
        before = await self._state(w.pid, True, w)
        await self._call(self.backend.key, combo)
        changes, _ = await self._changes(before, w.pid, w)
        return self._finish("key", ActionResult(True, True if changes else None, f"Pressed {combo} in {w.title!r}.", changes))

    async def clipboard_get(self) -> str:
        return await self._call(self.backend.clipboard_get)

    async def clipboard_set(self, text: str) -> ActionResult:
        await self._call(self.backend.clipboard_set, text)
        await asyncio.sleep(0.1)
        got = await self._call(self.backend.clipboard_get)
        ok = got == text
        return self._finish("clipboard", ActionResult(ok, ok, f"Copied {len(text)} characters to the clipboard; read back {'matches' if ok else 'does NOT match'}."))

    async def window_state(self, window_id: str, state: str) -> ActionResult:
        """Minimize, maximize, restore or close a window, then check what actually happened."""
        w = await self.window(window_id)
        w = Window(**w.to_dict())  # a snapshot: compare against how it was before
        await self._call(self.backend.window_state, w.id, state)
        for _ in range(12):
            await asyncio.sleep(0.25)
            now = next((x for x in await self.windows() if x.id == w.id), None)
            if state == "close" and now is None:
                return self._finish("window", ActionResult(True, True, f"Closed {w.title!r}.", [f"WINDOW GONE: {w.title!r}"]))
            if state == "maximize" and now and now.width * now.height > w.width * w.height:
                return self._finish("window", ActionResult(True, True, f"Maximized {w.title!r} to {now.width}x{now.height}.", data={"window": now.to_dict()}))
            if state == "minimize" and (now is None or not now.focused):
                return self._finish("window", ActionResult(True, True, f"Minimized {w.title!r}."))
            if state == "restore" and now and (now.width, now.height) != (w.width, w.height):
                return self._finish("window", ActionResult(True, True, f"Restored {w.title!r} to {now.width}x{now.height}.", data={"window": now.to_dict()}))
        if state == "close":
            dialogs = [x.title for x in await self.windows() if x.pid == w.pid and x.id != w.id]
            why = f" It is asking something first: {', '.join(repr(d) for d in dialogs)}." if dialogs else " It may be asking to save; observe it."
            return self._finish("window", ActionResult(False, False, f"Asked {w.title!r} to close, but it is still open.{why}"))
        return self._finish("window", ActionResult(True, None, f"Asked {w.title!r} to {state}; no change in size or focus was seen (it may already be {state}d)."))

    async def window_move(self, window_id: str, x: int, y: int, width: int, height: int) -> ActionResult:
        w = await self.window(window_id)
        await self._call(self.backend.window_move, w.id, x, y, width, height)
        await asyncio.sleep(0.3)
        now = await self.window(window_id)
        ok = abs(now.x - x) <= 16 and abs(now.y - y) <= 40 and abs(now.width - width) <= 24 and abs(now.height - height) <= 40
        return self._finish("window", ActionResult(True, ok, f"Moved {w.title!r} to ({now.x},{now.y}) {now.width}x{now.height}.", data={"window": now.to_dict()}))

    async def open_path(self, target: str, timeout: float = 10.0) -> ActionResult:
        """Open a file, folder or web link with its default app, and wait for a window to appear."""
        t = (target or "").strip()
        if re.match(r"^https?://", t, re.I):
            kind = "link"
        else:
            path = Path(os.path.expandvars(os.path.expanduser(t)))
            if not path.exists():
                raise ComputerError(f"{t!r} doesn't exist. Give a full path, or an http(s) link.")
            t, kind = str(path.resolve()), ("folder" if path.is_dir() else "file")
        before = {w.id for w in await self.windows()}
        await self._call(self.backend.open_path, t)
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            await asyncio.sleep(0.3)
            new = [w for w in await self.windows() if w.id not in before]
            if new:
                return self._finish("open", ActionResult(True, True, f"Opened the {kind} {t!r}: window {new[0].title!r} (id {new[0].id}).",
                                                         [f"NEW WINDOW: {new[0].title!r}"], {"window": new[0].to_dict()}))
        f = await self._call(self.backend.focused_window)
        return self._finish("open", ActionResult(True, None, f"Asked Windows to open the {kind} {t!r}. No new window appeared; it may have opened in an existing window"
                                                 + (f" (focus is on {f.title!r})." if f else ".")))

    async def wait_for(self, query: str, role: str | None = None, window_id: str | None = None, timeout: float = 15.0) -> list[Element]:
        """Wait until something with this text (and role) shows up, e.g. a page finishing loading."""
        started = time.monotonic()
        while True:
            found = await self.find(query, role, window_id)
            if found or time.monotonic() - started > min(timeout, 60):
                return found
            await asyncio.sleep(0.5)

    def app_entry(self, app: str) -> AppEntry | None:
        return self.registry.resolve(app)


def _fingerprint(e: Element, origins: dict[int, tuple[int, int]] | None = None) -> tuple[str, str, tuple[int, ...] | None]:
    """What identifies an element between looking and acting: role, name and where it sits in its window
    (to within a few pixels). Positions are relative to the window, so dragging the window is not a change."""
    if not e.bounds:
        return (e.role, e.name, None)
    ox, oy = (origins or {}).get(e.pid, (0, 0))
    x, y, w, h = e.bounds
    return (e.role, e.name, tuple(int(round(v / 4)) for v in (x - ox, y - oy, w, h)))


def _family(pid: int) -> set[int]:
    try:
        p = psutil.Process(pid)
        return {pid, *(c.pid for c in p.children(recursive=True))}
    except psutil.Error:
        return {pid}


def _alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False
