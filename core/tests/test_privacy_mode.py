"""Privacy Mode: one switch that keeps nothing new and sends nothing to online brains (SIMULATED brains, real database)."""

import pytest

from atlas_core.providers import AllBrainsUnavailable, Message
from atlas_core.tools import ToolError

from test_brains import Fake, _router


async def test_privacy_mode_uses_only_the_brain_on_this_computer(tmp_path):
    groq, local = Fake("groq"), Fake("ollama")
    r = _router(tmp_path, {"OLLAMA_MODEL": "qwen3:8b"}, groq=groq, ollama=local)
    r.local_only = True
    resp = await r.complete("fast", [Message("user", "hi")])
    assert resp.provider == "ollama" and groq.calls == 0


async def test_privacy_mode_without_a_local_brain_says_so_instead_of_going_online(tmp_path):
    groq = Fake("groq")
    r = _router(tmp_path, groq=groq)
    r.local_only = True
    with pytest.raises(AllBrainsUnavailable, match="Privacy Mode is on") as e:
        await r.complete("fast", [Message("user", "hi")])
    assert e.value.kind == "privacy" and groq.calls == 0
    with pytest.raises(AllBrainsUnavailable, match="speech"):
        await r.transcribe(b"x", "a.webm")


async def test_the_switch_pauses_memory_clipboard_and_watches_and_survives_a_restart(make_engine):
    eng = make_engine()
    assert eng.privacy_status()["on"] is False
    r = await eng.tools["privacy_mode"].run({"on": True})
    assert r.data["on"] and eng.router.local_only and "nothing is sent" in r.output
    with pytest.raises(ToolError, match="Privacy Mode"):
        eng.personal.remember("my PIN hint is the dog")
    eng.clipboard.enabled = True
    assert eng.clipboard.add("copied text") is False
    eng.watchtower.add({"kind": "page", "url": "https://example.com", "name": "x"})
    assert eng.watchtower.due() == []  # a new watch is due at once, except in Privacy Mode
    again = make_engine()  # a restart reads the saved switch
    assert again.router.local_only and again.privacy_status()["on"]
    off = await again.tools["privacy_mode"].run({"on": False})
    assert not off.data["on"] and not again.router.local_only
    assert again.clipboard.add("copied text") is True
    assert again.personal.remember("likes tea")["id"]
    assert len(again.watchtower.due()) == 1


def test_turning_it_off_needs_approval_turning_it_on_does_not(make_engine):
    from atlas_core.security import Risk

    t = make_engine().tools["privacy_mode"]
    assert t.risk({"on": True}) == Risk.READ and t.risk({"on": False}) == Risk.WRITE
