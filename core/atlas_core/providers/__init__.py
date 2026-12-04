"""Provider registry: maps model roles to configured provider adapters."""

from __future__ import annotations

import asyncio
import inspect
import time
from collections import deque
from typing import Any

from ..config import Settings
from .anthropic_claude import AnthropicProvider
from .base import LLMProvider, LLMResponse, Message, ProviderError, ToolCall, ToolSpec
from .fish_audio import FishAudioTTS
from .openai_chat import OpenAIChatProvider
from .responses import ResponsesProvider
from .scripted import ScriptedProvider

__all__ = [
    "LLMProvider", "LLMResponse", "Message", "ProviderError", "ToolCall", "ToolSpec",
    "AnthropicProvider", "FishAudioTTS", "OpenAIChatProvider", "ResponsesProvider", "ScriptedProvider", "ModelRouter",
    "AllBrainsUnavailable",
]


class NoProviderConfigured(ProviderError):
    pass


COOL_SECONDS = 30.0
WAIT_AT_MOST = 65.0  # a per-minute allowance frees up within a minute: worth waiting for rather than stopping the task
WAIT_TOTAL = 130.0  # longest total wait inside one call; beyond this the task pauses and resumes itself
OUTPUT_RESERVE = 1200  # tokens left free in a request's budget for the answer itself


PRIVACY_NO_LOCAL = ("Privacy Mode is on, so nothing is sent to online brains, and no brain on this computer is set up. "
                    "Set up the local brain (Ollama) in Settings, AI brains, or turn Privacy Mode off.")


class AllBrainsUnavailable(ProviderError):
    """Every configured brain failed or is resting. Carries one plain explanation per brain that was tried."""

    def __init__(self, message: str, kind: str, retry_after: float | None, tried: list[dict[str, Any]]):
        super().__init__(message, status=429 if kind in ("rate_minute", "quota_day") else None, kind=kind, retry_after=retry_after)
        self.kind = kind
        self.retry_after = retry_after
        self.tried = tried


