"""OpenAI-compatible Chat Completions adapter. Used for Groq and BazaarLink."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from .base import LLMResponse, Message, ProviderError, ToolCall, ToolSpec


def _parse_args(raw: str | dict | None) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {"value": val}
    except json.JSONDecodeError:
        return {"__invalid_json__": raw}


class OpenAIChatProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 60.0,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.max_retries = max_retries
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    @staticmethod
    def _encode(m: Message) -> dict[str, Any]:
        d: dict[str, Any] = {"role": m.role, "content": m.content}
        if m.role == "user" and m.images:
            d["content"] = [{"type": "text", "text": m.content}] + [
                {"type": "image_url", "image_url": {"url": url}} for url in m.images
            ]
        if m.role == "assistant" and m.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.raw_arguments or json.dumps(tc.arguments)},
                }
                for tc in m.tool_calls
            ]
            d["content"] = m.content or None
        if m.role == "tool":
            d["tool_call_id"] = m.tool_call_id
        return d

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: list[ToolSpec] | None = None,
        temperature: float = 0.3,
        json_mode: bool = False,
        on_text: Any = None,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": model,
            "messages": [self._encode(m) for m in messages],
            "temperature": temperature,
        }
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in tools
            ]
            body["tool_choice"] = "auto"
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        if on_text is not None and not json_mode:
            try:
                return await self._stream(body, model, on_text)
            except ProviderError as exc:
                if exc.status not in (400, 404, 422):
                    raise
                # Some OpenAI-compatible gateways reject streaming; ask again the ordinary way.
        data = await self._post("/chat/completions", body)
        try:
            choice = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape") from exc
        calls = [
            ToolCall(
                id=tc.get("id") or f"call_{i}",
                name=tc["function"]["name"],
                arguments=_parse_args(tc["function"].get("arguments")),
                raw_arguments=tc["function"].get("arguments") or "",
            )
            for i, tc in enumerate(choice.get("tool_calls") or [])
        ]
        return LLMResponse(
            content=choice.get("content") or "",
            tool_calls=calls,
            model=data.get("model", model),
            provider=self.name,
            usage={**(data.get("usage") or {}), **(data.get("_ratelimit") or {})},
        )

    async def _stream(self, body: dict[str, Any], model: str, on_text: Any) -> LLMResponse:
        """Server-sent events: text is handed to on_text as it arrives, so speech can start at the first sentence."""
        text: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        used_model, usage = model, {}
        limits: dict[str, int] = {}
        try:
            async with self._client.stream("POST", self.base_url + "/chat/completions", headers=self._headers(),
                                           json={**body, "stream": True}) as r:
                if r.status_code != 200:
                    await r.aread()
                    raise ProviderError(f"{self.name}: HTTP {r.status_code}: {_error_text(r)}", status=r.status_code,
                                        retryable=r.status_code in (408, 409, 429) or r.status_code >= 500,
                                        retry_after=_retry_after(r))
                limits = _rate_headers(r)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except ValueError:
                        continue
                    used_model = chunk.get("model") or used_model
                    usage = chunk.get("usage") or usage
                    for ch in chunk.get("choices") or []:
                        delta = ch.get("delta") or {}
                        if delta.get("content"):
                            text.append(delta["content"])
                            on_text(delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            slot = calls.setdefault(tc.get("index", 0), {"id": None, "name": "", "args": ""})
                            slot["id"] = tc.get("id") or slot["id"]
                            fn = tc.get("function") or {}
                            slot["name"] += fn.get("name") or ""
                            slot["args"] += fn.get("arguments") or ""
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error: {type(exc).__name__}", retryable=True) from exc
        tool_calls = [ToolCall(id=c["id"] or f"call_{i}", name=c["name"], arguments=_parse_args(c["args"]), raw_arguments=c["args"])
                      for i, c in sorted(calls.items()) if c["name"]]
        return LLMResponse(content="".join(text), tool_calls=tool_calls, model=used_model, provider=self.name,
                           usage={**(usage or {}), **limits})

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        delay = 1.0
        for attempt in range(self.max_retries + 1):
            try:
                r = await self._client.post(self.base_url + path, headers=self._headers(), json=body)
            except httpx.HTTPError as exc:
                if attempt == self.max_retries:
                    raise ProviderError(f"{self.name}: network error: {type(exc).__name__}", retryable=True) from exc
                await asyncio.sleep(delay)
                delay *= 2
                continue
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict):
                    data["_ratelimit"] = _rate_headers(r)
                return data
            retryable = r.status_code in (408, 409, 429) or r.status_code >= 500
            wait = _retry_after(r)
            # A short wait is worth it here; a long one is not: the router moves on to another brain instead.
            if retryable and attempt < self.max_retries and (wait is None or wait <= 3.0):
                await asyncio.sleep(wait if wait is not None else delay)
                delay *= 2
                continue
            raise ProviderError(
                f"{self.name}: HTTP {r.status_code}: {_error_text(r)}", status=r.status_code, retryable=retryable, retry_after=wait
            )
        raise ProviderError(f"{self.name}: exhausted retries")  # pragma: no cover

    async def list_models(self) -> list[str]:
        """Model ids this key can use (GET /models). Used to skip fallback models that don't exist."""
        r = await self._client.get(self.base_url + "/models", headers=self._headers())
        if r.status_code != 200:
            return []
        return [m.get("id") for m in (r.json().get("data") or []) if isinstance(m, dict) and m.get("id") and m.get("active", True)]

    async def transcribe(self, audio: bytes, filename: str, model: str, language: str = "") -> str:
        """OpenAI-style speech-to-text (Groq supports /audio/transcriptions)."""
        try:
            r = await self._client.post(
                self.base_url + "/audio/transcriptions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                files={"file": (filename, audio)},
                # Whisper models return per-segment confidence with verbose_json, so lines it made up from noise can be dropped.
                data={"model": model, "response_format": "verbose_json" if "whisper" in model else "json",
                      **({"language": language} if language else {})},
            )
        except httpx.HTTPError as exc:
            # Laptop log 27 Nov: "getaddrinfo failed" (no internet) escaped as a crash and a blank 500.
            raise ProviderError(f"{self.name}: network error: couldn't reach the speech service ({type(exc).__name__}). "
                                "Check the internet connection.", retryable=True) from exc
        if r.status_code != 200:
            raise ProviderError(f"{self.name}: STT HTTP {r.status_code}: {_error_text(r)}", status=r.status_code,
                                retryable=r.status_code in (408, 429) or r.status_code >= 500, retry_after=_retry_after(r))
        return speech_only(r.json())

    async def aclose(self) -> None:
        await self._client.aclose()


