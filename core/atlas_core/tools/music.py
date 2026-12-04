"""Play a song, artist or video and confirm it really started.

1. Find it: YouTube's search page, read without a browser window (the first real video, not an ad or a playlist).
2. Play it: open the video in the default browser (or YouTube Music), the same as clicking the link.
3. Check it: ask the operating system what is playing. On Windows that is the media session behind the volume
   flyout (title, artist, playing or paused); on Linux it is playerctl (MPRIS). If it is paused, Atlas presses
   play once and checks again. If nothing reports it playing, Atlas says it opened the song but couldn't confirm
   playback, rather than claiming it plays.
"""

from __future__ import annotations

import asyncio
import json
import platform
import re
import shutil
import subprocess
import webbrowser
from difflib import SequenceMatcher
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

import httpx

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
Playing = dict[str, Any]  # {"title", "artist", "playing": bool, "app"}


def _text(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    if "simpleText" in node:
        return node["simpleText"]
    return "".join(r.get("text", "") for r in node.get("runs") or [])


def _walk(obj: Any):
    if isinstance(obj, dict):
        if "videoRenderer" in obj:
            yield obj["videoRenderer"]
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def search_results(page: str, limit: int = 5) -> list[dict[str, Any]]:
    """Videos from a YouTube results page, in order, skipping live streams and items without a length."""
    i = page.find("ytInitialData")
    if i < 0:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(page[page.index("{", i):])
    except ValueError:
        return []
    out = []
    for v in _walk(data):
        vid, length = v.get("videoId"), _text(v.get("lengthText"))
        if not vid or not length:
            continue
        out.append({"id": vid, "title": _text(v.get("title")), "channel": _text(v.get("ownerText")), "length": length})
        if len(out) >= limit:
            break
    return out


def similar(a: str, b: str) -> float:
    norm = lambda s: re.sub(r"[^a-z0-9 ]", " ", s.lower())  # noqa: E731
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


async def windows_now_playing() -> Playing | None:
    try:
        from winrt.windows.media.control import (  # type: ignore[import-not-found]
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )
    except Exception:  # noqa: BLE001 - not installed or not Windows
        return None
    mgr = await Manager.request_async()
    s = mgr.get_current_session()
    if s is None:
        return {"title": "", "artist": "", "playing": False, "app": ""}
    props = await s.try_get_media_properties_async()
    status = s.get_playback_info().playback_status
    return {"title": props.title or "", "artist": props.artist or "", "playing": int(status) == 4, "app": s.source_app_user_model_id or ""}


async def linux_now_playing() -> Playing | None:
    if not shutil.which("playerctl"):
        return None

    def run() -> Playing:
        meta = subprocess.run(["playerctl", "metadata", "--format", "{{title}}\t{{artist}}\t{{status}}\t{{playerName}}"],
                              capture_output=True, text=True, timeout=5)
        if meta.returncode != 0 or not meta.stdout.strip():
            return {"title": "", "artist": "", "playing": False, "app": ""}
        title, artist, status, app = (meta.stdout.rstrip("\n").split("\t") + ["", "", "", ""])[:4]
        return {"title": title, "artist": artist, "playing": status == "Playing", "app": app}
    return await asyncio.to_thread(run)


async def now_playing() -> Playing | None:
    """What the OS says is playing, or None when this computer can't tell."""
    try:
        return await (windows_now_playing() if platform.system() == "Windows" else linux_now_playing())
    except Exception:  # noqa: BLE001
        return None


class Player:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None,
                 open_url: Callable[[str], Any] | None = None,
                 probe: Callable[[], Awaitable[Playing | None]] = now_playing,
                 press_play: Callable[[], Any] | None = None,
                 wait: float = 1.0, tries: int = 10):
        self.transport = transport
        self.open_url = open_url or webbrowser.open
        self.probe = probe
        self.press_play = press_play
        self.wait = wait
        self.tries = tries

    async def find(self, query: str) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15, transport=self.transport, follow_redirects=True,
                                     headers={"user-agent": UA, "accept-language": "en-GB,en;q=0.9"}) as c:
            r = await c.get(f"https://www.youtube.com/results?search_query={quote_plus(query)}&hl=en")
        if r.status_code >= 400:
            raise ToolError(f"YouTube search answered {r.status_code}.")
        return search_results(r.text)

    async def confirm(self, title: str) -> dict[str, Any]:
        """Poll the OS media session until our video plays. Presses play once if it is there but paused."""
        pressed = False
        last: Playing | None = None
        for _ in range(self.tries):
            await asyncio.sleep(self.wait)
            last = await self.probe()
            if last is None:
                return {"confirmed": False, "reason": "this computer can't report what's playing"}
            ours = similar(title, last["title"]) >= 0.6
            if ours and last["playing"]:
                return {"confirmed": True, "now": last}
            if ours and not last["playing"] and not pressed and self.press_play:
                await asyncio.to_thread(self.press_play)
                pressed = True
        if last and last["title"] and similar(title, last["title"]) < 0.6:
            return {"confirmed": False, "reason": f"something else is playing: {last['title']}", "now": last}
        return {"confirmed": False, "reason": "it opened but didn't start playing (the browser may have blocked autoplay)", "now": last}

    async def play(self, query: str, service: str = "youtube") -> dict[str, Any]:
        hits = await self.find(query)
        if not hits:
            raise ToolError(f"YouTube found nothing for {query!r}.")
        top = hits[0]
        host = "music.youtube.com" if service == "youtube_music" else "www.youtube.com"
        url = f"https://{host}/watch?v={top['id']}"
        await asyncio.to_thread(self.open_url, url)
        check = await self.confirm(top["title"])
        return {"video": top, "url": url, "alternatives": hits[1:4], **check}


def build_music_tools(player: Player, press_play: Callable[[], Any] | None = None) -> dict[str, Tool]:
    if press_play and not player.press_play:
        player.press_play = press_play

    async def play_music(a: dict[str, Any]) -> ToolResult:
        q = (a.get("query") or "").strip()
        if not q:
            raise ToolError("What should I play? Say a song, an artist or both.")
        r = await player.play(q, a.get("service") or "youtube")
        v = r["video"]
        what = f"{v['title']} ({v['channel']}, {v['length']})"
        if r["confirmed"]:
            msg = f"Playing {what}. Confirmed: the computer reports it playing."
        else:
            msg = f"Opened {what} at {r['url']}, but I couldn't confirm it's playing: {r['reason']}. Say so; don't claim it plays."
        return ToolResult(True, msg, {"video": v, "url": r["url"], "confirmed": r["confirmed"], "alternatives": r["alternatives"]})

    return {"play_music": Tool(
        "play_music",
        "Play a song, artist, album or video now ('play Usher', 'play Yeah by Usher', 'play lo-fi beats'). Finds it on "
        "YouTube, opens it and checks with the computer that it really started. Use media_control for pause, skip and volume.",
        _obj({"query": {"type": "string", "description": "Song and/or artist, as the user said it"},
              "service": {"type": "string", "enum": ["youtube", "youtube_music"]}}, ["query"]),
        lambda a: Risk.PERSONAL, play_music, "everyday")}
