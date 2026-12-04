"""'Play Usher': find the video, open it, and only say it plays when the computer reports it playing."""

from __future__ import annotations

import json

import httpx
import pytest

from atlas_core.tools.music import Player, build_music_tools, search_results, similar


def results_page(*videos):
    items = [{"videoRenderer": {"videoId": vid, "title": {"runs": [{"text": title}]}, "ownerText": {"runs": [{"text": ch}]},
                                **({"lengthText": {"simpleText": length}} if length else {})}} for vid, title, ch, length in videos]
    data = {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {"sectionListRenderer": {"contents": [
        {"itemSectionRenderer": {"contents": [{"adSlotRenderer": {}}, *items]}}]}}}}}
    return f"<html><script>var ytInitialData = {json.dumps(data)};</script></html>"


PAGE = results_page(("LIVE0000000", "Usher radio 24/7", "Lofi", None),
                    ("GxBSyx85Kp8", "Usher - Yeah! (Official Music Video) ft. Lil Jon, Ludacris", "UsherVEVO", "4:10"),
                    ("abcdefghijk", "Usher - Burn", "UsherVEVO", "4:20"))


def player(probe_states, opened, pressed):
    states = iter(probe_states)

    async def probe():
        return next(states, probe_states[-1])
    return Player(httpx.MockTransport(lambda r: httpx.Response(200, text=PAGE)), open_url=opened.append, probe=probe,
                  press_play=lambda: pressed.append(1), wait=0, tries=4)


def test_search_skips_live_streams_and_ads():
    hits = search_results(PAGE)
    assert [h["id"] for h in hits] == ["GxBSyx85Kp8", "abcdefghijk"]
    assert hits[0]["channel"] == "UsherVEVO" and hits[0]["length"] == "4:10"


def test_similar_titles():
    assert similar("Usher - Yeah! (Official Music Video)", "Usher - Yeah! (Official Music Video) - YouTube") == 1.0
    assert similar("Usher - Yeah!", "Coldplay - Yellow") < 0.6


@pytest.mark.asyncio
async def test_confirmed_when_the_computer_reports_it_playing():
    opened, pressed = [], []
    title = "Usher - Yeah! (Official Music Video) ft. Lil Jon, Ludacris"
    p = player([{"title": "", "artist": "", "playing": False, "app": ""},
                {"title": title, "artist": "UsherVEVO", "playing": True, "app": "MSEdge"}], opened, pressed)
    out = await build_music_tools(p)["play_music"].run({"query": "Usher Yeah"})
    assert out.data["confirmed"] is True and "Confirmed" in out.output
    assert opened == ["https://www.youtube.com/watch?v=GxBSyx85Kp8"] and not pressed


@pytest.mark.asyncio
async def test_paused_video_gets_one_play_press():
    opened, pressed = [], []
    title = "Usher - Yeah! (Official Music Video) ft. Lil Jon, Ludacris"
    p = player([{"title": title, "artist": "", "playing": False, "app": "MSEdge"},
                {"title": title, "artist": "", "playing": True, "app": "MSEdge"}], opened, pressed)
    out = await build_music_tools(p)["play_music"].run({"query": "Usher Yeah", "service": "youtube_music"})
    assert out.data["confirmed"] and pressed == [1]
    assert opened[0].startswith("https://music.youtube.com/watch?v=")


@pytest.mark.asyncio
async def test_never_claims_playback_it_cant_see():
    opened, pressed = [], []
    out = await build_music_tools(player([{"title": "Some podcast", "artist": "", "playing": True, "app": "Spotify"}], opened, pressed))["play_music"].run({"query": "Usher"})
    assert out.data["confirmed"] is False and "something else is playing" in out.output and "don't claim" in out.output

    async def blind():
        return None
    p = Player(httpx.MockTransport(lambda r: httpx.Response(200, text=PAGE)), open_url=opened.append, probe=blind, wait=0)
    out = await build_music_tools(p)["play_music"].run({"query": "Usher"})
    assert out.data["confirmed"] is False and "can't report" in out.output


@pytest.mark.asyncio
async def test_nothing_found_is_an_error():
    p = Player(httpx.MockTransport(lambda r: httpx.Response(200, text="<html></html>")), open_url=lambda u: None, wait=0)
    with pytest.raises(Exception, match="found nothing"):
        await build_music_tools(p)["play_music"].run({"query": "zzzz"})
