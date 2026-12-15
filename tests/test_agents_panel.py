"""A brain for each specialist, and who is doing what (each mission at work with its step, specialist, brain,
budget and a Stop)."""

import asyncio

from fastapi.testclient import TestClient

from atlas import llm

H = {"x-atlas-client": "1"}


def test_each_specialist_uses_the_brain_chosen_for_it(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-" + "x" * 30)
    used = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        used.append(provider)
        return llm.Reply("RESULT: done", [], {"role": "assistant", "content": "RESULT: done"})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", headers=H, json={"role_brains": {"wizard": "groq"}}).status_code == 422
        assert c.post("/api/settings", headers=H, json={"role_brains": {"researcher": "groq", "writer": "openai"}}).status_code == 200
        asyncio.run(app.state.assistant.work("find facts", "researcher"))
        asyncio.run(app.state.assistant.work("write it up", "writer"))
    assert used == ["groq", "openai"]


def test_who_is_doing_what(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/agents").json() == []
        c.post("/api/settings", headers=H, json={"role_brains": {"writer": "groq"}, "mission_budget": 50000})
        m = {"id": "abc123", "objective": "Write the carnival budget", "status": "running", "created": 0, "updated": 0,
             "budget": 50000, "log": [], "steps": [{"n": 1, "title": "Write budget.xlsx", "role": "writer", "status": "running",
                                                    "attempts": 1, "result": None, "tools": []}]}
        (tmp_path / "data" / "missions").mkdir(parents=True, exist_ok=True)
        import json
        (tmp_path / "data" / "missions" / "abc123.json").write_text(json.dumps(m))
        got = c.get("/api/agents").json()
        assert got == [{"id": "abc123", "objective": "Write the carnival budget", "status": "running",
                        "step": "Write budget.xlsx", "role": "writer", "brain": "Groq (free tier)", "done": 0, "total": 1,
                        "used": 0, "budget": 50000, "left": 50000}]
