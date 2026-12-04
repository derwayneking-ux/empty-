"""Runtime configuration. Secrets come only from environment variables, never from code."""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from pathlib import Path


def _csv(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip() and v.strip().lower() not in ("none", "off")]


def _path(value: str) -> Path:
    return Path(os.path.expanduser(value)).resolve()


def _headless(value: str, env: dict[str, str]) -> bool:
    v = (value or "auto").lower()
    if v == "auto":  # visible when there's a desktop to show it on
        return not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY") or platform.system() in ("Windows", "Darwin"))
    return v in ("1", "on", "true", "yes")



def _talk_style(raw: str) -> str:
    from .talkstyle import normalise  # imported here: talkstyle needs the tool classes, which need this module

    return normalise(raw)

@dataclass
class ProviderConfig:
    """One LLM endpoint. `kind` selects the wire protocol."""

    name: str
    kind: str  # "openai_chat" (OpenAI-compatible), "responses" (Meta) or "anthropic" (Claude)
    base_url: str
    api_key: str | None
    models: dict[str, str]  # role -> model id
    key_path: str = "/models"  # GET this (with the key) to check a key in the welcome screen
    # Other models on the same provider to try when the role's model is busy or out of its allowance. On Groq each
    # model has its own free allowance, so this multiplies what a single free key can do.
    fallbacks: list[str] = field(default_factory=list)
    # The most tokens one request may carry. Groq's free plan allows 8,000 tokens a minute per model, so a request
    # must stay well under that; None means "large enough not to matter" (the router learns a real limit from errors).
    request_budget: int | None = None
    local: bool = False  # runs on this computer (free, private, works offline)

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


