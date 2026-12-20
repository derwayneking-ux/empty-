"""Operating the computer: system health and diagnosis, apps and windows, keyboard and mouse, screenshots and vision.

Permission rules (security.ASK): reading the system's state, listing windows, taking a screenshot (it stays on this
computer) and comparing screenshots never ask. Opening an app, focusing or closing a window, typing, pressing keys,
clicking, and sending a screenshot to an AI to look at always ask.

Windows is the full target (Win32 through ctypes, no extra programs). On other systems the system-health tools work;
window and input tools say they are Windows-only instead of pretending.
"""

from __future__ import annotations

import asyncio
import base64
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from .config import data_dir
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

WINDOWS = sys.platform == "win32"


def _need_windows(what: str) -> None:
    if not WINDOWS:
        raise ToolError(f"{what} works on Windows only; this computer runs {platform.system()}.")


# --------------------------------------------------------------------------- system health


def _gb(n: float) -> str:
    return f"{n / 1024 ** 3:.1f} GB"


def system_status() -> dict[str, Any]:
    import psutil

    vm = psutil.virtual_memory()
    root = os.environ.get("SystemDrive", "C:") + "\\" if WINDOWS else "/"
    disk = psutil.disk_usage(root)
    net = psutil.net_io_counters()
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            procs.append((p.info["memory_info"].rss, p.info["name"] or "?"))
        except (psutil.Error, AttributeError, TypeError):
            continue
    top = [f"{name} ({_gb(rss)})" for rss, name in sorted(procs, reverse=True)[:5]]
    return {
        "os": f"{platform.system()} {platform.release()}", "cpu_percent": psutil.cpu_percent(interval=0.3),
        "cpu_cores": psutil.cpu_count(), "memory_percent": vm.percent, "memory_used": _gb(vm.used),
        "memory_total": _gb(vm.total), "disk": root, "disk_percent": disk.percent, "disk_free": _gb(disk.free),
        "network_sent": _gb(net.bytes_sent), "network_received": _gb(net.bytes_recv),
        "battery": None if bat is None else {"percent": round(bat.percent), "plugged_in": bat.power_plugged},
        "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1), "top_memory": top,
    }


