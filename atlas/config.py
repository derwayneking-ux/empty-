"""Where Atlas keeps its files, and its settings (names, talk style, AI provider and keys).

Everything lives in one folder that only you can read:
- Windows: %LOCALAPPDATA%\\Atlas
- elsewhere: ~/.atlas
ATLAS_DATA_DIR overrides it. Settings are in settings.json there; keys can also come from the usual environment
variables (GROQ_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY, OPENROUTER_API_KEY).
"""

from __future__ import annotations

import base64
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime

# Languages Atlas can be told to answer in, with the code speech input listens for
LANGUAGES = {"English": "en-US", "Spanish": "es-ES", "French": "fr-FR", "Portuguese": "pt-BR", "Dutch": "nl-NL",
             "Haitian Creole": "ht-HT", "Papiamento": "nl-NL", "Hindi": "hi-IN", "Chinese": "zh-CN", "Arabic": "ar-SA",
             "German": "de-DE", "Italian": "it-IT", "Japanese": "ja-JP", "Korean": "ko-KR", "Russian": "ru-RU"}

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
    # Offline: Ollama runs models on this computer. It needs no key; type "local" as the key to switch it on.
    "ollama": {"label": "Local AI (Ollama, offline)", "kind": "openai", "base_url": "http://127.0.0.1:11434/v1",
               "model": "llama3.2", "env": "OLLAMA_ENABLED", "key_url": "https://ollama.com/download"},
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


