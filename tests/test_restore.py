"""Restore points before big changes: made at most once a day, every Windows answer said plainly."""

import pytest

from atlas import restore


def test_answers_from_windows_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(restore.sys, "platform", "win32")
    assert restore.make("Atlas: before X", tmp_path, lambda s: "MADE|\n") == ("made", 'Made a Windows restore point "Atlas: before X".')
    assert restore.made_today(tmp_path)
    assert restore.make("x", tmp_path, lambda s: "SKIPPED|A new system restore point cannot be created")[0] == "skipped"
    kind, note = restore.make("x", tmp_path, lambda s: "FAILED|The service cannot be started, it is disabled")
    assert kind == "failed" and "System Restore is turned off" in note
    assert restore.make("x", tmp_path, lambda s: "")[1].startswith("No restore point was made: Windows gave no answer")


def test_once_a_day_before_an_install_and_off_when_turned_off(tmp_path, monkeypatch):
    monkeypatch.setattr(restore.sys, "platform", "win32")
    calls = []

    def run(script):
        calls.append(script)
        assert "Checkpoint-Computer" in script and "RestorePointType MODIFY_SETTINGS" in script
        return "MADE|"

    assert restore.before_big_change("installing VLC", tmp_path, True, run).startswith("Made a Windows restore point")
    assert restore.before_big_change("installing GIMP", tmp_path, True, run) == ""  # already one today
    assert len(calls) == 1
    assert restore.before_big_change("installing GIMP", tmp_path / "other", False, run) == ""


def test_the_install_carries_the_note(monkeypatch):
    import asyncio

    from atlas import software

    monkeypatch.setattr(software, "install", lambda pid: f"Installed {pid}.")
    t = software.build_software_tools(lambda what: f"Made a Windows restore point \"Atlas: before {what}\".")
    out = asyncio.run(t["software_install"].run({"id": "VideoLAN.VLC"})).output
    assert out == 'Installed VideoLAN.VLC. (Made a Windows restore point "Atlas: before installing VideoLAN.VLC".)'


@pytest.mark.skipif(restore.sys.platform == "win32", reason="the non-Windows answer")
def test_not_on_other_systems(tmp_path):
    assert restore.make("x", tmp_path)[0] == "failed"