@dataclass
class Settings:
    data_dir: Path
    workspace: Path
    read_roots: list[Path]
    assistant_name: str = "Atlas"
    user_name: str = ""
    call_me: str = ""  # how the assistant addresses the user ("sir", "boss", their name); empty = their name
    talk_style: str = "normal"  # normal | terse | ultra: how replies are worded (talkstyle.py)
    unreal_project: str = ""  # Unreal project folder or .uproject: where EngineWire keeps its capability token
    unreal_mcp_url: str = "http://127.0.0.1:3000/mcp"  # EngineWire's MCP endpoint inside the Unreal Editor
    unreal_tcp_port: int = 55557  # the UnrealMCP editor plugin (unreal-engine-mcp) listens here on 127.0.0.1
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    # Which provider serves each role. Falls back to the first configured provider.
    role_provider: dict[str, str] = field(default_factory=dict)
    stt_model: str = "whisper-large-v3-turbo"
    stt_language: str = "en"  # tell Whisper the language: it then stops inventing Spanish or Icelandic lines from noise
    fish_api_key: str | None = None
    fish_base_url: str = "https://api.fish.audio"
    fish_voice_id: str | None = None
    fish_model: str = "s2.1-pro"
    voice_engine: str = "auto"  # auto (Fish if set up, else the free local voice) | fish | local | system
    local_voice: str = "bm_george"
    clipboard_history: bool = True  # keep the last 50 copied texts on this computer (secrets are skipped)
    # Phone calls through Vapi
    vapi_private_key: str | None = None
    vapi_public_key: str | None = None
    vapi_phone_number_id: str | None = None
    vapi_assistant_id: str | None = None
    vapi_model_provider: str = "openai"
    vapi_model: str = "gpt-4o"
    vapi_voice_provider: str | None = None
    vapi_voice_id: str | None = None
    call_country_code: str = ""
    home_city: str = ""  # used for the weather when no place is named
    news_feeds: str = ""  # comma-separated RSS links for headlines; empty uses BBC World and Google News
    country: str = "TT"  # two-letter country, for emergency numbers the call assistant mentions
    emergency_numbers: str = ""  # overrides the country's list, e.g. "police 911"
    call_notice: bool = True  # the call assistant says it takes notes of the call
    # Email (IMAP read, SMTP send) with an app password; calendar feed (read-only ICS URL)
    email_address: str | None = None
    email_app_password: str | None = None
    email_imap_host: str = ""
    email_smtp_host: str = ""
    email_smtp_port: int = 465
    calendar_ics_url: str | None = None
    update_url: str | None = None  # https link to latest.json published with each release
    # Morning briefing: the person's OWN phone (the only number a briefing call may ring), time "HH:MM" local, phone or not
    my_phone: str = ""
    briefing_time: str = ""
    briefing_call: bool = False
    # Phone link: a second port for paired phones/tablets on the same network (off by default)
    phone_link: bool = False
    phone_port: int = 8766
    test_provider: bool = False  # scripted test double, enabled only by ASSISTANT_LLM_PROVIDER=scripted
    max_iterations: int = 12  # model turns per run
    max_tool_calls: int = 60  # tool actions per run
    max_run_seconds: float = 1800.0  # wall-clock budget per run (time spent waiting for approval excluded)
    max_same_failure: int = 2  # an identical action that failed this many times is not retried
    shell_timeout_s: float = 30.0
    # Computer control (phase 2)
    computer_control: bool = True
    app_allowlist: list[str] = field(default_factory=list)  # apps that may be launched (no args) without asking
    screen_to_vision: bool = False  # may screenshots be sent to the vision model without asking?
    atspi_python: str | None = None  # interpreter that can `import pyatspi` (Linux); auto-detected if unset
    # Browser automation
    browser_automation: bool = True
    browser_headless: bool = True
    browser_allow_local: bool = False  # may the automated browser reach localhost / private networks?

    ROLES = ("fast", "reasoning", "coding", "vision")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "assistant.db"

    def secret_values(self) -> list[str]:
        vals = [p.api_key for p in self.providers.values() if p.api_key]
        if self.fish_api_key:
            vals.append(self.fish_api_key)
        vals += [v for v in (self.vapi_private_key, self.vapi_public_key, self.email_app_password) if v]
        return vals

    def provider_for(self, role: str, strict: bool = False) -> tuple[ProviderConfig, str] | None:
        """Return (provider, model id) for a role, or None if nothing is configured.

        strict=True only accepts a model configured for exactly that role (used for vision,
        where falling back to a text-only model would silently fail)."""
        preferred = self.role_provider.get(role)
        order = ([preferred] if preferred else []) + list(self.providers)
        for name in order:
            p = self.providers.get(name)
            if p and p.configured:
                model = p.models.get(role) if strict else (p.models.get(role) or p.models.get("reasoning"))
                if model:
                    return p, model
        return None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        e = dict(os.environ if env is None else env)
        g = lambda k, d=None: (e.get(k) or "").strip() or d  # noqa: E731

        workspace = _path(g("ASSISTANT_WORKSPACE", "~/AtlasWorkspace"))
        roots_raw = g("ASSISTANT_READ_ROOTS", "")
        read_roots = [_path(p) for p in roots_raw.split(os.pathsep) if p.strip()] if roots_raw else [_path("~")]
        if workspace not in read_roots:
            read_roots.append(workspace)

        providers = {
            "groq": ProviderConfig(
                name="groq",
                kind="openai_chat",
                base_url=g("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
                api_key=g("GROQ_API_KEY"),
                models={
                    "fast": g("GROQ_MODEL_FAST", "openai/gpt-oss-20b"),
                    "reasoning": g("GROQ_MODEL_REASONING", "openai/gpt-oss-120b"),
                    "coding": g("GROQ_MODEL_CODING", "openai/gpt-oss-120b"),
                    **({"vision": g("GROQ_MODEL_VISION")} if g("GROQ_MODEL_VISION") else {}),
                },
                fallbacks=_csv(g("GROQ_FALLBACK_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b,meta-llama/llama-4-scout-17b-16e-instruct,"
                                              "llama-3.3-70b-versatile,moonshotai/kimi-k2-instruct-0905,qwen/qwen3-32b,qwen/qwen3.8-27b,"
                                              "llama-3.1-8b-instant")),
                request_budget=int(g("GROQ_TOKENS_PER_MINUTE", "8000")),
            ),
            "bazaarlink": ProviderConfig(
                name="bazaarlink",
                kind="openai_chat",
                base_url=g("BAZAARLINK_BASE_URL", "https://api.bazaarlink.ai/v1"),
                api_key=g("BAZAARLINK_API_KEY"),
                models={
                    k: v
                    for k, v in {
                        "fast": g("BAZAARLINK_MODEL_FAST"),
                        "reasoning": g("BAZAARLINK_MODEL_REASONING"),
                        "coding": g("BAZAARLINK_MODEL_CODING"),
                        "vision": g("BAZAARLINK_MODEL_VISION"),
                    }.items()
                    if v
                },
            ),
            "meta": ProviderConfig(
                name="meta",
                kind="responses",
                base_url=g("META_BASE_URL", "https://api.meta.ai/v1"),
                api_key=g("META_API_KEY") or g("MODEL_API_KEY"),
                models={
                    "fast": g("META_MODEL_FAST", "muse-ember-1.0"),
                    "reasoning": g("META_MODEL_REASONING", "muse-wonder-1.0"),
                    "coding": g("META_MODEL_CODING", "muse-wonder-1.0"),
                    "vision": g("META_MODEL_VISION", "muse-wonder-1.0"),
                },
            ),
            "anthropic": ProviderConfig(
                name="anthropic",
                kind="anthropic",
                base_url=g("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
                api_key=g("ANTHROPIC_API_KEY"),
                models={
                    # Quick replies use the fast model; long jobs and code use the strongest one.
                    "fast": g("ANTHROPIC_MODEL_FAST", g("ANTHROPIC_MODEL", "claude-haiku-5-5")),
                    **{r: g(f"ANTHROPIC_MODEL_{r.upper()}", g("ANTHROPIC_MODEL", "claude-opus-5-5")) for r in ("reasoning", "coding", "vision")},
                },
            ),
            "openrouter": ProviderConfig(
                name="openrouter",
                kind="openai_chat",
                base_url=g("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
                api_key=g("OPENROUTER_API_KEY"),
                models={
                    **{r: g(f"OPENROUTER_MODEL_{r.upper()}", "openrouter/auto") for r in ("fast", "reasoning", "coding")},
                    **({"vision": g("OPENROUTER_MODEL_VISION")} if g("OPENROUTER_MODEL_VISION") else {}),
                },
                key_path="/key",
            ),
            "llmgateway": ProviderConfig(
                name="llmgateway",
                kind="openai_chat",
                base_url=g("LLMGATEWAY_BASE_URL", "https://api.llmgateway.io/v1"),
                api_key=g("LLMGATEWAY_API_KEY"),
                models={
                    r: g(f"LLMGATEWAY_MODEL_{r.upper()}", "gpt-4o") for r in ("fast", "reasoning", "coding", "vision")
                },
                key_path="/key",
            ),
        }
        # Google Gemini's free tier (OpenAI-compatible). Note shown in Settings: on the free tier Google may use prompts
        # to improve its products and people may review them, so it is only used when the person adds a key.
        providers["gemini"] = ProviderConfig(
            name="gemini", kind="openai_chat",
            base_url=g("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
            api_key=g("GEMINI_API_KEY"),
            models={r: g(f"GEMINI_MODEL_{r.upper()}", g("GEMINI_MODEL", "gemini-flash-latest")) for r in ("fast", "reasoning", "coding", "vision")},
        )
        # A model running on this computer through Ollama (free, private, works without internet). Off until a model
        # name is set, because it needs Ollama installed and a model pulled (ollama pull qwen3:4b, for example).
        ollama_model = g("OLLAMA_MODEL")
        providers["ollama"] = ProviderConfig(
            name="ollama", kind="openai_chat", base_url=g("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"),
            api_key="ollama" if ollama_model else None,
            models={r: ollama_model for r in ("fast", "reasoning", "coding")} if ollama_model else {}, local=True,
        )
        role_provider = {r: g(f"ASSISTANT_PROVIDER_{r.upper()}") for r in cls.ROLES}
        role_provider = {k: v for k, v in role_provider.items() if v}

        return cls(
            data_dir=_path(g("ASSISTANT_DATA_DIR", "~/.atlas")),
            workspace=workspace,
            read_roots=read_roots,
            assistant_name=g("ASSISTANT_NAME", "Atlas"),
            user_name=g("ASSISTANT_USER_NAME", ""),
            call_me=g("ASSISTANT_CALL_ME", ""),
            talk_style=_talk_style(g("ASSISTANT_TALK_STYLE", "normal")),
            unreal_project=g("ATLAS_UNREAL_PROJECT", "").strip(),
            unreal_mcp_url=g("ATLAS_UNREAL_MCP_URL", "http://127.0.0.1:3000/mcp").strip() or "http://127.0.0.1:3000/mcp",
            unreal_tcp_port=int(g("ATLAS_UNREAL_TCP_PORT", "55557") or 55557),
            providers=providers,
            role_provider=role_provider,
            stt_model=g("GROQ_MODEL_STT", "whisper-large-v3-turbo"),
            stt_language=g("ASSISTANT_STT_LANGUAGE", "en").strip().lower()[:5],
            fish_api_key=g("FISH_AUDIO_API_KEY"),
            fish_base_url=g("FISH_AUDIO_BASE_URL", "https://api.fish.audio"),
            fish_voice_id=g("FISH_AUDIO_VOICE_ID"),
            voice_engine=(g("ATLAS_VOICE_ENGINE", "auto") or "auto").lower(),
            local_voice=g("ATLAS_LOCAL_VOICE", "bm_george") or "bm_george",
            clipboard_history=(g("ATLAS_CLIPBOARD_HISTORY", "on") or "on").lower() not in ("0", "off", "false", "no"),
            fish_model=g("FISH_AUDIO_MODEL", "s2.1-pro"),
            email_address=g("EMAIL_ADDRESS"),
            email_app_password=g("EMAIL_APP_PASSWORD"),
            email_imap_host=g("EMAIL_IMAP_HOST", ""),
            email_smtp_host=g("EMAIL_SMTP_HOST", ""),
            email_smtp_port=int(g("EMAIL_SMTP_PORT", "465") or 465),
            calendar_ics_url=g("CALENDAR_ICS_URL"),
            update_url=g("ATLAS_UPDATE_URL"),
            my_phone=g("ATLAS_MY_PHONE", ""),
            briefing_time=g("ATLAS_BRIEFING_TIME", ""),
            briefing_call=(g("ATLAS_BRIEFING_CALL", "") or "").lower() in ("1", "on", "true", "yes"),
            phone_link=(g("ATLAS_PHONE_LINK", "") or "").lower() in ("1", "on", "true", "yes"),
            phone_port=int(g("ATLAS_PHONE_PORT", "8766")),
            vapi_private_key=g("VAPI_PRIVATE_KEY"),
            vapi_public_key=g("VAPI_PUBLIC_KEY"),
            vapi_phone_number_id=g("VAPI_PHONE_NUMBER_ID"),
            vapi_assistant_id=g("VAPI_ASSISTANT_ID"),
            vapi_model_provider=g("VAPI_MODEL_PROVIDER", "openai"),
            vapi_model=g("VAPI_MODEL", "gpt-4o"),
            vapi_voice_provider=g("VAPI_VOICE_PROVIDER"),
            vapi_voice_id=g("VAPI_VOICE_ID"),
            call_country_code=g("ATLAS_CALL_COUNTRY_CODE", ""),
            home_city=g("ATLAS_HOME_CITY", ""),
            news_feeds=g("ATLAS_NEWS_FEEDS", ""),
            country=(g("ATLAS_COUNTRY", "TT") or "TT").upper()[:2],
            emergency_numbers=g("ATLAS_EMERGENCY_NUMBERS", ""),
            call_notice=(g("ATLAS_CALL_NOTICE", "on") or "on").lower() not in ("off", "0", "false", "no"),
            test_provider=(g("ASSISTANT_LLM_PROVIDER", "") or "").lower() == "scripted",
            computer_control=(g("ASSISTANT_COMPUTER_CONTROL", "on") or "on").lower() not in ("0", "off", "false", "no"),
            app_allowlist=[a.strip() for a in (g("ASSISTANT_APP_ALLOWLIST", "") or "").split(",") if a.strip()],
            screen_to_vision=(g("ASSISTANT_ALLOW_SCREEN_TO_VISION", "") or "").lower() in ("1", "on", "true", "yes"),
            atspi_python=g("ASSISTANT_ATSPI_PYTHON"),
            browser_automation=(g("ASSISTANT_BROWSER", "on") or "on").lower() not in ("0", "off", "false", "no"),
            browser_headless=_headless(g("ASSISTANT_BROWSER_HEADLESS", "auto"), e),
            browser_allow_local=(g("ASSISTANT_BROWSER_ALLOW_LOCAL", "") or "").lower() in ("1", "on", "true", "yes"),
            max_iterations=int(g("ASSISTANT_MAX_STEPS", "12")),
            max_tool_calls=int(g("ASSISTANT_MAX_ACTIONS", "60")),
            max_run_seconds=float(g("ASSISTANT_MAX_RUN_SECONDS", "1800")),
            max_same_failure=int(g("ASSISTANT_MAX_RETRIES", "2")),
        )