def write_private(path: Path, text: str | bytes) -> None:
    """Write a file only the current user can read, replacing it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with (os.fdopen(fd, "wb") if isinstance(text, bytes) else os.fdopen(fd, "w", encoding="utf-8")) as f:
        f.write(text)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# --------------------------------------------------------------------------- keys at rest
# On Windows, API keys are encrypted with DPAPI (CryptProtectData): only the same Windows user on the same computer can
# read them, so a copied settings.json or a backup holds no usable key. Elsewhere the file is readable by you only.


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    description = "Atlas API key" if protect else None  # shown nowhere; DPAPI stores it with the data
    if not fn(ctypes.byref(src), description, None, None, None, 0x1, ctypes.byref(out)):  # 0x1: never show UI
        raise OSError("Windows could not protect or unprotect the key")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect_key(key: str) -> str:
    if sys.platform != "win32" or not key:
        return key
    return "dpapi:" + base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode("ascii")


def unprotect_key(stored: str) -> str:
    """The key, or "" when it cannot be read here (another Windows user or computer)."""
    if not stored.startswith("dpapi:"):
        return stored
    if sys.platform != "win32":
        return ""
    try:
        return _dpapi(base64.b64decode(stored[6:]), False).decode("utf-8")
    except (OSError, ValueError):
        return ""


@dataclass
class Settings:
    assistant_name: str = "Atlas"
    call_me: str = ""
    talk_style: str = "normal"
    provider: str = ""          # "" = the first provider that has a key
    model: str = ""             # "" = the provider's default
    keys: dict[str, str] = field(default_factory=dict)
    voice_replies: bool = False
    verify_answers: bool = False  # a second pass checks each answer for mistakes (costs one more AI call)
    simulate: bool = False        # simulation mode: describe what would be done instead of doing anything that asks
    mail: dict[str, Any] = field(default_factory=dict)  # outgoing mail server: host, port, security, user, from_addr
    mail_password: str = ""       # stored protected, like the AI keys
    quiet_start: str = ""         # quiet hours, "22:00" to "07:00": reminders and alerts wait; "" = off
    quiet_end: str = ""
    home_place: str = ""          # for the weather in the daily briefing (looked up online); "" = none
    guest: bool = False           # guest mode: someone else uses the computer; personal things are off limits
    proactivity: str = "normal"   # quiet, normal or eager: how forward Atlas is with suggestions and alerts
    trusted_lookups: list[str] = field(default_factory=list)  # read-only lookups the user lets run without asking
    clipboard_history: bool = False  # keep the last copied texts, in memory only (Windows)
    offline: bool = False         # offline switch: only the local brain, and nothing goes online
    speed: str = "balanced"       # fast (quickest brain first), balanced (by the question) or best (strongest first)
    private_chat: bool = False    # private conversation: nothing from it is kept on disk or remembered
    mission_budget: int = 0       # tokens each mission may use before it stops and asks; 0 = no budget
    reply_language: str = ""      # "" = the language you write in; or one of LANGUAGES
    home_url: str = ""            # Home Assistant on the user's network, e.g. http://homeassistant.local:8123
    home_token: str = ""          # its long-lived access token, stored protected like the AI keys
    telegram_token: str = ""      # the user's own Telegram bot (from @BotFather), stored protected
    api_keys: dict[str, str] = field(default_factory=dict)  # keys for the web APIs added as tools, stored protected
    github_token: str = ""        # a fine-grained GitHub token for the repositories the user chose, stored protected
    role_brains: dict[str, str] = field(default_factory=dict)  # mission specialist -> the AI brain it uses first
    active_project: str = ""      # the project being worked on (its notes first; new notes and to-dos filed under it)
    restore_points: bool = True   # a Windows restore point before Atlas installs a program (one a day at most)
    sync_folder: str = ""         # a folder two computers share (OneDrive...), for moving settings and memory between them
    phone_access: bool = False    # Atlas on your phone: a separate HTTPS server for paired devices (off by default)
    phone_port: int = 8766
    notes_folder: str = ""        # the user's notes app folder (an Obsidian vault or any folder of Markdown notes)
    daily_token_cap: int = 0      # tokens a day the paid brains may use (Claude, OpenAI, OpenRouter); 0 = no cap
    daily_limits: dict[str, int] = field(default_factory=dict)  # requests a day per brain, e.g. {"groq": 1000}
    prices: dict[str, float] = field(default_factory=dict)      # the user's price per million tokens, per brain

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
        keys = {k: unprotect_key(v) for k, v in (s.keys or {}).items() if k in PROVIDERS and isinstance(v, str) and v}
        s.keys = {k: v for k, v in keys.items() if v}
        s.mail = s.mail if isinstance(s.mail, dict) else {}
        s.daily_limits = {k: int(v) for k, v in (s.daily_limits or {}).items()
                          if k in PROVIDERS and isinstance(v, (int, float)) and v > 0} if isinstance(s.daily_limits, dict) else {}
        s.prices = {k: float(v) for k, v in (s.prices or {}).items()
                    if k in PROVIDERS and isinstance(v, (int, float)) and v >= 0} if isinstance(s.prices, dict) else {}
        s.daily_token_cap = max(0, int(s.daily_token_cap)) if isinstance(s.daily_token_cap, (int, float)) else 0
        s.proactivity = s.proactivity if s.proactivity in ("quiet", "normal", "eager") else "normal"
        s.speed = s.speed if s.speed in ("fast", "balanced", "best") else "balanced"
        s.reply_language = s.reply_language if s.reply_language in LANGUAGES else ""
        from .security import TRUSTABLE

        s.trusted_lookups = [t for t in s.trusted_lookups if t in TRUSTABLE] if isinstance(s.trusted_lookups, list) else []
        s.mail_password = unprotect_key(s.mail_password) if isinstance(s.mail_password, str) and s.mail_password else ""
        s.home_token = unprotect_key(s.home_token) if isinstance(s.home_token, str) and s.home_token else ""
        s.telegram_token = unprotect_key(s.telegram_token) if isinstance(s.telegram_token, str) and s.telegram_token else ""
        s.github_token = unprotect_key(s.github_token) if isinstance(s.github_token, str) and s.github_token else ""
        s.api_keys = {k: unprotect_key(v) for k, v in (s.api_keys or {}).items() if isinstance(v, str) and v} \
            if isinstance(s.api_keys, dict) else {}
        return s

    def save(self) -> None:
        data = asdict(self)
        data["keys"] = {k: protect_key(v) for k, v in self.keys.items()}
        data["mail_password"] = protect_key(self.mail_password) if self.mail_password else ""
        data["home_token"] = protect_key(self.home_token) if self.home_token else ""
        data["telegram_token"] = protect_key(self.telegram_token) if self.telegram_token else ""
        data["github_token"] = protect_key(self.github_token) if self.github_token else ""
        data["api_keys"] = {k: protect_key(v) for k, v in (self.api_keys or {}).items() if v}
        write_private(self.path(), json.dumps(data, indent=2))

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
        return ([self.key_for(p) for p in PROVIDERS if self.key_for(p)] + ([self.mail_password] if self.mail_password else [])
                + ([self.home_token] if self.home_token else []) + ([self.telegram_token] if self.telegram_token else [])
                + ([self.github_token] if self.github_token else []) + [v for v in (self.api_keys or {}).values() if v])

    def public(self) -> dict[str, Any]:
        """For the window: never the keys themselves."""
        active = self.active_provider()
        return {
            "assistant_name": self.assistant_name, "call_me": self.call_me, "talk_style": self.talk_style,
            "provider": self.provider, "model": self.model, "voice_replies": self.voice_replies,
            "verify_answers": self.verify_answers, "simulate": self.simulate,
            "quiet_start": self.quiet_start, "quiet_end": self.quiet_end, "quiet_now": quiet_now(self),
            "home_place": self.home_place, "guest": self.guest, "proactivity": self.proactivity,
            "trusted_lookups": self.trusted_lookups, "clipboard_history": self.clipboard_history, "offline": self.offline,
            "speed": self.speed, "private_chat": self.private_chat, "mission_budget": self.mission_budget,
            "reply_language": self.reply_language, "languages": LANGUAGES, "home_url": self.home_url, "notes_folder": self.notes_folder, "sync_folder": self.sync_folder, "phone_access": self.phone_access, "phone_port": self.phone_port, "role_brains": self.role_brains, "active_project": self.active_project, "restore_points": self.restore_points, "home_token_set": bool(self.home_token), "telegram_set": bool(self.telegram_token), "github_set": bool(self.github_token),
            "daily_token_cap": self.daily_token_cap,
            "daily_limits": self.daily_limits, "prices": self.prices,
            "mail": {k: v for k, v in self.mail.items() if k != "password"}, "mail_password_set": bool(self.mail_password),
            "active_provider": active, "active_model": self.active_model(),
            "providers": [{"id": k, "label": v["label"], "default_model": v["model"], "key_url": v["key_url"],
                           "has_key": bool(self.key_for(k))} for k, v in PROVIDERS.items()],
            "data_dir": str(data_dir()),
        }


def quiet_now(s: "Settings", now: "datetime | None" = None) -> bool:
    """Inside the quiet hours (which may run past midnight)?"""
    from datetime import datetime

    if not (s.quiet_start and s.quiet_end):
        return False
    t = (now or datetime.now()).strftime("%H:%M")
    a, b = s.quiet_start.zfill(5), s.quiet_end.zfill(5)
    return a <= t < b if a < b else (t >= a or t < b)
