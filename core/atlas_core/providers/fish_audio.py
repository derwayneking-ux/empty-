"""Fish Audio text-to-speech adapter (POST https://api.fish.audio/v1/tts)."""

from __future__ import annotations

from typing import Any

import httpx

from .base import ProviderError
from .openai_chat import _error_text

FORMAT_MIME = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg", "pcm": "audio/L16"}


class FishAudioTTS:
    name = "fish_audio"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.fish.audio",
        model: str = "s2.1-pro",
        voice_id: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.voice_id = voice_id
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)

    async def synthesize(
        self, text: str, *, speed: float = 1.0, fmt: str = "mp3", voice_id: str | None = None
    ) -> tuple[bytes, str]:
        if not text.strip():
            raise ValueError("text is empty")
        if fmt not in FORMAT_MIME:
            raise ValueError(f"unsupported format {fmt}")
        speed = max(0.5, min(2.0, speed))
        body: dict[str, Any] = {
            "text": text,
            "format": fmt,
            "latency": "balanced",
            "prosody": {"speed": speed, "volume": 0, "normalize_loudness": True},
        }
        vid = voice_id or self.voice_id
        if vid:
            body["reference_id"] = vid
        r = await self._client.post(
            f"{self.base_url}/v1/tts",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "model": self.model,
            },
            json=body,
        )
        if r.status_code != 200:
            raise ProviderError(f"fish_audio: HTTP {r.status_code}: {_error_text(r)}", status=r.status_code)
        if not r.content:
            raise ProviderError("fish_audio: empty audio response")
        return r.content, FORMAT_MIME[fmt]

    async def aclose(self) -> None:
        await self._client.aclose()
