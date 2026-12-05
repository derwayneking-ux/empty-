import json
import subprocess

import pytest

from atlas import uia
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError


def test_reading_is_free_and_acting_asks():
    t = uia.build_uia_tools()
    assert t["ui_elements"].risk({}) is Risk.READ and t["browser_tabs"].risk({}) is Risk.READ
    for n in ("ui_press", "ui_fill", "browser_tab_switch", "browser_tab_close"):
        assert needs_approval(t[n].risk({})), n


def test_inputs_go_in_environment_variables_not_the_script(monkeypatch):
    seen = {}
    monkeypatch.setattr(uia, "WINDOWS", True)

    def fake_run(args, **kw):
        seen["args"], seen["env"] = args, kw["env"]
        return subprocess.CompletedProcess(args, 0, json.dumps({"ok": True, "result": {"did": "filled",
                                           "element": {"name": "Your name", "type": "Edit"}}}), "")

    monkeypatch.setattr(uia.subprocess, "run", fake_run)
    evil = "x'); Remove-Item C:\\ -Recurse; ('"
    uia.run("fill", "Atlas $(evil)", "Your name", evil)
    assert seen["env"]["ATLAS_UIA_TEXT"] == evil and seen["env"]["ATLAS_UIA_WINDOW"] == "Atlas $(evil)"
    assert evil not in " ".join(seen["args"])  # the script is fixed; only the encoded constant script is passed
    assert seen["args"][:2] == ["powershell", "-NoProfile"] and "-EncodedCommand" in seen["args"]


def test_errors_from_windows_are_reported(monkeypatch):
    monkeypatch.setattr(uia, "WINDOWS", True)
    monkeypatch.setattr(uia.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(
        args, 0, json.dumps({"ok": False, "error": "No open window has 'Paint' in its title."}), ""))
    with pytest.raises(ToolError, match="Paint"):
        uia.run("list", "Paint")
    with pytest.raises(ToolError, match="Which window"):
        uia.run("list", "  ")


@pytest.mark.skipif(uia.WINDOWS, reason="checks the message on other systems")
def test_not_windows_says_so():
    with pytest.raises(ToolError, match="Windows"):
        uia.run("list", "Notepad")


def test_lines_show_state():
    assert uia._line({"type": "CheckBox", "name": "Subscribe", "checked": True, "enabled": True}) == "- CheckBox: Subscribe (checked)"
    assert uia._line({"type": "Button", "name": "Go", "enabled": False}) == "- Button: Go (greyed out)"
    assert uia._line({"type": "Edit", "name": "", "id": "q", "value": "hi", "enabled": True}) == "- Edit: q (value: hi)"
    assert uia.browser_window("chrome") == "Chrome" and uia.browser_window("") == "Edge"
