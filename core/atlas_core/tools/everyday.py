"""Small everyday abilities: timers, media and volume keys, and the weather.

Timers ring on time (to the second), unlike to-do reminders which may come up to a minute early.
Media keys are the same keys as on a keyboard, so they control whatever is playing (Spotify, YouTube, ...).
Weather comes from Open-Meteo, which is free and needs no key; only the place name is sent.
"""

from __future__ import annotations

import platform
import secrets
import shutil
import subprocess
import time
from typing import Any

import httpx

from ..security import Risk
from . import Tool, ToolError, ToolResult, _obj
from .personal import Personal

MEDIA_VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}
MEDIA_XF86 = {"play_pause": "XF86AudioPlay", "next": "XF86AudioNext", "previous": "XF86AudioPrev", "stop": "XF86AudioStop",
              "volume_up": "XF86AudioRaiseVolume", "volume_down": "XF86AudioLowerVolume", "mute": "XF86AudioMute"}

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog", 51: "light drizzle",
       53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "heavy freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "heavy showers", 82: "violent showers",
       95: "thunderstorms", 96: "thunderstorms with hail", 99: "severe thunderstorms with hail"}


class Timers:
    """Countdown timers kept in the database, so they survive a restart."""

    def __init__(self, personal: Personal):
        self.p = personal
        self.db = personal.db

    def all(self) -> list[dict[str, Any]]:
        return sorted(self.db.get_kv("timers", []) or [], key=lambda t: t["at"])

    def add(self, seconds: float, label: str) -> dict[str, Any]:
        if not 1 <= seconds <= 24 * 3600:
            raise ToolError("A timer can run from 1 second to 24 hours.")
        t = {"id": f"tmr_{secrets.token_hex(4)}", "label": (label or "Timer").strip()[:80], "at": time.time() + seconds, "seconds": seconds}
        with self.db._lock:  # noqa: SLF001
            self.db.set_kv("timers", [*self.all(), t][-30:])
        return t

    def cancel(self, which: str) -> list[dict[str, Any]]:
        w = (which or "").lower().strip()
        timers = self.all()
        gone = [t for t in timers if w in ("all", "") or t["id"] == w or w in t["label"].lower()]
        with self.db._lock:  # noqa: SLF001
            self.db.set_kv("timers", [t for t in timers if t not in gone])
        return gone

    def ring(self, now: float | None = None) -> None:
        """Move finished timers into the notice queue the app polls."""
        now = time.time() if now is None else now
        timers = self.all()
        done = [t for t in timers if t["at"] <= now]
        if not done:
            return
        with self.db._lock:  # noqa: SLF001
            self.db.set_kv("timers", [t for t in timers if t["at"] > now])
        for t in done:
            self.p.push_notice({"kind": "timer", "id": t["id"], "text": f"{t['label']} is done", "at": t["at"]})


class Focus:
    """A focus session: calls are screened as 'do not disturb' and only urgent things get through until it ends."""

    def __init__(self, personal: Personal):
        self.p = personal
        self.db = personal.db

    def current(self, now: float | None = None) -> dict[str, Any] | None:
        f = self.db.get_kv("focus")
        now = time.time() if now is None else now
        return f if f and f["until"] > now else None

    def start(self, minutes: float, label: str = "") -> dict[str, Any]:
        if not 1 <= minutes <= 8 * 60:
            raise ToolError("A focus session can run from 1 minute to 8 hours.")
        f = {"label": (label or "Focus").strip()[:60], "start": time.time(), "until": time.time() + minutes * 60}
        self.db.set_kv("focus", f)
        return f

    def stop(self) -> dict[str, Any] | None:
        f = self.current()
        self.db.set_kv("focus", None)
        return f

    def tick(self, now: float | None = None) -> None:
        f = self.db.get_kv("focus")
        now = time.time() if now is None else now
        if f and f["until"] <= now:
            self.db.set_kv("focus", None)
            self.p.push_notice({"kind": "timer", "id": "focus", "text": f"{f['label']} session is over", "at": f["until"]})


def _human(seconds: float) -> str:
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = [f"{h} hour{'s' * (h != 1)}" if h else "", f"{m} minute{'s' * (m != 1)}" if m else "", f"{sec} second{'s' * (sec != 1)}" if sec else ""]
    return " ".join(p for p in parts if p) or "0 seconds"


def press_media(action: str, times: int = 1) -> None:
    if action not in MEDIA_VK:
        raise ToolError(f"Unknown media action {action!r}.")
    times = max(1, min(int(times), 25))
    system = platform.system()
    if system == "Windows":
        import ctypes

        user32 = ctypes.WinDLL("user32")
        for _ in range(times):
            user32.keybd_event(MEDIA_VK[action], 0, 0x1, 0)  # KEYEVENTF_EXTENDEDKEY
            user32.keybd_event(MEDIA_VK[action], 0, 0x1 | 0x2, 0)  # ... | KEYEVENTF_KEYUP
            time.sleep(0.03)
        return
    if system == "Linux" and shutil.which("xdotool"):
        for _ in range(times):
            subprocess.run(["xdotool", "key", MEDIA_XF86[action]], check=False, timeout=5)
        return
    raise ToolError(f"Media keys aren't supported on {system} yet.")


