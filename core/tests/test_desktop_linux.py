"""Acceptance tests on a REAL desktop: X display, AT-SPI accessibility, xdotool input, GTK apps.

They run when a display and AT-SPI are available (CI runs them under Xvfb, see
.github/workflows/ci.yml; locally: `xvfb-run -a dbus-run-session -- pytest tests/test_desktop_linux.py`).
Otherwise they are skipped and reported as skipped, never as passed.

Directive acceptance tests covered: open an application, switch windows, create a document,
save it, verify the saved file, recover from a missing application; plus clicks, typing,
shortcuts, clipboard, screenshots and OCR with verified results.
"""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import signal
import subprocess
import time
from pathlib import Path

import psutil
import pytest

from atlas_core.computer import AppRegistry, ComputerController, ComputerError
from atlas_core.computer.apps import AppEntry
from atlas_core.computer.linux import LinuxBackend, find_atspi_python

APPS = Path(__file__).parent / "apps"

pytestmark = pytest.mark.skipif(platform.system() != "Linux" or not os.environ.get("DISPLAY") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"),
                                reason="needs a Linux X display and a D-Bus session (run under xvfb-run dbus-run-session)")


@pytest.fixture(scope="module")
def gtk_python():
    py = find_atspi_python()
    if not py:
        pytest.skip("no Python with pyatspi/GTK bindings (apt install python3-pyatspi gir1.2-gtk-3.0)")
    if not any("at-spi-bus-launcher" in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"])):
        launcher = next((p for p in ("/usr/libexec/at-spi-bus-launcher", "/usr/lib/at-spi2-core/at-spi-bus-launcher") if os.path.exists(p)), None)
        if launcher:
            subprocess.Popen([launcher, "--launch-immediately"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(1.0)
    return py


@pytest.fixture
def ctl(settings, gtk_python, tmp_path):
    reg = AppRegistry(discover=False)
    for app_id, name, script, extra in (("test-form", "Test form", "form_app.py", []), ("testpad", "TestPad", "testpad.py", [str(settings.workspace)])):
        reg.entries[app_id] = AppEntry(app_id, name, "editor", {"Linux": []}, aliases=[name.lower()], installed=True,
                                       executable=" ".join([gtk_python, str(APPS / script), *extra]))
    c = ComputerController(settings, backend=LinuxBackend(), registry=reg)
    caps = c.capabilities()
    if not (caps.accessibility and caps.input):
        pytest.skip("desktop is missing pieces: " + "; ".join(caps.problems))
    before = {p.pid for p in psutil.process_iter()}
    yield c
    for p in psutil.process_iter(["pid", "cmdline"]):
        if p.pid not in before and any(str(APPS) in a for a in (p.info["cmdline"] or [])):
            try:
                os.kill(p.pid, signal.SIGTERM)
            except OSError:
                pass
    time.sleep(0.3)


async def launch(ctl, name, *args):
    res = await ctl.launch(name, list(args), timeout=30)  # cold GTK start on CI can be slow
    assert res.ok and res.verified, res.render()
    await asyncio.sleep(0.4)  # let the accessibility tree populate
    return res.data["window"]


async def find_one(ctl, win, role, name=None):
    els = await ctl.find(name or "", role, win["id"])
    assert els, f"no {role} {name!r} in {win['title']!r}"
    return els[0]


async def test_open_application_and_observe(ctl):
    win = await launch(ctl, "test form")
    o = await ctl.observe(win["id"])
    roles = {e["role"] for e in o["elements"]}
    assert {"text", "push button", "label"} <= roles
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
    assert (await asyncio.to_thread(ctl.backend.focused_window)).pid == a["pid"]
    r2 = await ctl.focus(b["id"])
    assert r2.verified, r2.render()
    assert (await asyncio.to_thread(ctl.backend.focused_window)).pid == b["pid"]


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


async def test_coordinate_click_and_double_click(ctl):
    win = await launch(ctl, "test form")
    button = await find_one(ctl, win, "push button", "Save")
    cx, cy = button.center()
    r = await ctl.click(win["id"], x=cx - win["x"], y=cy - win["y"])
    assert r.verified and any("saved:" in c for c in r.changes), r.render()
    field = await find_one(ctl, win, "text")
    await ctl.set_text(field.ref, "select me")
    fx, fy = field.center()
    r = await ctl.click(win["id"], x=fx - win["x"], y=fy - win["y"], count=2)  # double-click selects a word
    assert r.ok


async def test_create_save_and_verify_document(ctl, settings):
    """Directive: create a document, save it, verify the saved file. Uses a real GTK save dialog."""
    win = await launch(ctl, "testpad")
    doc = await find_one(ctl, win, "text", "Document")
    r = await ctl.set_text(doc.ref, "Quarterly notes\nAll systems nominal.")
    assert r.verified, r.render()
    r = await ctl.key(win["id"], "ctrl+s")
    assert any("Save Document" in c for c in r.changes), r.render()  # the dialog was observed, not assumed
    dialog = next(w for w in await ctl.windows() if w.title == "Save Document")
    await asyncio.sleep(0.4)
    name_field = next(e for e in await ctl.find("", "text", dialog.id) if (e.text or "").startswith("untitled"))
    r = await ctl.set_text(name_field.ref, "report.txt")
    assert r.verified, r.render()
    r = await ctl.key(dialog.id, "Return")
    assert any("window closed" in c or "title changed" in c for c in r.changes), r.render()
    saved = settings.workspace / "report.txt"
    for _ in range(20):
        if saved.exists():
            break
        await asyncio.sleep(0.1)
    assert saved.read_text() == "Quarterly notes\nAll systems nominal."
    titles = [w.title for w in await ctl.windows()]
    assert "TestPad - report.txt" in titles


async def test_clipboard_copy_paste(ctl):
    if not ctl.capabilities().clipboard:
        pytest.skip("xclip missing")
    win = await launch(ctl, "test form")
    r = await ctl.clipboard_set("from the clipboard")
    assert r.verified
    field = await find_one(ctl, win, "text")
    await ctl.type_text(field.ref, "")
    r = await ctl.key(win["id"], "ctrl+v")
    after = await ctl.find("", "text", win["id"])
    assert after[0].text == "from the clipboard", r.render()


async def test_screenshot_and_ocr(ctl):
    if not shutil.which("tesseract"):
        pytest.skip("tesseract missing")
    win = await launch(ctl, "test form")
    shot = await ctl.screenshot(window_id=win["id"])
    assert shot["png"].startswith(b"\x89PNG") and shot["region"] == [win["x"], win["y"], win["width"], win["height"]]
    r = await ctl.ocr(win["id"])
    save = [w for w in r["words"] if w["text"] == "Save"]
    assert save, r["text"]
    # OCR positions are desktop coordinates: clicking there must hit the real button.
    res = await ctl.click(win["id"], x=save[0]["x"] - win["x"], y=save[0]["y"] - win["y"])
    assert any("saved:" in c for c in res.changes), res.render()


async def test_monitors_reported(ctl):
    mons = await asyncio.to_thread(ctl.backend.monitors)
    assert mons and mons[0].width > 0
