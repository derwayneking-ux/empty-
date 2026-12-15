"""Talking to the AI: one function, `complete`, for every provider.

Claude goes through the official Anthropic SDK (with server-side refusal fallbacks on). Groq, OpenAI and OpenRouter
speak the OpenAI chat-completions format and go through httpx.

A conversation is kept in each provider's own message format (`history`), so nothing is lost between turns (Claude's
thinking blocks, for example, must be sent back unchanged). Switching provider starts a fresh history.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from contextvars import ContextVar
from typing import Callable

import httpx

from .config import PROVIDERS

# Streaming: while a chat window waits, each piece of the AI's text is passed here as it arrives (a preview; the
# finished answer still comes back whole, and Atlas's own checks run on it as before).
STREAM: ContextVar[Callable[[str], None] | None] = ContextVar("atlas_stream", default=None)


def _emit(text: str) -> None:
    emit = STREAM.get()
    if emit is not None and text:
        try:
            emit(text)
        except Exception:  # noqa: BLE001 - a preview must never lose the answer
            pass


class LLMError(Exception):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    assistant_message: dict[str, Any] = field(default_factory=dict)  # appended to history as-is
    stopped: str = ""  # "refusal", "max_tokens" or ""
    tokens_in: int = 0   # as the provider reported them (0 when it did not)
    tokens_out: int = 0


def user_message(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}


def tool_results_messages(kind: str, results: list[tuple[ToolCall, str, bool]]) -> list[dict[str, Any]]:
    """The messages that hand tool results back, in the provider's format."""
    if kind == "anthropic":
        # All results of one turn go back in a single user message.
        return [{"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": out, **({"is_error": True} if err else {})}
            for c, out, err in results]}]
    return [{"role": "tool", "tool_call_id": c.id, "content": out} for c, out, _ in results]


# Set by the app (atlas.usage.install): before(provider) may refuse with an LLMError, after(provider, model, reply)
# counts the answer, failed(provider, error) notes rate limits. Unset, nothing is counted or refused.
HOOKS: dict[str, Any] = {"before": None, "after": None, "failed": None}


async def complete(provider: str, key: str, model: str, system: str, history: list[dict[str, Any]],
                   tools: list[dict[str, Any]], timeout: float = 300.0) -> Reply:
    if HOOKS["before"]:
        HOOKS["before"](provider)
    try:
        reply = await _complete(provider, key, model, system, history, tools, timeout)
    except LLMError as exc:
        if HOOKS["failed"]:
            HOOKS["failed"](provider, str(exc))
        raise
    if HOOKS["after"]:
        try:
            HOOKS["after"](provider, model, reply)
        except Exception:  # noqa: BLE001 - counting must never lose an answer
            pass
    return reply


async def _complete(provider: str, key: str, model: str, system: str, history: list[dict[str, Any]],
                    tools: list[dict[str, Any]], timeout: float) -> Reply:
    kind = PROVIDERS[provider]["kind"]
    if kind == "anthropic":
        return await _anthropic(key, model, system, history, tools, timeout)
    if provider == "ollama":  # a computer without a graphics card can take minutes per answer
        return await _ollama(PROVIDERS[provider]["base_url"].removesuffix("/v1"), model, system, history, tools,
                             max(timeout, 900.0))
    return await _openai(PROVIDERS[provider]["base_url"], key, model, system, history, tools, timeout)


# --------------------------------------------------------------------------- Claude


