"""Free local voice: Kokoro (82M parameters, Apache 2.0) running on this computer's CPU.

The model files (about 340 MB) are downloaded once from the kokoro-onnx releases on GitHub into Atlas's data
folder and checked against fixed SHA-256 hashes before use. Nothing is sent anywhere when it speaks.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import threading
import wave
from pathlib import Path
from typing import Any

import httpx

from .base import ProviderError

RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": ("7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", 325_532_387),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28_214_398),
}
# English voices worth offering (British first: they suit an assistant called Atlas).
VOICES = {
    "bm_george": "George (British, male)", "bm_lewis": "Lewis (British, male)", "bm_daniel": "Daniel (British, male)",
    "bf_emma": "Emma (British, female)", "bf_isabella": "Isabella (British, female)",
    "am_michael": "Michael (American, male)", "am_adam": "Adam (American, male)",
    "af_heart": "Heart (American, female)", "af_bella": "Bella (American, female)",
}


def available() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
    except Exception:  # noqa: BLE001 - missing or broken install
        return False
    return True


class LocalVoice:
    name = "kokoro"

    def __init__(self, data_dir: str | Path, voice: str = "bm_george"):
        self.dir = Path(data_dir) / "voices" / "kokoro"
        self.voice = voice if voice in VOICES else "bm_george"
        self._model: Any = None
        self._lock = threading.Lock()
        self.progress: dict[str, Any] = {"state": "idle", "done": 0, "total": sum(s for _, s in FILES.values()), "error": None}

    # ------------------------------------------------------------------ install
    @property
    def installed(self) -> bool:
        return all((self.dir / f).is_file() and (self.dir / f).stat().st_size == size for f, (_, size) in FILES.items())

    @property
    def ready(self) -> bool:
        return self.installed and available()

    def status(self) -> dict[str, Any]:
        return {"engine": "kokoro", "package": available(), "installed": self.installed, "voice": self.voice, "voices": VOICES,
                "size_mb": round(self.progress["total"] / 1e6), "progress": self.progress, "licence": "Apache 2.0"}

    async def install(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if self.progress["state"] == "downloading":
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        self.progress.update(state="downloading", done=0, error=None)
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True, transport=transport) as c:
                for fname, (sha, size) in FILES.items():
                    dest = self.dir / fname
                    if dest.is_file() and dest.stat().st_size == size:
                        self.progress["done"] += size
                        continue
                    tmp = dest.with_suffix(dest.suffix + ".part")
                    h = hashlib.sha256()
                    async with c.stream("GET", RELEASE + fname) as r:
                        if r.status_code != 200:
                            raise ProviderError(f"Download failed ({r.status_code}) for {fname}.")
                        with tmp.open("wb") as fh:
                            async for chunk in r.aiter_bytes(1 << 20):
                                fh.write(chunk)
                                h.update(chunk)
                                self.progress["done"] += len(chunk)
                    if h.hexdigest() != sha:
                        tmp.unlink(missing_ok=True)
                        raise ProviderError(f"{fname} didn't match its expected checksum, so it was thrown away.")
                    tmp.replace(dest)
            self.progress["state"] = "done"
        except (httpx.HTTPError, OSError, ProviderError) as exc:
            self.progress.update(state="error", error=str(exc)[:300])
            raise ProviderError(str(exc)) from exc

    # ------------------------------------------------------------------ speak
    def _load(self) -> Any:
        if self._model is None:
            from kokoro_onnx import Kokoro

            self._model = Kokoro(str(self.dir / "kokoro-v1.0.onnx"), str(self.dir / "voices-v1.0.bin"))
        return self._model

    def _speak(self, text: str, speed: float) -> bytes:
        import numpy as np

        with self._lock:  # one sentence at a time; the model already uses every core
            audio, sr = self._load().create(text, voice=self.voice, speed=max(0.6, min(1.6, 1.05 * speed)),
                                            lang="en-gb" if self.voice.startswith("b") else "en-us")
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm)
        return buf.getvalue()

    async def synthesize(self, text: str, *, speed: float = 1.0, **_: Any) -> tuple[bytes, str]:
        if not text.strip():
            raise ValueError("text is empty")
        if not self.ready:
            raise ProviderError("The free local voice isn't installed yet (Settings, Voice).")
        try:
            return await asyncio.to_thread(self._speak, text[:1500], speed), "audio/wav"
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - surface engine errors as provider errors
            raise ProviderError(f"Local voice failed: {exc}") from exc
