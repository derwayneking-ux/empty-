"""PC power and songs from the Music folder (ideas from the Jarvis Desktop Voice Assistant project, made safe)."""

import asyncio
import random
from pathlib import Path

import pytest

from atlas_core.security import ALWAYS_ASK, Risk
from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError
from atlas_core.tools.pcpower import Power, build_pcpower_tools, pick, power_risk, songs


def run(coro):
    return asyncio.run(coro)


class Recorder:
    def __init__(self, code=0, out=""):
        self.cmds, self.code, self.out = [], code, out

    def __call__(self, cmd):
        self.cmds.append(cmd)
        return self.code, self.out


def test_only_lock_and_cancel_skip_the_question():
    for action in ("sleep", "sign_out", "restart", "shut_down"):
        assert power_risk({"action": action}) in ALWAYS_ASK
    assert power_risk({"action": "lock"}) == Risk.PERSONAL
    assert power_risk({"action": "cancel"}) == Risk.PERSONAL
    assert power_risk({"action": "anything else"}) in ALWAYS_ASK


def test_windows_restart_and_shutdown_wait_and_never_force():
    rec = Recorder()
    p = Power("win32", rec)
    assert "60 seconds" in p.do("restart")
    assert "60 seconds" in p.do("shut_down")
    for cmd in rec.cmds:
        assert cmd[0] == "shutdown" and "/f" not in cmd and "/t" in cmd and cmd[cmd.index("/t") + 1] == "60"
    p.do("cancel")
    assert rec.cmds[-1] == ["shutdown", "/a"]
    p.do("lock")
    assert rec.cmds[-1] == ["rundll32.exe", "user32.dll,LockWorkStation"]


def test_windows_sleep_uses_suspend_not_rundll32():
    called = []
    rec = Recorder()
    Power("win32", rec, sleep_windows=lambda: called.append(1)).do("sleep")
    assert called == [1] and rec.cmds == []


def test_failures_are_told_plainly():
    with pytest.raises(ToolError, match="Access is denied"):
        Power("win32", Recorder(1, "Access is denied.")).do("shut_down")
    assert "no restart or shutdown" in Power("win32", Recorder(1116, "")).do("cancel")
    with pytest.raises(ToolError, match="Unknown power action"):
        Power("win32", Recorder()).do("explode")


def test_linux_commands():
    rec = Recorder()
    Power("linux", rec).do("shut_down")
    assert rec.cmds[-1] == ["shutdown", "-h", "+1"]


def test_restart_the_song_is_not_a_power_request_by_itself():
    # The old project rebooted on any "restart". Here the word only offers the tool; the description steers media
    # requests to media_control, and restarting always asks first.
    assert "everyday" in groups_for("restart the song")
    assert "system" in groups_for("shut down the computer")
    assert "system" in groups_for("lock my laptop")


@pytest.fixture
def music(tmp_path: Path) -> Path:
    for rel in ["Bob Marley/Legend/03 Could You Be Loved.mp3", "Bob Marley/Legend/01 Is This Love.m4a",
                "Machel Montano/Like Ah Boss.mp3", "notes.txt", ".hidden/secret.mp3"]:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    return tmp_path


def test_finds_songs_by_title_artist_or_album(music: Path):
    files = songs(music)
    assert len(files) == 3  # not the .txt, not hidden folders
    assert pick("could you be loved", files, music)[0].stem == "03 Could You Be Loved"
    assert pick("like a boss machel", files, music)[0].stem == "Like Ah Boss"
    best, others = pick("bob marley legend", files, music)
    assert "Bob Marley" in str(best) and len(others) == 1
    assert pick("beethoven fifth", files, music)[0] is None
    assert pick("", files, music, random.Random(1))[0] in files


def test_play_local_music_opens_the_file_and_doesnt_overclaim(music: Path):
    opened = []
    tools = build_pcpower_tools(Power("win32", Recorder()), music, opened.append)
    r = run(tools["play_local_music"].run({"query": "is this love"}))
    assert opened and opened[0].name == "01 Is This Love.m4a"
    assert "can't confirm" in r.output
    with pytest.raises(ToolError, match="YouTube"):
        run(tools["play_local_music"].run({"query": "beethoven fifth"}))
    empty = build_pcpower_tools(Power("win32", Recorder()), music / "nothing", opened.append)
    with pytest.raises(ToolError, match="No song files"):
        run(empty["play_local_music"].run({}))