# Whisper's own rule for "this window held no speech" (no_speech_prob over 0.6 with low confidence in the words), plus a
# stricter cut-off on its own: on room noise Whisper writes lines such as "Thanks for watching" with high no_speech_prob.
NO_SPEECH = 0.6
NO_SPEECH_ALONE = 0.85
LOW_LOGPROB = -1.0
REPEATS = 2.4  # gzip compression ratio over this means the same words over and over, a known Whisper loop


def speech_only(payload: dict[str, Any]) -> str:
    """The text of a transcription, without segments Whisper itself scores as not speech.

    A reply with no segments (plain json, or a non-Whisper model) is returned as it came."""
    segments = payload.get("segments")
    if not isinstance(segments, list) or not segments:
        return str(payload.get("text", "") or "")
    kept = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        try:
            no_speech = float(seg.get("no_speech_prob", 0.0) or 0.0)
            logprob = float(seg.get("avg_logprob", 0.0) or 0.0)
            ratio = float(seg.get("compression_ratio", 0.0) or 0.0)
        except (TypeError, ValueError):
            no_speech, logprob, ratio = 0.0, 0.0, 0.0
        if no_speech > NO_SPEECH_ALONE or (no_speech > NO_SPEECH and logprob < LOW_LOGPROB) or ratio > REPEATS:
            continue
        kept.append(str(seg.get("text", "")).strip())
    return " ".join(t for t in kept if t).strip()


def _retry_after(r: httpx.Response) -> float | None:
    ra = (r.headers.get("retry-after") or "").strip()
    try:
        return max(0.0, float(ra)) if ra else None
    except ValueError:
        return None


def _error_text(r: httpx.Response) -> str:
    try:
        j = r.json()
        err = j.get("error", j)
        if isinstance(err, dict):
            return str(err.get("message") or err)[:300]
        return str(err)[:300]
    except Exception:
        return r.text[:300]


def _rate_headers(r: httpx.Response) -> dict[str, int]:
    """The model's real per-minute token allowance, when the provider says it (Groq does, on every answer).
    The router paces each model by this instead of a guess, so a model with a bigger allowance gets used more."""
    out: dict[str, int] = {}
    for header, key in (("x-ratelimit-limit-tokens", "limit_tokens_per_minute"), ("x-ratelimit-remaining-tokens", "remaining_tokens")):
        v = (r.headers.get(header) or "").strip()
        if v.isdigit():
            out[key] = int(v)
    m = re.fullmatch(r"(?:(\d+)m)?([\d.]+)(ms|s)", (r.headers.get("x-ratelimit-reset-tokens") or "").strip())
    if m:
        secs = float(m.group(2)) / (1000 if m.group(3) == "ms" else 1) + 60 * int(m.group(1) or 0)
        out["tokens_reset_ms"] = int(secs * 1000)
    return out
