"""Audiobooks and read-aloud scripts (a stand-in voice here; the real Windows voices in tests/windows_audio_check.py)."""

from __future__ import annotations

import asyncio
import wave

import pytest

from atlas import builtin
from atlas.audiobook import build_audio_tools, cast, chapters, script_lines


def fake_speak(text, out, voice="", rate=0):
    with wave.open(str(out), "wb") as w:  # a second of silence per 15 words
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
        w.writeframes(b"\0\0" * int(22050 * max(1, len(text.split()) / 15)))
    fake_speak.calls.append((text, voice))


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    fake_speak.calls = []
    return tmp_path


def test_chapters_scripts_and_the_cast():
    book = "Front matter.\n# The Market\nIt was early.\nChapter 2: Rain\nThe rain came.\n"
    assert chapters(book) == [("Opening", "Front matter."), ("The Market", "It was early."), ("Chapter 2: Rain", "The rain came.")]
    assert chapters("No headings at all.") == [("Opening", "No headings at all.")]
    lines = script_lines("ANA: Morning!\nThe sun rises.\nMarcus (quietly): Hush.\nANA: Why?")
    assert lines == [("ANA", "Morning!"), ("NARRATOR", "The sun rises."), ("MARCUS", "Hush."), ("ANA", "Why?")]
    roles = cast([sp for sp, _ in lines], ["Microsoft David", "Microsoft Zira", "Microsoft Mark"])
    assert roles == {"NARRATOR": "Microsoft David", "ANA": "Microsoft Zira", "MARCUS": "Microsoft Mark"}
    assert cast(["A", "B", "C"], ["Only One"])["C"] == "Only One"
    two = cast(["NARRATOR", "ANA", "MARCUS"], ["David", "Zira"])  # what a real Windows runner has
    assert two["ANA"] != two["MARCUS"]  # the two characters sound different from each other


def test_an_audiobook_and_a_cast_reading(ws):
    tools = build_audio_tools(speak=fake_speak, voices=lambda: ["Voice N", "Voice A", "Voice M"])
    assert tools["audiobook_make"].risk({}).value == "write"
    out = asyncio.run(tools["audiobook_make"].run({"text": "# One\n" + "word " * 30 + "\n# Two\n" + "word " * 30,
                                                     "title": "Salt Road"})).output
    assert out.startswith("Saved 2 chapter file(s) in Studio/Audiobooks/Salt Road")
    assert sorted(p.name for p in (builtin.workspace() / "Studio" / "Audiobooks" / "Salt Road").iterdir()) == ["01 One.wav", "02 Two.wav"]
    fake_speak.calls = []
    out = asyncio.run(tools["script_read"].run({"text": "ANA: Morning!\nThe sun rises.\nMARCUS: Hush.", "title": "Scene 1"})).output
    assert "The cast: Narrator: Voice N; Ana: Voice A; Marcus: Voice M" in out
    assert [v for _, v in fake_speak.calls] == ["Voice A", "Voice N", "Voice M"]
    f = next((builtin.workspace() / "Studio" / "Audiobooks").glob("*Scene 1.wav"))
    with wave.open(str(f)) as w:
        assert w.getnframes() == 3 * 22050  # the three parts, joined


def test_expressive_reading_is_valid_ssml_and_plain_stays_plain(ws):
    import xml.dom.minidom

    from atlas.audiobook import expressive

    x = expressive('It was early. "Who is there?" she asked... Not a *sound* — nothing.\n\nThe rain came! Over? Tom & Ana.')
    xml.dom.minidom.parseString(x)  # well-formed, with & escaped
    assert x.startswith('<speak version="1.0"') and 'xml:lang="en-US"' in x
    assert '<prosody pitch="high" rate="medium">Who is there?</prosody>' in x
    assert x.count('<break time="500ms"/>') == 1 and x.count('<break time="250ms"/>') == 1
    assert '<break time="700ms"/>' in x and '<emphasis level="strong">sound</emphasis>' in x
    assert '<prosody pitch="high" volume="loud">The rain came!</prosody>' in x and "Tom &amp; Ana." in x
    tools = build_audio_tools(fake_speak, lambda: ["Voice A"])
    asyncio.run(tools["audiobook_make"].run({"text": "It was early. The vendors came.", "title": "E"}))
    asyncio.run(tools["audiobook_make"].run({"text": "It was early. The vendors came.", "title": "P", "plain": True}))
    assert fake_speak.calls[0][0].startswith("<speak") and not fake_speak.calls[1][0].startswith("<speak")
