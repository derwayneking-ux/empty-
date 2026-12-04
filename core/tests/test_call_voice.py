"""Voice failure tests for the call assistant (the parts Atlas itself controls, checked without a real model).

How the real model behaves on these is measured separately with scripts/call_eval.py, which needs a key.
"""

import json

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.callassist.brain import CallBrain, _Splitter, for_voice
from atlas_core.config import Settings
from atlas_core.emergency import parse_custom, profile, spoken
from atlas_core.providers.scripted import ScriptedProvider, reply

H = {"x-atlas-client": "1"}


def said(text, **st):
    base = {"caller_name": None, "relationship": "unknown", "reason": "", "urgency": "normal", "wants": "message",
            "callback_time": None, "callback_number": None, "message": None, "suggest": "ask_more", "end_call": False}
    return reply(f"{text}\n###\n{json.dumps(base | st)}")


@pytest.fixture
def client(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws"), "ASSISTANT_USER_NAME": "Derwayne"})
    sp = ScriptedProvider()
    with TestClient(create_app(s, provider=sp)) as c:
        yield c, sp, s, env


def call(c, scenario="stranger"):
    sid = c.post("/api/callassist/practice", json={"scenario": scenario}, headers=H).json()["id"]
    c.post(f"/api/callassist/{sid}/answer", headers=H)
    return sid


def test_false_understanding_rule_is_in_the_prompt(client):
    c, sp, s, _ = client
    p = CallBrain(s, caller_number="", contact=None).system_prompt()
    assert "Don't pretend to have understood" in p and "never invent details" in p


def test_double_speech_each_sentence_once():
    out = []
    sp = _Splitter(out.append)
    for ch in "Sure. I can pass that on. Who should I say called?\n###\n{}":
        sp.feed(ch)  # one character at a time, the worst case for chunking
    sp.flush()
    assert " ".join(out) == "Sure. I can pass that on. Who should I say called?" and len(out) == 2  # nothing repeated, nothing lost


def test_interrupted_goodbye_keeps_the_call_open(client):
    c, sp, s, _ = client
    sid = call(c)
    sp.push(said("Thanks Marcus, I'll pass it on. Goodbye.", caller_name="Marcus", end_call=True))
    assert c.post(f"/api/callassist/{sid}/turn", json={"text": "That's all, bye"}, headers=H).json()["state"] == "closing"
    sp.push(said("Of course, what's the new number?", caller_name="Marcus"))
    r = c.post(f"/api/callassist/{sid}/turn", json={"text": "wait, one more thing, my number changed", "interrupted": True}, headers=H).json()
    assert r["state"] == "talking" and r["turns"][-3]["interrupted"] is True
    assert c.post(f"/api/callassist/{sid}/hangup", headers=H).status_code == 409  # no goodbye pending any more


def test_false_success_only_after_a_confirmed_alert(client):
    c, sp, s, _ = client
    p = CallBrain(s, caller_number="", contact=None).system_prompt()
    assert "Only say the phone owner has been alerted after a trusted app-generated \"[note]\" confirms it" in p and "never say anyone has been called" in p
    sid = call(c, "urgent")
    sp.push(said("I'm sorry. I'm trying to reach him now.", urgency="emergency", suggest="put_through"))
    r = c.post(f"/api/callassist/{sid}/turn", json={"text": "grandma fell"}, headers=H).json()
    assert r["turns"][-1] == {**r["turns"][-1], "who": "system", "text": "The phone owner has been alerted on their screen."}
    assert any(n.get("urgent") for n in c.get("/api/reminders/due").json()["due"])
    # the note reaches the model on the next turn, so only then may it say Derwayne knows
    c.post(f"/api/callassist/{sid}/turn", json={"text": "is he coming?"}, headers=H)
    assert "[note]: The phone owner has been alerted" in sp.calls[-1]["messages"][-1]["content"]
    # if alerting fails, nothing claims it worked
    sid2 = call(c, "urgent")

    def boom(_):
        raise RuntimeError("no screen")

    c.app.state.desk.notify = boom
    sp.push(said("Okay, stay with me.", urgency="emergency"))
    r = c.post(f"/api/callassist/{sid2}/turn", json={"text": "help"}, headers=H).json()
    assert not any(t["who"] == "system" for t in r["turns"])



def test_phone_book_match_is_not_treated_as_verified_identity(client):
    c, sp, s, _ = client
    # The contact list in this fixture starts empty; add a known entry before starting.
    contacts = c.app.state.engine.contacts
    contacts.save("Saved Friend", "+18685550123")
    session = c.app.state.desk.start(number="+18685550123")
    assert session.brain.contact and session.brain.contact["name"] == "Saved Friend"
    assert session.assessment.caller_name is None
    assert session.assessment.relationship == "unknown"
    public = session.public()
    assert public["caller"]["contact_match"] == "Saved Friend"
    assert public["caller"]["identity_status"] == "unverified"
    assert "contact" not in public["caller"]
    assert c.app.state.desk._headline(session) == "An unknown caller called."
    prompt = session.brain.system_prompt()
    assert "caller ID can be spoofed" in prompt
    assert "Saved Friend" not in prompt

def test_long_reply_is_cut_to_whole_sentences():
    long = "Thanks for calling. " + " ".join(f"This is sentence number {i} with a few more words in it." for i in range(8))
    short = for_voice(long)
    assert len(short.split()) <= 45 and short.endswith(".") and short.startswith("Thanks for calling.")
    out = []
    sp = _Splitter(out.append)
    sp.feed(long + "\n###\n{}")
    sp.flush()
    assert " ".join(out) == short


def test_repeated_greeting_is_not_said_again(client):
    c, sp, s, _ = client
    sid = call(c)
    greeting = c.get(f"/api/callassist/{sid}").json()["greeting"]
    sp.push(said(greeting + " Sorry, who did you say you were?"))
    r = c.post(f"/api/callassist/{sid}/turn", json={"text": "hello? who is this?"}, headers=H).json()
    assert r["turns"][-1]["text"] == "Sorry, who did you say you were?"


def test_changing_urgency_is_reassessed(client):
    c, sp, s, _ = client
    sid = call(c, "delivery")
    sp.push(said("Sure, where should they leave it?", relationship="delivery", reason="a parcel", urgency="low"))
    r = c.post(f"/api/callassist/{sid}/turn", json={"text": "I have a parcel"}, headers=H).json()
    assert r["assessment"]["urgency"] == "low" and not any(t["who"] == "system" for t in r["turns"])
    sp.push(said("Please call 811 now. I'm trying to reach Derwayne.", relationship="delivery", reason="a man collapsed outside", urgency="emergency", suggest="put_through"))
    r = c.post(f"/api/callassist/{sid}/turn", json={"text": "wait, a man just collapsed outside the house"}, headers=H).json()
    assert r["assessment"]["urgency"] == "emergency" and r["assessment"]["suggest"] == "put_through"
    assert r["turns"][-1]["who"] == "system"


def test_emergency_profile_is_a_setting(client):
    c, sp, s, env = client
    info = c.get("/api/emergency").json()
    assert info["code"] == "TT" and {"999", "990", "811", "511", "211"} == {n["number"] for n in info["numbers"]}
    assert "Ministry of Health" in info["source"] and info["spoken"] == "999 for police, 990 for fire, or 811 for an ambulance"
    r = c.post("/api/emergency", json={"country": "us", "numbers": ""}, headers=H).json()
    assert r["spoken"] == "911" and "ATLAS_COUNTRY=US" in env.read_text()
    r = c.post("/api/emergency", json={"country": "ZZ", "numbers": ""}, headers=H).json()
    assert r["numbers"] == [] and r["spoken"] == "the local emergency number"
    r = c.post("/api/emergency", json={"country": "ZZ", "numbers": "Police=112; Ambulance: 113"}, headers=H).json()
    assert r["custom"] and r["spoken"] == "112 for police, or 113 for an ambulance"
    assert parse_custom("911") == [{"service": "Emergency", "number": "911"}]
    assert "112 for police" in CallBrain(s, caller_number="", contact=None).system_prompt()
    assert profile(s)["source"] == "your settings" and spoken(s)
