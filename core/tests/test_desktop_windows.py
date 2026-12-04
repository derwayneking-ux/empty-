"""Acceptance tests on a REAL Windows desktop: UI Automation, SendInput, Win32 windows, WinForms apps.

They run on Windows with an interactive desktop (CI: the windows-latest runner, see
.github/workflows/windows.yml). Elsewhere they are skipped and reported as skipped, never as passed.
The same scenarios as tests/test_desktop_linux.py: open an application, switch windows, fill a
field and press a button, keyboard shortcuts, create and save a document through the real
Windows save dialog and verify the file, recover from a missing app, clipboard, screenshots.
"""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import time
from pathlib import Path

import psutil
import pytest

from atlas_core.computer import AppRegistry, ComputerController, ComputerError
from atlas_core.computer.apps import AppEntry

APPS = Path(__file__).parent / "apps"

pytestmark = pytest.mark.skipif(platform.system() != "Windows", reason="needs a Windows desktop")


@pytest.fixture
def ctl(settings):
    from atlas_core.computer.windows import WindowsBackend

    reg = AppRegistry(discover=False)
    ps = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-WindowStyle", "Hidden", "-File"]
    for app_id, name, script, extra in (("test-form", "Test form", "form_app.ps1", []),
                                        ("testpad", "TestPad", "testpad.ps1", [str(settings.workspace)])):
        reg.entries[app_id] = AppEntry(app_id, name, "editor", {"Windows": []}, aliases=[name.lower()], installed=True,
                                       executable=subprocess.list2cmdline([*ps, str(APPS / script), *extra]))
    c = ComputerController(settings, backend=WindowsBackend(), registry=reg)
    caps = c.capabilities()
    if not (caps.accessibility and caps.input):
        pytest.skip("desktop is missing pieces: " + "; ".join(caps.problems))
    before = {p.pid for p in psutil.process_iter()}
    yield c
    for p in psutil.process_iter(["pid", "cmdline"]):
        if p.pid not in before and any(str(APPS) in a for a in (p.info["cmdline"] or [])):
            try:
                p.kill()
            except psutil.Error:
                pass
    time.sleep(0.3)


def _diagnose(ctl, name, args) -> str:
    """Run the test app with its output captured, to show why it exited."""
    from atlas_core.computer.apps import split_command

    argv = split_command(ctl.registry.resolve(name).executable) + list(args)
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=8)
        return f"exit {r.returncode}; stdout {r.stdout[-800:]!r}; stderr {r.stderr[-1500:]!r}"
    except subprocess.TimeoutExpired:
        return "the app keeps running when started directly (so the launch path is at fault)"


async def launch(ctl, name, *args):
    res = await ctl.launch(name, list(args), timeout=30)
    assert res.ok and res.verified, res.render() + "\nDiagnosis: " + _diagnose(ctl, name, args)
    await asyncio.sleep(0.8)  # let the UI Automation tree populate
    return res.data["window"]


async def find_one(ctl, win, role, name=None):
    for _ in range(10):
        els = await ctl.find(name or "", role, win["id"])
        if els:
            return els[0]
        await asyncio.sleep(0.3)
    raise AssertionError(f"no {role} {name!r} in {win['title']!r}")


async def test_capabilities_report_windows_adapter(ctl):
    caps = ctl.capabilities()
    assert caps.platform == "windows" and caps.backend == "windows-uia"
    assert caps.accessibility and caps.input and caps.windows and caps.screenshots


async def test_open_application_and_observe(ctl):
    win = await launch(ctl, "test form")
    o = await ctl.observe(win["id"])
    roles = {e["role"] for e in o["elements"]}
    assert {"text", "push button", "label"} <= roles, roles
    assert o["target"]["title"] == "Atlas Test Form"


async def test_recover_from_missing_application(ctl):
    with pytest.raises(ComputerError, match="No installed application matches") as exc:
        await ctl.launch("definitely-not-installed-app")
    assert "might fit" in str(exc.value)


