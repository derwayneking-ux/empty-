"""Claude (Anthropic) adapter, built on the official `anthropic` SDK.

The key comes from settings (ANTHROPIC_API_KEY in the environment or ~/.atlas/atlas.env), never from code.
Requests use the server-side refusal fallback, so a request Claude declines is retried on a
fallback model inside the same call."""

from __future__ import annotations

import json
import re
from typing import Any

import anthropic

from .base import LLMResponse, Message, ProviderError, ToolCall, ToolSpec

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16000
_DATA_URL = re.compile(r"^data:(image/[a-z0-9.+-]+);base64,(.+)$", re.I | re.S)


def _image_block(url: str) -> dict[str, Any] | None:
    m = _DATA_URL.match(url or "")
    if not m:
        return {"type": "image", "source": {"type": "url", "url": url}} if url.startswith("https://") else None
    return {"type": "image", "source": {"type": "base64", "media_type": m.group(1).lower(), "data": m.group(2).strip()}}


class AnthropicProvider:
    def __init__(self, name: str, base_url: str, api_key: str, *, fallbacks: bool = True, http_client: Any = None):
        self.name = name
        self.fallbacks = fallbacks
        kw: dict[str, Any] = {"api_key": api_key, "max_retries": 2}
        if base_url:
            kw["base_url"] = base_url
        if http_client is not None:
            kw["http_client"] = http_client
        self.client = anthropic.AsyncAnthropic(**kw)
        # Claude's own assistant blocks (thinking included), keyed by tool call id, so a tool
        # loop sends them back exactly as they were produced.
        self._turns: dict[str, list[dict[str, Any]]] = {}

    # ---- encoding ---------------------------------------------------------------------------
    def _encode(self, messages: list[Message], json_mode: bool) -> tuple[str, list[dict[str, Any]]]:
        system = [m.content for m in messages if m.role == "system" and m.content]
        if json_mode:
            system.append("Reply with one JSON object only, with no text before or after it.")
        out: list[dict[str, Any]] = []

        def push(role: str, blocks: list[dict[str, Any]]) -> None:
            if not blocks:
                return
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})

        for m in messages:
            if m.role == "system":
                continue
            if m.role == "tool":
                push("user", [{"type": "tool_result", "tool_use_id": m.tool_call_id or "", "content": m.content or "(no output)"}])
            elif m.role == "assistant":
                saved = next((self._turns[tc.id] for tc in m.tool_calls if tc.id in self._turns), None)
                if saved is not None:
                    push("assistant", saved)
                    continue
                blocks: list[dict[str, Any]] = [{"type": "text", "text": m.content}] if m.content else []
                blocks += [{"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments or {}} for tc in m.tool_calls]
                push("assistant", blocks)
            else:
                blocks = [b for b in (_image_block(u) for u in m.images) if b]
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                push("user", blocks)
        if not out or out[0]["role"] != "user":
            out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(start)"}]})
        return "\n\n".join(system), out

    # ---- call -------------------------------------------------------------------------------
    async def complete(self, messages: list[Message], *, model: str, tools: list[ToolSpec] | None = None,
                       temperature: float = 0.3, json_mode: bool = False, on_text: Any = None) -> LLMResponse:
        # temperature is not sent: current Claude models choose their own sampling.
        system, msgs = self._encode(messages, json_mode)
        params: dict[str, Any] = {"model": model, "max_tokens": MAX_TOKENS, "messages": msgs}
        if system:
            params["system"] = system
        if tools:
            params["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        try:
            msg = await self._send(params, self.fallbacks, on_text)
        except anthropic.BadRequestError as e:
            if self.fallbacks and "fallback" in str(e).lower():
                self.fallbacks = False  # this model or account does not take fallbacks; carry on without
                msg = await self._send(params, False, on_text)
            else:
                raise ProviderError(f"{self.name}: {_message(e)}", status=400) from e
        return self._decode(msg, model)

    async def _send(self, params: dict[str, Any], fallbacks: bool, on_text: Any = None) -> Any:
        try:
            if fallbacks:
                async with self.client.beta.messages.stream(**params, betas=[FALLBACK_BETA], fallbacks="default") as s:
                    if on_text is not None:
                        async for t in s.text_stream:
                            on_text(t)
                    return await s.get_final_message()
            async with self.client.messages.stream(**params) as s:
                if on_text is not None:
                    async for t in s.text_stream:
                        on_text(t)
                return await s.get_final_message()
        except anthropic.BadRequestError:
            raise
        except anthropic.AuthenticationError as e:
            raise ProviderError(f"{self.name}: the key was refused. Make a new key at console.anthropic.com.", status=401) from e
        except anthropic.PermissionDeniedError as e:
            raise ProviderError(f"{self.name}: this key may not use that model. {_message(e)}", status=403) from e
        except anthropic.NotFoundError as e:
            raise ProviderError(f"{self.name}: unknown model or address. {_message(e)}", status=404) from e
        except anthropic.RateLimitError as e:
            raise ProviderError(f"{self.name}: too many requests right now. Try again in a minute.", status=429, retryable=True) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"{self.name}: {_message(e)}", status=e.status_code, retryable=e.status_code >= 500) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError(f"{self.name}: could not reach the service. Check your internet connection.", retryable=True) from e

    def _decode(self, msg: Any, model: str) -> LLMResponse:
        text: list[str] = []
        calls: list[ToolCall] = []
        for b in msg.content:
            if b.type == "text":
                text.append(b.text)
            elif b.type == "tool_use":
                args = b.input if isinstance(b.input, dict) else {}
                calls.append(ToolCall(id=b.id, name=b.name, arguments=args, raw_arguments=json.dumps(args)))
        if calls:
            # Fallback switch markers are not sent back; everything else is kept as produced.
            blocks = [b.model_dump(exclude_none=True) for b in msg.content if b.type != "fallback"]
            for c in calls:
                self._turns[c.id] = blocks
            if len(self._turns) > 400:
                for k in list(self._turns)[:200]:
                    self._turns.pop(k, None)
        content = "".join(text)
        if msg.stop_reason == "refusal" and not calls:
            content = content or "Claude declined to help with this request."
        u = getattr(msg, "usage", None)
        usage = {"input_tokens": getattr(u, "input_tokens", 0), "output_tokens": getattr(u, "output_tokens", 0)} if u else {}
        return LLMResponse(content=content, tool_calls=calls, model=getattr(msg, "model", model) or model,
                           provider=self.name, usage=usage)

    async def aclose(self) -> None:
        await self.client.close()


def _message(e: Exception) -> str:
    return getattr(e, "message", None) or str(e)


async def check_key(base_url: str, key: str) -> tuple[bool | None, str]:
    """True when Anthropic accepts the key, False when it refuses it, None when it could not be checked."""
    kw: dict[str, Any] = {"api_key": key, "max_retries": 0, "timeout": 10.0}
    if base_url:
        kw["base_url"] = base_url
    client = anthropic.AsyncAnthropic(**kw)
    try:
        await client.models.list(limit=1)
        return True, "Key accepted."
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return False, "Anthropic refused this key. Copy it again from console.anthropic.com."
    except anthropic.APIConnectionError:
        return None, "Saved, but Anthropic could not be reached to check it. Check your internet connection."
    except anthropic.APIStatusError as e:
        return None, f"Saved, but Anthropic answered {e.status_code} when checking it."
    finally:
        await client.close()
