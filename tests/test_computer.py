"""System health, diagnosis, screenshots comparison, and the permission rules for operating the computer.
The real Windows flow (open Notepad, type, verify on screen, close) runs on Windows: tests/windows_control_check.py."""

from __future__ import annotations

import asyncio
import sys

import pytest
from PIL import Image

from atlas import computer
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))


def run(coro):
    return asyncio.run(coro)


def tools(look=None):
    async def default(png, q):
        return f"saw {len(png)} bytes: {q}"
    return computer.build_computer_tools(look or default)


def test_system_status_is_real():
    s = computer.system_status()
    assert 0 <= s["cpu_percent"] <= 100 and 0 < s["memory_percent"] < 100 and s["cpu_cores"] >= 1
    assert s["disk_free"].endswith("GB") and s["top_memory"]
    out = run(tools()["system_status"].run({})).output
    assert "processor" in out and "memory" in out


def test_diagnose_flags_problems(monkeypatch):
    fake = {"os": "X", "cpu_percent": 97.0, "cpu_cores": 4, "memory_percent": 96.0, "memory_used": "15 GB",
            "memory_total": "16 GB", "disk": "C:\\", "disk_percent": 97.0, "disk_free": "1.0 GB",
            "battery": {"percent": 9, "plugged_in": False}, "uptime_hours": 900, "top_memory": ["chrome (4 GB)"]}
    monkeypatch.setattr(computer, "system_status", lambda: fake)
    monkeypatch.setattr(computer, "_can_reach", lambda *a, **k: False)
    found = {f["check"]: f for f in computer.diagnose()}
    assert found["Disk space"]["level"] == "problem" and "Disk Clean-up" in found["Disk space"]["fix"]
    assert found["Memory"]["level"] == "problem" and "chrome" in found["Memory"]["found"]
    assert found["Processor"]["level"] == "warning"
    assert found["Internet"]["level"] == "problem"
    assert found["Restart"]["level"] == "warning" and found["Battery"]["level"] == "warning"


def test_screenshot_comparison_verifies_change():
    d = computer.shots_dir()
    Image.new("RGB", (200, 100), "white").save(d / "a.png")
    im = Image.new("RGB", (200, 100), "white")
    for x in range(20, 60):
        for y in range(10, 30):
            im.putpixel((x, y), (0, 0, 0))
    im.save(d / "b.png")
    same = computer.compare("a", "a")
    assert same["changed_percent"] == 0 and same["box"] is None
    diff = computer.compare("a", "b")
    assert diff["changed_percent"] == 4.0 and diff["box"] == (20, 10, 60, 30)
    for bad in ["../x", "a.png", "c:\\x", ""]:
        with pytest.raises(ToolError):
            computer.shot_path(bad)


def test_looking_at_the_screen_sends_a_smaller_image():
    d = computer.shots_dir()
    Image.new("RGB", (3000, 2000), "navy").save(d / "big.png")
    seen = {}

    async def look(png, q):
        seen["png"], seen["q"] = png, q
        return "a blue screen"

    out = run(tools(look)["screen_look"].run({"screenshot": "big", "question": "what colour?"}))
    assert out.output == "a blue screen" and seen["q"] == "what colour?"
    import io
    with Image.open(io.BytesIO(seen["png"])) as im:
        assert max(im.size) == 1600


def test_permission_rules_for_operating_the_computer():
    t = tools()
    never = ["system_status", "system_diagnose", "windows_list", "screen_capture", "screen_compare"]
    always = ["app_open", "window_focus", "window_close", "keyboard_type", "keyboard_keys", "mouse_click", "screen_look"]
    for n in never:
        assert not needs_approval(t[n].risk({})), n
    for n in always:
        assert needs_approval(t[n].risk({})), n
    assert t["keyboard_type"].risk({}) == Risk.CONTROL and t["app_open"].risk({}) == Risk.EXECUTE


def test_known_apps_and_unknown_ones():
    assert computer.find_app("Notepad") == "notepad.exe" and computer.find_app("settings") == "ms-settings:"
    with pytest.raises(ToolError, match="Could not find"):
        computer.open_app("definitely-not-an-app-xyz")


@pytest.mark.skipif(sys.platform == "win32", reason="on Windows these really run (windows_control_check.py)")
def test_windows_only_tools_say_so_elsewhere():
    t = tools()
    for name, args in [("windows_list", {}), ("keyboard_type", {"text": "x"}), ("keyboard_keys", {"keys": "ctrl+s"}),
                       ("mouse_click", {"x": 1, "y": 1}), ("window_focus", {"title": "x"})]:
        with pytest.raises(ToolError, match="Windows only"):
            run(t[name].run(args))


def test_bad_key_names_are_refused(monkeypatch):
    monkeypatch.setattr(computer, "_need_windows", lambda what: None)
    with pytest.raises(ToolError, match="Unknown key"):
        computer.press_keys("ctrl+banana")


def test_window_positions_fill_the_work_area():
    import pytest as _pytest

    from atlas import computer
    from atlas.tools import ToolError

    area = (0, 0, 1920, 1040)  # a 1080p screen without its taskbar
    assert computer.place("left", area) == (0, 0, 960, 1040)
    assert computer.place("right", area) == (960, 0, 960, 1040)
    assert computer.place("bottom-right", area) == (960, 520, 960, 520)
    assert computer.place("center", area) == (320, 173, 1280, 693)
    odd = (0, 40, 1367, 768)  # a taskbar at the top, an odd width: nothing lost between halves
    l, r = computer.place("left", odd), computer.place("right", odd)
    assert l[0] + l[2] == r[0] and r[0] + r[2] == 1367
    with _pytest.raises(ToolError, match="Layouts: side-by-side"):
        computer.layout_windows(["a"], "diagonal")
    with _pytest.raises(ToolError, match="takes 1 to 2 windows"):
        computer.layout_windows(["a", "b", "c"], "side-by-side")


def test_the_right_monitor_for_a_window():
    from atlas import computer

    screens = [{"area": (0, 0, 1920, 1080), "work": (0, 0, 1920, 1040), "primary": True},
               {"area": (1920, 0, 4480, 1440), "work": (1920, 0, 4480, 1400), "primary": False}]
    assert computer.monitor_for((2000, 100, 2600, 700), screens)["work"] == (1920, 0, 4480, 1400)  # on the second one
    assert computer.monitor_for((1800, 0, 2100, 500), screens)["work"] == (1920, 0, 4480, 1400)   # mostly the second
    assert computer.monitor_for((-5000, 0, -4000, 10), screens)["primary"] is True                 # off screen: main
    assert computer.monitor_for((0, 0, 10, 10), screens, 2)["work"][0] == 1920                     # asked for
    with pytest.raises(computer.ToolError, match="no monitor 3"):
        computer.monitor_for((0, 0, 10, 10), screens, 3)
    # the left half of the second (larger, scaled) monitor, in its own pixels
    assert computer.place("left", (1920, 0, 4480, 1400)) == (1920, 0, 1280, 1400)
    assert computer.set_dpi_aware() in ("not Windows", "per-monitor v2", "per-monitor", "system", "unaware")
