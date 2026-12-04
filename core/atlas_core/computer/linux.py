"""Linux (X11) adapter.

- Accessibility: AT-SPI, through `atspi_helper.py` run under an interpreter that can import
  pyatspi (virtualenvs usually can't load the system GObject bindings).
- Input and windows: xdotool. Works on X11 and for XWayland apps; native Wayland apps
  can't receive synthetic input this way, which `capabilities()` reports.
- Screenshots: mss (pure Python, X11), falling back to ImageMagick `import`.
- Clipboard: xclip.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import psutil

from .base import Capabilities, ComputerError, Element, Monitor, Screenshot, Unsupported, Window

HELPER = Path(__file__).with_name("atspi_helper.py")
_PY_CANDIDATES = ("python3", "python3.12", "python3.13", "python3.11", "python3.10", "/usr/bin/python3")


def find_atspi_python(configured: str | None = None) -> str | None:
    candidates = [configured] if configured else list(_PY_CANDIDATES)
    for c in candidates:
        exe = shutil.which(c) if c else None
        if not exe:
            continue
        try:
            r = subprocess.run([exe, str(HELPER), '{"op":"ping"}'], capture_output=True, text=True, timeout=15)
            if r.returncode == 0 and '"ok": true' in r.stdout:
                return exe
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def _run(argv: list[str], timeout: float = 10, input: str | None = None) -> str:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, input=input)
    except FileNotFoundError:
        raise Unsupported(f"{argv[0]} is not installed.")
    except subprocess.TimeoutExpired:
        raise ComputerError(f"{argv[0]} timed out.")
    if r.returncode != 0:
        raise ComputerError(f"{' '.join(argv[:2])} failed: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def _proc_name(pid: int | None) -> str:
    if not pid:
        return ""
    try:
        return psutil.Process(pid).name()
    except (psutil.Error, ValueError):
        return ""


BUTTONS = {"left": "1", "middle": "2", "right": "3"}


class LinuxBackend:
    name = "linux-x11"

    def __init__(self, atspi_python: str | None = None):
        self._atspi_configured = atspi_python
        self._atspi_python: str | None | bool = False  # False = not probed yet

    # ------------------------------------------------------------------ probing
    @property
    def atspi_python(self) -> str | None:
        if self._atspi_python is False:
            self._atspi_python = find_atspi_python(self._atspi_configured)
        return self._atspi_python or None

    def capabilities(self) -> Capabilities:
        c = Capabilities(platform="linux", backend=self.name)
        display = os.environ.get("DISPLAY")
        wayland = os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland"
        c.display = bool(display)
        if not display:
            c.problems.append("No X display (DISPLAY is not set). Computer control needs a graphical session.")
        if wayland:
            c.problems.append("Wayland session: synthetic input only reaches XWayland apps; native Wayland apps can't be clicked or typed into yet.")
        has_xdo = shutil.which("xdotool") is not None
        if not has_xdo:
            c.problems.append("xdotool is missing (sudo apt install xdotool).")
        c.input = c.windows = bool(display and has_xdo)
        c.screenshots = bool(display)
        c.clipboard = bool(display and shutil.which("xclip"))
        if display and not c.clipboard:
            c.problems.append("xclip is missing (sudo apt install xclip), so clipboard tools are off.")
        c.accessibility = bool(display and self.atspi_python)
        if display and not c.accessibility:
            c.problems.append("AT-SPI accessibility is unavailable (sudo apt install python3-pyatspi at-spi2-core, or set ASSISTANT_ATSPI_PYTHON).")
        return c

    def _need_display(self) -> None:
        if not os.environ.get("DISPLAY"):
            raise Unsupported("No graphical display is available.")

    # ------------------------------------------------------------------ screen
    def monitors(self) -> list[Monitor]:
        self._need_display()
        try:
            import mss

            try:
                sct_cm = (getattr(mss, "MSS", None) or mss.mss)()
            except Exception as exc:  # noqa: BLE001
                raise ComputerError(f"Can't connect to the display: {exc}") from exc
            with sct_cm as sct:
                mons = sct.monitors[1:]  # [0] is the whole virtual desktop
                return [Monitor(i, m["left"], m["top"], m["width"], m["height"], primary=(i == 0)) for i, m in enumerate(mons)]
        except ImportError:
            out = _run(["xdotool", "getdisplaygeometry"])
            w, h = map(int, out.split())
            return [Monitor(0, 0, 0, w, h, primary=True)]

    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> Screenshot:
        self._need_display()
        try:
            import mss
            import mss.tools

            try:
                sct_cm = (getattr(mss, "MSS", None) or mss.mss)()
            except Exception as exc:  # noqa: BLE001
                raise ComputerError(f"Can't connect to the display for a screenshot: {exc}") from exc
            with sct_cm as sct:
                m = sct.monitors[0]
                region = _clip(region or (m["left"], m["top"], m["width"], m["height"]), (m["left"], m["top"], m["width"], m["height"]))
                x, y, w, h = region
                try:
                    shot = sct.grab({"left": x, "top": y, "width": w, "height": h})
                except Exception as exc:  # noqa: BLE001 — X errors surface as library-specific types
                    raise ComputerError(f"Screenshot failed: {exc}") from exc
                png = mss.tools.to_png(shot.rgb, shot.size)
                return Screenshot(png, region, shot.size[0], shot.size[1])
        except ImportError:
            pass
        geom = []
        if region:
            x, y, w, h = region
            geom = ["-crop", f"{w}x{h}+{x}+{y}"]
        try:
            r = subprocess.run(["import", "-window", "root", *geom, "png:-"], capture_output=True, timeout=15)
        except FileNotFoundError:
            raise Unsupported("Screenshots need the mss Python package or ImageMagick.")
        if r.returncode != 0:
            raise ComputerError("Screenshot failed: " + r.stderr.decode(errors="replace")[:200])
        w, h = _png_size(r.stdout)
        return Screenshot(r.stdout, region or (0, 0, w, h), w, h)

    def cursor(self) -> tuple[int, int]:
        out = _run(["xdotool", "getmouselocation", "--shell"])
        vals = dict(line.split("=", 1) for line in out.split() if "=" in line)
        return int(vals["X"]), int(vals["Y"])

    # ------------------------------------------------------------------ windows
    def _window(self, wid: str, focused_id: str | None) -> Window | None:
        try:
            title = _run(["xdotool", "getwindowname", wid]).strip()
        except ComputerError:
            return None
        try:
            pid = int(_run(["xdotool", "getwindowpid", wid]).strip())
        except (ComputerError, ValueError):
            pid = None
        x = y = w = h = 0
        try:
            vals = dict(l.split("=", 1) for l in _run(["xdotool", "getwindowgeometry", "--shell", wid]).split() if "=" in l)
            x, y, w, h = int(vals["X"]), int(vals["Y"]), int(vals["WIDTH"]), int(vals["HEIGHT"])
        except (ComputerError, KeyError, ValueError):
            pass
        return Window(wid, title, pid, _proc_name(pid), x, y, w, h, focused=(wid == focused_id))

    def _focused_id(self) -> str | None:
        for cmd in (["xdotool", "getactivewindow"], ["xdotool", "getwindowfocus"]):
            try:
                return _run(cmd).strip()
            except ComputerError:
                continue
        return None

    def windows(self) -> list[Window]:
        self._need_display()
        try:
            ids = _run(["xdotool", "search", "--onlyvisible", "--name", "."]).split()
        except ComputerError:
            ids = []  # xdotool exits 1 when nothing matches
        fid = self._focused_id()
        out = []
        for wid in ids[:60]:
            win = self._window(wid, fid)
            if win and win.title and win.width > 1 and win.height > 1:
                out.append(win)
        return out

    def focused_window(self) -> Window | None:
        fid = self._focused_id()
        if not fid:
            return None
        win = self._window(fid, fid)
        if win and not win.title:
            # Focus often sits on a child X window; report the top-level that contains it.
            for cand in self.windows():
                if cand.pid and cand.pid == win.pid:
                    cand.focused = True
                    return cand
        return win

    def focus_window(self, window_id: str) -> None:
        self._need_display()
        try:
            _run(["xdotool", "windowactivate", "--sync", window_id], timeout=5)
            return
        except ComputerError:
            pass  # no window manager support for _NET_ACTIVE_WINDOW; fall back
        _run(["xdotool", "windowraise", window_id])
        _run(["xdotool", "windowfocus", "--sync", window_id], timeout=5)

    def window_state(self, window_id: str, state: str) -> None:
        self._need_display()
        if state == "minimize":
            _run(["xdotool", "windowminimize", window_id])
        elif state == "close":
            _run(["xdotool", "windowclose", window_id]) if shutil.which("wmctrl") is None else _run(["wmctrl", "-ic", hex(int(window_id))])
        elif state in ("maximize", "restore"):
            if not shutil.which("wmctrl"):
                raise Unsupported("Maximize and restore need wmctrl on Linux.")
            op = "add" if state == "maximize" else "remove"
            _run(["wmctrl", "-ir", hex(int(window_id)), "-b", f"{op},maximized_vert,maximized_horz"])
        else:
            raise ComputerError(f"Unknown window state {state!r}.")

    def window_move(self, window_id: str, x: int, y: int, width: int, height: int) -> None:
        self._need_display()
        _run(["xdotool", "windowsize", window_id, str(int(width)), str(int(height))])
        _run(["xdotool", "windowmove", window_id, str(int(x)), str(int(y))])

    def open_path(self, target: str) -> int | None:
        if not shutil.which("xdg-open"):
            raise Unsupported("Opening files needs xdg-open.")
        return self.launch(["xdg-open", target])

    def launch(self, argv: list[str]) -> int:
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except FileNotFoundError:
            raise ComputerError(f"{argv[0]} is not installed or not on PATH.")
        return p.pid

    # ------------------------------------------------------------------ accessibility
    def _ax(self, cmd: dict) -> dict:
        self._need_display()
        py = self.atspi_python
        if not py:
            raise Unsupported("Accessibility (AT-SPI) is unavailable on this system.")
        try:
            r = subprocess.run([py, str(HELPER), json.dumps(cmd)], capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            raise ComputerError("The accessibility service did not respond (an app may be frozen).")
        try:
            data = json.loads(r.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            raise ComputerError("Accessibility helper failed: " + (r.stderr or r.stdout).strip()[-300:])
        if "error" in data:
            raise ComputerError(data["error"])
        return data

    def ax_tree(self, pid: int | None = None, max_nodes: int = 300) -> tuple[list[Element], bool]:
        d = self._ax({"op": "tree", "pid": pid, "max_nodes": max_nodes})
        return [Element.from_dict(e) for e in d["elements"]], bool(d.get("truncated"))

    def ax_read(self, ref: str) -> Element:
        return Element.from_dict(self._ax({"op": "read", "ref": ref})["element"])

    def ax_action(self, ref, action=None, expect_role=None, expect_name=None) -> str:
        d = self._ax({"op": "action", "ref": ref, "action": action, "expect_role": expect_role, "expect_name": expect_name})
        if not d.get("done"):
            raise ComputerError(f"The app refused the '{d.get('action')}' action.")
        return d["action"]

    def ax_set_text(self, ref, text, expect_role=None, expect_name=None) -> None:
        d = self._ax({"op": "set_text", "ref": ref, "text": text, "expect_role": expect_role, "expect_name": expect_name})
        if not d.get("done"):
            raise ComputerError("The text field refused the new text.")

    def ax_focus(self, ref: str) -> None:
        self._ax({"op": "focus", "ref": ref})

    # ------------------------------------------------------------------ input
    def move(self, x: int, y: int) -> None:
        _run(["xdotool", "mousemove", "--sync", str(x), str(y)])

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        b = BUTTONS.get(button)
        if not b:
            raise ComputerError(f"Unknown mouse button {button!r}.")
        _run(["xdotool", "mousemove", "--sync", str(x), str(y), "click", "--repeat", str(count), "--delay", "80", b])

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        _run(["xdotool", "mousemove", "--sync", str(x1), str(y1), "mousedown", "1",
              "mousemove", "--sync", str((x1 + x2) // 2), str((y1 + y2) // 2),
              "mousemove", "--sync", str(x2), str(y2), "mouseup", "1"])

    def scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        args = ["xdotool", "mousemove", "--sync", str(x), str(y)]
        if dy:
            args += ["click", "--repeat", str(abs(dy)), "--delay", "30", "5" if dy > 0 else "4"]
        if dx:
            args += ["click", "--repeat", str(abs(dx)), "--delay", "30", "7" if dx > 0 else "6"]
        _run(args)

    def type_text(self, text: str) -> None:
        _run(["xdotool", "type", "--clearmodifiers", "--delay", "8", "--", text], timeout=max(10, len(text) * 0.05))

    def key(self, combo: str) -> None:
        _run(["xdotool", "key", "--clearmodifiers", "--", *combo.split()])

    def clipboard_get(self) -> str:
        try:
            return _run(["xclip", "-selection", "clipboard", "-o"], timeout=5)
        except ComputerError:
            return ""  # empty clipboard

    def clipboard_set(self, text: str) -> None:
        # xclip forks a process that serves the selection until something else owns it.
        try:
            p = subprocess.Popen(["xclip", "-selection", "clipboard", "-i"], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except FileNotFoundError:
            raise Unsupported("xclip is not installed.")
        p.communicate(text.encode(), timeout=5)


def _png_size(png: bytes) -> tuple[int, int]:
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ComputerError("Screenshot is not a PNG.")
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def _clip(region: tuple[int, int, int, int], desktop: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Clip a region to the virtual desktop; windows can extend past the screen edge."""
    x, y, w, h = region
    dx, dy, dw, dh = desktop
    x0, y0 = max(x, dx), max(y, dy)
    x1, y1 = min(x + w, dx + dw), min(y + h, dy + dh)
    if x1 <= x0 or y1 <= y0:
        raise ComputerError("That region is entirely off-screen.")
    return x0, y0, x1 - x0, y1 - y0


def png_size(png: bytes) -> tuple[int, int]:
    return _png_size(png)

