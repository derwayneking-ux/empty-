"""API routes for the combined parts (api_more.py), the profile's talk style, and the engine wiring."""

import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core import toolpick
from atlas_core.api import create_app
from atlas_core.phonelink import remote_allowed
from atlas_core.providers import FishAudioTTS

H = {"x-atlas-client": "1"}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def client(settings, scripted, tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(tmp_path / "atlas.env"))
    tts = FishAudioTTS("fk", transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"ID3audio")))
    with TestClient(create_app(settings, provider=scripted, tts=tts)) as c:
        yield c


def test_routine_skills_route_is_not_shadowed(client):
    body = client.get("/api/skills", headers=H).json()
    assert set(body) == {"skills", "proposals"}  # the routines list, as before


def test_skills_routes(client):
    r = client.get("/api/skillpacks", headers=H)
    body = r.json()
    assert r.status_code == 200 and len(body["skills"]) >= 18 and body["problems"] == []
    assert set(body["packs"]) >= {"superpowers", "caveman", "atlas", "mine"}
    assert body["user_dir"].endswith("skills")
    one = client.get("/api/skillpacks/writing-plans", headers=H).json()
    assert one["pack"] == "superpowers" and one["license"] == "MIT" and one["body"].strip()
    assert client.get("/api/skillpacks/not-here", headers=H).status_code == 404


def test_mcp_routes(client, settings):
    assert client.get("/api/mcp/servers", headers=H).json()["servers"] == []
    r = client.post("/api/mcp/servers", json={"name": "bad name!", "config": {"url": "http://127.0.0.1:1/mcp"}}, headers=H)
    assert r.status_code == 422
    r = client.post("/api/mcp/servers", json={"name": "empty", "config": {}}, headers=H)
    assert r.status_code == 400 and "needs a command or a url" in r.json()["detail"]

    url = f"http://127.0.0.1:{free_port()}/mcp"
    r = client.post("/api/mcp/servers", json={"name": "web", "config": {"url": url, "headers": {"Authorization": "Bearer secret-1"}}},
                    headers=H)
    assert r.status_code == 200
    listed = r.json()["servers"]
    assert listed == [{"name": "web", "transport": "http", "url": url, "headers": ["Authorization"], "last_error": None}]
    assert "secret-1" not in r.text  # header values never go back to the page

    r = client.post("/api/mcp/servers/web/check", headers=H)
    assert r.status_code == 502 and "nothing is answering" in r.json()["detail"]
    assert "nothing is answering" in client.get("/api/mcp/servers", headers=H).json()["servers"][0]["last_error"]
    assert client.post("/api/mcp/servers/other/check", headers=H).status_code == 502

    assert client.delete("/api/mcp/servers/web", headers=H).json()["servers"] == []
    assert client.delete("/api/mcp/servers/web", headers=H).status_code == 404


def test_gamedev_routes(client):
    r = client.get("/api/gamedev/tools", params={"q": "pixel art", "tag": ["FREE", "WEB"], "limit": 5}, headers=H)
    body = r.json()
    assert r.status_code == 200 and 0 < body["count"] <= 5 and set(body["tags"]) >= {"OSS", "WEB"}
    assert all("WEB" in t["tags"] for t in body["tools"]) and len(body["sources"]) == 2
    assert client.get("/api/gamedev/tools", params={"limit": 0}, headers=H).status_code == 422
    cats = client.get("/api/gamedev/categories", headers=H).json()
    assert sum(c["count"] for c in cats) == 1039

    root = client.get("/api/gamedev/techmap", headers=H).json()
    assert root["path"] == ["Game development"] and len(root["node"]["children"]) == 6 and root["topics"] == 448
    assert "children" in root["node"]["children"][0]  # depth 2 by default
    net = client.get("/api/gamedev/techmap", params={"topic": "networking", "depth": 1}, headers=H).json()
    assert net["path"][-1] == "Client Network System" and net["license"].startswith("MIT")
    assert client.get("/api/gamedev/techmap", params={"topic": "zzqqxx"}, headers=H).status_code == 404
    assert client.get("/api/gamedev/techmap", params={"depth": 7}, headers=H).status_code == 422

    guides = client.get("/api/gamedev/learn", headers=H).json()
    assert len(guides) == 8 and guides[0]["sections"][0]["items"]


