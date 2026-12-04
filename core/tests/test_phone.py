"""Real calls through Microsoft Phone Link, tested against the simulated Phone Link (SIMULATED: no phone, no network).

The simulator produces the same window contents the real Phone Link shows, and the real classifier and call state
machine read them. tests/test_phone_windows.py runs the real UI Automation reader against a fake Phone Link window
on Windows.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.contacts import Contacts
from atlas_core.db import Database
from atlas_core.phone import PhoneError, PhoneService, classify, normalise, pretty, same
from atlas_core.phone.driver import Control
from atlas_core.phone.numbers import NumberError
from atlas_core.phone.sim import SimPhoneLink
from atlas_core.providers.scripted import ScriptedProvider
from atlas_core.tools import ToolError

H = {"x-atlas-client": "1"}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def go(self, s):
        self.t += s


class S:
    country = "TT"
    call_country_code = ""


# ---------------------------------------------------------------- numbers
def test_numbers_are_completed_only_when_the_country_is_known():
    assert normalise("868-555-1234", "TT") == "+18685551234"
    assert normalise("555 1234", "TT") == "+18685551234"  # a local 7-digit Trinidad number
    assert normalise("1 (868) 555-1234", "TT") == "+18685551234"
    assert normalise("+44 20 7946 0958") == "+442079460958"
    assert normalise("0044 20 7946 0958") == "+442079460958"
    assert normalise("020 7946 0958", "GB") == "+442079460958"
    with pytest.raises(NumberError):
        normalise("868-555-1234")  # the old code dialled +8685551234 here
    with pytest.raises(NumberError):
        normalise("555 1234", "US")  # no single US area code
    with pytest.raises(NumberError):
        normalise("call me")
    assert pretty("+18685551234") == "+1 868 555 1234"
    assert same("+18685551234", "868 555 1234") and not same("+18685551234", "+18685551235")


# ---------------------------------------------------------------- contacts
def test_contacts_normalise_refuse_duplicates_and_report_ambiguity(tmp_path):
    c = Contacts(Database(tmp_path / "a.db"), S())
    mom = c.save("Mom", "868-555-1234", aliases="mum, mother")
    assert mom["number"] == "+18685551234"
    with pytest.raises(ToolError, match="already saved as Mom"):
        c.save("Mother Dearest", "+1 868 555 1234")
    assert c.save("Mum", "+18685550099")["name"] == "Mom"  # Mum is another name for Mom: Mom is updated
    assert c.save("mom", "555 9999")["updated"] is True  # same name: an update, not a second Mom
    assert [r["number"] for r in c.all()] == ["+18685559999"]
    c.save("John Smith", "+18685550001")
    c.save("John Brown", "+18685550002")
    m = c.match("John")
    assert m["status"] == "ambiguous" and len(m["candidates"]) == 2
    assert c.match("john brown")["contact"]["number"] == "+18685550002"
    assert c.match("868 555 0001")["contact"]["name"] == "John Smith"  # by number
    assert {r["name"] for r in c.search("555000")} == {"John Smith", "John Brown"}
    assert c.find("John") is None and c.find("my mom")["name"] == "Mom"


def test_old_unnormalised_numbers_are_fixed_on_start(tmp_path):
    db = Database(tmp_path / "a.db")
    Contacts(db, S())
    db.execute("INSERT INTO contacts(id,name,number,aliases,notes,email,created_at) VALUES('ct_old','Dad','8685551111','','','',0)")
    assert Contacts(db, S()).find("Dad")["number"] == "+18685551111"


# ---------------------------------------------------------------- reading Phone Link's windows
def test_classifier_reads_incoming_outgoing_active_and_dialer():
    b = lambda n: Control("button", n, lambda: None)  # noqa: E731
    t = lambda n: Control("text", n)  # noqa: E731
    assert classify([[t("Phone Link"), b("Calls")]]).kind == "none"
    inc = classify([[t("Incoming call"), t("Mom"), b("Accept"), b("Decline")]])
    assert (inc.kind, inc.caller) == ("incoming", "Mom") and {"accept", "decline"} <= set(inc.buttons)
    out = classify([[t("+1 868 555 1234"), t("Calling…"), b("Mute"), b("End call")]])
    assert (out.kind, out.number) == ("outgoing", "+1 868 555 1234")
    act = classify([[t("Mom"), t("00:42"), b("Mute"), b("Keypad"), b("End call")]])
    assert (act.kind, act.timer, act.caller) == ("active", "00:42", "Mom")
    dial = classify([[t("Phone Link"), Control("edit", "+18685551234"), b("Call")]])
    assert dial.kind == "dialer" and "call" in dial.buttons
    # a ringing call is reported even while another Phone Link window is open
    assert classify([[t("Phone Link"), b("Calls")], [t("Incoming call"), t("Kevin"), b("Answer"), b("Decline")]]).kind == "incoming"


# ---------------------------------------------------------------- the call state machine
@pytest.fixture
def rig(tmp_path):
    clock = Clock()
    contacts = Contacts(Database(tmp_path / "a.db"), S())
    contacts.save("Mom", "+18685551234")
    sim = SimPhoneLink(clock=clock)
    events = []
    svc = PhoneService(sim, contacts, S(), clock=clock, on_event=lambda st, c: events.append((st, c["direction"])), emergency=lambda: ["999", "990", "811"])
    return svc, sim, clock, events


def test_full_outgoing_call(rig):
    svc, sim, clock, events = rig
    card = svc.prepare(contact="mom")
    assert (card["name"], card["display"], card["state"]) == ("Mom", "+1 868 555 1234", "awaiting_approval")
    assert sim.opened == []  # nothing dialled before the press
    c = svc.confirm(card["id"])
    assert sim.opened == ["+18685551234"] and c["state"] == "calling"
    clock.go(1)
    svc.tick()
    assert svc.get(card["id"]).state == "calling"
    clock.go(2)
    svc.tick()
    assert svc.get(card["id"]).state == "connected"
    clock.go(30)
    svc.tick()
    c = svc.hang_up(card["id"])
    assert c["state"] == "ended" and c["reason"] == "You ended the call." and c["connected_seconds"] == 30
    assert sim.pressed == ["end"]
    assert [e[0] for e in events] == ["handing_off", "calling", "connected", "ended"]


def test_card_dials_once_and_one_call_at_a_time(rig):
    svc, sim, clock, _ = rig
    card = svc.prepare(contact="Mom")
    svc.confirm(card["id"])
    svc.confirm(card["id"])  # a double press, or a retried request
    assert sim.opened == ["+18685551234"]
    other = svc.prepare(number="+18685550000")
    with pytest.raises(PhoneError, match="already on"):
        svc.confirm(other["id"])
    assert sim.opened == ["+18685551234"]


def test_card_expires_unconfirmed(rig):
    svc, sim, clock, _ = rig
    card = svc.prepare(contact="Mom")
    clock.go(121)
    with pytest.raises(PhoneError, match="2 minutes"):
        svc.confirm(card["id"])
    assert sim.opened == [] and svc.get(card["id"]).state == "expired"


def test_emergency_and_unknown_and_ambiguous_numbers_are_refused(rig):
    svc, sim, _, _ = rig
    for n in ("999", "911", "811", "112"):
        with pytest.raises(PhoneError, match="emergency"):
            svc.prepare(number=n)
    with pytest.raises(PhoneError, match="no contact"):
        svc.prepare(contact="Zed")
    svc.contacts.save("John Smith", "+18685550001")
    svc.contacts.save("John Brown", "+18685550002")
    with pytest.raises(PhoneError, match="More than one"):
        svc.prepare(contact="John")
    card = svc.prepare(number="868 555 7777")
    assert card["display"] == "+1 868 555 7777" and "isn't in your contacts" in card["warnings"][0]
    assert sim.opened == []


def test_phone_link_only_fills_the_number(rig):
    svc, sim, clock, _ = rig
    sim.faults.add("fill_only")
    card = svc.prepare(contact="Mom")
    c = svc.confirm(card["id"])
    assert sim.pressed == ["call"] and c["state"] == "calling"
    assert any("pressed its Call button" in e["note"] for e in c["events"])


def test_phone_link_never_shows_the_call(rig):
    svc, sim, clock, _ = rig
    sim.faults.add("unlinked")
    card = svc.prepare(contact="Mom")
    assert svc.confirm(card["id"])["state"] == "handing_off"
    clock.go(16)
    svc.tick()
    c = svc.get(card["id"])
    assert c.state == "failed" and "didn't show a call" in c.reason
    assert svc.live_call() is None  # a new call can be made after a failure


def test_busy_no_answer_and_far_end_hangup(rig):
    svc, sim, clock, _ = rig
    sim.behaviour = {"+18685550010": "busy", "+18685550011": "noanswer:20", "+18685550012": "answer:1:5"}
    for number, wait, state, words in (("+18685550010", 1, "failed", "ended at once"),
                                      ("+18685550011", 21, "ended", "before anyone answered"),
                                      ("+18685550012", 7, "ended", "they hung up")):
        cid = svc.prepare(number=number)["id"]
        svc.confirm(cid)
        for _ in range(int(wait)):
            clock.go(1)
            svc.tick()
        c = svc.get(cid)
        assert c.state == state and words in c.reason, (number, c.state, c.reason)


def test_hang_up_when_phone_link_has_no_end_button(rig):
    svc, sim, clock, _ = rig
    card = svc.prepare(contact="Mom")
    svc.confirm(card["id"])
    sim.faults.add("renamed")  # Microsoft renamed End call: Atlas must not press a guess
    with pytest.raises(PhoneError, match="didn't press anything"):
        svc.hang_up(card["id"])
    assert "end" not in sim.pressed


def test_incoming_answer_connect_end_and_missed(rig):
    svc, sim, clock, events = rig
    sim.ring("Mom")
    svc.tick()
    ringing = svc.history(1)[0]
    assert (ringing["state"], ringing["name"], ringing["known"]) == ("ringing", "Mom", True)
    svc.tick()
    assert len(svc.history()) == 1  # announced once
    out = svc.answer("answer")
    assert out["state"] == "connected" and sim.pressed == ["accept"]
    clock.go(12)
    sim.far_end_hangs_up()
    svc.tick()
    assert svc.history(1)[0]["state"] == "ended" and svc.history(1)[0]["connected_seconds"] == 12
    sim.ring("+1 868 555 4321")
    svc.tick()
    assert svc.history(1)[0]["known"] is False
    sim.stop_ringing()
    svc.tick()
    assert svc.history(1)[0]["state"] == "stopped_ringing"
    with pytest.raises(PhoneError, match="No call is ringing"):
        svc.answer("answer")
    sim.ring("Kevin")
    svc.tick()
    assert svc.answer("decline")["state"] == "declined"


def test_a_failing_read_keeps_the_last_state(rig):
    svc, sim, clock, _ = rig

    def boom():
        raise RuntimeError("window vanished")

    sim.ring("Mom")
    svc.tick()
    sim.snapshot = boom
    assert svc.tick().kind == "incoming" and "window vanished" in svc.error


# ---------------------------------------------------------------- the API, end to end (simulated Phone Link)
@pytest.fixture
def api(tmp_path, monkeypatch):
    (tmp_path / "atlas.env").write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(tmp_path / "atlas.env"))
    monkeypatch.setenv("ATLAS_PHONE_WATCH", "0")
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    clock = Clock()
    sim = SimPhoneLink(clock=clock)
    with TestClient(create_app(s, provider=ScriptedProvider(), phone_driver=sim)) as c:
        c.app.state.phone_svc.clock = clock
        yield c, sim, clock


def test_api_flow_save_recognise_approve_dial_state_end_repeat(api):
    c, sim, clock = api
    assert c.post("/api/contacts", json={"name": "Test Contact", "number": "868 555 0100"}, headers=H).json()["number"] == "+18685550100"
    st = c.get("/api/phone/status").json()
    assert st["available"] and st["simulated"] and st["audio"]["atlas_can_hear"] is False
    for round_ in range(3):
        card = c.post("/api/phone/calls", json={"contact": "test contact"}, headers=H).json()
        assert (card["name"], card["display"], card["state"]) == ("Test Contact", "+1 868 555 0100", "awaiting_approval")
        assert len(sim.opened) == round_
        r = c.post(f"/api/phone/calls/{card['id']}/confirm", headers=H).json()
        assert r["state"] == "calling" and r["simulated"] is True and len(sim.opened) == round_ + 1
        clock.go(3)
        assert c.get(f"/api/phone/calls/{card['id']}").json()["state"] == "connected"
        clock.go(5)
        assert c.post(f"/api/phone/calls/{card['id']}/hangup", headers=H).json()["state"] == "ended"
    # the guard: a page without Atlas's header can neither prepare nor confirm
    assert c.post("/api/phone/calls", json={"number": "+18685550100"}).status_code in (401, 403)
    card = c.post("/api/phone/calls", json={"number": "+18685550100"}, headers=H).json()
    assert c.post(f"/api/phone/calls/{card['id']}/confirm").status_code in (401, 403)
    assert c.post("/api/phone/calls", json={"number": "999"}, headers=H).status_code == 400
    assert c.post("/api/phone/calls", json={"contact": "Nobody"}, headers=H).status_code == 404
    hist = c.get("/api/phone/status").json()["history"]
    assert [h["state"] for h in hist][:4] == ["awaiting_approval", "ended", "ended", "ended"]


def test_api_emergency_stop_blocks_calls(api):
    c, sim, clock = api
    card = c.post("/api/phone/calls", json={"number": "+18685550100"}, headers=H).json()
    c.post("/api/emergency-stop", json={"active": True}, headers=H)
    assert c.post(f"/api/phone/calls/{card['id']}/confirm", headers=H).status_code == 423
    assert sim.opened == []


def test_api_incoming_answer_and_catch_up_log(api):
    c, sim, clock = api
    c.post("/api/contacts", json={"name": "Mom", "number": "+18685551234"}, headers=H)
    assert c.post("/api/calls/incoming/answer", headers=H).status_code == 409
    sim.ring("Mom")
    st = c.get("/api/calls/incoming").json()
    assert st["ringing"] and st["caller"] == "Mom" and st["known"]
    r = c.post("/api/calls/incoming/answer", headers=H).json()
    assert r["ok"] and r["call"]["state"] == "connected"
    clock.go(4)
    sim.far_end_hangs_up()
    assert c.get("/api/calls/incoming").json()["log"][0]["outcome"] == "ended"
    sim.ring("Kevin")
    c.get("/api/calls/incoming")
    sim.stop_ringing()
    c.get("/api/calls/incoming")
    log = c.app.state.engine.db.get_kv("call_log")
    assert [e["outcome"] for e in log] == ["answered on the PC", "missed or answered on the phone"]


def test_no_phone_link_off_windows(tmp_path, monkeypatch):
    (tmp_path / "atlas.env").write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(tmp_path / "atlas.env"))
    monkeypatch.delenv("ATLAS_PHONE_SIM", raising=False)
    import platform

    if platform.system() == "Windows":
        pytest.skip("this checks the non-Windows answer")
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    with TestClient(create_app(s, provider=ScriptedProvider())) as c:
        assert c.get("/api/phone/status").json()["available"] is False
        assert c.post("/api/phone/calls", json={"number": "+18685550100"}, headers=H).status_code == 409
        assert c.get("/api/calls/incoming").json()["available"] is False
