"""A real check on a Windows desktop: open Notepad, type into it, verify on screen, close it. Run on Windows:
    python tests/windows_control_check.py
Exits non-zero, with the reason, if any step fails."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time

os.environ.setdefault("ATLAS_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atlas import computer  # noqa: E402


def step(name, fn):
    t = time.monotonic()
    try:
        r = fn()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        sys.exit(1)
    print(f"ok   {name} ({time.monotonic() - t:.1f} s){': ' + str(r)[:160] if r is not None else ''}")
    return r


def wait_for_window(text, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        hits = [w for w in computer.list_windows() if text.lower() in (w["title"] + " " + str(w.get("app"))).lower()]
        if hits:
            return hits[0]
        time.sleep(0.5)
    raise RuntimeError(f"no window with {text!r}; open: {[w['title'] for w in computer.list_windows()][:15]}")


assert sys.platform == "win32", "run this on Windows"
step("system status", lambda: {k: v for k, v in computer.system_status().items() if k in ("os", "cpu_percent", "memory_percent")})
step("diagnose", lambda: [f"{f['check']}: {f['level']}" for f in computer.diagnose()])
step("open Notepad", lambda: computer.open_app("Notepad"))
w = step("its window appears", lambda: wait_for_window("notepad"))
before = step("screenshot before", lambda: computer.screenshot())
step("focus it", lambda: computer.focus_window(w["title"])["title"])
marker = f"Atlas typed this {int(time.time())}"
step("type text", lambda: computer.type_text(marker))
time.sleep(1.0)
after = step("screenshot after", lambda: computer.screenshot())
change = step("the screen changed", lambda: computer.compare(before["id"], after["id"]))
if change["changed_percent"] <= 0:
    print("FAIL typing did not change the screen")
    sys.exit(1)
step("press keys (select all)", lambda: computer.press_keys("ctrl+a"))
step("close Notepad", lambda: computer.close_window(w["title"])["title"])
time.sleep(2)
# Notepad asks whether to save typed text: answer "Don't save" with the keyboard, then confirm the window is gone.
leftover = [x for x in computer.list_windows() if "notepad" in str(x.get("app", "")).lower()]
if leftover:
    step("dismiss the save prompt", lambda: (computer.focus_window(leftover[0]["title"]), computer.press_keys("alt+n"),
                                              computer.press_keys("tab"))[-1])
    time.sleep(2)
    if [x for x in computer.list_windows() if "notepad" in str(x.get("app", "")).lower()]:
        import psutil

        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower() == "notepad.exe":
                p.kill()
        print("note Notepad's save prompt needed the process to be ended (Windows 11 Notepad keeps typed text)")
print("WINDOWS CONTROL CHECK PASSED")
