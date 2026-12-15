"""Video: real edits with ffmpeg on real clips (made here by ffmpeg), the original never changed."""

import asyncio
import shutil
import subprocess

import pytest

from atlas import builtin, video
from atlas.tools import ToolError

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed here")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "ws").mkdir()
    return tmp_path / "ws"


def _clip(path, seconds=4, size="640x360", tone=True, color="testsrc2"):
    args = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"{color}=size={size}:rate=30:duration={seconds}"]
    if tone:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest"]
    subprocess.run(args + ["-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _run(tools, **a):
    return asyncio.run(tools["video_edit"].run(a)).output


async def _look(png, question):
    _look.seen = (png, question)
    return "A test pattern with moving colours."


def test_edits_make_new_files_and_keep_the_original(ws):
    _clip(ws / "clip.mp4")
    (ws / "music.wav").write_bytes(b"")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=2",
                    str(ws / "music.wav")], check=True)
    before = (ws / "clip.mp4").read_bytes()
    t = video.build_video_tools(_look)
    assert "1.5 s" in _run(t, source="clip.mp4", action="trim", start="0:01", end="2.5")
    out = _run(t, source="clip.mp4", action="vertical")
    assert "1080x1920" in out and (ws / "Studio" / "Video" / "clip (vertical).mp4").is_file()
    assert "1080x1080" in _run(t, source="clip.mp4", action="square")
    m = video.info(ws / "Studio" / "Video" / "clip (trim).mp4")
    assert abs(m["seconds"] - 1.5) < 0.15 and m["audio"]
    cut = video.info(ws / "Studio" / "Video" / "clip (cut out).mp4") if _run(
        t, source="clip.mp4", action="cut_out", start=1, end=2) else None
    assert abs(cut["seconds"] - 3.0) < 0.2
    assert not video.info(ws / "Studio" / "Video" / "clip (mute).mp4")["audio"] if _run(t, source="clip.mp4", action="mute") else False
    _run(t, source="clip.mp4", action="speed", factor=2)
    assert abs(video.info(ws / "Studio" / "Video" / "clip (speed).mp4")["seconds"] - 2.0) < 0.2
    _run(t, source="clip.mp4", action="add_music", music="music.wav")
    m = video.info(ws / "Studio" / "Video" / "clip (add music).mp4")
    assert m["audio"] and abs(m["seconds"] - 4.0) < 0.2  # the music repeats under the whole clip
    assert "transcribe_offline" in _run(t, source="clip.mp4", action="extract_audio")
    assert (ws / "clip.mp4").read_bytes() == before  # never changed
    assert "(trim 2)" in _run(t, source="clip.mp4", action="trim", start=0, end=1)  # never over an earlier edit
    assert any(c["path"].startswith("Studio/Video/") for c in builtin.changes())


def test_join_captions_and_mistakes(ws):
    _clip(ws / "a.mp4", 2)
    _clip(ws / "b.mp4", 3, size="320x240", color="testsrc")
    (ws / "a.srt").write_text("1\n00:00:00,000 --> 00:00:01,500\nHello there\n", encoding="utf-8")
    t = video.build_video_tools(_look)
    out = _run(t, source="a.mp4", action="join", others=["b.mp4"])
    assert "640x360" in out and abs(video.info(ws / "Studio" / "Video" / "a (join).mp4")["seconds"] - 5.0) < 0.3
    _run(t, source="a.mp4", action="add_captions", captions="a.srt")
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", str(ws / "Studio" / "Video" / "a (add captions).mp4")],
                           capture_output=True, text=True).stdout
    assert "codec_type=subtitle" in probe
    with pytest.raises(ToolError, match="start must come before"):
        _run(t, source="a.mp4", action="trim", start=3, end=1)
    with pytest.raises(ToolError, match="One of: trim"):
        _run(t, source="a.mp4", action="explode")
    with pytest.raises(ToolError, match="captions_make makes one"):
        _run(t, source="a.mp4", action="add_captions")


def test_a_clip_is_understood_from_frames_across_it(ws):
    _clip(ws / "clip.mp4", 6)
    t = video.build_video_tools(_look)
    assert t["video_understand"].risk({}).value == "external"  # the frames go to the AI: the user approves it
    out = asyncio.run(t["video_understand"].run({"source": "clip.mp4", "question": "What colours are there?"})).output
    png, question = _look.seen
    assert out == "A test pattern with moving colours." and png[:8] == b"\x89PNG\r\n\x1a\n"
    assert "6 frames from a 6-second video" in question and question.endswith("What colours are there?")
    from io import BytesIO

    from PIL import Image
    assert Image.open(BytesIO(png)).size == (1440, 540)  # 3 across, 2 down, 480x270 each


def test_without_ffmpeg_atlas_says_how_to_get_it(monkeypatch):
    monkeypatch.setattr(video.shutil, "which", lambda name: None)
    monkeypatch.setattr(video.sys, "platform", "linux")
    with pytest.raises(ToolError, match="install ffmpeg"):
        video.ffmpeg()


def test_a_mission_step_for_the_editor_gets_the_video_tools_only(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.missions import ROLES, PLAN_PROMPT
    from atlas.server import create_app

    assert "editor" in ROLES and "editor (video, audio, captions)" in PLAN_PROMPT
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws2"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    seen = {}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen["tools"] = {t.get("name") or t.get("function", {}).get("name") for t in tools}
        seen["first"] = history[0]["content"]
        return llm.Reply("RESULT: ok", [], {"role": "assistant", "content": "RESULT: ok"})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        asyncio.run(app.state.assistant.work("Trim clip.mp4 to 10 seconds, make it vertical, add music.mp3", "editor"))
    assert {"video_edit", "video_info", "music_under", "captions_make"} <= seen["tools"]
    assert "keyboard_type" not in seen["tools"] and "email_send" not in seen["tools"]
    assert seen["first"].startswith("You are the video and audio editor")


def test_the_screen_is_recorded_for_real(ws, monkeypatch):
    import os
    import shutil
    import subprocess
    import time

    if not shutil.which("Xvfb"):
        pytest.skip("needs a virtual screen (Xvfb)")
    xvfb = subprocess.Popen(["Xvfb", ":97", "-screen", "0", "800x600x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1)
        monkeypatch.setenv("DISPLAY", ":97")
        t = video.build_video_tools(_look)
        assert t["screen_record"].risk({}).value == "control"  # it captures everything: the user approves it
        out = asyncio.run(t["screen_record"].run({"seconds": 2})).output
        assert "Recorded the screen for 2 s (800x600)" in out and "stays on this computer" in out
        saved = list((ws / "Studio" / "Video").glob("Screen *.mp4"))
        assert len(saved) == 1 and abs(video.info(saved[0])["seconds"] - 2) < 0.5
    finally:
        xvfb.kill()
    monkeypatch.setattr(video, "ffmpeg", lambda tool="ffmpeg": tool)
    monkeypatch.setattr(video.sys, "platform", "win32")  # on Windows: the whole desktop, every monitor
    args = video.record_args(ws / "x.mp4", 5)
    assert args[args.index("-f") + 1] == "gdigrab" and "desktop" in args and args[args.index("-t") + 1] == "5.0"
