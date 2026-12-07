"""Starting likely lookups early: only trusted lookups, never offline, never before a needed approval."""

import asyncio
import json
import types

from fastapi.testclient import TestClient

from atlas import llm, prefetch

H = {"x-atlas-client": "1"}
ALL = ["weather", "currency_convert"]


def test_what_a_message_is_plainly_about():
    g = prefetch.guess
    assert g("What's the weather in Port of Spain tomorrow?", "", ALL) == [("weather", {"place": "Port of Spain"})]
    assert g("Will it rain today?", "Kingston", ALL) == [("weather", {"place": "Kingston"})]  # home place
    assert g("Weather on Monday", "Kingston", ALL) == [("weather", {"place": "Kingston"})]
    assert g("Will it rain?", "", ALL) == []                       # no place known: no guess
    assert g("weather in Paris", "", ["currency_convert"]) == []   # not trusted: never early
    assert g("Convert 1,250.50 usd to jmd please", "", ALL) == [
        ("currency_convert", {"amount": 1250.5, "from": "USD", "to": "JMD"})]
    assert g("Write a poem about rain", "", []) == []


def test_started_in_the_background_only_when_allowed():
    ran = []

    async def run(name, args):
        ran.append((name, args))

    async def go(settings):
        out = prefetch.start("weather in Arima", settings, run)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return out

    s = types.SimpleNamespace(offline=False, home_place="", trusted_lookups=["weather"])
    assert asyncio.run(go(s)) == ["weather"] and ran == [("weather", {"place": "Arima"})]
    ran.clear()
    s.offline = True
    assert asyncio.run(go(s)) == [] and ran == []

    async def boom(name, args):
        raise RuntimeError("no network")

    async def failing():  # a failed early guess is quiet
        prefetch.start("weather in Arima", types.SimpleNamespace(offline=False, home_place="", trusted_lookups=["weather"]), boom)
        await asyncio.sleep(0.01)
    asyncio.run(failing())


def test_the_lookup_starts_before_the_brain_answers(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    events = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        await asyncio.sleep(0.05)  # the brain takes a moment to read
        events.append("brain answered")
        return llm.Reply("It looks sunny.", [], {"role": "assistant", "content": "It looks sunny."})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()

    async def early(name, args):
        events.append(f"{name} {json.dumps(args)}")

    app.state.assistant.early_lookup = early
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.post("/api/chat", headers=H, json={"text": "What's the weather in Arima?"})
        assert events == ["brain answered"]  # not trusted: nothing early
        events.clear()
        c.post("/api/trust", headers=H, json={"tool": "weather", "trusted": True})
        c.post("/api/chat", headers=H, json={"text": "What's the weather in Arima?"})
        assert events == ['weather {"place": "Arima"}', "brain answered"]
