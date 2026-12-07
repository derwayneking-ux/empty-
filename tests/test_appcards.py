"""App knowledge cards: the right card for the apps a task names, given to the operator."""

import asyncio

from atlas import appcards


def test_cards_for_the_apps_named():
    assert appcards.cards_for("Open Excel and add a total row")[0].startswith("Excel:")
    names = [c.split(":")[0] for c in appcards.cards_for("Copy the table from Chrome into Word")]
    assert names == ["Word", "Web browsers (Edge, Chrome, Firefox)"]
    assert appcards.cards_for("Change my password") == []          # "password" is not Word
    assert appcards.cards_for("Reply in Outlook")[0].count("FORWARD") == 1   # the trap is spelled out


def test_the_tool_and_the_list_of_cards():
    t = appcards.build_appcard_tools()["app_tips"]
    assert "Ctrl+Shift+N new folder" in asyncio.run(t.run({"app": "File Explorer"})).output
    assert "Win+I" in asyncio.run(t.run({"app": "settings"})).output
    out = asyncio.run(t.run({"app": "Blender"})).output
    assert out.startswith("No card for that app yet.") and "excel" in out


def test_every_card_is_short_and_has_names():
    for key, c in appcards.CARDS.items():
        assert c["names"] and 60 < len(c["card"]) < 800, key


def test_the_operator_gets_the_cards(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    seen = []

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        seen.append((history[0]["content"], [t["function"]["name"] if "function" in t else t.get("name") for t in tools]))
        return llm.Reply("RESULT: done", [], {"role": "assistant", "content": "RESULT: done"})

    monkeypatch.setattr(llm, "complete", complete)
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        asyncio.run(app.state.assistant.work("Open Notepad and save it as list.txt", role="operator"))
        asyncio.run(app.state.assistant.work("Summarise the notes", role="writer"))
    first, second = seen[0][0], seen[1][0]
    assert "App notes:" in first and "Notepad: Ctrl+S save" in first and "Win+D shows the desktop" in first
    assert "app_tips" in seen[0][1] and "App notes:" not in second
