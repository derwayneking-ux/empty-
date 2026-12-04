"""Where Atlas keeps its files, and its settings (names, talk style, AI provider and keys).

Everything lives in one folder that only you can read:
- Windows: %LOCALAPPDATA%\\Atlas
- elsewhere: ~/.atlas
ATLAS_DATA_DIR overrides it. Settings are in settings.json there; keys can also come from the usual environment
variables (GROQ_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PROVIDERS: dict[str, dict[str, str]] = {
    "groq": {"label": "Groq (free tier)", "kind": "openai", "base_url": "https://api.groq.com/openai/v1",
             "model": "llama-3.3-70b-versatile", "env": "GROQ_API_KEY", "key_url": "https://console.groq.com/keys"},
    "anthropic": {"label": "Claude (Anthropic)", "kind": "anthropic", "base_url": "",
                  "model": "claude-opus-5-5", "env": "ANTHROPIC_API_KEY",
                  "key_url": "https://platform.claude.com/settings/keys"},
    "openai": {"label": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1",
               "model": "gpt-4.1-mini", "env": "OPENAI_API_KEY", "key_url": "https://platform.openai.com/api-keys"},
    "openrouter": {"label": "OpenRouter (many models)", "kind": "openai", "base_url": "https://openrouter.ai/api/v1",
                   "model": "openrouter/auto", "env": "OPENROUTER_API_KEY", "key_url": "https://openrouter.ai/keys"},
}


def data_dir() -> Path:
    if os.environ.get("ATLAS_DATA_DIR"):
        d = Path(os.environ["ATLAS_DATA_DIR"]).expanduser()
    elif sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        d = Path(os.environ["LOCALAPPDATA"]) / "Atlas"
    else:
        d = Path.home() / ".atlas"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_private(path: Path, text: str) -> None:
    """Write a file only the current user can read, replacing it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


@dataclass
class Settings:
    assistant_name: str = "Atlas"
    call_me: str = ""
    talk_style: str = "normal"
    provider: str = ""          # "" = the first provider that has a key
    model: str = ""             # "" = the provider's default
    keys: dict[str, str] = field(default_factory=dict)
    voice_replies: bool = False

    # ------------------------------------------------------------------ files
    @classmethod
    def path(cls) -> Path:
        return data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        p = cls.path()
        raw: dict[str, Any] = {}
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}  # a damaged file must not stop Atlas from starting; it is rewritten on the next save
        known = {k: raw[k] for k in cls.__dataclass_fields__ if k in raw}
        s = cls(**known)
        s.keys = {k: v for k, v in (s.keys or {}).items() if k in PROVIDERS and isinstance(v, str) and v}
        return s

    def save(self) -> None:
        write_private(self.path(), json.dumps(asdict(self), indent=2))

    # ------------------------------------------------------------------ AI provider
    def key_for(self, provider: str) -> str:
        return self.keys.get(provider) or os.environ.get(PROVIDERS[provider]["env"], "")

    def active_provider(self) -> str | None:
        if self.provider in PROVIDERS and self.key_for(self.provider):
            return self.provider
        return next((p for p in PROVIDERS if self.key_for(p)), None)

    def active_model(self) -> str:
        p = self.active_provider()
        if not p:
            return ""
        return self.model if (self.model and p == self.provider) else PROVIDERS[p]["model"]

    def secrets(self) -> list[str]:
        return [self.key_for(p) for p in PROVIDERS if self.key_for(p)]

    def public(self) -> dict[str, Any]:
        """For the window: never the keys themselves."""
        active = self.active_provider()
        return {
            "assistant_name": self.assistant_name, "call_me": self.call_me, "talk_style": self.talk_style,
            "provider": self.provider, "model": self.model, "voice_replies": self.voice_replies,
            "active_provider": active, "active_model": self.active_model(),
            "providers": [{"id": k, "label": v["label"], "default_model": v["model"], "key_url": v["key_url"],
                           "has_key": bool(self.key_for(k))} for k, v in PROVIDERS.items()],
            "data_dir": str(data_dir()),
        }
