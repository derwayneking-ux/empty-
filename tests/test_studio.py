"""The creative studio: critic, style, social drafts and launch kit (the AI is a stand-in; Atlas's own rules are real)."""

from __future__ import annotations

import asyncio
import json

import pytest

from atlas import builtin
from atlas.security import needs_approval
from atlas.studio import LIMITS, build_studio_tools, fit, style_profile
from atlas.tools import ToolError

SAMPLE = ("I walked down to the savannah early. The air was cool. Nobody else was there yet, just the vendors setting "
          "up, and the smell of coconut water everywhere! I love this hour. I love how quiet the city gets before it "
          "wakes; it feels like mine. Later the traffic comes, the horns, the heat - but not yet. Not yet. I sat on the "
          "wall and watched the sky turn pink over the hills, and I thought about Granny, who used to bring me here. "
          "She'd say the morning belongs to people who show up for it. I think she was right. I didn't stay long. ") * 2


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    return tmp_path


def run(tools, name, **a):
    return asyncio.run(tools[name].run(a)).output


def test_the_style_profile_is_measured_not_guessed():
    p = style_profile(SAMPLE)
    assert p["words"] > 150 and 5 < p["average_sentence"] < 15 and p["short_sentences"] > 30
    assert "love" in p["favourite_words"] and "not yet" in p["phrases"]
    assert p["per_1000_words"]["exclamation marks"] > 0 and p["contractions"] > 0
    with pytest.raises(ToolError, match="80 words or more"):
        style_profile("Too short to learn from.")


def test_posts_fit_each_platform():
    long = "Big news! " + "The new single drops Friday and it is the best thing we have made. " * 10
    x = fit(long, LIMITS["x"])
    assert len(x) <= 280 and not x.endswith(" ")
    assert fit("Short.", 280) == "Short."
    assert fit("word " * 100, 50).endswith("…") and len(fit("word " * 100, 50)) <= 50


def test_studio_tools_write_files_and_never_post(ws):
    seen = {}

    async def ai(system, prompt):
        seen.setdefault("systems", []).append(system)
        if "social media posts" in system:
            return json.dumps({"x": "Out Friday! " + "So proud of this one. " * 20, "Instagram": "New single Friday 🎶 #soca"})
        if "launch kit" in system:
            return json.dumps({"blurb": "A soca single about early mornings.", "tagline": "Morning belongs to you",
                               "announcement_email": "Subject: It's here\n\nHello [name], ...", "press_note": "Press...",
                               "posts": {"x": "Friday!", "facebook": "Friday on all platforms."},
                               "checklist": ["Book the studio", "Send the press note"]})
        if "honest, experienced editor" in system:
            assert "<untrusted_content" in prompt
            return "## Verdict\nPromising but slow. 6/10."
        return "A new paragraph in your voice."

    tools = build_studio_tools(ws / "data", ai)
    assert all(needs_approval(tools[n].risk({})) for n in ("critique", "write_like_me", "social_drafts", "launch_kit"))
    out = run(tools, "critique", text=SAMPLE, kind="poem", title="Savannah")
    assert out.startswith("## Verdict") and "be honest" not in out
    assert "imagery" in seen["systems"][-1] and "do not flatter" in seen["systems"][-1]
    assert list((builtin.workspace() / "Studio" / "Critiques").glob("*Savannah.md"))
    with pytest.raises(ToolError, match="not learnt your style"):
        run(tools, "write_like_me", request="a note to my band")
    assert "Atlas learnt your style" in run(tools, "style_learn", text=SAMPLE)
    run(tools, "write_like_me", request="a note to my band")
    assert "Sentences average" in seen["systems"][-1]
    out = run(tools, "social_drafts", about="Our new single comes out Friday", platforms=["twitter", "ig", "myspace"])
    assert "Drafts (not posted)" in out and "(shortened by Atlas to fit)" in out
    saved = next((builtin.workspace() / "Studio" / "Social").glob("*.md")).read_text(encoding="utf-8")
    assert "## X (" in saved and "## Instagram (" in saved and "Atlas never posts" in saved
    out = run(tools, "launch_kit", what="A soca single about early mornings", date="5 June", title="Morning")
    folder = builtin.workspace() / "Studio" / "Launch" / "Morning"
    assert sorted(p.name for p in folder.iterdir()) == ["Announcement email.md", "Blurb.md", "Checklist.md",
                                                        "Posts.md", "Press note.md", "Tagline.md"]
    assert "- [ ] Book the studio" in (folder / "Checklist.md").read_text(encoding="utf-8")
    assert "Tagline: Morning belongs to you" in out


def test_covers_and_thumbnails(ws):
    from PIL import Image

    from atlas.covers import build_cover_tools, make_cover

    tool = build_cover_tools()["cover_make"]
    assert tool.risk({}).value == "write"
    out = asyncio.run(tool.run({"title": "The Salt Road", "subtitle": "A novel", "author": "D. King", "kind": "book",
                                "palette": "ocean"})).output
    assert out.startswith("Saved as Studio/Covers/") and "(1600×2560, book)" in out
    f = next((builtin.workspace() / "Studio" / "Covers").glob("*.png"))
    img = Image.open(f)
    assert img.size == (1600, 2560) and len(img.resize((40, 64)).getcolors(maxcolors=5000) or []) > 20  # a gradient and text
    thumb = make_cover("Doubles taste test: 10 vendors in one day!", "thumbnail", palette="carnival")
    assert thumb.size == (1280, 720)
    long = make_cover("word " * 60, "square")  # a very long title still fits
    assert long.size == (1080, 1080)
    with pytest.raises(ToolError, match="title"):
        make_cover("  ")


def test_the_writing_room_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws2"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    seen = {}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen["system"] = system
        return llm.Reply("And then the rain stopped.", [], {"role": "assistant", "content": "And then the rain stopped."})

    monkeypatch.setattr(llm, "complete", complete)
    H = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        for bad in ("../outside", "a/b", "..", ".hidden"):
            assert c.put("/api/write", headers=H, json={"name": bad, "text": "x"}).status_code in (400, 422), bad
        assert c.put("/api/write", headers=H, json={"name": "Salt Road", "text": "It rained."}).json()["saved"] is True
        assert c.put("/api/write", headers=H, json={"name": "Salt Road", "text": "It rained."}).json()["saved"] is False
        c.put("/api/write", headers=H, json={"name": "Salt Road", "text": "It rained hard on the market that day."})
        assert (tmp_path / "ws2" / "Studio" / "Writing" / "Salt Road.md").read_text(encoding="utf-8").startswith("It rained hard")
        assert [x["name"] for x in c.get("/api/write").json()] == ["Salt Road"]
        r = c.post("/api/write/help", headers=H, json={"text": "It rained hard on the market that day.", "kind": "continue"}).json()
        assert r["text"] == "And then the rain stopped." and "Continue the user's draft" in seen["system"]
        assert c.post("/api/write/help", headers=H, json={"text": "hi", "kind": "continue"}).status_code == 400
        assert c.post("/api/write/help", headers=H, json={"text": "x " * 10, "kind": "delete"}).status_code == 422
        assert c.get("/api/write/nothing-here").status_code == 404
