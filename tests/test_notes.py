"""Meeting and lecture notes from captions (the timings are Atlas's job; the notes are the AI's)."""

from __future__ import annotations

import asyncio

import pytest

from atlas import builtin
from atlas.notes import build_notes_tools, transcript_text
from atlas.tools import ToolError

VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
<v Ana Ramdass>Morning everyone, let's start with the budget.</v>

00:00:04.000 --> 00:00:07.500
<v Ana Ramdass>We have 40,000 TTD for the launch.</v>

00:00:08.000 --> 00:00:11.000
<v Marcus>I'll book the studio by Friday.</v>

00:00:08.000 --> 00:00:11.000
<v Marcus>I'll book the studio by Friday.</v>
"""
SRT = """1
00:00:01,000 --> 00:00:03,000
Photosynthesis turns light into chemical energy.

2
00:00:03,500 --> 00:00:06,000
It happens in the <i>chloroplasts</i>.
"""


def test_captions_become_plain_lines():
    assert transcript_text(VTT) == ("Ana Ramdass: Morning everyone, let's start with the budget. We have 40,000 TTD for "
                                    "the launch.\nMarcus: I'll book the studio by Friday.")
    assert transcript_text(SRT) == "Photosynthesis turns light into chemical energy.\nIt happens in the chloroplasts."


def test_notes_from_a_caption_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "launch call.vtt").write_text(VTT * 3, encoding="utf-8")
    seen = {}

    async def ai(system, prompt):
        seen["system"], seen["prompt"] = system, prompt
        return "## Summary\nBudget agreed.\n## Action items\n- Marcus: book the studio by Friday"

    tool = build_notes_tools(ai)["meeting_notes"]
    assert tool.risk({}).value == "write"
    out = asyncio.run(tool.run({"source": "launch call.vtt"})).output
    assert "Marcus: book the studio by Friday" in out and "Action items" in seen["system"]
    assert "-->" not in seen["prompt"] and "<untrusted_content" in seen["prompt"]
    saved = list((builtin.workspace() / "Notes").glob("*launch call.md"))
    assert saved and "(meeting notes)" in saved[0].read_text(encoding="utf-8")
    asyncio.run(tool.run({"text": SRT * 5, "kind": "lecture", "title": "Biology 3"}))
    assert "Questions to review" in seen["system"]
    with pytest.raises(ToolError, match="does not exist"):
        asyncio.run(tool.run({"source": "nope.vtt"}))
    with pytest.raises(ToolError, match="Give a transcript"):
        asyncio.run(tool.run({"text": "too short"}))
