"""Windows adapter.

- Accessibility: Microsoft UI Automation through the `uiautomation` package (COM). Element
  references are "pid:hwnd/i/j" - the owning process, the top-level window handle, then child
  indexes - and are checked against the expected role and name before use.
- Windows, focus, keyboard, mouse, clipboard: Win32 through ctypes (SendInput, SetCursorPos,
  EnumWindows, SetForegroundWindow, the clipboard API). The process is made per-monitor DPI
  aware first, so every coordinate is a physical desktop pixel, the same unit screenshots use.
- Screenshots: mss.

Roles are reported with the same names the Linux adapter uses ("push button", "text",
"dialog", ...) so risk rules, workflows and the model see one vocabulary on every platform.
Limits: apps running as administrator can't be read or driven from a normal process (Windows
UIPI), and some apps (games, remote desktops) expose no accessibility tree.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from typing import Any

import psutil

from .base import Capabilities, ComputerError, Element, Monitor, Screenshot, Unsupported, Window
from .uia_thread import on_uia_thread

MAX_TEXT = 400

ROLE_MAP = {
    "ButtonControl": "push button", "SplitButtonControl": "push button", "EditControl": "text", "DocumentControl": "text",
    "WindowControl": "frame", "PaneControl": "panel", "GroupControl": "panel", "TextControl": "label",
    "CheckBoxControl": "check box", "RadioButtonControl": "radio button", "ComboBoxControl": "combo box",
    "ListControl": "list", "ListItemControl": "list item", "MenuControl": "menu", "MenuBarControl": "menu bar",
    "MenuItemControl": "menu item", "TabControl": "page tab list", "TabItemControl": "page tab", "TreeControl": "tree",
    "TreeItemControl": "tree item", "HyperlinkControl": "link", "ImageControl": "image", "ToolBarControl": "tool bar",
    "StatusBarControl": "status bar", "ScrollBarControl": "scroll bar", "SliderControl": "slider",
    "SpinnerControl": "spin button", "TitleBarControl": "title bar", "HeaderControl": "header", "HeaderItemControl": "column header",
    "TableControl": "table", "DataGridControl": "table", "DataItemControl": "table cell", "ToolTipControl": "tool tip",
    "ProgressBarControl": "progress bar", "CalendarControl": "calendar", "ThumbControl": "slider", "SeparatorControl": "separator",
    "AppBarControl": "tool bar", "CustomControl": "unknown", "SemanticZoomControl": "panel",
}

# ---------------------------------------------------------------- Win32 plumbing (Windows only)
if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]

    try:  # physical pixels everywhere (per-monitor v2); harmless if already set
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, KEYEVENTF_EXTENDEDKEY = 0x0002, 0x0004, 0x0001
MOUSE_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
GWL_EXSTYLE, WS_EX_TOOLWINDOW = -20, 0x00000080
GA_ROOT = 2

VK = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "super": 0x5B, "win": 0x5B, "meta": 0x5B, "cmd": 0x5B,
    "return": 0x0D, "enter": 0x0D, "kp_enter": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "page_up": 0x21, "prior": 0x21, "pageup": 0x21,
    "page_down": 0x22, "next": 0x22, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "space": 0x20, "menu": 0x5D, "caps_lock": 0x14, "print": 0x2C, "pause": 0x13,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5D}


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> "INPUT":
    i = INPUT(type=INPUT_KEYBOARD)
    i.u.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    return i


def _mouse_input(flags: int, data: int = 0) -> "INPUT":
    i = INPUT(type=INPUT_MOUSE)
    i.u.mi = MOUSEINPUT(dx=0, dy=0, mouseData=ctypes.c_ulong(data & 0xFFFFFFFF).value, dwFlags=flags, time=0, dwExtraInfo=0)
    return i


def _send(inputs: list) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise ComputerError("Windows blocked the input (the target may be running as administrator, or the screen is locked).")


def parse_combo(combo: str) -> list[list[int]]:
    """'ctrl+s Return' -> [[VK_CONTROL, 'S'], [VK_RETURN]]. Same syntax as the Linux adapter."""
    out = []
    for chord in combo.split():
        keys = []
        for part in chord.split("+"):
            p = part.strip().lower()
            if not p:
                continue
            if p in VK:
                keys.append(VK[p])
            elif len(part) == 1:
                if sys.platform == "win32":
                    code = user32.VkKeyScanW(part)
                    if code == -1:
                        raise ComputerError(f"Key {part!r} can't be typed on this keyboard layout.")
                    keys.append(code & 0xFF)
                else:
                    keys.append(ord(part.upper()))
            else:
                raise ComputerError(f"Unknown key {part!r}.")
        if keys:
            out.append(keys)
    if not out:
        raise ComputerError("No keys given.")
    return out


def pe_subsystem(path: str) -> int | None:
    """Subsystem field of a Windows executable: 2 = GUI, 3 = console. None if unreadable."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        pe = int.from_bytes(head[0x3C:0x40], "little")
        if head[:2] != b"MZ" or head[pe:pe + 4] != b"PE\0\0":
            return None
        return int.from_bytes(head[pe + 24 + 68:pe + 24 + 70], "little")
    except (OSError, ValueError):
        return None