async def _anthropic(key: str, model: str, system: str, history: list[dict[str, Any]], tools: list[dict[str, Any]],
                     timeout: float) -> Reply:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=key, timeout=timeout)
    params = dict(
        model=model,
        max_tokens=16000,
        system=system,
        messages=history,
        tools=[{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools],
        # If a safety classifier declines, the API retries on Anthropic's recommended fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    try:
        resp = None
        if STREAM.get() is not None:
            try:
                async with client.beta.messages.stream(**params) as stream:
                    async for piece in stream.text_stream:
                        _emit(piece)
                    resp = await stream.get_final_message()
            except TypeError:  # a library without streaming for these options: the whole answer at once
                resp = None
        if resp is None:
            resp = await client.beta.messages.create(**params)
    except anthropic.AuthenticationError as exc:
        raise LLMError("Claude did not accept the API key. Check it in Settings.") from exc
    except anthropic.PermissionDeniedError as exc:
        raise LLMError("This Claude API key is not allowed to use that model.") from exc
    except anthropic.NotFoundError as exc:
        raise LLMError(f"Claude does not know the model {model!r}. Pick another in Settings.") from exc
    except anthropic.RateLimitError as exc:
        after = exc.response.headers.get("retry-after", "") if getattr(exc, "response", None) is not None else ""
        raise LLMError("Claude is rate-limiting this key (429). Wait a minute and try again."
                       + (f" Retry after {after}s." if after.replace(".", "").isdigit() else "")) from exc
    except anthropic.APIStatusError as exc:
        raise LLMError(f"Claude answered with an error ({exc.status_code}): {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMError("Could not reach Claude. Check the internet connection.") from exc
    finally:
        await client.close()

    content = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
    text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    calls = [ToolCall(b.id, b.name, dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
    stopped = ""
    if resp.stop_reason == "refusal":
        stopped = "refusal"
        if not text:
            text = "I can't help with that one."
    elif resp.stop_reason == "max_tokens":
        stopped = "max_tokens"
    u = getattr(resp, "usage", None)
    return Reply(text, calls, {"role": "assistant", "content": content}, stopped,
                 int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0))


# --------------------------------------------------------------------------- OpenAI-compatible


async def _openai(base_url: str, key: str, model: str, system: str, history: list[dict[str, Any]],
                  tools: list[dict[str, Any]], timeout: float) -> Reply:
    body: dict[str, Any] = {"model": model, "messages": [{"role": "system", "content": system}, *history]}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    streaming = STREAM.get() is not None
    if streaming:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    try:
        local = base_url.startswith(("http://127.0.0.1", "http://localhost"))
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=not local) as client:
            if streaming:
                r = await _openai_stream(client, f"{base_url}/chat/completions", body, {"Authorization": f"Bearer {key}"})
            else:
                r = await client.post(f"{base_url}/chat/completions", json=body,
                                      headers={"Authorization": f"Bearer {key}"})
    except httpx.ConnectError as exc:
        if local:
            raise LLMError("The local AI (Ollama) is not running. Install it from ollama.com, start it, and run "
                           "'ollama pull llama3.2' once.") from exc
        raise LLMError("Could not reach the AI service. Check the internet connection.") from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"Could not reach the AI service ({type(exc).__name__}). Check the internet connection.") from exc
    if r.status_code in (401, 403):
        raise LLMError("The AI service did not accept the API key. Check it in Settings.")
    if r.status_code == 429:
        after = r.headers.get("retry-after", "")
        raise LLMError("The AI service is rate-limiting this key (429). Wait a minute and try again."
                       + (f" Retry after {after}s." if after.replace(".", "").isdigit() else ""))
    if r.status_code >= 400:
        try:
            detail = r.json().get("error", {}).get("message") or r.text
        except ValueError:
            detail = r.text
        raise LLMError(f"The AI service answered with an error ({r.status_code}): {str(detail)[:300]}")
    try:
        msg = r.json()["choices"][0]["message"]
        finish = r.json()["choices"][0].get("finish_reason") or ""
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("The AI service sent an answer Atlas could not read.") from exc

    calls: list[ToolCall] = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {}
        calls.append(ToolCall(c.get("id") or "", fn.get("name") or "", args if isinstance(args, dict) else {}))
    assistant = {"role": "assistant", "content": msg.get("content") or ""}
    if msg.get("tool_calls"):
        assistant["tool_calls"] = msg["tool_calls"]
    try:
        u = r.json().get("usage") or {}
        used = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
    except (ValueError, TypeError, AttributeError):
        used = 0, 0
    return Reply((msg.get("content") or "").strip(), calls, assistant, "max_tokens" if finish == "length" else "", *used)


async def _openai_stream(client: httpx.AsyncClient, url: str, body: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
    """A streamed chat completion, passed on piece by piece and put back together as the one answer the rest of
    Atlas reads (returned as if it had come whole)."""
    async with client.stream("POST", url, json=body, headers=headers) as r:
        if r.status_code >= 400:
            await r.aread()
            return r
        content, calls, finish, usage = "", {}, "", {}
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage
            for ch in chunk.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content"):
                    content += d["content"]
                    _emit(d["content"])
                for tc in d.get("tool_calls") or []:
                    c = calls.setdefault(tc.get("index", 0), {"id": "", "type": "function",
                                                              "function": {"name": "", "arguments": ""}})
                    c["id"] = tc.get("id") or c["id"]
                    fn = tc.get("function") or {}
                    c["function"]["name"] += fn.get("name") or ""
                    c["function"]["arguments"] += fn.get("arguments") or ""
                finish = ch.get("finish_reason") or finish
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    whole = {"choices": [{"message": msg, "finish_reason": finish}], "usage": usage}
    return httpx.Response(200, json=whole, request=r.request)


# --------------------------------------------------------------------------- local AI (Ollama's own API)

OLLAMA_CONTEXT = 8192  # tokens. Ollama's default window is small and it cuts prompts silently, dropping the tools.
OLLAMA_MAX_ANSWER = 2048  # tokens. Ollama's default is no limit, and a small model can repeat itself for ever.
OLLAMA_TEMPERATURE: float | None = None  # None: the model's own. ATLAS_OLLAMA_TEMPERATURE sets it (0 to 2).


def ollama_options() -> dict[str, Any]:
    opts: dict[str, Any] = {"num_ctx": OLLAMA_CONTEXT, "num_predict": OLLAMA_MAX_ANSWER}
    raw = os.environ.get("ATLAS_OLLAMA_TEMPERATURE", "").strip().lower()
    temp = OLLAMA_TEMPERATURE
    if raw == "default":
        temp = None
    elif raw:
        try:
            temp = min(max(float(raw), 0.0), 2.0)
        except ValueError:
            pass  # not a number: keep Atlas's own setting
    if temp is not None:
        opts["temperature"] = temp
    return opts


def _for_ollama(m: dict[str, Any]) -> dict[str, Any]:
    """Ollama's own API wants tool-call arguments as objects, not JSON text."""
    if m.get("role") == "assistant" and m.get("tool_calls"):
        calls = []
        for c in m["tool_calls"]:
            fn = dict(c.get("function") or {})
            if isinstance(fn.get("arguments"), str):
                try:
                    fn["arguments"] = json.loads(fn["arguments"] or "{}")
                except ValueError:
                    fn["arguments"] = {}
            calls.append({"function": fn})
        return {"role": "assistant", "content": m.get("content") or "", "tool_calls": calls}
    if isinstance(m.get("content"), list):  # text and images (vision): Ollama wants images in their own field
        text, images = [], []
        for part in m["content"]:
            if part.get("type") == "text":
                text.append(part.get("text", ""))
            elif part.get("type") == "image_url":
                url = (part.get("image_url") or {}).get("url", "")
                images.append(url.split(",", 1)[1] if url.startswith("data:") else url)
        out: dict[str, Any] = {"role": m.get("role", "user"), "content": "\n".join(text)}
        if images:
            out["images"] = images
        return out
    if not isinstance(m.get("content"), str):
        return {**m, "content": json.dumps(m.get("content"))}
    return m


def _closed(text: str) -> str:
    """JSON cut off mid-way, with its open strings, arrays and objects closed (whatever was cut is lost)."""
    stack, in_str, esc = [], False, False
    for ch in text:
        if in_str:
            esc, in_str = (False, in_str) if esc else (ch == "\\", ch != '"')
            continue
        if ch == '"':
            in_str = True
        elif ch in "[{":
            stack.append("]" if ch == "[" else "}")
        elif ch in "]}" and stack:
            stack.pop()
    out = text + ('"' if in_str else "")
    out = re.sub(r',\s*("[^"]*"\s*:?\s*)?$', "", out)  # a dangling key or comma
    return out + "".join(reversed(stack))


def _call_written_as_text(text: str, offered: set[str]) -> dict[str, Any] | None:
    """{"name": "system_diagnose", "parameters": {...}} written as text instead of as a tool call, naming a tool that
    was offered: that is a tool call. Small models do this in a few ways, all seen with a real one: the whole answer,
    in a code fence, at the end of a sentence ("Here is the revised output: {...}"), or with '"parameters{' for
    '"parameters": {'. Anything else is just text. What the call does still asks the user when it should."""
    body = text.strip()
    body = re.sub(r"```(?:json)?\s*|\s*```", "", body).strip()
    start = body.find('{"name"') if not body.startswith("{") else 0
    if start < 0:
        return None
    if not body.endswith("}"):  # cut off before the end (a long call, as a real model wrote): close what is open
        if start:
            return None
        body = _closed(body)
    body = body[start:]
    obj = None
    fix = lambda t: re.sub(r'"(parameters|arguments)"?\s*[:=]?\s*\{', r'"\1": {', t)  # noqa: E731 - '"parameters={'
    tries = [body, body.replace('\\"', '"')]  # also with \" for " (a real reminder_add)
    # still broken somewhere inside: the longest part that closes properly (back to an earlier finished item)
    cuts = [m.end() for m in re.finditer(r'[}\]"]\s*(?=,)', body)][::-1][:40]
    tries += [_closed(body[:c]) for c in cuts]
    for attempt in tries:
        try:
            obj = json.loads(fix(attempt))
            break
        except ValueError:
            continue
    if obj is None:
        return None
    if not isinstance(obj, dict) or obj.get("name") not in offered:
        return None
    if start and not ({"parameters", "arguments"} & set(obj)):  # after a sentence, only a full call counts
        return None
    args = obj.get("parameters", obj.get("arguments", {}))
    return {"name": obj["name"], "arguments": args if isinstance(args, dict) else {}}


async def _ollama(base_url: str, model: str, system: str, history: list[dict[str, Any]], tools: list[dict[str, Any]],
                  timeout: float) -> Reply:
    streaming = STREAM.get() is not None
    body: dict[str, Any] = {"model": model, "stream": streaming,
                            "options": ollama_options(),
                            "messages": [*([{"role": "system", "content": system}] if system else []),
                                         *map(_for_ollama, history)]}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            r = await (_ollama_stream(client, f"{base_url}/api/chat", body) if streaming
                       else client.post(f"{base_url}/api/chat", json=body))
    except httpx.ConnectError as exc:
        raise LLMError("The local AI (Ollama) is not running. Install it from ollama.com, start it, and run "
                       f"'ollama pull {model}' once.") from exc
    except httpx.HTTPError as exc:
        raise LLMError(f"The local AI did not answer ({type(exc).__name__}). It may still be loading the model; "
                       "try again in a minute.") from exc
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code == 404 or "not found" in str(data.get("error", "")):
        raise LLMError(f"The local AI does not have the model '{model}' yet. Run 'ollama pull {model}' once.")
    if r.status_code >= 400 or "message" not in data:
        raise LLMError(f"The local AI answered with an error ({r.status_code}): {str(data.get('error') or r.text)[:300]}")
    msg = data["message"]
    calls: list[ToolCall] = []
    wire: list[dict[str, Any]] = []
    if not msg.get("tool_calls") and tools:
        written = _call_written_as_text(msg.get("content") or "", {t["name"] for t in tools})
        if written:  # small models sometimes write the call as JSON text instead of making it
            msg = {**msg, "content": "", "tool_calls": [{"function": written}]}
    for i, c in enumerate(msg.get("tool_calls") or []):
        fn = c.get("function") or {}
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        cid = c.get("id") or f"call_{i}"
        calls.append(ToolCall(cid, fn.get("name") or "", args if isinstance(args, dict) else {}))
        wire.append({"id": cid, "type": "function", "function": {"name": fn.get("name") or "", "arguments": json.dumps(args)}})
    assistant: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
    if wire:
        assistant["tool_calls"] = wire  # kept in the common format; converted again on the way out
    return Reply((msg.get("content") or "").strip(), calls, assistant,
                 "max_tokens" if data.get("done_reason") == "length" else "",
                 int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0))


async def _ollama_stream(client: httpx.AsyncClient, url: str, body: dict[str, Any]) -> httpx.Response:
    """Ollama's streamed answer (one JSON object per line), passed on piece by piece and put back together."""
    async with client.stream("POST", url, json=body) as r:
        if r.status_code >= 400:
            await r.aread()
            return r
        content, calls, last = "", [], {}
        async for line in r.aiter_lines():
            try:
                chunk = json.loads(line)
            except ValueError:
                continue
            m = chunk.get("message") or {}
            if m.get("content"):
                content += m["content"]
                if not content.lstrip().startswith(("{", "[", "`")):  # not a tool call written out as text
                    _emit(m["content"])
            calls += m.get("tool_calls") or []
            if chunk.get("done"):
                last = chunk
    whole = {**last, "message": {"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})}}
    return httpx.Response(200, json=whole, request=r.request)


# --------------------------------------------------------------------------- vision

VISION_MODELS = {"anthropic": None, "openai": None, "openrouter": None,
                 "groq": "meta-llama/llama-4-scout-17b-16e-instruct", "ollama": None}  # local: the installed one that can see


async def look(provider: str, key: str, model: str, prompt: str, png: bytes, timeout: float = 120.0) -> str:
    """Ask a vision-capable brain about an image (a screenshot or a photo)."""
    import base64

    data = base64.b64encode(png).decode("ascii")
    model = VISION_MODELS.get(provider) or model
    if PROVIDERS[provider]["kind"] == "anthropic":
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                   {"type": "text", "text": prompt}]
    else:
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}]
    # Small local vision models (moondream) answer the question best on its own: with a system prompt a real one
    # answered "urn" to "what colour is the circle?"
    system = "" if provider == "ollama" else ("You look at images and answer precisely. When asked where something "
                                              "is, give pixel coordinates of its centre in the image as x,y.")
    r = await complete(provider, key, model, system, [{"role": "user", "content": content}], [], timeout)
    return r.text
