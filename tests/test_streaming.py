"""Answers that start at once: streamed text passed on as it arrives, the whole answer (with tool calls) put back
together exactly as before, and the window's event stream."""

import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from atlas import llm

H = {"x-atlas-client": "1"}


REAL = httpx.AsyncClient


def _mock(monkeypatch, handler):
    def factory(*a, **k):
        k["transport"] = httpx.MockTransport(handler)
        return REAL(*a, **k)
    monkeypatch.setattr(llm.httpx, "AsyncClient", factory)


def _collect(coro):
    got = []

    async def go():
        llm.STREAM.set(got.append)
        return await coro()
    return asyncio.run(go()), got


def test_openai_style_stream_with_a_tool_call_in_pieces(monkeypatch):
    chunks = [{"choices": [{"delta": {"content": "Let me "}}]}, {"choices": [{"delta": {"content": "check."}}]},
              {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "weather", "arguments": '{"pla'}}]}}]},
              {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'ce": "Arima"}'}}]}, "finish_reason": "tool_calls"}]},
              {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 7}}]

    def handler(request):
        body = json.loads(request.content)
        assert body["stream"] is True
        text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    _mock(monkeypatch, handler)
    reply, got = _collect(lambda: llm._openai("https://api.example.com/v1", "k", "m", "sys", [llm.user_message("hi")],
                                              [{"name": "weather", "description": "", "parameters": {}}], 30))
    assert got == ["Let me ", "check."] and reply.text == "Let me check."
    assert [(c.name, c.arguments) for c in reply.tool_calls] == [("weather", {"place": "Arima"})]
    assert (reply.tokens_in, reply.tokens_out) == (12, 7)
    assert reply.assistant_message["tool_calls"][0]["function"]["arguments"] == '{"place": "Arima"}'


def test_without_a_window_nothing_changes(monkeypatch):
    def handler(request):
        assert "stream" not in json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hi."}, "finish_reason": "stop"}]})
    _mock(monkeypatch, handler)
    assert asyncio.run(llm._openai("https://api.example.com/v1", "k", "m", "s", [], [], 30)).text == "Hi."


def test_ollama_stream_and_a_call_written_as_text_is_not_shown(monkeypatch):
    lines = [{"message": {"content": "The "}}, {"message": {"content": "time is 9."}},
             {"done": True, "done_reason": "stop", "prompt_eval_count": 5, "eval_count": 3, "message": {"content": ""}}]
    _mock(monkeypatch, lambda r: httpx.Response(200, text="\n".join(json.dumps(x) for x in lines)))
    reply, got = _collect(lambda: llm._ollama("http://127.0.0.1:11434", "llama3.2", "s", [], [], 30))
    assert got == ["The ", "time is 9."] and reply.text == "The time is 9." and reply.tokens_out == 3
    written = [{"message": {"content": '{"name": "time_now", '}}, {"message": {"content": '"parameters": {}}'}},
               {"done": True, "message": {"content": ""}}]
    _mock(monkeypatch, lambda r: httpx.Response(200, text="\n".join(json.dumps(x) for x in written)))
    reply, got = _collect(lambda: llm._ollama("http://127.0.0.1:11434", "llama3.2", "s", [],
                                              [{"name": "time_now", "description": "", "parameters": {}}], 30))
    assert got == [] and [c.name for c in reply.tool_calls] == ["time_now"]  # JSON junk is never shown


def test_the_window_gets_start_tools_text_then_the_answer(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "x" * 20)

    async def complete(provider, key, model, system, history, tools, timeout=300.0):
        if history[-1].get("role") == "tool":
            for piece in ("It is ", "noon."):
                llm._emit(piece)
            return llm.Reply("It is noon.", [], {"role": "assistant", "content": "It is noon."})
        return llm.Reply("", [llm.ToolCall("c1", "time_now", {})], {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "time_now", "arguments": "{}"}}]})

    monkeypatch.setattr(llm, "complete", complete)
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        with c.stream("POST", "/api/chat/stream", headers=H, json={"text": "what is the time where I am, roughly?"}) as r:
            events = [json.loads(line[5:]) for line in r.iter_lines() if line.startswith("data:")]
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and "Groq" in events[0]["brain"]
    assert kinds.index("tool") < kinds.index("delta") < kinds.index("done") == len(kinds) - 1
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "It is noon."
    assert events[-1]["result"]["answer"].startswith("It is noon.")
