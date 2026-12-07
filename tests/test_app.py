"""The app around the MCP client: server guards, settings, the permission flow, both AI formats, the launcher."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import stat
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import agent as agent_mod
from atlas import launcher, llm
from atlas.config import Settings
from atlas.server import create_app
from test_mcp import FAKE_SERVER

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "workspace"))
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path / "data"


@pytest.fixture
def client():
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        yield c


# --------------------------------------------------------------------------- guards


def test_changes_need_the_atlas_header(client):
    assert client.post("/api/chat/reset").status_code == 403
    assert client.post("/api/chat/reset", headers=H).status_code == 200


def test_other_hosts_are_refused(client):
    for host in ["evil.example", "testserver", "127.0.0.1", "127.0.0.1:9999", "localhost.evil.example:8765"]:
        assert client.get("/api/health", headers={"host": host}).status_code == 403, host
    assert client.get("/api/health").json()["app"] == "atlas"


def test_no_cross_site_reading_and_strict_page_policy(client):
    r = client.get("/api/health", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    page = client.get("/")
    assert page.status_code == 200 and "script-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"


def test_only_the_window_files_are_served(client):
    assert client.get("/app.js").status_code == 200
    for bad in ["/config.py", "/..%2Fconfig.py", "/settings.json", "/%2e%2e/atlas/config.py"]:
        assert client.get(bad).status_code == 404, bad


# --------------------------------------------------------------------------- settings


def test_keys_are_saved_privately_and_never_shown(client, data):
    r = client.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "a" * 40})
    assert r.status_code == 200
    body = json.dumps(client.get("/api/settings").json())
    assert "gsk_" not in body and '"has_key": true' in body
    assert client.get("/api/settings").json()["active_provider"] == "groq"
    if os.name != "nt":
        assert stat.S_IMODE((data / "settings.json").stat().st_mode) == 0o600
    # the activity log records that a key was saved, not the key
    assert "gsk_" not in (data / "activity.log").read_text(encoding="utf-8")


def test_key_must_be_one_line(client):
    assert client.post("/api/keys", headers=H, json={"provider": "groq", "key": "abc\nEVIL=1"}).status_code == 422
    assert client.post("/api/keys", headers=H, json={"provider": "nope", "key": "abc"}).status_code == 400


def test_names_style_and_jarvis(client):
    r = client.post("/api/settings", headers=H, json={"assistant_name": "JARVIS", "call_me": "sir", "talk_style": "ultra"})
    assert r.status_code == 200
    s = Settings.load()
    assert (s.assistant_name, s.call_me, s.talk_style) == ("JARVIS", "sir", "ultra")
    prompt = agent_mod.system_prompt(s)
    assert "You are JARVIS" in prompt and '"sir"' in prompt and "ultra terse" in prompt
    assert client.post("/api/settings", headers=H, json={"talk_style": "shouty"}).status_code == 422


def test_damaged_settings_file_does_not_stop_atlas(data):
    data.mkdir(parents=True, exist_ok=True)
    (data / "settings.json").write_text("{not json")
    assert Settings.load().assistant_name == "Atlas"


def test_chat_without_a_key_explains_what_to_do(client):
    r = client.post("/api/chat", headers=H, json={"text": "hi"})
    assert r.status_code == 502 and "Add one in Settings" in r.json()["detail"]


# --------------------------------------------------------------------------- the permission flow


def _scripted(replies):
    """A stand-in AI: returns the given replies in order and records what it was sent."""
    seen = []

    async def complete(provider, key, model, system, history, tools, timeout=120.0):
        seen.append({"history": json.loads(json.dumps(history)), "tools": [t["name"] for t in tools]})
        return replies.pop(0)

    return complete, seen


def _call(name, args, cid="c1"):
    return llm.Reply("", [llm.ToolCall(cid, name, args)], {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]})


def _answer(text):
    return llm.Reply(text, [], {"role": "assistant", "content": text})


def _setup(tmp_path, client):
    script = tmp_path / "fake_mcp_server.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    client.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "b" * 40})
    imported = client.post("/api/mcp/import", headers=H, json={"text": json.dumps(
        {"mcpServers": {"local": {"command": sys.executable, "args": ["-I", str(script)],
                                  "toolFilter": {"exclude": ["env"]}}}})})
    assert imported.status_code == 200, imported.text


async def _decide_when_asked(client, allow, count=1):
    decided = 0
    for _ in range(200):
        pending = client.get("/api/approvals").json()
        for a in pending:
            assert "local" in a["explain"]
            client.post(f"/api/approvals/{a['id']}", headers=H, json={"allow": allow})
            decided += 1
        if decided >= count:
            return decided
        await asyncio.sleep(0.05)
    return decided


@pytest.mark.parametrize("allow", [True, False])
def test_tool_calls_wait_for_permission(tmp_path, client, monkeypatch, allow):
    _setup(tmp_path, client)
    complete, seen = _scripted([_call("mcp_call", {"server": "local", "tool": "echo", "arguments": {"text": "hello"}}),
                                _answer("done")])
    monkeypatch.setattr(llm, "complete", complete)

    async def go():
        ask = asyncio.create_task(asyncio.to_thread(
            client.post, "/api/chat", headers=H, json={"text": "echo hello"}))
        decided = await _decide_when_asked(client, allow)
        return decided, await ask

    decided, r = asyncio.run(go())
    assert decided == 1 and r.status_code == 200, r.text
    # whatever the AI says, when the call was refused Atlas adds its own plain line saying so
    expected = "done" if allow else "done\n\n— Atlas: mcp_call was not run because you did not allow it."
    assert r.json()["answer"] == expected and r.json()["tools"] == [{"tool": "mcp_call", "ok": allow}]
    tool_msg = next(m for m in seen[1]["history"] if m["role"] == "tool")
    if allow:
        assert "echo: hello" in tool_msg["content"] and "<untrusted_content" in tool_msg["content"]
    else:
        assert "did not allow" in tool_msg["content"]
    assert client.get("/api/approvals").json() == []
    log = client.get("/api/activity").json()
    assert any(e["action"] == ("approval.allowed" if allow else "approval.denied") for e in log)


def test_filtered_tool_is_refused_without_asking(tmp_path, client, monkeypatch):
    _setup(tmp_path, client)
    complete, seen = _scripted([_call("mcp_call", {"server": "local", "tool": "env", "arguments": {"names": ["HOME"]}}),
                                _answer("ok")])
    monkeypatch.setattr(llm, "complete", complete)
    r = client.post("/api/chat", headers=H, json={"text": "read env"})
    assert r.status_code == 200 and r.json()["tools"] == [{"tool": "mcp_call", "ok": False}]
    tool_msg = next(m for m in seen[1]["history"] if m["role"] == "tool")
    assert "does not allow" in tool_msg["content"]


def test_unanswered_permission_counts_as_no(tmp_path, client, monkeypatch):
    _setup(tmp_path, client)
    monkeypatch.setattr(agent_mod, "APPROVAL_WAIT", 0.2)
    complete, _ = _scripted([_call("mcp_call", {"server": "local", "tool": "echo", "arguments": {"text": "x"}}),
                             _answer("ok")])
    monkeypatch.setattr(llm, "complete", complete)
    r = client.post("/api/chat", headers=H, json={"text": "go"})
    assert r.json()["tools"] == [{"tool": "mcp_call", "ok": False}]


def test_a_looping_model_is_stopped(tmp_path, client, monkeypatch):
    _setup(tmp_path, client)
    complete, _ = _scripted([_call("mcp_servers", {}, f"c{i}") for i in range(agent_mod.MAX_STEPS)])
    monkeypatch.setattr(llm, "complete", complete)
    r = client.post("/api/chat", headers=H, json={"text": "loop"})
    assert r.status_code == 200 and "stopped after several tool steps" in r.json()["answer"]


def test_failed_ai_call_leaves_the_conversation_usable(tmp_path, client, monkeypatch):
    client.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "c" * 40})

    async def broken(*a, **k):
        raise llm.LLMError("The AI service did not accept the API key gsk_" + "c" * 40)

    monkeypatch.setattr(llm, "complete", broken)
    r = client.post("/api/chat", headers=H, json={"text": "hi"})
    assert r.status_code == 502 and "gsk_" not in r.json()["detail"]  # the key is removed from errors
    complete, seen = _scripted([_answer("hello")])
    monkeypatch.setattr(llm, "complete", complete)
    assert client.post("/api/chat", headers=H, json={"text": "hi again"}).json()["answer"] == "hello"
    assert [m["role"] for m in seen[0]["history"]] == ["user"]


# --------------------------------------------------------------------------- AI formats


def _mock_httpx(monkeypatch, handler):
    real = httpx.AsyncClient

    def make(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(llm.httpx, "AsyncClient", make)


def test_openai_format_tool_call(monkeypatch):
    sent = {}

    def handler(request):
        sent["body"] = json.loads(request.content)
        sent["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None, "tool_calls": [
                {"id": "t1", "type": "function", "function": {"name": "mcp_servers", "arguments": "{}"}}]}}]})

    _mock_httpx(monkeypatch, handler)
    tools = [{"name": "mcp_servers", "description": "d", "parameters": {"type": "object", "properties": {}}}]
    r = asyncio.run(llm.complete("groq", "k123", "m", "sys", [llm.user_message("hi")], tools))
    assert r.tool_calls[0].name == "mcp_servers" and sent["auth"] == "Bearer k123"
    assert sent["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert sent["body"]["tools"][0]["type"] == "function"


def test_openai_errors_are_plain(monkeypatch):
    _mock_httpx(monkeypatch, lambda req: httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(llm.LLMError, match="did not accept the API key"):
        asyncio.run(llm.complete("groq", "k", "m", "s", [llm.user_message("hi")], []))


def test_claude_format_with_fallbacks(monkeypatch):
    import anthropic
    import httpx2

    sent = {}

    def handler(request):
        sent["body"] = json.loads(request.content)
        sent["headers"] = dict(request.headers)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": "Let me check."},
                        {"type": "tool_use", "id": "tu_1", "name": "mcp_servers", "input": {}}],
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}})

    real = anthropic.AsyncAnthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kw: real(
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)), **kw))
    tools = [{"name": "mcp_servers", "description": "d", "parameters": {"type": "object", "properties": {}}}]
    r = asyncio.run(llm.complete("anthropic", "sk-ant-test", "claude-opus-5-5", "sys", [llm.user_message("hi")], tools))
    assert r.text == "Let me check." and r.tool_calls[0].id == "tu_1"
    assert sent["body"]["model"] == "claude-opus-5-5" and sent["body"]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["headers"]["anthropic-beta"]
    assert sent["body"]["tools"][0]["input_schema"] == {"type": "object", "properties": {}}
    # the assistant turn goes back unchanged, and tool results go back in one user message
    assert r.assistant_message["content"][1]["type"] == "tool_use"
    back = llm.tool_results_messages("anthropic", [(r.tool_calls[0], "out", False)])
    assert back == [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "out"}]}]


# --------------------------------------------------------------------------- launcher


def test_busy_port_means_another_port():
    with socket.socket() as s:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # bind even if old connections are in TIME_WAIT
        try:
            s.bind(("127.0.0.1", launcher.DEFAULT_PORT))
            s.listen()
        except OSError:
            pass  # something else already holds the port: the same situation this test sets up
        p = launcher.choose_port()
        assert p != launcher.DEFAULT_PORT and launcher.port_free(p)


def test_other_programs_are_not_mistaken_for_atlas():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert launcher.atlas_on(s.getsockname()[1], 0.3) is False


def test_stop_when_nothing_runs():
    assert launcher.stop(1) is False


def test_mcp_command_line(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        launcher.main(["mcp", "add", "docs", "--url", "https://mcp.example.com/mcp", "--transport", "streamable-http",
                       "--include", "search,read_*"])
    assert e.value.code == 0 and "Added docs" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        launcher.main(["mcp", "list"])
    assert "only search,read_*" in capsys.readouterr().out


def test_activity_log_stays_small(client, data, monkeypatch):
    from atlas.server import Audit

    monkeypatch.setattr(Audit, "MAX_BYTES", 5000)
    for i in range(400):
        client.post("/api/settings", headers=H, json={"call_me": f"name {i}"})
    assert (data / "activity.log").stat().st_size < 10000
    assert client.get("/api/activity").json()[0]["detail"] == {"call_me": "name 399"}


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_keys_are_encrypted_on_windows(client, data):
    key = "gsk_" + "d" * 40
    client.post("/api/keys", headers=H, json={"provider": "groq", "key": key})
    stored = json.loads((data / "settings.json").read_text(encoding="utf-8"))["keys"]["groq"]
    assert stored.startswith("dpapi:") and key not in (data / "settings.json").read_text(encoding="utf-8")
    assert Settings.load().key_for("groq") == key


def test_unreadable_protected_key_is_dropped_not_crashing(data):
    data.mkdir(parents=True, exist_ok=True)
    (data / "settings.json").write_text(json.dumps({"keys": {"groq": "dpapi:bm90IHJlYWw="}}))
    assert Settings.load().keys == {}


def test_dropped_connections_are_not_logged_as_errors():
    from atlas.server import quiet_disconnects

    seen = []

    class Loop:
        def default_exception_handler(self, context):
            seen.append(context)

    quiet_disconnects(Loop(), {"message": "x", "exception": ConnectionResetError(10054, "forcibly closed")})
    quiet_disconnects(Loop(), {"message": "x", "exception": ConnectionAbortedError()})
    assert seen == []
    quiet_disconnects(Loop(), {"message": "real", "exception": ValueError("bug")})
    assert [c["message"] for c in seen] == ["real"]


def test_late_bytes_on_a_closed_connection_are_not_logged():
    """Seen in the 200-start soak on Windows: uvicorn answered 400 on a connection that was already closed."""
    import h11

    from atlas.server import quiet_disconnects

    conn = h11.Connection(h11.SERVER)
    conn.receive_data(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    conn.next_event(); conn.next_event()
    conn.send(h11.Response(status_code=200, headers=[("content-length", "0")]))
    conn.send(h11.EndOfMessage())
    conn.send(h11.ConnectionClosed())
    try:
        conn.send(h11.Response(status_code=400, headers=[]))
        raise AssertionError("h11 accepted a response on a closed connection")
    except h11.LocalProtocolError as exc:
        late = exc
    assert "state=CLOSED" in str(late)

    seen = []

    class Loop:
        def default_exception_handler(self, context):
            seen.append(context)

    quiet_disconnects(Loop(), {"message": "late", "exception": late})
    assert seen == []
    quiet_disconnects(Loop(), {"message": "other", "exception": h11.LocalProtocolError("Too much data for declared Content-Length")})
    assert [c["message"] for c in seen] == ["other"]


def test_an_unexpected_error_is_explained_not_a_bare_500(client, monkeypatch):
    client.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "g" * 40})

    async def bug(*a, **k):
        raise KeyError("oops")

    monkeypatch.setattr(llm, "complete", bug)
    r = client.post("/api/chat", headers=H, json={"text": "hi"})
    assert r.status_code == 500 and "Something went wrong inside Atlas" in r.json()["detail"]
    assert client.get("/api/chat").json()["messages"] == []  # the conversation is left as it was


def test_saving_a_key_keeps_the_brain_choice(client):
    client.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "h" * 40})
    client.post("/api/keys", headers=H, json={"provider": "anthropic", "key": "sk-ant-" + "h" * 40})
    assert client.get("/api/settings").json()["provider"] == ""  # still Automatic
    client.post("/api/settings", headers=H, json={"provider": "groq"})
    client.post("/api/keys", headers=H, json={"provider": "openai", "key": "sk-" + "h" * 40})
    assert client.get("/api/settings").json()["provider"] == "groq"


@pytest.mark.skipif(sys.platform == "win32", reason="TIME_WAIT blocks binding only without SO_REUSEADDR on POSIX")
def test_port_is_free_again_right_after_atlas_stops():
    """Connections from the last run linger in TIME_WAIT; Atlas must still get its usual port back."""
    import socket

    from atlas import launcher

    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0)); srv.listen(); port = srv.getsockname()[1]
    cli = socket.create_connection(("127.0.0.1", port)); conn, _ = srv.accept()
    conn.close(); srv.close()  # the server side closes first, so its end stays in TIME_WAIT
    cli.close()
    assert launcher.port_free(port)
    held = socket.socket(); held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    held.bind(("127.0.0.1", port)); held.listen()
    try:
        assert not launcher.port_free(port)  # a real listener still counts as busy
    finally:
        held.close()


def test_stop_everything_and_unlock(tmp_path, monkeypatch):
    import asyncio
    import threading
    import time as _t

    from fastapi.testclient import TestClient

    from atlas import llm
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    calls = iter([_call("files_write", {"path": "a.txt", "content": "x"}), _answer("Done.")] * 3)

    async def complete(*a, **k):
        return next(calls)

    monkeypatch.setattr(llm, "complete", complete)
    h = {"x-atlas-client": "1"}
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        # a permission request is waiting when the user presses Stop everything
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("r", c.post("/api/chat", json={"text": "save a"}, headers=h)))
        t.start()
        for _ in range(100):
            if c.get("/api/approvals", headers=h).json():
                break
            _t.sleep(0.02)
        r = c.post("/api/stop-everything", headers=h).json()
        t.join(10)
        assert r["stopped"] and r["approvals_refused"] == 1 and not (tmp_path / "ws" / "a.txt").exists()
        assert "was not run because you did not allow it" in out["r"].json()["answer"]
        assert c.get("/api/health").json()["stopped"] is True
        # while stopped: no tool runs at all, reading included, and no mission starts
        assert asyncio.run(app.state.assistant.run_tool("time_now", {}))[1] is True
        assert "Stop everything" in asyncio.run(app.state.assistant.run_tool("time_now", {}))[0]
        assert c.post("/api/missions", json={"objective": "tidy"}, headers=h).status_code == 409
    # a restart does not undo it; unlocking does, and tools run again
    again = create_app()
    with TestClient(again, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/health").json()["stopped"] is True
        assert c.post("/api/unlock", headers=h).json() == {"stopped": False}
        assert c.get("/api/health").json()["stopped"] is False
        assert asyncio.run(again.state.assistant.run_tool("time_now", {}))[1] is False


def test_quiet_hours_hold_reminders_and_alerts(tmp_path, monkeypatch):
    from datetime import datetime

    from fastapi.testclient import TestClient

    from atlas import config
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    s = config.Settings(quiet_start="22:00", quiet_end="07:00")
    assert config.quiet_now(s, datetime(2026, 12, 6, 23, 30)) and config.quiet_now(s, datetime(2026, 12, 6, 6, 59))
    assert not config.quiet_now(s, datetime(2026, 12, 6, 7, 0)) and not config.quiet_now(s, datetime(2026, 12, 6, 12, 0))
    assert not config.quiet_now(config.Settings(), datetime(2026, 12, 6, 23, 30))  # none set: never quiet
    day = config.Settings(quiet_start="13:00", quiet_end="14:00")
    assert config.quiet_now(day, datetime(2026, 12, 6, 13, 30)) and not config.quiet_now(day, datetime(2026, 12, 6, 14, 1))
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/settings", json={"quiet_start": "25:00", "quiet_end": "07:00"}, headers=h).status_code == 422
        now = datetime.now()
        # quiet hours around now: a due reminder waits
        start, end = f"{(now.hour - 1) % 24:02d}:00", f"{(now.hour + 2) % 24:02d}:00"
        assert c.post("/api/settings", json={"quiet_start": start, "quiet_end": end}, headers=h).json()["quiet_now"]
        from atlas import productivity  # a reminder already due, in the store the app reads
        rem = productivity.Reminders(tmp_path / "data" / "reminders.json")
        rem.add("stretch", "in 1 minutes")
        items = rem.all()
        items[0]["due"] = 0
        rem._save(items)
        assert c.get("/api/reminders/due", headers=h).json() == []
        # quiet hours over: it comes
        assert c.post("/api/settings", json={"quiet_start": "", "quiet_end": ""}, headers=h).json()["quiet_now"] is False
        assert [x["text"] for x in c.get("/api/reminders/due", headers=h).json()] == ["stretch"]


def test_caribbean_money_and_holidays_are_understood():
    from atlas import sources

    assert sources.currency_code("TT dollars") == "TTD" and sources.currency_code("j$") == "JMD"
    assert sources.currency_code("EC dollars") == "XCD" and sources.currency_code("bajan dollars") == "BBD"
    assert sources.country_code("Trinidad and Tobago") == "TT" and sources.country_code("T&T") == "TT"
    assert sources.country_code("St Lucia") == "LC" and sources.country_code("Guyana") == "GY"


def test_while_you_were_away(tmp_path, monkeypatch):
    import time as _t

    from fastapi.testclient import TestClient

    from atlas import productivity
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        seen = _t.time()
        rem = productivity.Reminders(tmp_path / "data" / "reminders.json")
        rem.add("water the plants", "in 1 minutes")
        items = rem.all()
        items[0]["due"] = 0
        rem._save(items)
        c.get("/api/reminders/due", headers=h)
        c.post("/api/stop-everything", headers=h)
        c.post("/api/unlock", headers=h)
        got = c.get(f"/api/away?since={seen}", headers=h).json()
        assert [(x["kind"], x["text"]) for x in got] == [("reminder", "Reminder: water the plants"),
                                                         ("stop", "Stop everything was pressed.")]
        assert c.get(f"/api/away?since={_t.time() + 1}", headers=h).json() == []  # after "Got it": nothing new


def test_a_tripwire_stops_everything_when_permission_is_asked_again_and_again(tmp_path, monkeypatch):
    import asyncio

    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    a = app.state.assistant
    import atlas.agent as agent_mod
    monkeypatch.setattr(agent_mod, "APPROVAL_WAIT", 0.01)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        async def many():
            return [await a.run_tool("files_write", {"path": f"f{i}.txt", "content": "x"}) for i in range(10)]
        out = asyncio.run(many())
        assert c.get("/api/health").json()["stopped"] is True  # it stopped itself
        assert out[-1][0].startswith("Atlas is stopped")
        alerts = c.get("/api/alerts").json()
        assert any("a tripwire" in x["text"] for x in alerts)
        assert any(e["action"] == "stop.tripwire" for e in c.get("/api/activity").json())


def test_requests_the_person_allows_never_set_off_the_tripwire(tmp_path, monkeypatch):
    import asyncio

    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    a = app.state.assistant
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        async def many():
            async def yes():
                while True:
                    for k, v in list(a.approvals.items()):
                        if not v.future.done():
                            a.decide(k, True)
                    await asyncio.sleep(0.005)
            t = asyncio.create_task(yes())
            out = [await a.run_tool("files_write", {"path": f"f{i}.txt", "content": "x"}) for i in range(15)]
            t.cancel()
            return out
        out = asyncio.run(many())
        assert c.get("/api/health").json()["stopped"] is False  # a mission saving many files is not a runaway
        assert not any(o[0].startswith("Atlas is stopped") for o in out)


def test_guest_mode_keeps_personal_things_off_limits(tmp_path, monkeypatch):
    import asyncio

    from fastapi.testclient import TestClient

    from atlas.agent import GUEST, system_prompt
    from atlas.config import Settings
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    h = {"x-atlas-client": "1"}
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        a = app.state.assistant
        asyncio.run(a.run_tool("memory_save", {"fact": "My PIN hint is the dog's name"}))
        assert c.post("/api/settings", json={"guest": True}, headers=h).json()["guest"] is True
        assert asyncio.run(a.run_tool("memory_list", {})) == (GUEST, True)
        assert asyncio.run(a.run_tool("journal_read", {}))[0] == GUEST
        assert asyncio.run(a.run_tool("calculate", {"expression": "2+2"}))[1] is False  # ordinary help still works
        c.post("/api/settings", json={"guest": False}, headers=h)
        assert "dog's name" in asyncio.run(a.run_tool("memory_list", {}))[0]
    s = Settings()
    assert "say how sure you are" in system_prompt(s) and "say so politely and why" in system_prompt(s)


def test_safe_mode_after_two_failed_starts(data, monkeypatch):
    monkeypatch.delenv("ATLAS_SAFE", raising=False)
    data.mkdir(parents=True, exist_ok=True)
    assert launcher.begin_start() is False  # first start: counted as failed until it finishes
    assert launcher.begin_start() is False  # the first never finished: one failed start
    assert launcher.begin_start() is True   # two failed starts in a row: safe mode
    assert os.environ["ATLAS_SAFE"] == "1"
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/health").json()["safe_mode"] is True
        assert not any(t.startswith("mcp") for t in c.app.state.assistant.tools)  # no MCP servers in safe mode
        assert c.post("/api/chat/reset", headers=H).status_code == 200  # the core still works
    launcher.start_finished()
    os.environ.pop("ATLAS_SAFE", None)  # begin_start set it directly; it must not leak into later tests
    assert launcher.begin_start() is False  # a start that finished resets the count
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/health").json()["safe_mode"] is False


def test_private_notes_never_reach_an_online_brain(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    systems = {}

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        systems[provider] = system
        return _answer("ok")

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        tools = c.app.state.assistant.tools
        asyncio.run(tools["memory_save"].run({"fact": "Diabetic, takes insulin", "privacy": "local"}))
        asyncio.run(tools["memory_save"].run({"fact": "Safe combination 7-2-9", "privacy": "me"}))
        asyncio.run(tools["memory_save"].run({"fact": "Likes teal"}))
        c.post("/api/settings", headers=H, json={"provider": "groq"})
        c.post("/api/chat", headers=H, json={"text": "what do you know about me?"})
        c.post("/api/settings", headers=H, json={"provider": "ollama"})
        c.post("/api/chat", headers=H, json={"text": "what do you know about me?"})
        assert "Likes teal" in systems["groq"] and "insulin" not in systems["groq"] and "7-2-9" not in systems["groq"]
        assert "insulin" in systems["ollama"] and "7-2-9" not in systems["ollama"]
        items = c.get("/api/memory").json()["items"]
        safe = next(i for i in items if "7-2-9" in i["fact"])
        assert safe["privacy"] == "me"  # the Memory screen shows everything to the user
        r = c.patch(f"/api/memory/{safe['id']}", headers=H, json={"privacy": "nobody"})
        assert r.status_code == 422
        assert c.patch(f"/api/memory/{safe['id']}", headers=H, json={"important": True}).status_code == 200
        assert c.patch("/api/memory/nope", headers=H, json={"important": True}).status_code == 404


def test_thumbs_become_training_examples(client):
    client.post("/api/feedback", headers=H, json={"good": False, "question": "Capital of Australia?",
                                                  "answer": "Sydney.", "note": "It is Canberra."})
    client.post("/api/feedback", headers=H, json={"good": True, "question": "2+2?", "answer": "4"})
    r = client.get("/api/feedback/examples")
    assert r.status_code == 200 and "atlas-examples.jsonl" in r.headers["content-disposition"]
    rows = [json.loads(x) for x in r.text.splitlines()]
    assert rows[0] | {"at": 0} == {"question": "Capital of Australia?", "answer": "Sydney.", "good": False,
                                   "correction": "It is Canberra.", "at": 0}
    assert rows[1]["good"] is True and len(rows) == 2


def test_the_watchdog_restarts_a_stuck_atlas_but_not_endlessly():
    answers, restarts, now = [], [], [0.0]
    dog = launcher.Watchdog(lambda: answers.pop(0) if answers else False, lambda: restarts.append(now[0]),
                            misses=3, limit=2, clock=lambda: now[0])
    answers[:] = [True, False, False, True, False]  # a slow moment is not a stuck Atlas
    assert not any(dog.check() for _ in range(5)) and restarts == []
    for _ in range(3):
        dog.check()  # three misses in a row: restart
    assert restarts == [0.0]
    for _ in range(3):
        dog.check()
    assert restarts == [0.0, 0.0]
    for _ in range(6):
        dog.check()  # the limit (2 an hour) is reached: restarting again would not help
    assert len(restarts) == 2
    now[0] = 3700.0
    for _ in range(3):
        dog.check()
    assert len(restarts) == 3  # an hour later it may try again


def test_call_history_from_the_log(client):
    app = client.app
    app.state.audit("tool.run", {"tool": "call_start", "arguments": {"contact": "Sam Rivera"}})
    app.state.audit("approval.denied", {"tool": "call_start", "arguments": {"number": "+1 555 0199"}})
    out = asyncio.run(app.state.assistant.tools["call_history"].run({})).output
    lines = out.splitlines()
    assert "+1 555 0199 (you did not allow it)" in lines[0] and "Sam Rivera" in lines[1]
