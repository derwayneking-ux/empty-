"""Phone book and dialling through the PC's phone app (Phone Link on Windows)."""

import pytest
from fastapi.testclient import TestClient

from atlas_core.phone.sim import SimPhoneLink
from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.providers.scripted import ScriptedProvider

H = {"x-atlas-client": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    monkeypatch.setenv("ATLAS_PHONE_WATCH", "0")
    sim = SimPhoneLink()
    with TestClient(create_app(s, provider=ScriptedProvider(), phone_driver=sim)) as c:
        yield c, sim.opened


def test_contacts_crud_and_lookup(client):
    c, _ = client
    assert c.post("/api/contacts", json={"name": "Mom", "number": "+1 868 555 1234", "aliases": "mother, mum"}, headers=H).status_code == 200
    c.post("/api/contacts", json={"name": "Kevin Ali", "number": "+18685550000"}, headers=H)
    assert c.post("/api/contacts", json={"name": "Bad", "number": "12345"}, headers=H).status_code == 400
    assert c.get("/api/contacts/resolve", params={"name": "my mom"}).json()["number"] == "+18685551234"
    assert c.get("/api/contacts/resolve", params={"name": "mum"}).json()["name"] == "Mom"
    assert c.get("/api/contacts/resolve", params={"name": "kevin"}).json()["name"] == "Kevin Ali"
    assert c.get("/api/contacts/resolve", params={"name": "Zed"}).status_code == 404
    # saving the same name again updates the number instead of adding a duplicate
    c.post("/api/contacts", json={"name": "mom", "number": "+1 868 555 9999"}, headers=H)
    rows = c.get("/api/contacts").json()
    assert len(rows) == 2 and next(r for r in rows if r["name"] == "Mom")["number"] == "+18685559999"
    cid = rows[0]["id"]
    assert c.delete(f"/api/contacts/{cid}", headers=H).status_code == 200
    assert len(c.get("/api/contacts").json()) == 1


def test_dial_by_contact_and_number(client):
    """SIMULATED Phone Link. A call needs the card (prepare) and the press (confirm); see test_phone.py for the rest."""
    c, opened = client
    c.post("/api/contacts", json={"name": "Mom", "number": "+1 868 555 1234"}, headers=H)
    card = c.post("/api/phone/calls", json={"contact": "Mom"}, headers=H).json()
    assert card["name"] == "Mom" and opened == []
    assert c.post(f"/api/phone/calls/{card['id']}/confirm", headers=H).status_code == 200 and opened == ["+18685551234"]
    c.post(f"/api/phone/calls/{card['id']}/hangup", headers=H)
    assert c.post("/api/phone/calls", json={"number": "+1 (868) 555-0000"}, headers=H).json()["number"] == "+18685550000"
    assert c.post("/api/phone/calls", json={"contact": "Nobody"}, headers=H).status_code == 404
    assert c.post("/api/phone/calls", json={"number": "12"}, headers=H).status_code == 400
    # the guard: a page without the Atlas header can't make the PC dial
    assert c.post("/api/phone/calls", json={"number": "+18685550000"}).status_code in (401, 403)
    assert len(opened) == 1


def test_contact_tools_and_reset(client):
    c, _ = client
    eng = c.app.state.engine if hasattr(c.app.state, "engine") else None
    assert eng is not None and {"contact_save", "contact_find"} <= set(eng.tools)
    c.post("/api/contacts", json={"name": "Mom", "number": "+18685551234"}, headers=H)
    c.post("/api/profile/reset", json={"wipe_personal": True}, headers=H)
    assert c.get("/api/contacts").json() == []


def test_contact_email_for_send_that_to_mom(client, tmp_path):
    c, _ = client
    c.post("/api/contacts", json={"name": "Mom", "number": "+1 868 555 1234"}, headers=H)
    r = c.post("/api/contacts", json={"name": "Mom", "email": "mom@example.com"}, headers=H).json()
    assert r["number"] == "+18685551234" and r["email"] == "mom@example.com"  # adding an email keeps the number
    assert c.post("/api/contacts", json={"name": "Aunt", "email": "not-an-email"}, headers=H).status_code == 400
    assert c.post("/api/contacts", json={"name": "Aunt", "email": "aunt@example.com"}, headers=H).status_code == 200
    from atlas_core.toolpick import groups_for
    assert {"email", "personal"} <= groups_for("send that to Mom")
