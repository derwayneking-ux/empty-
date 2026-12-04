"""audio_transcribe: reads audio files in readable folders through the speech service; refuses video and big files."""

import pytest

from atlas_core.toolpick import groups_for
from atlas_core.tools import ToolError
from atlas_core.tools.audio import build_audio_tools


class FakeRouter:
    def __init__(self):
        self.got = []

    async def transcribe(self, audio, filename):
        self.got.append((len(audio), filename))
        return "Meeting notes: launch moves to Friday."


async def test_reads_an_audio_file(settings):
    (settings.workspace / "memo.m4a").write_bytes(b"\0" * 2000)
    r = FakeRouter()
    t = build_audio_tools(settings, r)["audio_transcribe"]
    out = await t.run({"path": str(settings.workspace / "memo.m4a")})
    assert out.ok and "launch moves to Friday" in out.output and "untrusted_content" in out.output
    assert r.got == [(2000, "memo.m4a")]


async def test_refuses_video_other_files_and_outside(settings, tmp_path):
    t = build_audio_tools(settings, FakeRouter())["audio_transcribe"]
    (settings.workspace / "clip.mp4").write_bytes(b"x")
    (settings.workspace / "a.txt").write_text("x")
    for name, why in (("clip.mp4", "video"), ("a.txt", "isn't an audio file")):
        with pytest.raises(ToolError, match=why):
            await t.run({"path": str(settings.workspace / name)})
    with pytest.raises(ToolError, match="outside|denied"):
        await t.run({"path": "/etc/hostname"})


def test_audio_words_pick_the_file_tools():
    assert "files" in groups_for("summarise the voice note in my downloads")
    assert "files" in groups_for("what's said in meeting.mp3")