async def test_switch_windows(ctl):
    a = await launch(ctl, "test form", "Window A")
    b = await launch(ctl, "test form", "Window B")
    r1 = await ctl.focus(a["id"])
    assert r1.verified, r1.render()
    assert (await asyncio.to_thread(ctl.backend.focused_window)).id == a["id"]
    r2 = await ctl.focus(b["id"])
    assert r2.verified, r2.render()
    assert (await asyncio.to_thread(ctl.backend.focused_window)).id == b["id"]


async def test_fill_field_and_press_button_verified(ctl):
    win = await launch(ctl, "test form")
    field = await find_one(ctl, win, "text")
    r = await ctl.set_text(field.ref, "Ada")
    assert r.verified, r.render()
    button = await find_one(ctl, win, "push button", "Save")
    r = await ctl.press(button.ref, expect_name="Save")
    assert r.verified and any("saved: Ada" in c for c in r.changes), r.render()


async def test_keyboard_typing_and_shortcut(ctl):
    win = await launch(ctl, "test form")
    field = await find_one(ctl, win, "text")
    r = await ctl.type_text(field.ref, "typed by keyboard")
    assert r.verified, r.render()
    r = await ctl.key(win["id"], "F5")
    assert any("refreshed" in c for c in r.changes), r.render()


async def test_coordinate_click(ctl):
    win = await launch(ctl, "test form")
    button = await find_one(ctl, win, "push button", "Save")
    cx, cy = button.center()
    r = await ctl.click(win["id"], x=cx - win["x"], y=cy - win["y"])
    assert r.verified and any("saved:" in c for c in r.changes), r.render()


async def test_create_save_and_verify_document(ctl, settings):
    """Directive: create a document, save it, verify the saved file. Uses the real Windows save dialog."""
    win = await launch(ctl, "testpad")
    doc = await find_one(ctl, win, "text", "Document")
    r = await ctl.set_text(doc.ref, "Quarterly notes\nAll systems nominal.")
    assert r.verified, r.render()
    r = await ctl.key(win["id"], "ctrl+s")
    assert any("Save Document" in c for c in r.changes), r.render()  # the dialog was observed, not assumed
    dialog = next(w for w in await ctl.windows() if w.title == "Save Document")
    await asyncio.sleep(1.0)
    fields = []
    for _ in range(10):
        fields = [e for e in await ctl.find("", "text", dialog.id) if (e.text or "").startswith("untitled")]
        if fields:
            break
        await asyncio.sleep(0.3)
    assert fields, "file-name field not found in the save dialog"
    r = await ctl.set_text(fields[0].ref, "report.txt")
    assert r.verified, r.render()
    r = await ctl.key(dialog.id, "Return")
    assert any("window closed" in c or "title changed" in c for c in r.changes), r.render()
    saved = settings.workspace / "report.txt"
    for _ in range(50):
        if saved.exists():
            break
        await asyncio.sleep(0.1)
    assert saved.exists(), (f"files in workspace: {sorted(p.name for p in settings.workspace.iterdir())}; "
                            f"windows: {[w.title for w in await ctl.windows()]}; changes: {r.changes}")
    assert saved.read_text() == "Quarterly notes\nAll systems nominal."
    titles = [w.title for w in await ctl.windows()]
    assert "TestPad - report.txt" in titles


async def test_clipboard_roundtrip(ctl):
    r = await ctl.clipboard_set("from the clipboard\nline two")
    assert r.verified, r.render()
    got = await ctl.clipboard_get()
    assert got == "from the clipboard\nline two"


async def test_screenshot_of_window(ctl):
    win = await launch(ctl, "test form")
    shot = await ctl.screenshot(window_id=win["id"])
    assert shot["png"].startswith(b"\x89PNG") and shot["region"][2] > 50 and shot["region"][3] > 50


async def test_monitors_reported(ctl):
    mons = await asyncio.to_thread(ctl.backend.monitors)
    assert mons and mons[0].width > 0


async def test_stale_reference_is_refused(ctl):
    win = await launch(ctl, "test form")
    button = await find_one(ctl, win, "push button", "Save")
    with pytest.raises(ComputerError):
        await ctl.press(button.ref, expect_name="Delete everything")
    assert os.path.exists(APPS / "form_app.ps1")
