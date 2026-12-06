"""Telegram: only the paired chat talks to Atlas; from the phone, no refuses anything, yes allows only lookups."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
from fastapi.testclient import TestClient

from atlas import telegram as tg

H = {"x-atlas-client": "1"}
TOKEN = "123456789:" + "A" * 35


def stand_in(monkeypatch, sent, updates):
    def handler(req: httpx.Request) -> httpx.Response:
        method = req.url.path.rsplit("/", 1)[-1]
        if not req.url.path.startswith(f"/bot{TOKEN}/"):
            return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
        body = json.loads(req.content or b"{}")
        if method == "sendMessage":
            sent.append((body["chat_id"], body["text"]))
            return httpx.Response(200, json={"ok": True, "result": {}})
        if method == "getUpdates":
            batch = [u for u in updates if u["update_id"] >= body.get("offset", 0)]
            return httpx.Response(200, json={"ok": True, "result": batch})
        return httpx.Response(404, json={"ok": False})
    monkeypatch.setattr(tg, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def msg(uid, chat, text):
    return {"update_id": uid, "message": {"chat": {"id": chat}, "text": text}}


def test_pairing_strangers_and_long_answers(tmp_path, monkeypatch):
    sent, updates = [], []
    stand_in(monkeypatch, sent, updates)
    t = tg.Telegram(tmp_path / "telegram.json", lambda: TOKEN)
    code = t.pairing_code()
    answers = []

    async def chat_fn(text):
        answers.append(text)
        return "x" * 5000 if text == "long" else f"You said {text}"

    async def run(*items):
        for it in items:
            await t.handle(it, chat_fn, lambda text: None)

    asyncio.run(run(msg(1, 42, "hello"), msg(2, 42, "/pair 000000")))
    assert sent == [] and t.paired() is None  # not paired: nothing is said back
    asyncio.run(run(msg(3, 42, f"/pair {code}")))
    assert t.paired() == 42 and sent[-1][1].startswith("Paired.")
    asyncio.run(run(msg(4, 99, "I am someone else"), msg(5, 99, f"/pair {code}")))
    assert answers == [] and all(c == 42 for c, _ in sent)  # another chat is ignored, even with the code
    asyncio.run(run(msg(6, 42, "long")))
    assert [len(x) for c, x in sent[-2:]] == [4000, 1000]  # split to Telegram's size
    asyncio.run(run(msg(7, 42, "/unpair")))
    assert t.paired() is None and sent[-1][1].startswith("Unpaired")


def test_through_the_app_with_a_permission_refused_from_the_phone(tmp_path, monkeypatch):
    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    sent, updates = [], []
    stand_in(monkeypatch, sent, updates)

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        if history[-1].get("role") == "tool":
            return llm.Reply("Not saved, as you said.", [], {"role": "assistant", "content": "Not saved, as you said."})
        args = {"path": "phone.txt", "content": "from the phone"}
        return llm.Reply("", [llm.ToolCall("c1", "files_write", args)], {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "files_write", "arguments": json.dumps(args)}}]})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/telegram", headers=H, json={"token": "not a token"}).status_code == 422
        view = c.post("/api/telegram", headers=H, json={"token": TOKEN}).json()
        assert view["set"] and not view["paired"] and len(view["code"]) == 6
        assert TOKEN not in json.dumps(c.get("/api/settings").json())
        phone_chat, phone_decide = app.state.telegram_handlers
        t = app.state.telegram

        async def scene():
            await t.handle(msg(1, 7, f"/pair {view['code']}"), phone_chat, phone_decide)
            ask = asyncio.create_task(t.handle(msg(2, 7, "save a note"), phone_chat, phone_decide))
            for _ in range(100):
                if any("Atlas wants to" in x for _, x in sent):
                    break
                await asyncio.sleep(0.05)
            assert phone_decide("yes").startswith("That one needs your OK on the computer")  # yes: lookups only
            await t.handle(msg(3, 7, "no"), phone_chat, phone_decide)
            await asyncio.wait_for(ask, 10)

        asyncio.run(scene())
        texts = [x for _, x in sent]
        assert any(x.startswith("Atlas wants to: Save") and "Reply no to refuse" in x for x in texts)
        assert any(x.startswith("Refused: ") for x in texts) and texts[-1].startswith("Not saved, as you said.")
        assert "files_write was not run because you did not allow it" in texts[-1]
        assert not (tmp_path / "ws" / "phone.txt").exists()
        assert c.get("/api/telegram").json()["paired"] is True
        assert c.delete("/api/telegram/pairing", headers=H).json()["paired"] is False
        log = (tmp_path / "data" / "activity.log").read_text(encoding="utf-8")
        assert TOKEN not in log and "telegram.message" in log
