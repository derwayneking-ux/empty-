import subprocess

import pytest

from atlas import software
from atlas.security import Risk, needs_approval
from atlas.tools import ToolError

TABLE = """\r   - \r\\ \r
Name                 Id                       Version   Match           Source
------------------------------------------------------------------------------
Mozilla Firefox      Mozilla.Firefox          133.0.3   Moniker: firefox winget
Firefox Nightly      Mozilla.Firefox.Nightly  135.0a1             winget
"""


def fake(monkeypatch, code=0, out=TABLE):
    calls = []
    monkeypatch.setattr(software, "winget", lambda: "winget.exe")

    def run(args, timeout):
        calls.append(args)
        return subprocess.CompletedProcess(args, code, out, "")

    monkeypatch.setattr(software, "_run", run)
    return calls


def test_parse_winget_table():
    rows = software.parse_table(TABLE)
    assert [r["id"] for r in rows] == ["Mozilla.Firefox", "Mozilla.Firefox.Nightly"]
    assert rows[0]["name"] == "Mozilla Firefox" and rows[0]["version"] == "133.0.3"
    assert software.parse_table("No package found matching input criteria.") == []


def test_search_and_install_build_safe_commands(monkeypatch):
    calls = fake(monkeypatch)
    assert software.search("firefox")[0]["id"] == "Mozilla.Firefox"
    assert software.install("Mozilla.Firefox") == "Installed Mozilla.Firefox."
    inst = calls[-1]
    assert inst[:5] == ["winget.exe", "install", "--id", "Mozilla.Firefox", "--exact"] and "--silent" in inst


@pytest.mark.parametrize("bad", ["", "a", "Foo.Bar && del C:\\", "x; rm -rf /", "--source=evil", "Foo Bar", "Foo|Bar"])
def test_install_rejects_anything_but_an_id(monkeypatch, bad):
    calls = fake(monkeypatch)
    with pytest.raises(ToolError):
        software.install(bad)
    assert calls == []


def test_install_outcomes(monkeypatch):
    fake(monkeypatch, code=0x8A15002B)
    assert "already installed" in software.install("Git.Git")
    fake(monkeypatch, code=1, out="Installer failed")
    with pytest.raises(ToolError, match="Installer failed"):
        software.install("Git.Git")


def test_install_asks_and_search_does_not():
    tools = software.build_software_tools()
    assert needs_approval(tools["software_install"].risk({"id": "Git.Git"}))
    assert tools["software_search"].risk({}) is Risk.EXECUTE_SAFE
    assert not needs_approval(Risk.EXECUTE_SAFE)


@pytest.mark.skipif(software.WINDOWS, reason="checks the message on other systems")
def test_not_windows_says_so():
    with pytest.raises(ToolError, match="Windows"):
        software.winget()
