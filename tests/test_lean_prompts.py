"""Shorter prompts: big brains get the tools that fit plus every other tool by name, can add any within the same
answer, and a long conversation keeps a summary of its older part."""

import json

from fastapi.testclient import TestClient

from atlas import brains, llm
from atlas.agent import summarise_turns

H = {"x-atlas-client": "1"}


def _app(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    return create_app()


def test_far_fewer_words_and_nothing_out_of_reach(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    specs = [t.spec() for t in app.state.assistant.tools.values()]
    lean = brains.lean_tools(specs, "What's the weather in Arima?")
    assert lean[-1]["name"] == "tools_find" and "weather" in [t["name"] for t in lean]
    assert len(json.dumps(lean)) < len(json.dumps(specs)) / 2  # less than half the words, every message
    named = set(lean[-1]["description"].split("Other tools exist: ")[1].split(". Give")[0].split(", "))
    assert named | {t["name"] for t in lean[:-1]} == {t["name"] for t in specs}  # every tool offered or named
    more = brains.found_tools(specs, lean, {"names": ["ebook_make"], "need": "make captions"})
    names = [t["name"] for t in more]
    assert names[0] == "ebook_make" and "captions_make" in names


def test_a_tool_asked_for_is_used_in_the_same_answer(tmp_path, monkeypatch):
    offered = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        offered.append([t["name"] for t in tools])
        if len(offered) == 1:
            return llm.Reply("", [llm.ToolCall("f1", "tools_find", {"names": ["prepublish_check"]})],
                             {"role": "assistant", "content": "", "tool_calls": [{"id": "f1", "type": "function",
                              "function": {"name": "tools_find", "arguments": '{"names": ["prepublish_check"]}'}}]})
        return llm.Reply("Done.", [], {"role": "assistant", "content": "Done."})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(_app(tmp_path, monkeypatch), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/chat", headers=H, json={"text": "hello there"}).json()
    assert "prepublish_check" not in offered[0] and "prepublish_check" in offered[1]
    assert r["answer"].startswith("Done.") and r["tools"] == []  # asking for tools is not counted as using one


def test_older_conversation_is_summarised_not_lost():
    msgs = [{"role": "user", "content": "(Summary of the earlier part of this conversation: the user said: hi)"},
            {"role": "assistant", "content": "Understood."},
            {"role": "user", "content": "Plan my trip to Tobago"}, {"role": "assistant", "content": "Sure."},
            {"role": "user", "content": [{"type": "text", "text": "Book the ferry"}]}]
    s = summarise_turns(msgs)
    assert s == "the user said: hi; the user said: Plan my trip to Tobago; the user said: Book the ferry"
    assert len(summarise_turns([{"role": "user", "content": "x" * 160}] * 30, limit=200)) <= 201


def test_a_long_conversation_keeps_a_summary(tmp_path, monkeypatch):
    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        return llm.Reply("Ok.", [], {"role": "assistant", "content": "Ok."})

    monkeypatch.setattr(llm, "complete", complete)
    app = _app(tmp_path, monkeypatch)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        for i in range(45):
            c.post("/api/chat", headers=H, json={"text": f"topic number {i} please"})
    h = app.state.assistant.history
    assert len(h) <= 82 and "Summary of the earlier part" in h[0]["content"] and "topic number 0 please" in h[0]["content"]
