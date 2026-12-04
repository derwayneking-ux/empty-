"""Phone link: a second port that only paired phones can use, and only for phone-safe things."""

import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.phonelink import host_ok, remote_allowed
from atlas_core.providers.scripted import ScriptedProvider

H = {"x-atlas-client": "1"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_remote_rules():
    assert remote_allowed("GET", "/") and remote_allowed("GET", "/assets/x.js")
    assert remote_allowed("POST", "/api/runs") and remote_allowed("POST", "/api/approvals/ap_1")
    assert remote_allowed("POST", "/api/emergency-stop")
    for m, p in [("POST", "/api/profile"), ("POST", "/api/profile/reset"), ("POST", "/api/setup"), ("DELETE", "/api/keys/groq"),
                 ("POST", "/api/phone/pair"), ("GET", "/api/phone"), ("POST", "/api/look"), ("POST", "/api/computer/screenshot"),
                 ("POST", "/api/update/install"), ("POST", "/api/emergency-stop/release"), ("POST", "/api/briefing/settings"),
                 ("POST", "/api/quit"), ("GET", "/api/audit"), ("POST", "/api/email/setup")]:
        assert not remote_allowed(m, p), (m, p)
    assert host_ok("192.168.1.20:8766".rsplit(":", 1)[0]) and host_ok("mypc.local") and not host_ok("evil.example.com")


@pytest.fixture
def linked(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    port = free_port()
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "ATLAS_PHONE_PORT": str(port)})
    monkeypatch.setattr("atlas_core.phonelink.lan_ip", lambda: "127.0.0.1")
    with TestClient(create_app(s, provider=ScriptedProvider())) as c:
        yield c, s, env, port


def test_pair_a_phone_and_use_it(linked):
    c, s, env, port = linked
    assert c.post("/api/phone/pair", headers=H).status_code == 409  # off by default
    r = c.post("/api/phone", json={"enabled": True}, headers=H)
    assert r.status_code == 200 and r.json()["running"], r.text
    assert "ATLAS_PHONE_LINK=on" in env.read_text()
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=base, timeout=10) as phone:
        # not paired: nothing works
        assert phone.get("/api/health").status_code == 401
        assert "not paired" in phone.get("/").text
        assert phone.get("/pair?code=guess").status_code == 401
        url = c.post("/api/phone/pair", headers=H).json()["url"]
        assert url.startswith(base + "/pair?code=")
        r = phone.get(url.replace(base, ""), headers={"user-agent": "Mozilla/5.0 (Linux; Android 14)"})
        assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
        assert phone.get(url.replace(base, "")).status_code == 401  # one use only
        h = phone.get("/api/health").json()
        assert h["remote"] is True
        assert phone.post("/api/todos", json={"text": "Buy milk"}, headers=H).status_code == 200
        assert phone.post("/api/todos", json={"text": "no header"}).status_code == 403
        # settings, keys and pairing stay on the PC
        assert phone.post("/api/profile/reset", json={}, headers=H).status_code == 403
        assert phone.post("/api/phone/pair", headers=H).status_code == 403
        assert phone.get("/api/phone").status_code == 403
        # a bad host name is refused even with the cookie (DNS rebinding)
        assert phone.get("/api/health", headers={"host": "evil.example.com"}).status_code == 403
        devs = c.get("/api/phone").json()["devices"]
        assert len(devs) == 1 and devs[0]["name"] == "Android phone"
        c.delete(f"/api/phone/devices/{devs[0]['id']}", headers=H)
        assert phone.get("/api/health").status_code == 401
    assert c.get("/api/health").json()["remote"] is False
    assert c.get("/api/todos").json()[0]["text"] == "Buy milk"
    r = c.post("/api/phone", json={"enabled": False}, headers=H)
    assert r.json()["running"] is False
    with pytest.raises(httpx.ConnectError):
        httpx.get(f"{base}/api/health", timeout=3)