def _can_reach(host: str, port: int = 443, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def diagnose() -> list[dict[str, str]]:
    """What might be wrong: each finding has a level (ok, warning, problem), what was found and a safe next step."""
    s = system_status()
    out: list[dict[str, str]] = []

    def add(level: str, check: str, found: str, fix: str = "") -> None:
        out.append({"level": level, "check": check, "found": found, "fix": fix})

    d = s["disk_percent"]
    add("problem" if d >= 95 else "warning" if d >= 85 else "ok", "Disk space",
        f"{s['disk']} is {d}% full ({s['disk_free']} free)",
        "Empty the Recycle Bin, run Disk Clean-up, or move large files." if d >= 85 else "")
    m = s["memory_percent"]
    add("problem" if m >= 95 else "warning" if m >= 85 else "ok", "Memory",
        f"{m}% in use ({s['memory_used']} of {s['memory_total']}); largest: {', '.join(s['top_memory'][:3])}",
        "Close programs you are not using, starting with the largest above." if m >= 85 else "")
    c = s["cpu_percent"]
    add("warning" if c >= 90 else "ok", "Processor", f"{c}% busy on {s['cpu_cores']} cores",
        "Something is using the processor heavily; check Task Manager." if c >= 90 else "")
    online = _can_reach("1.1.1.1") or _can_reach("8.8.8.8")
    dns = True
    try:
        socket.getaddrinfo("www.microsoft.com", 443)
    except OSError:
        dns = False
    if not online:
        add("problem", "Internet", "No internet connection.", "Check Wi-Fi or the cable, then restart the router.")
    elif not dns:
        add("problem", "Internet", "Connected, but names cannot be looked up (DNS).",
            "Restart the router, or set DNS to 1.1.1.1 in network settings.")
    else:
        add("ok", "Internet", "Online, and names resolve.")
    if s["uptime_hours"] > 24 * 14:
        add("warning", "Restart", f"Running for {s['uptime_hours'] / 24:.0f} days without a restart.",
            "Restart Windows to finish updates and free memory.")
    if s["battery"] and s["battery"]["percent"] < 15 and not s["battery"]["plugged_in"]:
        add("warning", "Battery", f"Battery at {s['battery']['percent']}% and not charging.", "Plug in the charger.")
    log = data_dir() / "atlas.log"
    if log.exists():
        tail = log.read_text(encoding="utf-8", errors="replace")[-20000:]
        n = tail.count("Traceback")
        add("warning" if n else "ok", "Atlas itself", f"{n} error(s) in Atlas's recent log" if n else "No recent errors.",
            f"See {log}." if n else "")
    return out


# --------------------------------------------------------------------------- apps


_KNOWN = {"notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe", "paint": "mspaint.exe",
          "explorer": "explorer.exe", "file explorer": "explorer.exe", "task manager": "taskmgr.exe",
          "command prompt": "cmd.exe", "settings": "ms-settings:", "edge": "msedge", "microsoft edge": "msedge",
          "word": "winword", "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook"}


def _start_menu_shortcuts() -> list[Path]:
    roots = [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs"]
    found = []
    for r in roots:
        if r.is_dir():
            found += list(r.rglob("*.lnk"))[:2000]
    return found


def find_app(name: str) -> str | None:
    n = name.strip().lower()
    if n in _KNOWN:
        return _KNOWN[n]
    if WINDOWS:
        best = None
        for p in _start_menu_shortcuts():
            stem = p.stem.lower()
            if stem == n:
                return str(p)
            if n in stem and (best is None or len(stem) < len(best.stem)):
                best = p
        if best:
            return str(best)
    return shutil.which(n)


def open_app(name: str) -> str:
    target = find_app(name)
    if not target:
        raise ToolError(f"Could not find an app called {name!r}. Try its exact name from the Start menu.")
    if WINDOWS:
        if target.endswith(":") or target.endswith(".lnk") or os.path.exists(target):
            os.startfile(target)  # noqa: S606 - the user approved opening this app
        else:
            subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return target


# --------------------------------------------------------------------------- windows (Win32)


def _user32():
    import ctypes

    return ctypes.windll.user32


def list_windows() -> list[dict[str, Any]]:
    _need_windows("Listing windows")
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    out: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                out.append({"handle": int(hwnd), "title": buf.value, "pid": pid.value})
        return True

    user32.EnumWindows(each, 0)
    try:
        import psutil

        for w in out:
            try:
                w["app"] = psutil.Process(w["pid"]).name()
            except psutil.Error:
                w["app"] = "?"
    except ImportError:
        pass
    return out


def find_window(title: str) -> dict[str, Any]:
    t = title.lower().strip()
    wins = list_windows()
    exact = [w for w in wins if w["title"].lower() == t]
    part = [w for w in wins if t in w["title"].lower() or t in str(w.get("app", "")).lower()]
    if not (exact or part):
        raise ToolError(f"No open window matches {title!r}.")
    return (exact or part)[0]


def focus_window(title: str) -> dict[str, Any]:
    w = find_window(title)
    user32 = _user32()
    user32.ShowWindow(w["handle"], 9)  # SW_RESTORE
    # Windows only lets the foreground app hand focus over; a harmless Alt tap makes Atlas that app.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(w["handle"])
    time.sleep(0.3)
    return w


def close_window(title: str) -> dict[str, Any]:
    w = find_window(title)
    _user32().PostMessageW(w["handle"], 0x0010, 0, 0)  # WM_CLOSE: the app can still ask to save
    return w


# --------------------------------------------------------------------------- frozen apps


def not_responding() -> list[dict[str, Any]]:
    """Windows that Windows itself says are not responding (hung)."""
    _need_windows("Finding frozen apps")
    user32 = _user32()
    return [w for w in list_windows() if user32.IsHungAppWindow(w["handle"])]


def end_app(name: str, wait: float = 5.0) -> dict[str, Any]:
    """The recovery playbook for a frozen or stuck app: ask it to close (it may still save), wait, then end it."""
    import psutil

    want = name.lower().removesuffix(".exe")
    wins = [w for w in list_windows() if want in str(w.get("app", "")).lower().removesuffix(".exe")
            or want in w["title"].lower()]
    pids = {w["pid"] for w in wins}
    if not pids:
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().removesuffix(".exe") == want}
    if not pids:
        raise ToolError(f"No running app matches {name!r}.")
    own = {os.getpid(), os.getppid()}
    try:  # and Atlas's own helpers, such as the independent watchdog
        own |= {c.pid for c in psutil.Process(os.getpid()).children(recursive=True)}
    except psutil.Error:
        pass
    if any(p in own for p in pids):
        raise ToolError("Atlas does not end itself or its watchdog this way; use Turn off Atlas.")
    for w in wins:
        _user32().PostMessageW(w["handle"], 0x0010, 0, 0)  # WM_CLOSE: the polite way first
    gone, alive = psutil.wait_procs([psutil.Process(p) for p in pids if psutil.pid_exists(p)], timeout=wait)
    ended = []
    for proc in alive:
        try:
            proc.kill()
            ended.append(proc.pid)
        except psutil.Error:
            continue
    return {"closed": len(gone), "ended": len(ended), "pids": sorted(pids)}


# --------------------------------------------------------------------------- window layouts

POSITIONS = ("left", "right", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right", "center",
             "maximize", "minimize", "restore")


def set_dpi_aware() -> str:
    """Tell Windows Atlas works in real pixels on every monitor, whatever each one's scaling (125%, 150%...), so
    window positions, clicks and screenshots line up on all of them. Done once, at start."""
    if sys.platform != "win32":
        return "not Windows"
    import ctypes

    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # per monitor, version 2
            return "per-monitor v2"
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per monitor (Windows 8.1)
        return "per-monitor"
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return "system"
    except (AttributeError, OSError):
        return "unaware"


def monitors() -> list[dict[str, Any]]:
    """Every monitor, left to right: its whole area, its work area (without the taskbar) and whether it is the main one."""
    _need_windows("Arranging windows")
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    found = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def each(hmon, hdc, rect, data):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if _user32().GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m, w = mi.rcMonitor, mi.rcWork
            found.append({"area": (m.left, m.top, m.right, m.bottom), "work": (w.left, w.top, w.right, w.bottom),
                          "primary": bool(mi.dwFlags & 1)})
        return 1

    _user32().EnumDisplayMonitors(None, None, proc(each), 0)
    return sorted(found, key=lambda m: (m["area"][0], m["area"][1]))


def monitor_for(rect: tuple[int, int, int, int], screens: list[dict[str, Any]], number: int | None = None) -> dict[str, Any]:
    """The monitor asked for (1 = leftmost), else the one holding most of the window, else the main one."""
    if not screens:
        raise ToolError("Windows reports no monitor.")
    if number is not None:
        if not 1 <= number <= len(screens):
            raise ToolError(f"There is no monitor {number}; this computer has {len(screens)}.")
        return screens[number - 1]

    def overlap(a):
        l, t, r, b = a["area"]
        return max(0, min(r, rect[2]) - max(l, rect[0])) * max(0, min(b, rect[3]) - max(t, rect[1]))
    best = max(screens, key=overlap)
    return best if overlap(best) > 0 else next((m for m in screens if m["primary"]), screens[0])


def work_area(handle: int | None = None, monitor: int | None = None) -> tuple[int, int, int, int]:
    """The work area (without the taskbar) of the monitor asked for, or the one the window is on."""
    _need_windows("Arranging windows")
    rect = window_rect(handle) if handle else (0, 0, 1, 1)
    return monitor_for(rect, monitors(), monitor)["work"]


def window_rect(handle: int) -> tuple[int, int, int, int]:
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    _user32().GetWindowRect(handle, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def place(position: str, area: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """x, y, width, height for a position in the work area."""
    left, top, right, bottom = area
    w, h = right - left, bottom - top
    half_w, half_h = w // 2, h // 2
    return {
        "left": (left, top, half_w, h), "right": (left + half_w, top, w - half_w, h),
        "top": (left, top, w, half_h), "bottom": (left, top + half_h, w, h - half_h),
        "top-left": (left, top, half_w, half_h), "top-right": (left + half_w, top, w - half_w, half_h),
        "bottom-left": (left, top + half_h, half_w, h - half_h),
        "bottom-right": (left + half_w, top + half_h, w - half_w, h - half_h),
        "center": (left + w // 6, top + h // 6, w * 2 // 3, h * 2 // 3),
    }[position]


def arrange_window(title: str, position: str, monitor: int | None = None) -> dict[str, Any]:
    position = position.lower().replace(" ", "-").replace("_", "-")
    position = {"left-half": "left", "right-half": "right", "full": "maximize", "full-screen": "maximize",
                "middle": "center", "centre": "center", "hide": "minimize"}.get(position, position)
    if position not in POSITIONS:
        raise ToolError("Positions: " + ", ".join(POSITIONS) + ".")
    w = find_window(title)
    user32 = _user32()
    if position in ("maximize", "minimize", "restore"):
        user32.ShowWindow(w["handle"], {"maximize": 3, "minimize": 6, "restore": 9}[position])
    else:
        user32.ShowWindow(w["handle"], 9)  # restore first: a maximized window does not move
        x, y, cx, cy = place(position, work_area(w["handle"], monitor))  # on its own monitor, or the one asked for
        user32.SetWindowPos(w["handle"], 0, x, y, cx, cy, 0x0004 | 0x0040)  # SWP_NOZORDER | SWP_SHOWWINDOW
    time.sleep(0.2)
    return {**w, "position": position, "rect": window_rect(w["handle"])}


LAYOUTS = {"side-by-side": ("left", "right"), "stacked": ("top", "bottom"),
           "four": ("top-left", "top-right", "bottom-left", "bottom-right"), "focus": ("maximize",)}


def layout_windows(titles: list[str], layout: str) -> list[dict[str, Any]]:
    layout = layout.lower().replace(" ", "-").replace("_", "-")
    if layout not in LAYOUTS:
        raise ToolError("Layouts: " + ", ".join(LAYOUTS) + ".")
    spots = LAYOUTS[layout]
    if not titles or len(titles) > len(spots):
        raise ToolError(f"The {layout} layout takes 1 to {len(spots)} windows.")
    return [arrange_window(t, spot) for t, spot in zip(titles, spots)]


# --------------------------------------------------------------------------- keyboard and mouse (SendInput)


_VK = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "enter": 0x0D, "return": 0x0D,
       "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "space": 0x20,
       "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21,
       "pagedown": 0x22, **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def _send(inputs: list) -> None:
    import ctypes

    arr = (type(inputs[0]) * len(inputs))(*inputs)
    _user32().SendInput(len(inputs), arr, ctypes.sizeof(type(inputs[0])))


def _input_types():
    import ctypes
    from ctypes import wintypes

    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    return INPUT, KEYBDINPUT, MOUSEINPUT, _U


def type_text(text: str) -> int:
    from .desk import TAKEOVER

    TAKEOVER.check("typing")
    _need_windows("Typing")
    INPUT, KEYBDINPUT, _, U = _input_types()
    events = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            events += [INPUT(1, U(ki=KEYBDINPUT(0x0D, 0, 0, 0, 0))), INPUT(1, U(ki=KEYBDINPUT(0x0D, 0, 2, 0, 0)))]
            continue
        for unit in ch.encode("utf-16-le").decode("utf-16-le"):
            code = ord(unit)
            events += [INPUT(1, U(ki=KEYBDINPUT(0, code, 0x0004, 0, 0))),          # KEYEVENTF_UNICODE
                       INPUT(1, U(ki=KEYBDINPUT(0, code, 0x0004 | 0x0002, 0, 0)))]
    for i in range(0, len(events), 200):
        _send(events[i:i + 200])
        time.sleep(0.02)
    TAKEOVER.placed()
    return len(text)


def press_keys(combo: str) -> str:
    from .desk import TAKEOVER

    TAKEOVER.check("pressing keys")
    _need_windows("Pressing keys")
    INPUT, KEYBDINPUT, _, U = _input_types()
    keys = []
    for part in combo.lower().replace(" ", "").split("+"):
        if part in _VK:
            keys.append(_VK[part])
        elif len(part) == 1 and part.isalnum():
            keys.append(ord(part.upper()))
        else:
            raise ToolError(f"Unknown key {part!r}. Use names like ctrl, alt, shift, win, enter, tab, esc, f5, a-z.")
    down = [INPUT(1, U(ki=KEYBDINPUT(k, 0, 0, 0, 0))) for k in keys]
    up = [INPUT(1, U(ki=KEYBDINPUT(k, 0, 2, 0, 0))) for k in reversed(keys)]
    _send(down + up)
    TAKEOVER.placed()
    return combo


def click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    from .desk import TAKEOVER

    TAKEOVER.check("clicking")
    _need_windows("Clicking")
    INPUT, _, MOUSEINPUT, U = _input_types()
    user32 = _user32()
    user32.SetCursorPos(int(x), int(y))
    downf, upf = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[button]
    events = [INPUT(0, U(mi=MOUSEINPUT(0, 0, 0, downf, 0, 0))), INPUT(0, U(mi=MOUSEINPUT(0, 0, 0, upf, 0, 0)))]
    _send(events * (2 if double else 1))
    TAKEOVER.placed(int(x), int(y))
    return f"{'double-' if double else ''}{button} click at {x},{y}"


# --------------------------------------------------------------------------- screen


def shots_dir() -> Path:
    d = data_dir() / "screenshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def screenshot() -> dict[str, Any]:
    import mss
    import mss.tools

    try:
        with mss.mss() as sct:
            mon = sct.monitors[1]
            img = sct.grab(mon)
            sid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
            path = shots_dir() / f"{sid}.png"
            mss.tools.to_png(img.rgb, img.size, output=str(path))
    except Exception as exc:  # noqa: BLE001 - no display, locked session, ...
        raise ToolError(f"Could not take a screenshot: {exc}") from exc
    old = sorted(shots_dir().glob("*.png"))[:-50]  # keep the last 50
    for p in old:
        p.unlink(missing_ok=True)
    return {"id": sid, "path": str(path), "width": img.size[0], "height": img.size[1]}


def shot_path(sid: str) -> Path:
    if not sid or any(c in sid for c in "/\\.:"):
        raise ToolError("Unknown screenshot id.")
    p = shots_dir() / f"{sid}.png"
    if not p.exists():
        raise ToolError("That screenshot no longer exists.")
    return p


def compare(a: str, b: str) -> dict[str, Any]:
    from PIL import Image, ImageChops

    with Image.open(shot_path(a)) as ia, Image.open(shot_path(b)) as ib:
        if ia.size != ib.size:
            return {"changed_percent": 100.0, "box": None, "note": "the screen size changed"}
        diff = ImageChops.difference(ia.convert("L"), ib.convert("L")).point(lambda v: 255 if v > 24 else 0)
        box = diff.getbbox()
        hist = diff.histogram()
        changed = hist[255] / (ia.size[0] * ia.size[1]) * 100
    return {"changed_percent": round(changed, 3), "box": box}


def png_for_ai(path: Path, max_side: int = 1600) -> bytes:
    """A smaller PNG for the AI to look at (keeps detail, cuts upload size)."""
    import io

    from PIL import Image

    with Image.open(path) as im:
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return buf.getvalue()


# --------------------------------------------------------------------------- tools


def build_computer_tools(look: Any, remember: Any = None) -> dict[str, Tool]:
    """`look(png_bytes, question) -> str` sends an image to a vision-capable brain (see agent.Assistant.look)."""
    s, i, b = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}

    async def status(a):
        st = system_status()
        bat = f", battery {st['battery']['percent']}%" if st["battery"] else ""
        return ToolResult(True, f"{st['os']}: processor {st['cpu_percent']}% busy ({st['cpu_cores']} cores), memory "
                          f"{st['memory_percent']}% ({st['memory_used']} of {st['memory_total']}), disk {st['disk']} "
                          f"{st['disk_percent']}% full ({st['disk_free']} free){bat}, up {st['uptime_hours']} h. "
                          f"Largest programs: {', '.join(st['top_memory'])}.", st)

    async def diag(a):
        found = diagnose()
        lines = [f"[{f['level'].upper()}] {f['check']}: {f['found']}" + (f" Fix: {f['fix']}" if f["fix"] else "")
                 for f in found]
        return ToolResult(True, "\n".join(lines), {"findings": found})

    async def wins(a):
        ws = list_windows()
        return ToolResult(True, "\n".join(f"- {w['title']} ({w.get('app', '?')})" for w in ws) or "No windows.",
                          {"windows": ws})

    async def app(a):
        target = open_app(str(a.get("name", "")))
        return ToolResult(True, f"Opened {a.get('name')} ({target}).")

    async def focus(a):
        w = focus_window(str(a.get("title", "")))
        return ToolResult(True, f"Brought \"{w['title']}\" to the front.")

    async def frozen(a):
        hung = await asyncio.to_thread(not_responding)
        if not hung:
            return ToolResult(True, "Every window is responding.")
        return ToolResult(True, "Not responding: " + "; ".join(f"\"{w['title']}\" ({w.get('app', '?')})" for w in hung)
                          + ". Wait a minute, or end it with app_end (unsaved work in it may be lost).")

    async def ending(a):
        r = await asyncio.to_thread(end_app, str(a.get("name", "")))
        how = ("closed when asked" if r["closed"] and not r["ended"] else
               "did not close when asked, so it was ended" if r["ended"] else "closed")
        return ToolResult(True, f"{a.get('name')}: {how}. You can open it again with app_open.")

    async def arrange(a):
        mon = a.get("monitor")
        mon = int(mon) if str(mon or "").strip().isdigit() else None
        w = await asyncio.to_thread(arrange_window, str(a.get("title", "")), str(a.get("position", "")), mon)
        return ToolResult(True, f"Moved \"{w['title']}\" to {w['position']}" + (f" on monitor {mon}." if mon else "."))

    async def screens(a):
        ms = await asyncio.to_thread(monitors)
        return ToolResult(True, "\n".join(f"Monitor {i}: {m['area'][2] - m['area'][0]}x{m['area'][3] - m['area'][1]} "
                                          f"at ({m['area'][0]}, {m['area'][1]})" + (" (main)" if m["primary"] else "")
                                          for i, m in enumerate(ms, 1)) or "No monitor found.")

    async def layout(a):
        titles = a.get("titles") or []
        if isinstance(titles, str):
            titles = [t.strip() for t in titles.split(",") if t.strip()]
        done = await asyncio.to_thread(layout_windows, [str(t) for t in titles], str(a.get("layout", "")))
        return ToolResult(True, "Arranged: " + "; ".join(f"\"{w['title']}\" {w['position']}" for w in done) + ".")

    async def close(a):
        w = close_window(str(a.get("title", "")))
        return ToolResult(True, f"Asked \"{w['title']}\" to close (it may ask to save first).")

    async def typing(a):
        n = type_text(str(a.get("text", "")))
        return ToolResult(True, f"Typed {n} characters into the window in front.")

    async def keys(a):
        return ToolResult(True, f"Pressed {press_keys(str(a.get('keys', '')))}.")

    async def clicking(a):
        return ToolResult(True, click(int(a.get("x", 0)), int(a.get("y", 0)), str(a.get("button") or "left"),
                                      bool(a.get("double"))))

    async def shot(a):
        info = screenshot()
        return ToolResult(True, f"Screenshot {info['id']} taken ({info['width']}x{info['height']}); it stays on this "
                          "computer. Use screen_look to have it described, or screen_compare to check a change.", info)

    async def cmp(a):
        r = compare(str(a.get("before", "")), str(a.get("after", "")))
        return ToolResult(True, f"{r['changed_percent']}% of the screen changed" +
                          (f" (area {r['box']})." if r.get("box") else ".") + (f" {r['note']}" if r.get("note") else ""), r)

    async def see(a):
        sid = a.get("screenshot") or screenshot()["id"]
        question = str(a.get("question") or "Describe what is on the screen.")
        answer = await look(png_for_ai(shot_path(str(sid))), question)
        if remember is not None:  # what was seen is kept, to find the screen again later by its description
            try:
                remember("screen", shot_path(str(sid)).name, question, answer)
            except Exception:  # noqa: BLE001 - remembering is a bonus
                pass
        return ToolResult(True, answer)

    return {
        "system_status": Tool("system_status", "This computer's state: processor, memory, disk, battery, uptime and the "
                              "largest programs.", _obj({}, []), lambda a: Risk.READ, status),
        "system_diagnose": Tool("system_diagnose", "Check this computer for problems (disk, memory, processor, "
                                "internet, restarts, battery, Atlas's own errors) and suggest safe fixes.",
                                _obj({}, []), lambda a: Risk.READ, diag),
        "windows_list": Tool("windows_list", "List the open windows (title and app). Windows only.", _obj({}, []),
                             lambda a: Risk.READ, wins),
        "app_open": Tool("app_open", "Open an app by name, e.g. Notepad, Calculator, Settings, Word, or any Start menu "
                         "app. The user approves it.", _obj({"name": s}, ["name"]), lambda a: Risk.EXECUTE, app),
        "window_focus": Tool("window_focus", "Bring a window to the front by (part of) its title.",
                             _obj({"title": s}, ["title"]), lambda a: Risk.CONTROL, focus),
        "window_close": Tool("window_close", "Ask a window to close by (part of) its title.",
                             _obj({"title": s}, ["title"]), lambda a: Risk.CONTROL, close),
        "apps_not_responding": Tool("apps_not_responding", "Which windows are frozen (not responding), as Windows "
                                    "sees them.", _obj({}, []), lambda a: Risk.READ, frozen),
        "app_end": Tool("app_end", "Recovery for a frozen or stuck app: ask it to close, wait a few seconds, then end it. "
                        "Unsaved work in it may be lost. The user approves it.", _obj({"name": s}, ["name"]),
                        lambda a: Risk.EXECUTE, ending),
        "window_arrange": Tool("window_arrange", "Move a window: left, right, top, bottom, top-left, top-right, "
                               "bottom-left, bottom-right, center, maximize, minimize or restore.",
                               _obj({"title": s, "position": {"type": "string", "enum": list(POSITIONS)},
                                     "monitor": {"type": "integer", "description": "1 = leftmost; leave out for the "
                                                 "monitor the window is on"}},
                                    ["title", "position"]), lambda a: Risk.CONTROL, arrange),
        "monitors_list": Tool("monitors_list", "The monitors on this computer, left to right, with their sizes.",
                              _obj({}, []), lambda a: Risk.READ, screens),
        "window_layout": Tool("window_layout", "Arrange several windows at once: side-by-side (2), stacked (2), four "
                              "(up to 4) or focus (1, maximized). Give the window titles in order.",
                              _obj({"titles": {"type": "array", "items": s},
                                    "layout": {"type": "string", "enum": list(LAYOUTS)}}, ["titles", "layout"]),
                              lambda a: Risk.CONTROL, layout),
        "keyboard_type": Tool("keyboard_type", "Type text into the window in front (focus it first).",
                              _obj({"text": s}, ["text"]), lambda a: Risk.CONTROL, typing),
        "keyboard_keys": Tool("keyboard_keys", "Press a key combination, e.g. 'ctrl+s', 'alt+tab', 'enter', 'win'.",
                              _obj({"keys": s}, ["keys"]), lambda a: Risk.CONTROL, keys),
        "mouse_click": Tool("mouse_click", "Click at screen coordinates (from a screenshot).",
                            _obj({"x": i, "y": i, "button": s, "double": b}, ["x", "y"]), lambda a: Risk.CONTROL,
                            clicking),
        "screen_capture": Tool("screen_capture", "Take a screenshot (kept on this computer) and get its id.",
                               _obj({}, []), lambda a: Risk.READ, shot),
        "screen_compare": Tool("screen_compare", "Compare two screenshots by id to verify that an action changed the "
                               "screen.", _obj({"before": s, "after": s}, ["before", "after"]), lambda a: Risk.READ, cmp),
        "screen_look": Tool("screen_look", "Have an AI look at the screen (or a screenshot id) and answer a question "
                            "about it: read text, find buttons and their coordinates, spot errors. The image is sent "
                            "to the AI provider, so the user approves it.",
                            _obj({"question": s, "screenshot": s}, []), lambda a: Risk.EXTERNAL, see),
    }


def image_b64(png: bytes) -> str:
    return base64.b64encode(png).decode("ascii")
