"""Autonomy by category, narrowly: only read-only public lookups can be trusted to run without asking, and the
trust ladder only ever offers; the user decides."""

from __future__ import annotations

import json
import threading
import time

from fastapi.testclient import TestClient

from atlas import llm
from atlas.config import Settings
from atlas.security import TRUSTABLE, Risk, must_ask
from atlas.tools import Tool, ToolResult, _obj

H = {"x-atlas-client": "1"}


def test_only_public_lookups_can_be_trusted(tmp_path, monkeypatch):
    assert not must_ask("weather", Risk.EXTERNAL, ["weather"]) and must_ask("weather", Risk.EXTERNAL, [])
    for tool, risk in (("files_write", Risk.WRITE), ("email_send", Risk.EXTERNAL), ("mcp_call", Risk.EXTERNAL),
                       ("ui_press", Risk.CONTROL), ("software_install", Risk.EXECUTE)):
        assert must_ask(tool, risk, [tool]), tool  # never, even if somehow listed
    assert set(TRUSTABLE) <= {"weather", "currency_convert", "word_define", "encyclopedia", "public_holidays",
                              "news_headlines", "service_status", "web_search", "web_read"}
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path))
    (tmp_path / "settings.json").write_text(json.dumps({"trusted_lookups": ["weather", "files_write", "email_send"]}),
                                            encoding="utf-8")
    assert Settings.load().trusted_lookups == ["weather"]  # a hand-edited file cannot trust anything else


def _call(name, args):
    return llm.Reply("", [llm.ToolCall("c1", name, args)], {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]})


def test_trusting_a_lookup_and_the_ladder(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    looked = []

    async def weather(a):
        looked.append(a["place"])
        return ToolResult(True, f"Sunny in {a['place']}.")

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        last = history[-1]
        if last.get("role") == "tool":
            return llm.Reply("Done.", [], {"role": "assistant", "content": "Done."})
        return _call("weather", {"place": "Arima"})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    app.state.assistant.tools["weather"] = Tool("weather", "Weather.", _obj({"place": {"type": "string"}}, ["place"]),
                                                lambda a: Risk.EXTERNAL, weather)

    def chat_and_decide(c, allow):
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("r", c.post("/api/chat", headers=H, json={"text": "weather?"})))
        t.start()
        for _ in range(200):
            pending = c.get("/api/approvals").json()
            if pending:
                assert pending[0]["trustable"] == "Weather"
                c.post(f"/api/approvals/{pending[0]['id']}", headers=H, json={"allow": allow})
                break
            time.sleep(0.02)
        t.join(10)
        return out["r"].json()

    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/trust", headers=H, json={"tool": "files_write", "trusted": True}).status_code == 400
        for _ in range(4):
            chat_and_decide(c, True)
        assert not any(i["kind"] == "trust" for i in c.get("/api/suggestions").json()["items"])
        chat_and_decide(c, True)  # the fifth yes: Atlas offers, it does not decide
        offer = [i for i in c.get("/api/suggestions").json()["items"] if i["kind"] == "trust"]
        assert offer and offer[0]["tool"] == "weather" and "5 times" in offer[0]["text"]
        assert "weather" not in c.get("/api/settings").json()["trusted_lookups"]
        view = c.post("/api/trust", headers=H, json={"tool": "weather", "trusted": True}).json()
        assert next(x for x in view["lookups"] if x["tool"] == "weather") == {
            "tool": "weather", "label": "Weather", "trusted": True, "allowed": 5, "denied": 0}
        # now it runs without asking, and the log says it was trusted
        r = c.post("/api/chat", headers=H, json={"text": "weather?"}).json()
        assert r["answer"].startswith("Done.") and len(looked) == 6 and c.get("/api/approvals").json() == []
        assert '"trusted": true' in (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")
        assert not any(i["kind"] == "trust" for i in c.get("/api/suggestions").json()["items"])
        # taking it back: it asks again; one no stops the offer from coming back
        c.post("/api/trust", headers=H, json={"tool": "weather", "trusted": False})
        chat_and_decide(c, False)
        assert len(looked) == 6
        assert not any(i["kind"] == "trust" for i in c.get("/api/suggestions").json()["items"])
