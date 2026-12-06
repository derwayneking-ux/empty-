"""Smart home through Home Assistant (against a stand-in), and the media keys."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import home
from atlas.config import Settings
from atlas.security import needs_approval
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}
STATES = [
    {"entity_id": "light.living_room", "state": "off", "attributes": {"friendly_name": "Living room"}},
    {"entity_id": "sensor.patio_temp", "state": "29.5", "attributes": {"friendly_name": "Patio", "unit_of_measurement": "°C"}},
    {"entity_id": "lock.front_door", "state": "locked", "attributes": {"friendly_name": "Front door"}},
    {"entity_id": "automation.x", "state": "on", "attributes": {}},
]


def stand_in(monkeypatch, seen, token="good"):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path, json.loads(req.content or b"null")))
        if req.headers.get("authorization") != f"Bearer {token}":
            return httpx.Response(401)
        if req.url.path == "/api/states":
            return httpx.Response(200, json=STATES)
        return httpx.Response(200, json=[])
    monkeypatch.setattr(home, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_devices_and_control(monkeypatch):
    seen = []
    stand_in(monkeypatch, seen)
    s = Settings(home_url="http://ha.local:8123", home_token="good")
    tools = home.build_home_tools(lambda: s)
    assert not needs_approval(tools["home_devices"].risk({})) and needs_approval(tools["home_control"].risk({}))
    listed = asyncio.run(tools["home_devices"].run({})).output
    assert "- Living room (light.living_room): off" in listed and "- Patio (sensor.patio_temp): 29.5 °C" in listed
    assert "lock.front_door" not in listed and "automation" not in listed
    out = asyncio.run(tools["home_control"].run({"entity_id": "light.living_room", "action": "turn_on", "brightness": 40})).output
    assert out == "Done: light.living_room turn on at 40%."
    assert seen[-1] == ("POST", "/api/services/light/turn_on", {"entity_id": "light.living_room", "brightness_pct": 40})
    for unsafe in ("lock.front_door", "cover.garage", "script.anything", "alarm_control_panel.home"):
        with pytest.raises(ToolError, match="left to you, on purpose"):
            asyncio.run(tools["home_control"].run({"entity_id": unsafe, "action": "turn_off"}))
    with pytest.raises(ToolError, match="did not accept the access token"):
        s.home_token = "wrong"
        asyncio.run(tools["home_devices"].run({}))
    with pytest.raises(ToolError, match="not set up yet"):
        asyncio.run(home.build_home_tools(lambda: Settings())["home_devices"].run({}))


def test_media_keys():
    pressed = []
    tools = home.build_home_tools(Settings, press=pressed.append)
    assert asyncio.run(tools["media_control"].run({"action": "play_pause"})).output == "Play/pause pressed."
    assert asyncio.run(tools["media_control"].run({"action": "volume_up", "times": 3})).output == "Volume up 3 steps."
    assert pressed == [0xB3, 0xAF, 0xAF, 0xAF]
    with pytest.raises(ToolError, match="play_pause, next"):
        asyncio.run(tools["media_control"].run({"action": "explode"}))


def test_the_token_is_kept_protected_and_never_shown(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/home", headers=H, json={"url": "javascript:alert(1)"}).status_code == 422
        r = c.post("/api/home", headers=H, json={"url": "http://homeassistant.local:8123/", "token": "eyJ.secret-token"}).json()
        assert r["home_url"] == "http://homeassistant.local:8123" and r["home_token_set"] is True
        assert "secret-token" not in json.dumps(c.get("/api/settings").json())
        r = c.post("/api/home", headers=H, json={"url": "http://192.168.1.5:8123"}).json()  # no token: kept
        assert r["home_token_set"] is True
        assert "secret-token" not in (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")
        from atlas import backup

        assert "secret-token" not in backup.make_zip(without_secrets=True).decode("latin-1")