def _proc_name(pid: int | None) -> str:
    try:
        return psutil.Process(pid).name() if pid else ""
    except psutil.Error:
        return ""


def _role(ctrl) -> str:
    t = ctrl.ControlTypeName
    if t == "WindowControl":
        try:
            if ctrl.ClassName == "#32770" or ctrl.GetWindowPattern().IsModal:
                return "dialog"
        except Exception:  # noqa: BLE001
            pass
    if t == "EditControl":
        try:
            if ctrl.IsPassword:
                return "password text"
        except Exception:  # noqa: BLE001
            pass
    return ROLE_MAP.get(t, t.replace("Control", "").lower() or "unknown")


def _pattern(ctrl, name: str):
    import uiautomation as auto

    try:
        return ctrl.GetPattern(getattr(auto.PatternId, name))
    except Exception:  # noqa: BLE001
        return None


def _text(ctrl) -> str | None:
    if ctrl.ControlTypeName not in ("EditControl", "DocumentControl"):
        return None
    vp = _pattern(ctrl, "ValuePattern")
    if vp is not None:
        try:
            return (vp.Value or "")[:MAX_TEXT]
        except Exception:  # noqa: BLE001
            pass
    tp = _pattern(ctrl, "TextPattern")
    if tp is not None:
        try:
            return (tp.DocumentRange.GetText(MAX_TEXT) or "").replace("\r\n", "\n").replace("\r", "\n")
        except Exception:  # noqa: BLE001
            pass
    return None


def _actions(ctrl) -> list[str]:
    acts = []
    for pat, name in (("InvokePattern", "click"), ("TogglePattern", "toggle"), ("SelectionItemPattern", "select"),
                      ("ExpandCollapsePattern", "expand or collapse")):
        if _pattern(ctrl, pat) is not None:
            acts.append(name)
    if not acts:
        la = _pattern(ctrl, "LegacyIAccessiblePattern")
        try:
            if la is not None and la.DefaultAction:
                acts.append(la.DefaultAction.lower())
        except Exception:  # noqa: BLE001
            pass
    return acts


def _states(ctrl) -> list[str]:
    st = []
    try:
        if ctrl.IsEnabled:
            st += ["enabled", "sensitive"]
        if ctrl.HasKeyboardFocus:
            st.append("focused")
        if ctrl.IsKeyboardFocusable:
            st.append("focusable")
        if not ctrl.IsOffscreen:
            st += ["showing", "visible"]
    except Exception:  # noqa: BLE001
        pass
    tp = _pattern(ctrl, "TogglePattern")
    if tp is not None:
        try:
            if tp.ToggleState == 1:
                st.append("checked")
        except Exception:  # noqa: BLE001
            pass
    sp = _pattern(ctrl, "SelectionItemPattern")
    if sp is not None:
        try:
            if sp.IsSelected:
                st.append("selected")
        except Exception:  # noqa: BLE001
            pass
    if ctrl.ControlTypeName in ("EditControl", "DocumentControl"):
        vp = _pattern(ctrl, "ValuePattern")
        try:
            if vp is None or not vp.IsReadOnly:
                st.append("editable")
        except Exception:  # noqa: BLE001
            pass
    return st


def _bounds(ctrl) -> list[int] | None:
    try:
        r = ctrl.BoundingRectangle
        return [r.left, r.top, r.right - r.left, r.bottom - r.top]
    except Exception:  # noqa: BLE001
        return None


