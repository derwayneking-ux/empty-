"""Claude adapter: request shape, tool loop, images, refusal fallback, errors and key check, against a
mocked Anthropic API (no network, no real key)."""

import importlib
import json

import anthropic._base_client as _sdk_base
import pytest

# anthropic 2.17+ talks through httpx2 and rejects httpx objects; older releases use httpx. Mock with whichever the
# installed SDK uses, so these tests follow the SDK instead of pinning it.
httpx = importlib.import_module("httpx2" if hasattr(_sdk_base, "httpx2") else "httpx")

from atlas_core.config import Settings
from atlas_core.providers import ModelRouter, ProviderError
from atlas_core.providers import anthropic_claude as ac
from atlas_core.providers.base import Message, ToolSpec

PNG = "data:image/png;base64,iVBORw0KGgo="


def sse(blocks, stop="end_turn", model="claude-opus-5-5"):
    """A streamed Messages API answer made of text / tool_use blocks."""
    ev = [("message_start", {"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 11, "output_tokens": 0}}})]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            ev.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}))
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}))
        else:
            ev.append(("content_block_start", {"type": "content_block_start", "index": i,
                                               "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}))
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                                               "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}))
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    ev.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 7}}))
    ev.append(("message_stop", {"type": "message_stop"}))
    body = "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in ev)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def provider(handler, **kw):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ac.AnthropicProvider("anthropic", "https://api.anthropic.com", "sk-ant-test", http_client=client, **kw)


async def test_tool_loop_request_shape_and_answer():
    seen = []

    def handler(req):
        seen.append((req, json.loads(req.content)))
        if len(seen) == 1:
            return sse([{"type": "text", "text": "Looking."}, {"type": "tool_use", "id": "toolu_1", "name": "list_files", "input": {"path": "~"}}], stop="tool_use")
        return sse([{"type": "text", "text": "You have 3 files."}])

    p = provider(handler)
    tools = [ToolSpec("list_files", "List files", {"type": "object", "properties": {"path": {"type": "string"}}})]
    msgs = [Message("system", "You are Atlas."), Message("user", "What is here?", images=[PNG])]
    r1 = await p.complete(msgs, model="claude-opus-5-5", tools=tools, temperature=0.9)
    assert r1.content == "Looking." and r1.tool_calls[0].name == "list_files" and r1.tool_calls[0].arguments == {"path": "~"}

    req, body = seen[0]
    assert req.url.path == "/v1/messages"
    assert "sk-ant-test" in (req.headers.get("x-api-key", "") + req.headers.get("authorization", "")) and ac.FALLBACK_BETA in req.headers["anthropic-beta"]
    assert body["fallbacks"] == "default" and body["stream"] is True and body["system"] == "You are Atlas."
    assert "temperature" not in body and "tool_choice" not in body
    assert body["tools"][0]["input_schema"]["properties"]["path"]["type"] == "string"
    assert body["messages"][0]["content"][0] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}

    msgs += [Message("assistant", r1.content, tool_calls=r1.tool_calls), Message("tool", "a\nb\nc", tool_call_id="toolu_1")]
    r2 = await p.complete(msgs, model="claude-opus-5-5", tools=tools)
    assert r2.content == "You have 3 files." and not r2.tool_calls and r2.usage["output_tokens"] == 7
    turns = seen[1][1]["messages"]
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert turns[1]["content"][1]["type"] == "tool_use" and turns[1]["content"][1]["id"] == "toolu_1"
    assert turns[2]["content"] == [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "a\nb\nc"}]


async def test_refusal_is_reported_plainly():
    p = provider(lambda req: sse([], stop="refusal"))
    r = await p.complete([Message("user", "hi")], model="claude-opus-5-5")
    assert "declined" in r.content


async def test_retries_without_fallbacks_when_not_supported():
    calls = []

    def handler(req):
        body = json.loads(req.content)
        calls.append("fallbacks" in body)
        if "fallbacks" in body:
            return httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "fallbacks: not supported for this model"}})
        return sse([{"type": "text", "text": "ok"}])

    p = provider(handler)
    assert (await p.complete([Message("user", "hi")], model="claude-older")).content == "ok"
    assert calls == [True, False] and p.fallbacks is False


async def test_errors_become_provider_errors():
    p = provider(lambda req: httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    with pytest.raises(ProviderError) as e:
        await p.complete([Message("user", "hi")], model="claude-opus-5-5")
    assert e.value.status == 401 and "console.anthropic.com" in str(e.value) and "sk-ant-test" not in str(e.value)


async def test_check_key(monkeypatch):
    real = ac.anthropic.AsyncAnthropic

    def fake(code):
        def make(**kw):
            h = lambda req: httpx.Response(code, json={"data": [], "has_more": False, "first_id": None, "last_id": None} if code == 200
                                            else {"type": "error", "error": {"type": "authentication_error", "message": "no"}})
            return real(http_client=httpx.AsyncClient(transport=httpx.MockTransport(h)), **kw)
        return make

    monkeypatch.setattr(ac.anthropic, "AsyncAnthropic", fake(401))
    assert (await ac.check_key("https://api.anthropic.com", "k"))[0] is False
    monkeypatch.setattr(ac.anthropic, "AsyncAnthropic", fake(200))
    assert (await ac.check_key("https://api.anthropic.com", "k"))[0] is True


def test_settings_and_router_pick_new_providers():
    s = Settings.from_env({"ANTHROPIC_API_KEY": "sk-ant-x", "OPENROUTER_API_KEY": "sk-or-x", "LLMGATEWAY_API_KEY": "llmgtwy_x"})
    assert s.providers["anthropic"].models["reasoning"] == "claude-opus-5-5"
    assert s.providers["openrouter"].models["fast"] == "openrouter/auto" and s.providers["openrouter"].key_path == "/key"
    assert s.providers["llmgateway"].base_url == "https://api.llmgateway.io/v1"
    assert {"sk-ant-x", "sk-or-x", "llmgtwy_x"} <= set(s.secret_values())
    adapter, model = ModelRouter(s).resolve("reasoning")
    assert isinstance(adapter, ac.AnthropicProvider) and model == "claude-opus-5-5"
