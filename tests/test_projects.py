"""Project memory: switching to a project brings its notes first, files new notes and to-dos under it, and its
files live in Projects/<name>."""

import asyncio

from fastapi.testclient import TestClient

from atlas import llm

H = {"x-atlas-client": "1"}


def test_working_on_a_project(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    seen = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen.append(system)
        return llm.Reply("Ok.", [], {"role": "assistant", "content": "Ok."})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    a = app.state.assistant
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        out, _ = asyncio.run(a.run_tool("project_switch", {"name": "Carnival costumes"}))
        assert out.startswith('Started the project "Carnival costumes"') and (tmp_path / "ws" / "Projects" / "Carnival costumes").is_dir()
        asyncio.run(a.run_tool("memory_save", {"fact": "The band wears blue and gold"}))
        asyncio.run(a.run_tool("todo_add", {"text": "Order the feathers"}))
        c.post("/api/chat", headers=H, json={"text": "what colours again?"})
        assert "Current project: Carnival costumes" in seen[-1] and "blue and gold" in seen[-1]
        out, _ = asyncio.run(a.run_tool("todo_list", {}))
        assert "[Carnival costumes] Order the feathers" in out
        assert "Carnival costumes: 1 note(s)" in asyncio.run(a.run_tool("project_list", {}))[0]
        assert asyncio.run(a.run_tool("project_leave", {}))[0] == 'Left "Carnival costumes": back to everything.'
        c.post("/api/chat", headers=H, json={"text": "hello"})
        assert "Current project" not in seen[-1]