def _describe(ctrl, ref: str, depth: int) -> dict[str, Any]:
    d: dict[str, Any] = {"ref": ref, "role": _role(ctrl), "name": ctrl.Name or "", "depth": depth,
                         "states": _states(ctrl), "actions": _actions(ctrl), "bounds": _bounds(ctrl)}
    txt = _text(ctrl)
    if txt is not None:
        d["text"] = txt
    if ctrl.ControlTypeName in ("SliderControl", "ProgressBarControl", "SpinnerControl"):
        rv = _pattern(ctrl, "RangeValuePattern")
        try:
            if rv is not None:
                d["value"] = rv.Value
        except Exception:  # noqa: BLE001
            pass
    return d


def _in_system_dialog(ctrl) -> bool:
    """Is this control inside a standard Windows dialog (class #32770, e.g. Open/Save)?"""
    try:
        node, hops = ctrl, 0
        while node is not None and hops < 30:
            if getattr(node, "ClassName", "") == "#32770":
                return True
            node, hops = node.GetParentControl(), hops + 1
    except Exception:  # noqa: BLE001 — UIA can fail mid-walk; fall back to SetValue
        return False
    return False


class WindowsBackend:
    name = "windows-uia"

    def __init__(self):
        self._uia_error: str | None = None
        try:
            import uiautomation  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            self._uia_error = f"UI Automation is unavailable ({str(exc).splitlines()[0][:120]}); install the 'uiautomation' package."

    # ------------------------------------------------------------------ probing
    def capabilities(self) -> Capabilities:
        c = Capabilities(platform="windows", backend=self.name, display=True, input=True, windows=True, clipboard=True)
        try:
            import mss  # noqa: F401
            c.screenshots = True
        except ImportError:
            c.problems.append("The mss package is missing, so screenshots are off.")
        c.accessibility = self._uia_error is None
        if self._uia_error:
            c.problems.append(self._uia_error)
        if not user32.GetForegroundWindow():
            c.problems.append("No foreground window: the screen may be locked or this is a non-interactive session.")
        return c

    # ------------------------------------------------------------------ screen
    def monitors(self) -> list[Monitor]:
        import mss

        with (getattr(mss, "MSS", None) or mss.mss)() as sct:
            mons = sct.monitors[1:]
        return [Monitor(i, m["left"], m["top"], m["width"], m["height"], primary=(m["left"] == 0 and m["top"] == 0)) for i, m in enumerate(mons)]

    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> Screenshot:
        from .linux import _clip  # shared helper; importing linux.py is safe on Windows

        try:
            import mss
            import mss.tools
        except ImportError:
            raise Unsupported("Screenshots need the mss Python package.")
        try:
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                m = sct.monitors[0]
                desk = (m["left"], m["top"], m["width"], m["height"])
                x, y, w, h = _clip(region or desk, desk)
                shot = sct.grab({"left": x, "top": y, "width": w, "height": h})
                return Screenshot(mss.tools.to_png(shot.rgb, shot.size), (x, y, w, h), shot.size[0], shot.size[1])
        except ComputerError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ComputerError(f"Screenshot failed: {exc}") from exc

    def cursor(self) -> tuple[int, int]:
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    # ------------------------------------------------------------------ windows
    @staticmethod
    def _title(hwnd: int) -> str:
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    @staticmethod
    def _pid(hwnd: int) -> int | None:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value or None

    @staticmethod
    def _cloaked(hwnd: int) -> bool:
        try:
            v = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(v), ctypes.sizeof(v))
            return bool(v.value)
        except (AttributeError, OSError):
            return False

    def _window(self, hwnd: int, fg: int | None) -> Window | None:
        if not user32.IsWindow(hwnd):
            return None
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        pid = self._pid(hwnd)
        return Window(str(hwnd), self._title(hwnd), pid, _proc_name(pid), r.left, r.top, r.right - r.left, r.bottom - r.top,
                      focused=(hwnd == fg))

    def _foreground(self) -> int | None:
        h = user32.GetForegroundWindow()
        if not h:
            return None
        root = user32.GetAncestor(h, GA_ROOT)
        return int(root or h)

    def windows(self) -> list[Window]:
        hwnds: list[int] = []
        cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _):
            h = int(hwnd)
            if user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h) > 0 and not (user32.GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_TOOLWINDOW) \
                    and not self._cloaked(h):
                hwnds.append(h)
            return True

        user32.EnumWindows(cb_type(cb), 0)
        fg = self._foreground()
        out = []
        for h in hwnds[:80]:
            w = self._window(h, fg)
            if w and w.width > 1 and w.height > 1 and not user32.IsIconic(h):
                out.append(w)
        return out

    def focused_window(self) -> Window | None:
        fg = self._foreground()
        return self._window(fg, fg) if fg else None

    def focus_window(self, window_id: str) -> None:
        hwnd = int(window_id)
        if not user32.IsWindow(hwnd):
            raise ComputerError(f"Window {window_id} no longer exists.")
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        # Windows only lets the process that last received input change the foreground window;
        # a harmless Alt tap gives us that right.
        _send([_key_input(0x12), _key_input(0x12, flags=KEYEVENTF_KEYUP)])
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        for _ in range(20):
            if self._foreground() == hwnd:
                return
            time.sleep(0.05)

    def window_state(self, window_id: str, state: str) -> None:
        hwnd = int(window_id)
        if not user32.IsWindow(hwnd):
            raise ComputerError(f"Window {window_id} no longer exists.")
        if state == "close":
            # WM_CLOSE is the same as pressing the X: the app can still ask to save first.
            user32.PostMessageW(hwnd, 0x0010, 0, 0)
            return
        cmd = {"minimize": 6, "maximize": 3, "restore": 9}.get(state)  # SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE
        if cmd is None:
            raise ComputerError(f"Unknown window state {state!r}.")
        user32.ShowWindow(hwnd, cmd)

    def window_move(self, window_id: str, x: int, y: int, width: int, height: int) -> None:
        hwnd = int(window_id)
        if not user32.IsWindow(hwnd):
            raise ComputerError(f"Window {window_id} no longer exists.")
        if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        if not user32.MoveWindow(hwnd, int(x), int(y), int(width), int(height), True):
            raise ComputerError("Windows refused to move that window (it may belong to an administrator app).")

    def open_path(self, target: str) -> int | None:
        try:
            os.startfile(target)  # type: ignore[attr-defined]  # the default app, exactly like double-clicking it
        except OSError as exc:
            raise ComputerError(f"Windows couldn't open {target!r}: {exc.strerror or exc}") from exc
        return None

    def launch(self, argv: list[str]) -> int:
        if not argv:
            raise ComputerError("Nothing to launch.")
        if argv[0].endswith(":") and "\\" not in argv[0]:  # a URI such as ms-settings:
            argv = ["explorer.exe", *argv]
        exe = shutil.which(argv[0]) or argv[0]
        # Console programs (cmd, PowerShell, Python) get a console window of their own, like
        # starting them from the Start menu; GUI programs just start. Both are a new process group.
        flags = 0x00000200 | (0x00000010 if pe_subsystem(exe) == 3 else 0)
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        except FileNotFoundError:
            raise ComputerError(f"{argv[0]} is not installed or not on PATH.")
        return p.pid

    # ------------------------------------------------------------------ accessibility
    def _need_uia(self):
        if self._uia_error:
            raise Unsupported(self._uia_error)
        import uiautomation as auto

        return auto

    def _top_level(self, pid: int | None) -> list[int]:
        return [int(w.id) for w in self.windows() if pid is None or w.pid == pid]

    @on_uia_thread
    def ax_tree(self, pid: int | None = None, max_nodes: int = 300) -> tuple[list[Element], bool]:
        auto = self._need_uia()
        out: list[dict] = []
        truncated = False
        with auto.UIAutomationInitializerInThread():
            def walk(ctrl, ref, depth):
                nonlocal truncated
                if len(out) >= max_nodes:
                    truncated = True
                    return
                try:
                    if depth > 0 and ctrl.IsOffscreen and ctrl.ControlTypeName not in ("MenuItemControl",):
                        return
                    out.append(_describe(ctrl, ref, depth))
                    if depth >= 25:
                        return
                    for i, child in enumerate(ctrl.GetChildren()):
                        walk(child, f"{ref}/{i}", depth + 1)
                except Exception:  # noqa: BLE001 — elements vanish while we walk
                    return

            for hwnd in self._top_level(pid):
                wpid = self._pid(hwnd)
                try:
                    root = auto.ControlFromHandle(hwnd)
                except Exception:  # noqa: BLE001
                    continue
                if root is not None:
                    walk(root, f"{wpid}:{hwnd}", 0)
        return [Element.from_dict(e) for e in out], truncated

    def _resolve(self, auto, ref: str):
        pid_s, _, path = ref.partition(":")
        parts = [p for p in path.split("/") if p != ""]
        if not parts:
            raise ComputerError(f"Bad element reference {ref!r}.")
        hwnd = int(parts[0])
        if not user32.IsWindow(hwnd) or self._pid(hwnd) != int(pid_s):
            raise ComputerError(f"Element {ref} no longer exists (its window closed). Observe again.")
        ctrl = auto.ControlFromHandle(hwnd)
        for part in parts[1:]:
            kids = ctrl.GetChildren()
            idx = int(part)
            if idx >= len(kids):
                raise ComputerError(f"Element {ref} no longer exists (the UI changed). Observe again.")
            ctrl = kids[idx]
        return ctrl

    @staticmethod
    def _check(ctrl, ref: str, expect_role: str | None, expect_name: str | None) -> None:
        from .atspi_helper import ROLE_ALIASES

        if expect_role and _role(ctrl) != ROLE_ALIASES.get(expect_role, expect_role):
            raise ComputerError(f"Element {ref} moved: expected a {expect_role} but found a {_role(ctrl)}. Observe again.")
        if expect_name is not None and (ctrl.Name or "") != expect_name:
            raise ComputerError(f"Element {ref} changed: expected name {expect_name!r} but found {ctrl.Name!r}. Observe again.")

    @on_uia_thread
    def ax_read(self, ref: str) -> Element:
        auto = self._need_uia()
        with auto.UIAutomationInitializerInThread():
            return Element.from_dict(_describe(self._resolve(auto, ref), ref, 0))

    @on_uia_thread
    def ax_action(self, ref, action=None, expect_role=None, expect_name=None) -> str:
        auto = self._need_uia()
        with auto.UIAutomationInitializerInThread():
            ctrl = self._resolve(auto, ref)
            self._check(ctrl, ref, expect_role, expect_name)
            names = _actions(ctrl)
            if not names:
                raise ComputerError(f"This {_role(ctrl)} has no accessible actions; use a coordinate click instead.")
            if action and action not in names:
                raise ComputerError(f"Action {action!r} is not available; available: {names}.")
            act = action or names[0]
            try:
                if act == "click":
                    _pattern(ctrl, "InvokePattern").Invoke()
                elif act == "toggle":
                    _pattern(ctrl, "TogglePattern").Toggle()
                elif act == "select":
                    _pattern(ctrl, "SelectionItemPattern").Select()
                elif act == "expand or collapse":
                    ec = _pattern(ctrl, "ExpandCollapsePattern")
                    (ec.Collapse if ec.ExpandCollapseState == 1 else ec.Expand)()
                else:
                    _pattern(ctrl, "LegacyIAccessiblePattern").DoDefaultAction()
            except Exception as exc:  # noqa: BLE001
                raise ComputerError(f"The app refused the '{act}' action: {str(exc).splitlines()[0][:200]}") from exc
            return act

    @on_uia_thread
    def ax_set_text(self, ref, text, expect_role=None, expect_name=None) -> None:
        auto = self._need_uia()
        with auto.UIAutomationInitializerInThread():
            ctrl = self._resolve(auto, ref)
            self._check(ctrl, ref, expect_role, expect_name)
            if ctrl.ControlTypeName not in ("EditControl", "DocumentControl", "ComboBoxControl"):
                raise ComputerError(f"This {_role(ctrl)} is not an editable text field.")
            vp = _pattern(ctrl, "ValuePattern")
            # Standard Windows file dialogs keep their own copy of the file name and can ignore a
            # value set through UI Automation, so type into them like a person does.
            try:
                if vp is not None and not vp.IsReadOnly and not _in_system_dialog(ctrl):
                    vp.SetValue(text)
                    return
            except Exception:  # noqa: BLE001 — some rich edits reject SetValue; type instead
                pass
            # Rich editors (Notepad on Windows 11, Word) don't take ValuePattern.SetValue:
            # focus, select all, type. The controller reads the text back to verify.
            try:
                ctrl.SetFocus()
            except Exception as exc:  # noqa: BLE001
                raise ComputerError(f"Couldn't focus the text field: {exc}") from exc
            time.sleep(0.1)
            self.key("ctrl+a")
            if text:
                self.type_text(text)
            else:
                self.key("Delete")

    @on_uia_thread
    def ax_focus(self, ref: str) -> None:
        auto = self._need_uia()
        with auto.UIAutomationInitializerInThread():
            self._resolve(auto, ref).SetFocus()

    # ------------------------------------------------------------------ input
    def move(self, x: int, y: int) -> None:
        if not user32.SetCursorPos(int(x), int(y)):
            raise ComputerError("Windows refused to move the mouse.")

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        flags = MOUSE_FLAGS.get(button)
        if not flags:
            raise ComputerError(f"Unknown mouse button {button!r}.")
        self.move(x, y)
        time.sleep(0.03)
        for i in range(max(1, count)):
            _send([_mouse_input(flags[0]), _mouse_input(flags[1])])
            if i + 1 < count:
                time.sleep(0.06)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        down, up = MOUSE_FLAGS["left"]
        self.move(x1, y1)
        _send([_mouse_input(down)])
        try:
            for t in (0.25, 0.5, 0.75, 1.0):
                time.sleep(0.04)
                self.move(round(x1 + (x2 - x1) * t), round(y1 + (y2 - y1) * t))
        finally:
            _send([_mouse_input(up)])

    def scroll(self, x: int, y: int, dx: int, dy: int) -> None:
        self.move(x, y)
        ev = []
        if dy:  # positive dy scrolls down, as on Linux
            ev += [_mouse_input(MOUSEEVENTF_WHEEL, -120 if dy > 0 else 120) for _ in range(abs(dy))]
        if dx:
            ev += [_mouse_input(MOUSEEVENTF_HWHEEL, 120 if dx > 0 else -120) for _ in range(abs(dx))]
        _send(ev)

    def type_text(self, text: str) -> None:
        ev = []
        for ch in text.replace("\r\n", "\n"):
            if ch == "\n":
                ev += [_key_input(0x0D), _key_input(0x0D, flags=KEYEVENTF_KEYUP)]
            elif ch == "\t":
                ev += [_key_input(0x09), _key_input(0x09, flags=KEYEVENTF_KEYUP)]
            else:
                b = ch.encode("utf-16-le")
                for k in range(0, len(b), 2):  # characters outside the BMP are two UTF-16 units
                    unit = int.from_bytes(b[k:k + 2], "little")
                    ev += [_key_input(0, unit, KEYEVENTF_UNICODE), _key_input(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
        for k in range(0, len(ev), 200):  # keep batches small so slow apps keep up
            _send(ev[k:k + 200])
            time.sleep(0.01)

    def key(self, combo: str) -> None:
        for keys in parse_combo(combo):
            down = [_key_input(v, flags=KEYEVENTF_EXTENDEDKEY if v in EXTENDED else 0) for v in keys]
            up = [_key_input(v, flags=KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if v in EXTENDED else 0)) for v in reversed(keys)]
            _send(down + up)
            time.sleep(0.03)

    # ------------------------------------------------------------------ clipboard
    @staticmethod
    def _open_clipboard() -> None:
        for _ in range(20):
            if user32.OpenClipboard(None):
                return
            time.sleep(0.05)
        raise ComputerError("The clipboard is busy (another app has it open).")

    def clipboard_get(self) -> str:
        self._open_clipboard()
        try:
            h = user32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return ""
            p = kernel32.GlobalLock(h)
            try:
                return (ctypes.wstring_at(p) if p else "").replace("\r\n", "\n")
            finally:
                kernel32.GlobalUnlock(h)
        finally:
            user32.CloseClipboard()

    def clipboard_set(self, text: str) -> None:
        data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\x00\x00"
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            raise ComputerError("Out of memory for the clipboard.")
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        self._open_clipboard()
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(CF_UNICODETEXT, h):
                kernel32.GlobalFree(h)
                raise ComputerError("Windows refused to set the clipboard.")
        finally:
            user32.CloseClipboard()