def test_craft_plan_routes(client):
    r = client.post("/api/gamedev/craftplan", json={"goal": "16 torches", "inventory": "1 wooden pickaxe, 3 logs"}, headers=H)
    body = r.json()
    assert r.status_code == 200 and len(body["steps"]) == 4 and body["text"].startswith("Plan for 16 torches")
    assert body["memory"] == [] and body["from_inventory"] == {"log": 1} and body["edition"] == "Java Edition 1.20"
    bad = client.post("/api/gamedev/craftplan", json={"goal": "netherite pickaxe"}, headers=H)
    assert bad.status_code == 400 and "recipe" in bad.json()["detail"]
    assert client.post("/api/gamedev/craftplan", json={"goal": "torch", "fuel": "lava"}, headers=H).status_code == 422

    saved = client.post("/api/gamedev/craftplan/result", json={"goal": "16 torches", "success": False, "note": "no coal nearby"},
                        headers=H).json()
    assert saved["goal"] == "16 torch" and saved["success"] is False
    again = client.post("/api/gamedev/craftplan", json={"goal": "16 torch"}, headers=H).json()
    assert again["memory"][-1]["note"] == "no coal nearby"
    assert client.post("/api/gamedev/craftplan/result", json={"goal": "zzz", "success": True}, headers=H).status_code == 400


def test_unreal_status_route(client, settings):
    settings.unreal_tcp_port = free_port()
    settings.unreal_mcp_url = f"http://127.0.0.1:{free_port()}/mcp"
    st = client.get("/api/gamedev/unreal/status", headers=H).json()
    assert st["connected"] is False and st["unrealmcp"]["port"] == settings.unreal_tcp_port
    assert st["enginewire"]["url"] == settings.unreal_mcp_url


def test_prompt_library(client):
    every = client.get("/api/prompts", headers=H).json()
    assert [c["category"] for c in every][:2] == ["Everyday", "Plan my day"] and len(every) == 9
    first = every[0]["prompts"][0]
    assert first["text"] == "What's the weather in [city] tomorrow?" and first["placeholders"] == ["city"]
    hits = client.get("/api/prompts", params={"q": "minecraft plan"}, headers=H).json()
    assert [c["category"] for c in hits] == ["Minecraft"] and hits[0]["prompts"][0]["text"].startswith("Plan [16 torches]")
    assert client.get("/api/prompts", params={"q": "zzqqxx"}, headers=H).json() == []


def test_phone_reach():
    assert remote_allowed("GET", "/api/prompts")
    for m, p in [("GET", "/api/skillpacks"), ("GET", "/api/mcp/servers"), ("POST", "/api/mcp/servers"),
                 ("POST", "/api/mcp/servers/x/check"), ("DELETE", "/api/mcp/servers/x"), ("GET", "/api/gamedev/tools"),
                 ("POST", "/api/gamedev/craftplan"), ("GET", "/api/gamedev/unreal/status")]:
        assert not remote_allowed(m, p), (m, p)