async def weather(place: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10) as c:
        g = (await c.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": place, "count": 1})).json()
        hits = g.get("results") or []
        if not hits:
            raise ToolError(f"I couldn't find a place called {place!r}.")
        h = hits[0]
        w = (await c.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": h["latitude"], "longitude": h["longitude"], "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        })).json()
    cur, day = w.get("current") or {}, w.get("daily") or {}
    return {
        "place": ", ".join(x for x in (h.get("name"), h.get("admin1"), h.get("country")) if x),
        "now": {"temp_c": cur.get("temperature_2m"), "feels_c": cur.get("apparent_temperature"), "humidity": cur.get("relative_humidity_2m"),
                "wind_kmh": cur.get("wind_speed_10m"), "sky": WMO.get(cur.get("weather_code"), "unknown")},
        "days": [{"date": d, "high_c": hi, "low_c": lo, "rain_chance": p, "sky": WMO.get(code, "unknown")}
                 for d, hi, lo, p, code in zip(day.get("time", []), day.get("temperature_2m_max", []), day.get("temperature_2m_min", []),
                                               day.get("precipitation_probability_max", []), day.get("weather_code", []))],
    }


def build_everyday_tools(timers: Timers, settings: Any, focus: "Focus | None" = None) -> dict[str, Tool]:
    async def timer_set(a: dict[str, Any]) -> ToolResult:
        secs = float(a.get("seconds") or 0) + 60 * float(a.get("minutes") or 0) + 3600 * float(a.get("hours") or 0)
        t = timers.add(secs, a.get("label") or "Timer")
        return ToolResult(True, f"Timer set: {t['label']} rings in {_human(secs)}.", {"timer": t})

    async def timer_list(a: dict[str, Any]) -> ToolResult:
        now = time.time()
        ts = timers.all()
        lines = [f"- {t['label']}: {_human(max(0, t['at'] - now))} left (id {t['id']})" for t in ts]
        return ToolResult(True, "\n".join(lines) or "No timers running.", {"count": len(ts)})

    async def timer_cancel(a: dict[str, Any]) -> ToolResult:
        gone = timers.cancel(a.get("which", ""))
        return ToolResult(bool(gone), f"Cancelled {', '.join(t['label'] for t in gone)}." if gone else "No timer matched.", {"cancelled": len(gone)})

    async def media(a: dict[str, Any]) -> ToolResult:
        press_media(a["action"], int(a.get("times", 1)))
        return ToolResult(True, f"Pressed {a['action'].replace('_', ' ')}{' x' + str(a.get('times')) if int(a.get('times', 1)) > 1 else ''}. "
                                "(Media keys can't report back whether a player reacted.)", {"verified": None})

    async def weather_now(a: dict[str, Any]) -> ToolResult:
        place = (a.get("place") or getattr(settings, "home_city", "") or "").strip()
        if not place:
            raise ToolError("Which place? Say a town or city.")
        try:
            w = await weather(place)
        except httpx.HTTPError as exc:
            raise ToolError(f"The weather service didn't answer ({exc.__class__.__name__}).") from exc
        n = w["now"]
        lines = [f"{w['place']}: {n['sky']}, {n['temp_c']}°C (feels {n['feels_c']}°C), humidity {n['humidity']}%, wind {n['wind_kmh']} km/h."]
        lines += [f"{d['date']}: {d['sky']}, {d['low_c']}–{d['high_c']}°C, rain chance {d['rain_chance']}%." for d in w["days"]]
        return ToolResult(True, "\n".join(lines), {"weather": w})

    async def focus_start(a: dict[str, Any]) -> ToolResult:
        assert focus is not None
        f = focus.start(float(a.get("minutes") or 25), a.get("label", ""))
        return ToolResult(True, f"Focus on for {_human(f['until'] - f['start'])}. Calls are screened as do-not-disturb; only urgent ones reach you.", {"focus": f})

    async def focus_stop(a: dict[str, Any]) -> ToolResult:
        assert focus is not None
        f = focus.stop()
        return ToolResult(True, "Focus is off." if f else "Focus wasn't on.", {"focus": None})

    s, n = {"type": "string"}, {"type": "number"}
    C = "everyday"
    tools = [
        Tool("timer_set", "Start a countdown timer that rings on time (for cooking, breaks, 'remind me in 10 minutes').",
             _obj({"minutes": n, "seconds": n, "hours": n, "label": s}, []), lambda a: Risk.PERSONAL, timer_set, C),
        Tool("timer_list", "List running timers and the time left.", _obj({}, []), lambda a: Risk.READ, timer_list, C),
        Tool("timer_cancel", "Cancel a timer by its label or id, or 'all'.", _obj({"which": s}, ["which"]), lambda a: Risk.PERSONAL, timer_cancel, C),
        Tool("media_control", "Control music and video playing on this PC (Spotify, YouTube, any player) and the volume, like the keyboard's media keys.",
             _obj({"action": {"type": "string", "enum": list(MEDIA_VK)}, "times": {"type": "integer", "description": "Repeat, e.g. volume_up 5 times"}}, ["action"]),
             lambda a: Risk.PERSONAL, media, C),
        Tool("weather", "Current weather and the next two days for a place.", _obj({"place": s}, []), lambda a: Risk.READ, weather_now, C),
    ]
    if focus is not None:
        tools += [
            Tool("focus_start", "Start a focus session (default 25 minutes): calls are screened as do-not-disturb until it ends. If the user wants focus music, also call play_music (e.g. 'lo-fi beats').",
                 _obj({"minutes": n, "label": s}, []), lambda a: Risk.PERSONAL, focus_start, C),
            Tool("focus_stop", "End the focus session now.", _obj({}, []), lambda a: Risk.PERSONAL, focus_stop, C),
        ]
    return {t.name: t for t in tools}
