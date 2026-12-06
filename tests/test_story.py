"""The story bible and its continuity checker (plain rules, the same every time)."""

from __future__ import annotations

import asyncio

from atlas.security import Risk, needs_approval
from atlas.story import Bible, bible_text, build_story_tools, continuity, timeline_text


def run(tools, tool, **args):
    return asyncio.run(tools[tool].run(args)).output


def test_a_bible_with_facts_notes_aliases_and_worlds(tmp_path):
    b = Bible(tmp_path / "story.json")
    b.add("", "Keisha Ramdass", "character", {"eyes": "hazel", "born": "1990", "Home": "San Fernando"},
          note="Hates the rain.", chapter="Ch 1", aliases=["Kei"])
    b.add("", "keisha ramdass", facts={"job": "pan tuner"})  # same person, any case
    b.add("Sky Isles", "Keisha Ramdass", facts={"eyes": "violet"})  # another world, kept apart
    e = b.find("", "kei")
    assert e["name"] == "Keisha Ramdass" and b.facts_of(e) == {"eyes": "hazel", "born": "1990", "home": "San Fernando",
                                                                "job": "pan tuner"}
    assert b.worlds() == ["main", "sky isles"]
    text = bible_text(b)
    assert "## Keisha Ramdass (also Kei) [character]" in text and "- eyes: hazel" in text and "Hates the rain." in text
    assert continuity(b) == [] and continuity(b, "Sky Isles") == []


def test_contradictions_in_the_bible_are_found(tmp_path):
    b = Bible(tmp_path / "story.json")
    b.add("", "Marcus", facts={"eyes": "green", "born": "1980"}, chapter="Ch 1")
    b.add("", "Marcus", facts={"eyes": "blue"}, chapter="Ch 9")
    b.add("", "Marcus", facts={"age": "30 in 2005"})
    b.event("", "Marcus is killed in the flood", 2008, ["Marcus"])
    b.event("", "Carnival at the Savannah", 2010, ["Marcus", "Ana"], "Port of Spain")
    b.event("", "Ana's first fete", 1975, ["Ana"])
    b.event("", "Ana is born", 1979, ["Ana"])
    issues = continuity(b)
    assert 'Marcus: eyes is "green" (Ch 1) but later "blue" (Ch 9).' in issues
    assert "Marcus is 30 in 2005, but born in 1980 that makes 25." in issues
    assert 'Marcus is at "Carnival at the Savannah" in 2010, after dying in 2008.' in issues
    assert 'Ana is at "Ana\'s first fete" in 1975, before being born in 1979.' in issues
    assert len(issues) == 4
    assert timeline_text(b).splitlines()[1:3] == ["- 1975: Ana's first fete (Ana)", "- 1979: Ana is born (Ana)"]


def test_a_new_chapter_is_checked_against_the_bible(tmp_path):
    b = Bible(tmp_path / "story.json")
    b.add("", "Keisha Ramdass", facts={"eyes": "hazel", "hair": "black"}, aliases=["Kei"])
    b.add("", "Devon", facts={"eyes": "blue"})
    b.event("", "Devon dies at sea", 2012, ["Devon"])
    chapter = ("Kei looked up, her green eyes wet from the rain. Devon laughed beside her, his blue eyes bright. "
               "Keisha tied back her black hair.")
    issues = continuity(b, text=chapter, year=2015)
    assert issues[0].startswith("In the new text, Keisha Ramdass has green eyes, but the bible says hazel")
    assert "Devon appears in a chapter set in 2015, but died in 2012 (fine for a memory or a flashback)." in issues
    assert len(issues) == 2  # Devon's blue eyes and Keisha's black hair match the bible
    assert continuity(b, text="Kei smiled, hazel eyes shining.", year=2010) == []
    assert continuity(b, text="Kei glanced at Devon's blue eyes, then at her own hazel eyes.", year=2010) == []


def test_the_tools(tmp_path):
    tools = build_story_tools(Bible(tmp_path / "story.json"))
    assert set(tools) == {"story_add", "story_event", "story_show", "story_timeline", "story_check"}
    assert all(not needs_approval(t.risk({})) for t in tools.values())
    assert tools["story_show"].risk({}) is Risk.READ
    assert run(tools, "story_show") .startswith("The story bible is empty.")
    assert run(tools, "story_add", name="Ana", facts="eyes: brown; born: 1979") == \
        "In the story bible: Ana (character), 2 facts."
    out = run(tools, "story_event", title="Ana and Leon fight at the docks", year=1970, who="Ana and Leon")
    assert out.startswith("On the timeline: Ana and Leon fight at the docks (1970).")
    assert 'Continuity: Ana is at "Ana and Leon fight at the docks" in 1970, before being born in 1979.' in out
    assert "## Leon [character]" in run(tools, "story_show")  # people named in an event join the bible
    assert run(tools, "story_check").startswith("1 continuity problem(s):")
    assert run(tools, "story_check", text="Ana's brown eyes narrowed.").startswith("1 continuity problem(s):")
    assert "ERROR" not in run(tools, "story_timeline")
