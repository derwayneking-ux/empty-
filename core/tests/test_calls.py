"""Phone calls through Vapi, against a mocked Vapi API (no real calls, no real keys)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.calls import CallError, normalise
from atlas_core.config import Settings
from atlas_core.launcher import parse_env

H = {"x-atlas-client": "1"}
PN = "3f2b1c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def test_normalise():
    assert normalise("+1 (868) 555-1234") == "+18685551234"
    assert normalise("868 555 1234", "1") == "+18685551234"
    with pytest.raises(CallError):
        normalise("12")


@pytest.fixture
def app(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "ASSISTANT_LLM_PROVIDER": "scripted", "ASSISTANT_USER_NAME": "79"})
    return create_app(s), env


def test_setup_place_and_follow_a_call(app, monkeypatch):
    a, env = app
    sent = []
    real = httpx.AsyncClient

    def handler(req):
        assert req.headers["authorization"] == "Bearer vapi_private_test"
        if req.url.path == "/phone-number":
            return httpx.Response(200, json=[{"id": PN, "number": "+18685559999", "provider": "twilio", "name": "Main"}])
        if req.method == "POST":
            sent.append(json.loads(req.content))
            return httpx.Response(201, json={"id": "call-abc123", "status": "queued", "customer": {"number": "+18685551234"}})
        return httpx.Response(200, json={"id": "call-abc123", "status": "ended", "endedReason": "assistant-ended-call",
                                         "artifact": {"transcript": "AI: Hi..."}, "analysis": {"summary": "Booked for 3pm."}})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with TestClient(a) as c:
        assert c.get("/api/health").json()["calls_configured"] is False
        assert c.post("/api/calls", json={"number": "+18685551234", "purpose": "book a table"}, headers=H).status_code == 503
        assert c.post("/api/calls/setup", json={"private_key": "vapi_private_test", "phone_number_id": "pn_123456", "country_code": "1"}).status_code == 403
        # a phone number instead of Vapi's ID: Atlas finds the ID; an unknown ID is refused with a plain message
        r = c.post("/api/calls/setup", json={"private_key": "vapi_private_test", "phone_number_id": "1 868 555 0000"}, headers=H)
        assert r.status_code == 400 and "+18685559999" in r.json()["detail"]
        r = c.post("/api/calls/setup", json={"private_key": "vapi_private_test", "phone_number_id": "00000000-0000-4000-8000-000000000000"}, headers=H)
        assert r.status_code == 400 and "isn't in this Vapi account" in r.json()["detail"]
        assert c.post("/api/calls/numbers", json={"private_key": "vapi_private_test"}, headers=H).json()[0]["id"] == PN
        assert c.post("/api/calls/setup", json={"private_key": "vapi_private_test", "phone_number_id": "(868) 555-9999", "country_code": "1"}, headers=H).json()["ok"]
        assert c.get("/api/calls/status").json()["configured"] is True
        call = c.post("/api/calls", json={"number": "868 555 1234", "purpose": "book a table for two at 7"}, headers=H).json()
        assert call["id"] == "call-abc123" and call["status"] == "queued"
        body = sent[0]
        assert body["phoneNumberId"] == PN and body["customer"] == {"number": "+18685551234"}
        system = body["assistant"]["model"]["messages"][0]["content"]
        assert "book a table for two at 7" in system and "AI assistant" in system and "on behalf of 79" in system
        done = c.get("/api/calls/call-abc123").json()
        assert done["status"] == "ended" and done["summary"] == "Booked for 3pm." and done["transcript"].startswith("AI:")
        assert c.post("/api/calls", json={"number": "12345", "purpose": "x x x"}, headers=H).status_code == 400
        audit = json.dumps(c.get("/api/audit").json())
        assert "call.placed" in audit and "vapi_private_test" not in audit
    saved = parse_env(env.read_text())
    assert saved["VAPI_PHONE_NUMBER_ID"] == PN
    assert saved["VAPI_PRIVATE_KEY"] == "vapi_private_test" and saved["ATLAS_CALL_COUNTRY_CODE"] == "1"


def test_vapi_refused_key(app, monkeypatch):
    a, _ = app
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})), **kw))
    with TestClient(a) as c:
        r = c.post("/api/calls/setup", json={"private_key": "vapi_bad_key1", "phone_number_id": PN}, headers=H)
        assert r.status_code == 400 and "VAPI_PRIVATE_KEY" in r.json()["detail"]
        assert c.get("/api/calls/status").json()["configured"] is False


def test_old_saved_phone_number_gets_a_plain_message(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"),
                           "VAPI_PRIVATE_KEY": "vapi_private_test", "VAPI_PHONE_NUMBER_ID": "+18685559999"})
    with TestClient(create_app(s)) as c:
        r = c.post("/api/calls", json={"number": "+18685551234", "purpose": "say hello"}, headers=H)
    assert r.status_code == 400 and "Find my Vapi numbers" in r.json()["detail"]


def test_vapi_end_reasons_are_explained():
    from atlas_core.calls import explain, public
    assert "Twilio" in explain("call.start.error-vapi-number-international")
    assert explain("customer-busy") == "The line was busy."
    assert "Twilio" in explain("unknown", "Vapi Numbers Can't Dial Outbound Yet.")
    assert public({"id": "c1", "endedReason": "customer-did-not-answer"})["why"] == "They didn't pick up."
