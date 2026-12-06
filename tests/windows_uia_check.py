"""Real check on a Windows desktop: Atlas reads and operates a real form and real Microsoft Edge tabs through UI
Automation. Run by CI on a throwaway Windows runner."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

from atlas import uia
from atlas.tools import ToolError

if not uia.WINDOWS:
    sys.exit("This check runs on Windows only.")

tmp = Path(tempfile.mkdtemp(prefix="atlas-uia-"))


def step(name, fn):
    try:
        out = fn()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        sys.exit(1)
    print(f"ok   {name}")
    return out


def wait_for(fn, what, seconds=40):
    end = time.time() + seconds
    last = None
    while time.time() < end:
        try:
            r = fn()
            if r:
                return r
        except ToolError as exc:
            last = exc
        time.sleep(1)
    raise AssertionError(f"timed out waiting for {what} ({last})")


def expect(cond, msg):
    if not cond:
        raise AssertionError(msg)


# ------------------------------------------------------------------ a real Windows form
out_file = tmp / "form-result.txt"
FORM = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form; $f.Text = 'Atlas UIA Test'; $f.Width = 460; $f.Height = 260; $f.TopMost = $true
$t = New-Object Windows.Forms.TextBox; $t.AccessibleName = 'Your name'; $t.Top = 20; $t.Left = 120; $t.Width = 220
$c = New-Object Windows.Forms.CheckBox; $c.Text = 'Subscribe'; $c.Top = 60; $c.Left = 120
$b = New-Object Windows.Forms.Button; $b.Text = 'Submit'; $b.Top = 100; $b.Left = 120
$d = New-Object Windows.Forms.Button; $d.Text = 'Disabled action'; $d.Enabled = $false; $d.Top = 140; $d.Left = 120; $d.Width = 160
$b.Add_Click({ [IO.File]::WriteAllText($env:ATLAS_FORM_OUT, "$($t.Text)|$($c.Checked)") })
$f.Controls.AddRange(@($t, $c, $b, $d))
[void]$f.ShowDialog()
"""
form = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-Command", FORM], env={**os.environ, "ATLAS_FORM_OUT": str(out_file)})
try:
    items = step("list the form's controls", lambda: wait_for(lambda: uia.run("list", "Atlas UIA Test"), "the form"))
    kinds = {(i["type"], i["name"]) for i in items}
    print("     ", sorted(kinds))
    step("it sees the field, checkbox and buttons", lambda: expect(
        {("Edit", "Your name"), ("CheckBox", "Subscribe"), ("Button", "Submit")} <= kinds, kinds))
    step("it sees the greyed-out button as greyed out", lambda: expect(
        any(i["name"] == "Disabled action" and not i["enabled"] for i in items), "enabled?"))
    step("fill in the name", lambda: uia.run("fill", "Atlas UIA Test", "Your name", "Ada Lovelace"))
    step("the field holds the name", lambda: expect(
        any(i["name"] == "Your name" and i.get("value") == "Ada Lovelace" for i in uia.run("list", "Atlas UIA Test")), "value"))
    step("tick the checkbox", lambda: uia.run("press", "Atlas UIA Test", "Subscribe"))
    step("the checkbox is ticked", lambda: expect(
        any(i["name"] == "Subscribe" and i.get("checked") for i in uia.run("list", "Atlas UIA Test")), "not ticked"))

    def refused():
        try:
            uia.run("press", "Atlas UIA Test", "Disabled action")
        except ToolError as exc:
            return "greyed out" in str(exc)
        return False
    step("a greyed-out button is not pressed", lambda: expect(refused(), "pressed a disabled button"))
    step("press Submit", lambda: uia.run("press", "Atlas UIA Test", "Submit", kind="Button"))
    got = step("the form received what Atlas filled in", lambda: wait_for(
        lambda: out_file.exists() and out_file.read_text(encoding="utf-8"), "the form's result", 10))
    step("…exactly", lambda: expect(got == "Ada Lovelace|True", got))

    def missing():
        try:
            uia.run("press", "Atlas UIA Test", "No such button")
        except ToolError as exc:
            return "Nothing called" in str(exc)
        return False
    step("a missing control is reported, not guessed", lambda: expect(missing(), "no error"))
