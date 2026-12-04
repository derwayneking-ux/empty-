"""Responses-API adapter (POST {base}/responses). Used for the Meta endpoint.

Request shape follows the example the user supplied:
  {"model": ..., "input": [{"role": "user", "content": [{"type": "input_text", "text": ...}]}], "stream": false}
Tool calling uses the OpenAI Responses conventions (function tools, function_call /
function_call_output items). This adapter is tested against mocked HTTP only; it has not
been verified against the live Meta API.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from .base import LLMResponse, Message, ProviderError, ToolCall, ToolSpec
from .openai_chat import _error_text, _parse_args


class ResponsesProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 90.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)

    @staticmethod
    def _encode(messages: list[Message]) -> tuple[str | None, list[dict[str, Any]]]:
        instructions: list[str] = []
        items: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                instructions.append(m.content)
            elif m.role == "user":
                parts: list[dict[str, Any]] = [{"type": "input_text", "text": m.content}]
                parts += [{"type": "input_image", "image_url": url} for url in m.images]
                items.append({"role": "user", "content": parts})
            elif m.role == "assistant":
                if m.content:
                    items.append({"role": "assistant", "content": [{"type": "output_text", "text": m.content}]})
                for tc in m.tool_calls:
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": tc.id,
                            "name": tc.name,
                            "arguments": tc.raw_arguments or json.dumps(tc.arguments),
                        }
                    )
            elif m.role == "tool":
                items.append({"type": "function_call_output", "call_id": m.tool_call_id, "output": m.content})
        return ("\n\n".join(instructions) or None), items

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: list[ToolSpec] | None = None,
        temperature: float = 0.3,
        json_mode: bool = False,
    ) -> LLMResponse:
        instructions, items = self._encode(messages)
        body: dict[str, Any] = {"model": model, "input": items, "stream": False}
        if instructions:
            body["instructions"] = instructions
        if tools:
            body["tools"] = [
                {"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters}
                for t in tools
            ]
        if json_mode:
            body["text"] = {"format": {"type": "json_object"}}
        r = await self._client.post(
            self.base_url + "/responses",
            headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            json=body,
        )
        if r.status_code != 200:
            raise ProviderError(
                f"{self.name}: HTTP {r.status_code}: {_error_text(r)}",
                status=r.status_code,
                retryable=r.status_code == 429 or r.status_code >= 500,
            )
        data = r.json()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for item in data.get("output") or []:
            t = item.get("type")
            if t == "message":
                for c in item.get("content") or []:
                    if c.get("type") in ("output_text", "text"):
                        text_parts.append(c.get("text", ""))
            elif t == "function_call":
                raw = item.get("arguments") or ""
                calls.append(
                    ToolCall(
                        id=item.get("call_id") or item.get("id") or f"call_{len(calls)}",
                        name=item["name"],
                        arguments=_parse_args(raw),
                        raw_arguments=raw if isinstance(raw, str) else json.dumps(raw),
                    )
                )
        if not text_parts and isinstance(data.get("output_text"), str):
            text_parts.append(data["output_text"])
        return LLMResponse(
            content="".join(text_parts),
            tool_calls=calls,
            model=data.get("model", model),
            provider=self.name,
            usage=data.get("usage") or {},
        )

    async def aclose(self) -> None:
        await self._client.aclose()