class ModelRouter:
    """Resolves a role (fast/reasoning/coding/vision) to (adapter, model id), and runs a call with fallback.

    One failure path for every model call in Atlas:
    - each error is sorted into a kind (see providers/failures.py);
    - a model that is busy or out of its allowance rests until the time the provider gave, and is skipped without a
      call meanwhile; a refused key rests the whole provider; a retired model is dropped for the session;
    - the next candidate is another model on the same provider (on Groq every model has its own free allowance),
      then the next provider, then a local model when one is set up;
    - every request is trimmed to fit the brain's per-request budget before it is sent (context.fit), and when a
      provider still says "too large" the limit it quoted is learned and the request is trimmed again;
    - on Groq the tokens sent in the last minute are counted per model, so Atlas moves to another model before it
      trips the minute limit instead of after;
    - the whole conversation goes to whichever brain answers, so nothing is lost when switching.
    Every call is logged (provider, model, tokens, time, outcome, kind) for the Brains panel."""

    def __init__(self, settings: Settings, override: LLMProvider | None = None, clock: Any = time.monotonic, sleep: Any = None):
        self.settings = settings
        self.override = override
        self.clock = clock
        self.sleep = sleep or asyncio.sleep
        self._adapters: dict[str, LLMProvider] = {}
        self._cool_until: dict[str, float] = {}  # "provider" or "provider:model" -> when it may be tried again
        self._cool_kind: dict[str, str] = {}
        self._dead: set[str] = set()  # "provider:model" that the provider says doesn't exist
        self.local_only = False  # Privacy Mode: only brains running on this computer (Ollama) are used
        self._budget: dict[str, int] = {}  # learned per-request token limits
        self._tpm: dict[str, int] = {}  # each model's real tokens-a-minute allowance, from the provider's own headers
        self._sent: dict[str, deque] = {}  # "provider:model" -> (time, tokens) in the last minute
        self._discovered: dict[str, set[str] | None] = {}
        self.calls: deque[dict[str, Any]] = deque(maxlen=200)
        self.totals: dict[str, dict[str, Any]] = {}
        if override is None and settings.test_provider:
            self.override = ScriptedProvider()

    def adapter(self, name: str) -> LLMProvider:
        if name not in self._adapters:
            cfg = self.settings.providers[name]
            if cfg.kind == "anthropic":
                self._adapters[name] = AnthropicProvider(cfg.name, cfg.base_url, cfg.api_key or "")
            elif cfg.kind == "responses":
                self._adapters[name] = ResponsesProvider(cfg.name, cfg.base_url, cfg.api_key or "")
            else:
                self._adapters[name] = OpenAIChatProvider(cfg.name, cfg.base_url, cfg.api_key or "",
                                                          timeout=180.0 if cfg.local else 60.0)
        return self._adapters[name]

    def forget(self, name: str) -> None:
        """Drop a cached adapter so the next call uses the provider's current key (and give it a fresh start)."""
        self._adapters.pop(name, None)
        for k in [k for k in self._cool_until if k == name or k.startswith(name + ":")]:
            self._cool_until.pop(k, None)
        self._dead = {d for d in self._dead if not d.startswith(name + ":")}

    def resolve(self, role: str, strict: bool = False) -> tuple[LLMProvider, str]:
        if self.override is not None:
            return self.override, f"{getattr(self.override, 'name', 'override')}:{role}"
        found = self.settings.provider_for(role, strict=strict)
        if not found and strict:
            raise NoProviderConfigured(
                f"No model is configured for the '{role}' role. Set GROQ_MODEL_VISION, OPENROUTER_MODEL_VISION "
                "or another provider's *_MODEL_VISION to a model that accepts images."
            )
        if not found:
            raise NoProviderConfigured(
                "No language model is configured. Open Atlas and paste a key on the welcome screen, or set "
                "GROQ_API_KEY, ANTHROPIC_API_KEY, OPENROUTER_API_KEY, LLMGATEWAY_API_KEY, BAZAARLINK_API_KEY or "
                "META_API_KEY (see .env.example)."
            )
        cfg, model = found
        return self.adapter(cfg.name), model

    # ------------------------------------------------------------------ candidates and state
    def _resting(self, name: str, model: str) -> float:
        """Seconds until this brain may be tried again (0 = ready)."""
        now = self.clock()
        return max(self._cool_until.get(name, 0.0), self._cool_until.get(f"{name}:{model}", 0.0)) - now

    def candidates(self, role: str, strict: bool = False) -> list[tuple[str, LLMProvider, str]]:
        """Every configured (name, adapter, model) that can serve `role`, preferred first, resting ones last.

        After the role's own model come the provider's other models (Groq gives each model its own allowance),
        then other providers, then a local model."""
        if self.override is not None:
            return [(getattr(self.override, "name", "override"), self.override, f"{getattr(self.override, 'name', 'override')}:{role}")]
        preferred = self.settings.role_provider.get(role)
        names = ([preferred] if preferred else []) + [n for n in self.settings.providers if n != preferred]
        names.sort(key=lambda n: bool(self.settings.providers[n].local) if n in self.settings.providers else True)  # local last
        if self.local_only:
            names = [n for n in names if n in self.settings.providers and self.settings.providers[n].local]
        out: list[tuple[str, LLMProvider, str]] = []
        seen: set[str] = set()
        for name in names:
            cfg = self.settings.providers.get(name)
            if not cfg or not cfg.configured:
                continue
            first = cfg.models.get(role) if strict else (cfg.models.get(role) or cfg.models.get("reasoning"))
            models = [first] if first else []
            if not strict and (first or not cfg.models):
                known = self._discovered.get(name)
                models += [m for m in cfg.fallbacks if known is None or m in known]
            for model in models:
                key = f"{name}:{model}"
                if not model or key in seen or key in self._dead:
                    continue
                seen.add(key)
                out.append((name, self.adapter(name), model))
        return sorted(out, key=lambda c: self._resting(c[0], c[2]) > 0)  # stable: order kept within each half

    def _rest(self, name: str, model: str | None, seconds: float, kind: str) -> None:
        key = f"{name}:{model}" if model else name
        self._cool_until[key] = max(self._cool_until.get(key, 0.0), self.clock() + max(1.0, seconds))
        self._cool_kind[key] = kind

    def budget_for(self, name: str, model: str) -> int | None:
        learned = self._budget.get(f"{name}:{model}")
        cfg = self.settings.providers.get(name)
        # The provider's own figure for this model beats the configured guess (Groq gives some models 30,000 a minute).
        configured = self._tpm.get(f"{name}:{model}") or (cfg.request_budget if cfg else None)
        vals = [v for v in (learned, configured) if v]
        return min(vals) if vals else None

    def _room_in(self, key: str, excess: int) -> float:
        """Seconds until `excess` tokens have left this model's one-minute window."""
        now = self.clock()
        freed = 0
        for t, n in self._sent.get(key) or ():
            freed += n
            if freed >= excess:
                return max(1.0, 60.0 - (now - t))
        return 60.0

    def _sent_last_minute(self, key: str) -> int:
        q = self._sent.get(key)
        if not q:
            return 0
        now = self.clock()
        while q and now - q[0][0] >= 60.0:
            q.popleft()
        return sum(n for _, n in q)

    async def _discover(self, name: str) -> None:
        """Ask the provider once which models exist, so fallbacks that don't exist are never called."""
        if name in self._discovered:
            return
        self._discovered[name] = None
        lister = getattr(self.adapter(name), "list_models", None)
        if lister is None:
            return
        try:
            ids = await asyncio.wait_for(lister(), timeout=10)
            self._discovered[name] = set(ids) if ids else None
        except Exception:  # noqa: BLE001 - discovery is a nicety; without it every fallback is simply tried
            self._discovered[name] = None

    # ------------------------------------------------------------------ the call
    async def complete(self, role: str, messages: list[Message], *, strict: bool = False, purpose: str = "",
                       on_text: Any = None, focus: str = "", on_wait: Any = None, prefer_not: str | None = None,
                       max_wait: float | None = None, **kw: Any) -> LLMResponse:
        """One model call for `role`, with trimming, pacing and fallback across models and providers."""
        if self.override is None and self.local_only and not self.candidates(role, strict):
            raise AllBrainsUnavailable(PRIVACY_NO_LOCAL, "privacy", None, [])
        if self.override is None and not self.candidates(role, strict):
            self.resolve(role, strict=strict)  # raises the helpful NoProviderConfigured message
        tried: list[dict[str, Any]] = []
        waited = 0.0
        for _round in range(8):
            cands = self.candidates(role, strict)
            if self.override is None and len(cands) > 1:
                for name in {c[0] for c in cands}:
                    if self.settings.providers[name].fallbacks:
                        await self._discover(name)
                cands = self.candidates(role, strict)
            if prefer_not:
                # A second opinion: ask a different provider first (Atlas Council); the same one only if no other answers.
                cands = sorted(cands, key=lambda c: c[0] == prefer_not)
            resp = await self._attempt(cands, role, messages, purpose, on_text, focus, kw, tried)
            if resp is not None:
                return resp
            # Nothing answered. If the soonest brain is back within a short wait, wait once and go again.
            # Only per-minute limits are worth waiting for here: the provider said when they free up. An outage or a
            # spent daily allowance pauses the task instead (the engine resumes it later by itself).
            waits = [self._resting(n, m) for n, _, m in cands
                     if (self._cool_kind.get(f"{n}:{m}") or self._cool_kind.get(n)) == "rate_minute"]
            soonest = min(waits, default=0.0)
            budget = WAIT_TOTAL if max_wait is None else max_wait  # the caller may have something better to do than wait
            if 0 < soonest <= WAIT_AT_MOST and waited + soonest <= budget:
                if on_wait is not None:
                    on_wait(soonest, tried[-1]["kind"] if tried else "rate_minute")
                await self.sleep(soonest + 0.2)
                waited += soonest + 0.2
                continue
            break
        raise self._exhausted(role, strict, tried)

    async def complete_on(self, name: str, model: str, role: str, messages: list[Message], *, purpose: str = "",
                          **kw: Any) -> tuple[LLMResponse | None, list[dict[str, Any]]]:
        """One call pinned to one brain, with the usual trimming, pacing and logging but no fallback.

        For the council, where each seat must really be a different brain: if this brain is resting or fails, the
        seat is left empty (None) rather than quietly answered by another brain. Returns (response, what was tried)."""
        tried: list[dict[str, Any]] = []
        resp = await self._attempt([(name, self.adapter(name), model)], role, messages, purpose, None, "", kw, tried)
        return resp, tried

    async def _attempt(self, cands: list[tuple[str, LLMProvider, str]], role: str, messages: list[Message], purpose: str,
                       on_text: Any, focus: str, kw: dict[str, Any], tried: list[dict[str, Any]]) -> LLMResponse | None:
        from ..context import estimate_tokens, fit

        tools = kw.get("tools")
        for name, adapter, model in cands:
            key = f"{name}:{model}"
            if self.override is None and self._resting(name, model) > 0:
                continue
            for shrink_try in range(2):
                send = messages
                budget = self.budget_for(name, model) if self.override is None else None
                trimmed: dict[str, Any] | None = None
                if budget:
                    target = max(1500, int(budget * 0.85) - OUTPUT_RESERVE)
                    send, trimmed = fit(messages, tools, target, focus)
                    need = trimmed["after"]
                    used = self._sent_last_minute(key)
                    if used and used + need + OUTPUT_RESERVE > budget:
                        # This model's minute is nearly spent: try another first, come back when it frees up.
                        free_in = self._room_in(key, used + need + OUTPUT_RESERVE - budget)
                        self._rest(name, model, free_in, "rate_minute")
                        tried.append({"provider": name, "model": model, "kind": "rate_minute", "retry_after": free_in, "skipped": True})
                        break
                call_kw = dict(kw)
                if on_text is not None and "on_text" in inspect.signature(adapter.complete).parameters:
                    call_kw["on_text"] = on_text
                started = self.clock()
                try:
                    resp = await adapter.complete(send, model=model, **call_kw)
                except ProviderError as exc:
                    kind = getattr(exc, "kind", "bad_request")
                    self._log(name, model, role, purpose, started, None, str(exc), exc.status, kind=kind, trimmed=trimmed)
                    tried.append({"provider": name, "model": model, "kind": kind, "retry_after": exc.retry_after, "error": str(exc)[:300]})
                    if kind == "too_large":
                        cur = self.budget_for(name, model) or estimate_tokens(send, tools) + OUTPUT_RESERVE
                        self._budget[key] = max(2000, min(exc.limit or cur, int(cur * 0.7)) if exc.limit else int(cur * 0.6))
                        if shrink_try == 0:
                            continue  # trim harder and ask the same brain again
                    elif kind == "rate_minute":
                        self._rest(name, model, min(exc.retry_after or COOL_SECONDS, 120.0), kind)
                        if exc.limit and exc.limit >= 1000 and "token" in str(exc).lower():
                            # The provider told us this model's real tokens-a-minute limit: pace by it from now on.
                            self._budget[key] = min(self._budget.get(key) or exc.limit, exc.limit)
                    elif kind == "quota_day":
                        self._rest(name, model, min(exc.retry_after or 3600.0, 24 * 3600.0), kind)
                    elif kind == "auth":
                        self._rest(name, None, 3600.0, kind)
                    elif kind == "model_missing":
                        self._dead.add(key)
                    elif kind == "outage":
                        self._rest(name, model, min(exc.retry_after or 60.0, 300.0), kind)
                    elif kind == "network":
                        self._rest(name, None, 15.0, kind)
                    break
                self._cool_until.pop(key, None)
                rl = resp.usage or {}
                if isinstance(rl.get("limit_tokens_per_minute"), int) and rl["limit_tokens_per_minute"] >= 1000:
                    self._tpm[key] = rl["limit_tokens_per_minute"]
                if isinstance(rl.get("remaining_tokens"), int) and rl["remaining_tokens"] < 2500 and rl.get("tokens_reset_ms"):
                    # The provider says this model's minute is nearly spent: use another brain until it refills.
                    self._rest(name, model, rl["tokens_reset_ms"] / 1000, "rate_minute")
                if budget:
                    self._sent.setdefault(key, deque()).append((self.clock(), (resp.usage or {}).get("prompt_tokens") or (trimmed or {}).get("after", 0)))
                self._log(name, resp.model or model, role, purpose, started, resp.usage, None, None,
                          fell_back=bool(tried), trimmed=trimmed)
                if tried:
                    resp.usage = {**(resp.usage or {}), "fell_back_from": [f"{t['provider']}:{t['model']} ({t['kind']})" for t in tried]}
                return resp
        return None

    def _exhausted(self, role: str, strict: bool, tried: list[dict[str, Any]]) -> AllBrainsUnavailable:
        from .failures import explain

        cands = self.candidates(role, strict) if self.override is None else []
        waits = [w for w in (self._resting(n, m) for n, _, m in cands) if w > 0]
        soonest = min(waits) if waits else None
        kinds = [t["kind"] for t in tried] or [self._cool_kind.get(f"{n}:{m}") or self._cool_kind.get(n) or "rate_minute" for n, _, m in cands]
        order = ("quota_day", "rate_minute", "auth", "outage", "network", "too_large", "model_missing", "bad_request")
        kind = next((k for k in order if k in kinds), "bad_request")
        lines, seen = [], set()
        for t in tried or [{"provider": n, "model": m, "kind": self._cool_kind.get(f"{n}:{m}") or self._cool_kind.get(n) or "rate_minute",
                            "retry_after": self._resting(n, m)} for n, _, m in cands]:
            k = (t["provider"], t["model"])
            if k in seen:
                continue
            seen.add(k)
            lines.append(explain(t["kind"], t["provider"], t["model"], self._resting(t["provider"], t["model"]) or t.get("retry_after")))
        others = [n for n, c in self.settings.providers.items() if not c.configured and not c.local]
        hint = ""
        if len({c[0] for c in cands}) <= 1 and kind in ("quota_day", "rate_minute"):
            hint = (" Only one AI provider has a key, so there was nothing else to switch to. A second free key "
                    "(for example OpenRouter or Gemini in Settings, AI brains) or a local Ollama model would keep Atlas going.")
        detail = next((t["error"] for t in reversed(tried) if t.get("error")), "")
        msg = "No AI brain could answer right now. " + " ".join(lines) + hint + (f" (Details: {detail})" if detail else "")
        return AllBrainsUnavailable(msg, kind, soonest, tried)

    def _log(self, name: str, model: str, role: str, purpose: str, started: float, usage: dict[str, Any] | None,
             error: str | None, status: int | None, fell_back: bool = False, kind: str | None = None,
             trimmed: dict[str, Any] | None = None) -> None:
        usage = usage or {}
        tin = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        tout = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        entry = {"at": time.time(), "provider": name, "model": model, "role": role, "purpose": purpose,
                 "ms": int((self.clock() - started) * 1000), "tokens_in": tin, "tokens_out": tout,
                 "ok": error is None, "status": status, "error": (error or "")[:200], "fell_back": fell_back, "kind": kind,
                 "trimmed": bool(trimmed and trimmed.get("trimmed")),
                 "tokens_est": (trimmed or {}).get("after")}
        self.calls.append(entry)
        t = self.totals.setdefault(name, {"calls": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0, "ms": 0})
        t["calls"] += 1
        t["failed"] += 0 if error is None else 1
        t["tokens_in"] += tin
        t["tokens_out"] += tout
        t["ms"] += entry["ms"]

    async def transcribe(self, audio: bytes, filename: str) -> str:
        """Speech to text on Groq Whisper, falling back from the chosen model to the other Whisper model.

        Each Whisper model has its own allowance (20 requests a minute, 2,000 a day, 7,200 audio seconds an hour), so a
        busy one rests and the other is used. When both are resting, the error says which limit and for how long."""
        from .failures import explain

        if self.local_only:
            raise AllBrainsUnavailable("Privacy Mode is on, so speech isn't sent to Groq to be turned into text. "
                                       "Type instead, or turn Privacy Mode off in Settings.", "privacy", None, [])
        groq = self.settings.providers.get("groq")
        if not groq or not groq.configured:
            raise AllBrainsUnavailable("Speech-to-text needs a Groq key (Settings, AI brains). Typing still works.",
                                       "auth", None, [])
        adapter = self.adapter("groq")
        models = list(dict.fromkeys([self.settings.stt_model, "whisper-large-v3-turbo", "whisper-large-v3"]))
        tried: list[dict[str, Any]] = []
        for model in models:
            if self._resting("groq", model) > 0 or f"groq:{model}" in self._dead:
                continue
            started = self.clock()
            try:
                text = await adapter.transcribe(audio, filename, model, getattr(self.settings, "stt_language", ""))  # type: ignore[attr-defined]
            except ProviderError as exc:
                kind = getattr(exc, "kind", "bad_request")
                self._log("groq", model, "stt", "speech to text", started, None, str(exc), exc.status, kind=kind)
                tried.append({"provider": "groq", "model": model, "kind": kind, "retry_after": exc.retry_after, "error": str(exc)[:300]})
                if kind == "model_missing":
                    self._dead.add(f"groq:{model}")
                elif kind == "auth":
                    self._rest("groq", None, 3600.0, kind)
                    break
                elif kind in ("rate_minute", "quota_day", "outage", "network"):
                    default = {"rate_minute": COOL_SECONDS, "quota_day": 3600.0, "outage": 60.0, "network": 15.0}[kind]
                    self._rest("groq", model, min(exc.retry_after or default, 24 * 3600.0), kind)
                elif kind == "bad_request":
                    break  # the audio itself was refused; another model won't help
                continue
            self._log("groq", model, "stt", "speech to text", started, None, None, None)
            return text
        if not tried:
            soon = min((self._resting("groq", m) for m in models), default=0.0)
            kind = self._cool_kind.get(f"groq:{models[0]}") or self._cool_kind.get("groq") or "rate_minute"
            tried = [{"provider": "groq", "model": models[0], "kind": kind, "retry_after": soon}]
        last = tried[-1]
        msg = "Couldn't turn your speech into text. " + explain(last["kind"], "groq", last["model"], last.get("retry_after"))
        if last["kind"] == "bad_request":
            msg = "Groq couldn't read that recording (it may be empty, too short or an unsupported format). Try again."
        raise AllBrainsUnavailable(msg + " Typing still works.", last["kind"], last.get("retry_after"), tried)

    def usage(self) -> dict[str, Any]:
        now = self.clock()
        return {"calls": list(self.calls)[-50:][::-1], "totals": self.totals,
                "cooling": {n: round(t - now) for n, t in self._cool_until.items() if t > now},
                "cooling_why": {n: self._cool_kind.get(n, "") for n, t in self._cool_until.items() if t > now},
                "retired": sorted(self._dead)}

    def status(self) -> dict:
        out = {}
        for name, cfg in self.settings.providers.items():
            out[name] = {"configured": cfg.configured, "kind": cfg.kind, "base_url": cfg.base_url, "models": cfg.models}
        return out

    async def aclose(self) -> None:
        for a in self._adapters.values():
            close = getattr(a, "aclose", None)
            if close:
                await close()