def test_profile_talk_style_and_unreal_project(client, settings, tmp_path):
    prof = client.get("/api/profile", headers=H).json()
    assert prof["talk_style"] == "normal" and [s["id"] for s in prof["talk_styles"]] == ["normal", "terse", "ultra"]
    r = client.post("/api/profile", json={"talk_style": "ultra", "unreal_project": "  C:/Games/MyGame/MyGame.uproject "}, headers=H)
    assert r.status_code == 200 and r.json()["talk_style"] == "ultra" and settings.talk_style == "ultra"
    assert r.json()["unreal_project"] == "C:/Games/MyGame/MyGame.uproject"
    env = (tmp_path / "atlas.env").read_text()
    assert "ASSISTANT_TALK_STYLE=ultra" in env and "ATLAS_UNREAL_PROJECT=" in env
    assert client.post("/api/profile", json={"talk_style": "loud"}, headers=H).status_code == 422
    # a line break could add other settings to atlas.env (for example a different API address): refused
    assert client.post("/api/profile", json={"unreal_project": "C:/x\nGROQ_BASE_URL=https://evil.example"}, headers=H).status_code == 422
    assert "evil" not in (tmp_path / "atlas.env").read_text()
    client.post("/api/profile/reset", headers=H)
    prof = client.get("/api/profile", headers=H).json()
    assert prof["talk_style"] == "normal" and prof["unreal_project"] == ""


def test_engine_has_the_combined_tools(make_engine):
    eng = make_engine()
    new = {"skill_list", "use_skill", "talk_style", "mcp_servers", "mcp_tools", "mcp_call", "gamedev_tools", "gamedev_map",
           "gamedev_learn", "craft_plan", "craft_plan_result", "unreal_status", "unreal_find", "unreal_describe", "unreal_run"}
    assert new <= set(eng.tools)
    for name in new:
        assert eng.tools[name].category in toolpick.GROUPS, name
    assert {"skills"} <= toolpick.groups_for("caveman ultra mode please")
    assert {"gamedev"} <= toolpick.groups_for("how do I get a diamond pickaxe in minecraft")
    assert {"unreal"} <= toolpick.groups_for("spawn a point light in my unreal level")
    assert {"mcp"} <= toolpick.groups_for("what tools does my mcp server have")


def test_mcp_import_doctor_and_switch(client):
    snippet = "{mcp: {servers: {docs: {url: 'https://mcp.example.com/mcp', transport: 'streamable-http', " \
              "toolFilter: {include: ['search', 'read_*']},},},},}"
    r = client.post("/api/mcp/import", json={"text": snippet}, headers=H)
    assert r.status_code == 200 and r.json()["added"] == ["docs"]
    assert r.json()["servers"][0]["toolFilter"] == {"include": ["search", "read_*"], "exclude": []}
    r = client.post("/api/mcp/import", json={"text": "openclaw mcp add local --command node --arg ./s.js"}, headers=H)
    assert r.json()["added"] == ["local"]
    assert client.post("/api/mcp/import", json={"text": "{nope"}, headers=H).status_code == 400

    report = client.post("/api/mcp/servers/docs/doctor", headers=H).json()
    assert report["ok"] and report["checks"][0]["check"] == "settings"
    assert client.post("/api/mcp/servers/missing/doctor", headers=H).status_code == 404

    off = client.post("/api/mcp/servers/docs/enabled", json={"enabled": False}, headers=H).json()
    assert [s.get("enabled", True) for s in off["servers"] if s["name"] == "docs"] == [False]
    assert client.post("/api/mcp/servers/docs/check", headers=H).status_code == 502  # switched off: nothing is contacted
    assert client.post("/api/mcp/servers/missing/enabled", json={"enabled": True}, headers=H).status_code == 404
    for m, p in [("POST", "/api/mcp/import"), ("POST", "/api/mcp/servers/docs/doctor"), ("POST", "/api/mcp/servers/docs/enabled")]:
        assert not remote_allowed(m, p)  # a paired phone cannot add or change servers


def test_mcp_preset_route(client):
    presets = client.get("/api/mcp/presets", headers=H).json()
    assert [p["id"] for p in presets] == ["openclaw"] and any(f.get("secret") for f in presets[0]["fields"])
    r = client.post("/api/mcp/presets/openclaw", json={"values": {"token": "gw-secret-9"}}, headers=H)
    assert r.status_code == 200 and "gw-secret-9" not in r.text
    assert r.json()["servers"][0]["env"] == ["OPENCLAW_GATEWAY_TOKEN", "OPENCLAW_URL"]
    assert client.post("/api/mcp/presets/openclaw", json={"values": {}}, headers=H).status_code == 400
