"""Smart home through Home Assistant, and music and volume through the media keys.

Home Assistant runs on the user's own network; Atlas talks to it with a long-lived access token the user creates in
Home Assistant (their profile, Security). The token is kept protected like the AI keys. Atlas can see device states
without asking, and every change asks first. Locks, alarms, garage doors and scripts are left out on purpose: Atlas
does not open doors or run scripts it cannot see.

Media keys (Windows): play or pause, next, previous, volume up and down, mute, whatever app is playing.
"""

from __future__ import annotations

import sys
from typing import Any, Callable

import httpx

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

CONTROLLABLE = ("light", "switch", "fan", "media_player", "climate", "scene", "input_boolean", "humidifier", "vacuum")
SHOWN = CONTROLLABLE + ("sensor", "binary_sensor", "weather")
ACTIONS = ("turn_on", "turn_off", "toggle")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10.0, trust_env=False, follow_redirects=False)


async def _ha(settings: Any, method: str, path: str, body: dict | None = None) -> Any:
    url, token = (getattr(settings, "home_url", "") or "").rstrip("/"), getattr(settings, "home_token", "")
    if not url or not token:
        raise ToolError("Home Assistant is not set up yet: add its address and an access token in Settings.")
    try:
        async with _client() as c:
            r = await c.request(method, url + path, json=body, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        raise ToolError(f"Could not reach Home Assistant at {url} ({type(exc).__name__}).") from exc
    if r.status_code in (401, 403):
        raise ToolError("Home Assistant did not accept the access token. Make a new one in Home Assistant "
                        "(your profile, Security) and save it in Settings.")
    if r.status_code >= 400:
        raise ToolError(f"Home Assistant answered with an error ({r.status_code}).")
    try:
        return r.json()
    except ValueError:
        return {}


def build_home_tools(settings: Callable[[], Any], press: Callable[[int], None] | None = None) -> dict[str, Tool]:
    s = {"type": "string"}

    async def devices(a):
        states = await _ha(settings(), "GET", "/api/states")
        want = str(a.get("filter") or "").lower()
        rows = []
        for st in states if isinstance(states, list) else []:
            eid = str(st.get("entity_id", ""))
            if eid.split(".")[0] not in SHOWN:
                continue
            name = (st.get("attributes") or {}).get("friendly_name") or eid
            unit = (st.get("attributes") or {}).get("unit_of_measurement") or ""
            line = f"- {name} ({eid}): {st.get('state')}{(' ' + unit) if unit else ''}"
            if not want or want in line.lower():
                rows.append(line)
        return ToolResult(True, "\n".join(rows[:80]) or "No devices found" + (f" matching '{want}'." if want else "."))

    async def control(a):
        eid = str(a.get("entity_id") or "").strip().lower()
        action = str(a.get("action") or "toggle").strip().lower()
        domain = eid.split(".")[0] if "." in eid else ""
        if domain not in CONTROLLABLE:
            raise ToolError("Atlas can switch lights, switches, fans, media players, climate, scenes, humidifiers and "
                            "vacuums. Locks, alarms, garage doors and scripts are left to you, on purpose.")
        if action not in ACTIONS:
            raise ToolError("The action is turn_on, turn_off or toggle.")
        body: dict[str, Any] = {"entity_id": eid}
        if a.get("brightness") is not None and domain == "light" and action == "turn_on":
            body["brightness_pct"] = max(1, min(int(a["brightness"]), 100))
        service = "turn_on" if domain == "scene" else action
        await _ha(settings(), "POST", f"/api/services/{domain}/{service}", body)
        return ToolResult(True, f"Done: {eid} {action.replace('_', ' ')}"
                          + (f" at {body['brightness_pct']}%" if "brightness_pct" in body else "") + ".")

    keys = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF}

    def _press(vk: int) -> None:
        if sys.platform != "win32":
            raise ToolError("Media keys work on Windows.")
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP

    async def media(a):
        action = str(a.get("action") or "").lower()
        if action not in keys:
            raise ToolError("The action is " + ", ".join(keys) + ".")
        times = max(1, min(int(a.get("times") or (5 if action.startswith("volume") else 1)), 25))
        for _ in range(times if action.startswith("volume") else 1):
            (press or _press)(keys[action])
        return ToolResult(True, {"play_pause": "Play/pause pressed.", "next": "Next track.", "previous": "Previous track.",
                                 "mute": "Mute pressed (press again to unmute).",
                                 "volume_up": f"Volume up {times} steps.", "volume_down": f"Volume down {times} steps."}[action])

    return {
        "home_devices": Tool("home_devices", "The smart-home devices in the user's Home Assistant and their states "
                             "(lights, switches, fans, climate, sensors...). Optional filter word.",
                             _obj({"filter": s}, []), lambda a: Risk.EXECUTE_SAFE, devices),
        "home_control": Tool("home_control", "Turn a smart-home device on or off, or toggle it, through Home Assistant "
                             "(lights, switches, fans, media players, climate, scenes). Brightness 1-100 for lights.",
                             _obj({"entity_id": s, "action": {"type": "string", "enum": list(ACTIONS)},
                                   "brightness": {"type": "integer"}}, ["entity_id"]), lambda a: Risk.CONTROL, control),
        "media_control": Tool("media_control", "Press a media key on this computer: play_pause, next, previous, mute, "
                              "volume_up, volume_down (times = steps).",
                              _obj({"action": {"type": "string", "enum": list(keys)}, "times": {"type": "integer"}},
                                   ["action"]), lambda a: Risk.CONTROL, media),
    }
