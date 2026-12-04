"""What exactly went wrong with an AI brain, in one place.

Every provider error is sorted into one kind, so the router knows whether to try another model, shrink the
request, wait, or give up, and so the person sees an honest sentence instead of a raw HTTP error:

- too_large     one request is bigger than this model accepts per minute or per call (Groq 413, context length)
- rate_minute   too many tokens or requests this minute; it frees up within seconds or a minute
- quota_day     the daily (or monthly) allowance or credit is used up; it comes back hours later
- auth          the key is wrong, revoked or not allowed this model
- model_missing the model name is unknown or retired
- outage        the provider is down or overloaded (5xx, 503 over capacity)
- network       no connection, DNS or timeout on our side
- bad_request   the provider rejected the request for another reason
"""

from __future__ import annotations

import re
from dataclasses import dataclass

KINDS = ("too_large", "rate_minute", "quota_day", "auth", "model_missing", "outage", "network", "bad_request")

_TOO_LARGE = re.compile(r"request too large|reduce (?:your )?message size|context[_ ]length|maximum context|too many tokens|"
                        r"prompt is too long|input is too long|exceeds? the (?:model'?s? )?(?:context|maximum)", re.I)
_DAY = re.compile(r"per day|\(TPD\)|\(RPD\)|daily|insufficient[_ ]quota|quota exceeded|exceeded your current quota|"
                  r"credit|billing|balance|payment required|monthly|free[- ]tier limit|free-models-per-day", re.I)
_MODEL = re.compile(r"model[_ ]not[_ ]found|does not exist|decommissioned|no longer supported|unknown model|not a valid model", re.I)
_WAIT = re.compile(r"try again in\s+(?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*(?:([\d.]+)s)?\s*(?:([\d.]+)ms)?", re.I)
_LIMIT = re.compile(r"Limit\s+(\d+)\s*,\s*(?:Used\s+(\d+)\s*,\s*)?Requested\s+(\d+)", re.I)


@dataclass
class Failure:
    kind: str
    retry_after: float | None = None  # seconds until it should work again, when known
    limit: int | None = None          # the token limit the provider quoted
    requested: int | None = None      # how many tokens we asked for


def wait_seconds(text: str) -> float | None:
    """'Please try again in 9m27.36s' -> 567.36; '2h3m' -> 7380; '450ms' -> 0.45."""
    m = _WAIT.search(text or "")
    if not m or not any(m.groups()):
        return None
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0) + float(ms or 0) / 1000


def classify(status: int | None, text: str, retry_after: float | None = None) -> Failure:
    text = text or ""
    wait = retry_after if retry_after is not None else wait_seconds(text)
    lim = _LIMIT.search(text)
    limit, requested = (int(lim.group(1)), int(lim.group(3))) if lim else (None, None)
    if status is None:
        if re.search(r"network|connect|timed? ?out|unreachable|dns|ssl", text, re.I):
            return Failure("network", wait or 15.0)
        return Failure("outage" if re.search(r"exhausted retries|empty", text, re.I) else "bad_request", wait)
    if status == 413 or _TOO_LARGE.search(text):
        # Groq says "Request too large ... on tokens per minute": the request alone is bigger than the minute budget.
        return Failure("too_large", None, limit, requested)
    if status == 402:
        return Failure("quota_day", wait, limit, requested)
    if status == 429:
        if _DAY.search(text):
            return Failure("quota_day", wait if wait is not None else 3600.0, limit, requested)
        return Failure("rate_minute", wait if wait is not None else 20.0, limit, requested)
    if status in (401, 403):
        if _DAY.search(text):
            return Failure("quota_day", wait, limit, requested)
        return Failure("auth")
    if status == 404 or _MODEL.search(text):
        return Failure("model_missing")
    if status in (408, 504):
        return Failure("network", wait or 15.0)
    if status >= 500:
        return Failure("outage", wait or 60.0)
    return Failure("bad_request")


def explain(kind: str, provider: str, model: str = "", retry_after: float | None = None) -> str:
    """One plain sentence about a failure, for the person (no raw HTTP)."""
    who = f"{provider} ({model})" if model else provider
    when = ""
    if retry_after:
        mins = retry_after / 60
        when = f" It should be available again in about {int(retry_after)} seconds." if retry_after < 90 else \
            f" It should be available again in about {round(mins)} minutes." if mins < 90 else f" It should be available again in about {round(mins / 60, 1)} hours."
    return {
        "too_large": f"The request was too big for {who}'s per-minute allowance, even after trimming it.",
        "rate_minute": f"{who} is busy: this minute's free allowance is used up.{when}",
        "quota_day": f"{who}'s daily free allowance is used up.{when}",
        "auth": f"{who} refused the key. Check it in Settings, AI brains.",
        "model_missing": f"{who} doesn't offer that model any more.",
        "outage": f"{who} is having trouble right now (server error).{when}",
        "network": f"Couldn't reach {provider}. Check the internet connection.",
        "bad_request": f"{who} rejected the request.",
    }.get(kind, f"{who} failed.")
