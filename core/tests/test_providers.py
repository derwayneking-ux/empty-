import json

import httpx
import pytest

from atlas_core.config import Settings
from atlas_core.providers import FishAudioTTS, ModelRouter, OpenAIChatProvider, ProviderError, ResponsesProvider
from atlas_core.providers.base import Message, ToolCall, ToolSpec

TOOL = ToolSpec("fs_list", "List", {"type": "object", "properties": {}})


async def test_openai_chat_request_and_tool_parsing():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "model": "openai/gpt-oss-120b",
            "choices": [{"message": {"content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "fs_list", "arguments": "{\"path\": \".\"}"}}
            ]}}],
            "usage": {"total_tokens": 10},
        })

    p = OpenAIChatProvider("groq", "https://api.groq.com/openai/v1", "k123", transport=httpx.MockTransport(handler))
    msgs = [
        Message("system", "s"), Message("user", "u"),
        Message("assistant", "", tool_calls=[ToolCall("c0", "fs_list", {}, "{}")]),
        Message("tool", "result", tool_call_id="c0", name="fs_list"),
    ]
    r = await p.complete(msgs, model="openai/gpt-oss-120b", tools=[TOOL])
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer k123"
    b = seen["body"]
    assert b["tools"][0]["function"]["name"] == "fs_list"
    assert b["messages"][2]["tool_calls"][0]["function"]["arguments"] == "{}"
    assert b["messages"][3] == {"role": "tool", "content": "result", "tool_call_id": "c0"}
    assert r.tool_calls[0].name == "fs_list" and r.tool_calls[0].arguments == {"path": "."}


async def test_openai_chat_retries_then_errors(monkeypatch):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": {"message": "slow down"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    p = OpenAIChatProvider("groq", "https://x/v1", "k", transport=httpx.MockTransport(handler))
    r = await p.complete([Message("user", "hi")], model="m")
    assert r.content == "ok" and calls["n"] == 3

    p2 = OpenAIChatProvider("groq", "https://x/v1", "k", max_retries=0,
                            transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": "Invalid API Key"}})))
    with pytest.raises(ProviderError, match="401.*Invalid API Key"):
        await p2.complete([Message("user", "hi")], model="m")


async def test_responses_provider_shape():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"model": "muse-wonder-1.0", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": "Hello"}]},
            {"type": "function_call", "call_id": "fc1", "name": "fs_list", "arguments": "{}"},
        ]})

    p = ResponsesProvider("meta", "https://api.meta.ai/v1", "k", transport=httpx.MockTransport(handler))
    r = await p.complete(
        [Message("system", "be nice"), Message("user", "hi"),
         Message("assistant", "", tool_calls=[ToolCall("fc0", "fs_list", {}, "{}")]),
         Message("tool", "out", tool_call_id="fc0")],
        model="muse-wonder-1.0", tools=[TOOL],
    )
    b = seen["body"]
    assert seen["url"] == "https://api.meta.ai/v1/responses"
    assert b["instructions"] == "be nice" and b["stream"] is False
    assert b["input"][0] == {"role": "user", "content": [{"type": "input_text", "text": "hi"}]}
    assert b["input"][1]["type"] == "function_call" and b["input"][2]["type"] == "function_call_output"
    assert b["tools"][0]["name"] == "fs_list"
    assert r.content == "Hello" and r.tool_calls[0].id == "fc1"


async def test_fish_audio_request():
    seen = {}

    def handler(req):
        seen["headers"] = dict(req.headers)
        seen["body"] = json.loads(req.content)
        seen["url"] = str(req.url)
        return httpx.Response(200, content=b"ID3fakeaudio")

    t = FishAudioTTS("fk", model="s2.1-pro", voice_id="voice1", transport=httpx.MockTransport(handler))
    audio, mime = await t.synthesize("Good evening.", speed=5)
    assert audio == b"ID3fakeaudio" and mime == "audio/mpeg"
    assert seen["url"] == "https://api.fish.audio/v1/tts"
    assert seen["headers"]["authorization"] == "Bearer fk" and seen["headers"]["model"] == "s2.1-pro"
    assert seen["body"]["reference_id"] == "voice1"
    assert seen["body"]["prosody"]["speed"] == 2.0  # clamped


def test_router_roles_and_missing_config(tmp_path):
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path), "META_API_KEY": "m"})
    prov, model = ModelRouter(s).resolve("fast")
    assert prov.name == "meta" and model == "muse-ember-1.0"
    s2 = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path), "META_API_KEY": "m", "GROQ_API_KEY": "g", "ASSISTANT_PROVIDER_REASONING": "meta"})
    r = ModelRouter(s2)
    assert r.resolve("reasoning")[0].name == "meta"
    assert r.resolve("coding")[0].name == "groq"
    empty = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path)})
    with pytest.raises(ProviderError, match="No language model"):
        ModelRouter(empty).resolve("fast")
