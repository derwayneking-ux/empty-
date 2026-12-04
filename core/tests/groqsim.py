"""SIMULATED Groq server for reproducing limit failures without a key or network.

It speaks the OpenAI-compatible /chat/completions protocol through httpx.MockTransport, so the real
OpenAIChatProvider adapter, router and engine code all run unchanged. It enforces Groq's documented per-model
limits (console.groq.com/docs/rate-limits, read 2026-11-26: openai/gpt-oss-120b and openai/gpt-oss-20b are
8K tokens per minute and 200K tokens per day) and answers with Groq's error wording:

- a single request bigger than the minute budget gets HTTP 413 "Request too large ... (TPM)";
- going over the minute budget gets HTTP 429 "... tokens per minute (TPM) ... Please try again in Xs";
- going over the day budget gets HTTP 429 "... tokens per day (TPD) ... Please try again in 9m27.4s".

Token counts are estimated as len(json body) / 4, close to what Groq's tokenizer gives for English and JSON.
The "model" itself is a policy function supplied by the test: it sees the request and returns a reply.
Everything here is a simulation: it proves how Atlas handles these answers, not what Groq does today.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx


@dataclass
class Limits:
    tpm: int = 8000
    tpd: int = 200_000


@dataclass
class GroqSim:
    policy: Callable[[dict[str, Any]], dict[str, Any]]
    limits: dict[str, Limits] = field(default_factory=lambda: {
        "openai/gpt-oss-120b": Limits(), "openai/gpt-oss-20b": Limits(), "qwen/qwen3-32b": Limits(6000, 500_000),
    })
    clock: Callable[[], float] = time.monotonic
    used_day: dict[str, int] = field(default_factory=dict)
    window: dict[str, list[tuple[float, int]]] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)  # every request seen: model, tokens, status

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    @staticmethod
    def tokens(body: dict[str, Any]) -> int:
        return len(json.dumps(body)) // 4

    def _err(self, status: int, message: str, retry_after: float | None = None) -> httpx.Response:
        headers = {"retry-after": str(int(retry_after + 0.999))} if retry_after is not None else {}
        return httpx.Response(status, headers=headers, json={"error": {"message": message, "type": "tokens", "code": "rate_limit_exceeded"}})

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": m, "object": "model", "active": True} for m in self.limits]})
        body = json.loads(request.content or b"{}")
        model = body.get("model", "")
        need = self.tokens(body)
        rec = {"model": model, "tokens": need, "status": 200, "messages": len(body.get("messages", []))}
        self.requests.append(rec)
        lim = self.limits.get(model)
        if lim is None:
            rec["status"] = 404
            return httpx.Response(404, json={"error": {"message": f"The model `{model}` does not exist or you do not have access to it.",
                                                       "type": "invalid_request_error", "code": "model_not_found"}})
        org = "in organization `org_sim` service tier `on_demand`"
        if need > lim.tpm:
            rec["status"] = 413
            return self._err(413, f"Request too large for model `{model}` {org} on tokens per minute (TPM): Limit {lim.tpm}, "
                                  f"Requested {need}, please reduce your message size and try again. Need more tokens? Upgrade to "
                                  "Dev Tier today at https://console.groq.com/settings/billing")
        day = self.used_day.get(model, 0)
        if day + need > lim.tpd:
            rec["status"] = 429
            return self._err(429, f"Rate limit reached for model `{model}` {org} on tokens per day (TPD): Limit {lim.tpd}, Used {day}, "
                                  f"Requested {need}. Please try again in 9m27.36s. Need more tokens? Upgrade to Dev Tier today at "
                                  "https://console.groq.com/settings/billing", retry_after=567.36)
        now = self.clock()
        win = [(t, n) for t, n in self.window.get(model, []) if now - t < 60.0]
        used_min = sum(n for _, n in win)
        if used_min + need > lim.tpm:
            wait = 60.0 - (now - win[0][0]) if win else 1.0
            rec["status"] = 429
            return self._err(429, f"Rate limit reached for model `{model}` {org} on tokens per minute (TPM): Limit {lim.tpm}, Used {used_min}, "
                                  f"Requested {need}. Please try again in {wait:.2f}s. Need more tokens? Upgrade to Dev Tier today at "
                                  "https://console.groq.com/settings/billing", retry_after=wait)
        win.append((now, need))
        self.window[model] = win
        self.used_day[model] = day + need
        reply = self.policy(body)
        msg: dict[str, Any] = {"role": "assistant", "content": reply.get("content", "")}
        if reply.get("tool_calls"):
            msg["tool_calls"] = [{"id": f"call_{len(self.requests)}_{i}", "type": "function",
                                  "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(reply["tool_calls"])]
        usage = {"prompt_tokens": need, "completion_tokens": 50}
        if body.get("stream"):
            delta: dict[str, Any] = {"content": msg["content"]}
            if msg.get("tool_calls"):
                delta["tool_calls"] = [{"index": i, **tc} for i, tc in enumerate(msg["tool_calls"])]
            chunks = [{"model": model, "choices": [{"delta": delta}]}, {"model": model, "choices": [], "usage": usage}]
            sse = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse.encode())
        return httpx.Response(200, json={"model": model, "choices": [{"message": msg, "finish_reason": "stop"}], "usage": usage})
