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


def wait_for_window_free(cond, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.25)
    raise AssertionError("it did not happen in time")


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
# ready-made app skills: open Documents in File Explorer and see its window, then close it
import asyncio  # noqa: E402

from atlas import appskills  # noqa: E402

skills = appskills.build_appskill_tools()
step("open Documents in File Explorer", lambda: asyncio.run(skills["explorer_open"].run({"folder": "Documents"})).output)
for _ in range(20):
    found = [x for x in computer.list_windows() if "Documents" in x["title"]]
    if found:
        break
    time.sleep(0.5)
if not found:
    print("FAIL File Explorer did not show Documents")
    sys.exit(1)
print(f"ok   File Explorer shows: {found[0]['title']}")
computer.close_window(found[0]["title"])

# window layouts: snap Notepad to the left half, then to the bottom-right quarter, and check where it really is
dpi = step("aware of each monitor's scaling", computer.set_dpi_aware)
if dpi == "unaware":
    print("FAIL Atlas could not tell Windows it handles scaling")
    sys.exit(1)
screens = step("the monitors", computer.monitors)
if not screens or not any(m["primary"] for m in screens):
    print("FAIL no main monitor found")
    sys.exit(1)
area = step("the screen's work area", computer.work_area)


def snapped(position):
    r = computer.arrange_window(w["title"], position)["rect"]
    x, y, cx, cy = computer.place(position, area)
    # Windows adds an invisible resize border of a few pixels around a window
    if not (abs(r[0] - x) <= 12 and abs(r[1] - y) <= 12 and abs((r[2] - r[0]) - cx) <= 24 and abs((r[3] - r[1]) - cy) <= 24):
        raise AssertionError(f"{position}: window at {r}, wanted {(x, y, x + cx, y + cy)}")
    return r


step("snap Notepad to the left half", lambda: snapped("left"))
step("snap Notepad to the bottom-right quarter", lambda: snapped("bottom-right"))
step("maximize it", lambda: computer.arrange_window(w["title"], "maximize")["rect"])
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
# the frozen-app playbook: nothing is frozen; then a Notepad is ended (asked to close first)
step("no window is frozen", lambda: [w["title"] for w in computer.not_responding()] or "none")
step("open Notepad again", lambda: computer.open_app("Notepad"))
step("its window appears", lambda: wait_for_window("notepad"))
r = step("end it with the recovery playbook", lambda: computer.end_app("notepad"))
time.sleep(1)
import psutil  # noqa: E402

if any((p.info["name"] or "").lower() == "notepad.exe" for p in psutil.process_iter(["name"])):
    print("FAIL Notepad is still running after app_end")
    sys.exit(1)
# the tray icon: it appears in the notification area, and stops cleanly
from atlas import tray  # noqa: E402

icon = step("the tray icon starts", lambda: tray.start("http://127.0.0.1:9", lambda: None))
step("it is shown in the notification area", lambda: wait_for_window_free(lambda: icon.visible, 10))
step("it stops cleanly", lambda: icon.stop())
from atlas import builtin  # noqa: E402

docs = step("Windows says where Documents is", lambda: str(builtin.documents_dir()))
import subprocess  # noqa: E402

ps = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('MyDocuments')"],
                    capture_output=True, text=True).stdout.strip()
if os.path.normcase(os.path.normpath(docs)) != os.path.normcase(os.path.normpath(ps)):
    print(f"FAIL Atlas found Documents at {docs}, Windows says {ps}")
    sys.exit(1)
step("cloud folders found on this runner", lambda: builtin.cloud_folders() or "none")
print("WINDOWS CONTROL CHECK PASSED")
