"""The free local voice: download with checksums, engine choice, and speaking through /api/voice/tts."""

import asyncio
import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.providers import local_tts
from atlas_core.providers.base import ProviderError
from atlas_core.providers.local_tts import LocalVoice
from atlas_core.providers.scripted import ScriptedProvider

H = {"x-atlas-client": "1"}


def fake_files(monkeypatch, good=True):
    blobs = {"kokoro-v1.0.onnx": b"model" * 10, "voices-v1.0.bin": b"voices" * 10}
    monkeypatch.setattr(local_tts, "FILES", {k: (hashlib.sha256(v if good else b"x").hexdigest(), len(v)) for k, v in blobs.items()})

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=blobs[req.url.path.rsplit("/", 1)[-1]])

    return httpx.MockTransport(handler)


def test_install_checks_hashes(tmp_path, monkeypatch):
    t = fake_files(monkeypatch)
    v = LocalVoice(tmp_path)
    assert not v.installed
    asyncio.run(v.install(transport=t))
    assert v.installed and v.progress["state"] == "done" and v.progress["done"] == v.progress["total"]
    bad = fake_files(monkeypatch, good=False)
    v2 = LocalVoice(tmp_path / "other")
    with pytest.raises(ProviderError, match="checksum"):
        asyncio.run(v2.install(transport=bad))
    assert not v2.installed and v2.progress["state"] == "error" and not list((tmp_path / "other").rglob("*.part"))


def test_engine_choice_and_speaking(tmp_path, monkeypatch):
    env = tmp_path / "atlas.env"
    env.write_text("")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
    monkeypatch.setattr(LocalVoice, "ready", property(lambda self: True))
    monkeypatch.setattr(LocalVoice, "_speak", lambda self, text, speed: b"RIFF....WAVEfake")
    with TestClient(create_app(s, provider=ScriptedProvider())) as c:
        assert c.get("/api/health").json()["tts_engine"] == "kokoro"  # auto: no Fish key, so the free voice
        r = c.post("/api/voice/tts", json={"text": "Hello there."}, headers=H)
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
        info = c.post("/api/voice/engines", json={"engine": "system", "voice": "bf_emma"}, headers=H).json()
        assert info["using"] == "system" and info["local"]["voice"] == "bf_emma" and "Free" in info["costs"]["local"]
        assert "ATLAS_VOICE_ENGINE=system" in env.read_text() and "ATLAS_LOCAL_VOICE=bf_emma" in env.read_text()
        assert c.post("/api/voice/tts", json={"text": "Hi"}, headers=H).status_code == 503
        import io as _io
        import wave as _wave

        def wav(self, text, speed):
            b = _io.BytesIO()
            with _wave.open(b, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\0\0" * 24000)
            return b.getvalue()

        monkeypatch.setattr(LocalVoice, "_speak", wav)
        bench = c.post("/api/voice/benchmark", json={"engine": "local"}, headers=H).json()
        assert bench["measured"] and len(bench["rows"]) == 5 and bench["rows"][0]["audio_s"] == 1.0 and bench["machine"]["cores"]
        assert c.get("/api/voice/engines").json()["benchmark"]["voice"] == "bf_emma"
        assert c.post("/api/voice/benchmark", json={"engine": "fish"}, headers=H).status_code == 400  # never spends money
        assert c.post("/api/voice/engines", json={"engine": "loud"}, headers=H).status_code == 422
        assert c.post("/api/voice/engines", json={"engine": "local", "voice": "zz_nobody"}, headers=H).status_code == 422


@pytest.mark.skipif(not __import__("os").environ.get("ATLAS_KOKORO_DIR"), reason="set ATLAS_KOKORO_DIR to a folder with the Kokoro model files")
def test_real_kokoro_speaks(tmp_path):
    import os
    import shutil

    d = tmp_path / "voices" / "kokoro"
    d.mkdir(parents=True)
    for f in local_tts.FILES:
        os.symlink(os.path.join(os.environ["ATLAS_KOKORO_DIR"], f), d / f) if hasattr(os, "symlink") else shutil.copy(os.path.join(os.environ["ATLAS_KOKORO_DIR"], f), d / f)
    v = LocalVoice(tmp_path, "bm_george")
    assert v.ready
    audio, mime = asyncio.run(v.synthesize("Hello, this is Atlas."))
    assert mime == "audio/wav" and audio[:4] == b"RIFF" and len(audio) > 20000