finally:
    form.kill()

# ------------------------------------------------------------------ real Edge tabs
profile = tmp / "edge-profile"
pages = []
for n in ("One", "Two"):
    p = tmp / f"tab{n}.html"
    p.write_text(f"<!doctype html><title>Atlas Tab {n}</title><h1>Tab {n}</h1>", encoding="utf-8")
    pages.append(p.as_uri())
subprocess.Popen(["cmd", "/c", "start", "", "msedge", "--no-first-run", "--no-default-browser-check", "--new-window",
                  f"--user-data-dir={profile}", *pages])
try:
    def names():
        return [i["name"] for i in uia.run("list", "Edge", kind="TabItem")]
    tabs = step("list Edge's tabs", lambda: wait_for(
        lambda: (lambda n: n if any("Atlas Tab One" in x for x in n) and any("Atlas Tab Two" in x for x in n) else None)(names()),
        "both tabs", 60))
    print("     ", tabs)
    step("switch to tab One", lambda: uia.run("press", "Edge", "Atlas Tab One", kind="TabItem"))
    step("tab One is now the current tab", lambda: wait_for(lambda: any(
        "Atlas Tab One" in i["name"] and i.get("selected") for i in uia.run("list", "Edge", kind="TabItem")), "selection", 15))
    step("close tab Two", lambda: uia.run("closetab", "Edge", "Atlas Tab Two"))
    step("tab Two is gone and tab One is still open", lambda: wait_for(
        lambda: (lambda n: not any("Atlas Tab Two" in x for x in n) and any("Atlas Tab One" in x for x in n))(names()),
        "tab Two to close", 15))
finally:
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() == "msedge.exe" and str(profile) in " ".join(p.info["cmdline"] or []):
                p.kill()
        except psutil.Error:
            pass
# ------------------------------------------------------------------ Windows Settings, opened and read for real
from atlas import extras  # noqa: E402

step("open the Settings page 'about'", lambda: extras.open_settings("about"))
try:
    def about_page():
        names = " ".join(i["name"] for i in uia.run("list", "Settings"))
        return names if any(k in names for k in ("Device specifications", "Windows specifications", "About")) else None
    shown = step("the real Settings window shows the About page", lambda: wait_for(about_page, "the About page", 90))
    print("     ", shown[:200])
finally:
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == "systemsettings.exe":
                p.kill()
        except psutil.Error:
            pass
# a real pop-up: Atlas reads its message and buttons, and presses the one the user chose
import ctypes  # noqa: E402
import threading  # noqa: E402

answer = {}
threading.Thread(target=lambda: answer.setdefault("r", ctypes.windll.user32.MessageBoxW(
    None, "Keep the changes to the shopping list?", "Atlas pop-up test", 0x4)), daemon=True).start()  # MB_YESNO


def the_popup():
    found = [p for p in uia.run("popups", "") if p["title"] == "Atlas pop-up test"]
    return found[0] if found else None


pop = step("the pop-up is found, with its message and buttons", lambda: wait_for(the_popup, "the pop-up", 20))
if "shopping list" not in pop["text"] or not {"Yes", "No"} <= set(pop["buttons"]):
    print(f"FAIL the pop-up was not read right: {pop}")
    sys.exit(1)
step("press the button the user chose (No)", lambda: uia.run("press", "Atlas pop-up test", "No"))
step("the app got that answer", lambda: wait_for(lambda: answer.get("r"), "the answer", 10))
if answer["r"] != 7:  # IDNO
    print(f"FAIL the pop-up answered {answer['r']}, not No")
    sys.exit(1)
print("WINDOWS UI AUTOMATION CHECK PASSED")
