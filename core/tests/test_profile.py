"""Each person sets their own assistant name, what it calls them and which AI brain it uses; reset hands it over."""

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.launcher import parse_env
from atlas_core.persona import core_prompt

H = {"x-atlas-client": "1"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("# mine\nGROQ_API_KEY=gsk_one\nANTHROPIC_API_KEY=sk-ant-two\nASSISTANT_NAME=Atlas\n")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "GROQ_API_KEY": "gsk_one", "ANTHROPIC_API_KEY": "sk-ant-two"})
    return create_app(s), s, env


def test_rename_choose_brain_and_reset(app):
    a, s, env = app
    with TestClient(a) as c:
        p = c.get("/api/profile").json()
        assert p["brain"] == "auto" and p["active_brain"] == "groq" and p["autostart"]["supported"] is False
        assert {b["name"]: b["configured"] for b in p["brains"]}["anthropic"] is True
        p = c.post("/api/profile", json={"assistant_name": "Rose", "user_name": "Huw", "call_me": "boss", "brain": "anthropic"}, headers=H).json()
        assert p["assistant_name"] == "Rose" and p["brain"] == "anthropic" and p["active_brain"] == "anthropic"
        assert c.get("/api/health").json()["assistant_name"] == "Rose"
        assert c.post("/api/profile", json={"brain": "openrouter"}, headers=H).status_code == 400  # no key for it
        assert c.post("/api/profile", json={"assistant_name": "<script>"}, headers=H).status_code == 422
        p = c.delete("/api/keys/anthropic", headers=H).json()
        assert p["brain"] == "auto" and p["active_brain"] == "groq"
        p = c.post("/api/profile/reset", headers=H).json()
        assert p["assistant_name"] == "Atlas" and p["user_name"] == "" and p["active_brain"] is None
        assert c.get("/api/setup").json()["needs_key"] is True
    saved = parse_env(env.read_text())
    assert env.read_text().startswith("# mine") and not saved.get("GROQ_API_KEY") and not saved.get("ANTHROPIC_API_KEY") and "gsk_one" not in env.read_text()


def test_call_me_goes_into_the_prompt():
    assert 'Address the user as "sir"' in core_prompt("Atlas", "Tony", "/ws", "copilot", "", "sir")
    assert "Address the user" not in core_prompt("Atlas", "Tony", "/ws", "copilot", "")
