"""Find private details in text before it leaves the computer, without a model call.

Kinds found: payment card numbers (checked with the Luhn sum, so random digit runs are not flagged), email addresses,
phone numbers, IBANs (checked with their mod-97 sum), US social security numbers and API keys. Each finding keeps only a
masked preview (last four characters), so a scan report never repeats the secret itself.
"""

from __future__ import annotations

import re
from typing import Any

CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w+])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)|(?<!\w)\+\d{1,3}[ .-]?\d{2,4}[ .-]?\d{3,4}[ .-]?\d{3,4}(?!\d)")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")
SSN = re.compile(r"(?<!\d)(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?!\d)")
KEY = re.compile(r"\b(?:gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_\-]{20,}|AIza[0-9A-Za-z_\-]{30,}|ghp_[A-Za-z0-9]{30,})")

PRIVACY_KEY = "privacy_mode"


def privacy_on(db: Any) -> bool:
    """Privacy Mode: Atlas keeps nothing new about you and nothing leaves the computer (see Engine.set_privacy)."""
    try:
        return bool(db.get_kv(PRIVACY_KEY, False))
    except Exception:  # noqa: BLE001 - no database (tests, tools used alone) means the mode is off
        return False


LABEL = {"card": "payment card number", "email": "email address", "phone": "phone number", "iban": "bank account (IBAN)",
         "ssn": "US social security number", "key": "API key"}


def luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def iban_ok(raw: str) -> bool:
    s = raw.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


def _mask(s: str) -> str:
    keep = re.sub(r"\W", "", s)[-4:]
    return "…" + keep


def scan(text: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    taken: list[tuple[int, int]] = []

    def add(kind: str, m: re.Match[str]) -> None:
        a, b = m.span()
        if any(a < y and x < b for x, y in taken):
            return
        taken.append((a, b))
        found.append({"kind": kind, "what": LABEL[kind], "start": a, "end": b, "preview": _mask(m.group())})

    for m in KEY.finditer(text):
        add("key", m)
    for m in CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn(digits):
            add("card", m)
    for m in IBAN.finditer(text):
        if iban_ok(m.group()):
            add("iban", m)
    for m in SSN.finditer(text):
        add("ssn", m)
    for m in EMAIL.finditer(text):
        add("email", m)
    for m in PHONE.finditer(text):
        add("phone", m)
    found.sort(key=lambda f: f["start"])
    return found


def redact(text: str, kinds: set[str] | None = None) -> tuple[str, list[dict[str, Any]]]:
    hits = [f for f in scan(text) if kinds is None or f["kind"] in kinds]
    out = text
    for f in sorted(hits, key=lambda f: -f["start"]):
        out = out[:f["start"]] + f"[{f['what'].upper()} REMOVED]" + out[f["end"]:]
    return out, hits


def summary(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "No private details found (cards, bank accounts, ID numbers, emails, phone numbers, keys)."
    counts: dict[str, int] = {}
    for h in hits:
        counts[h["what"]] = counts.get(h["what"], 0) + 1
    return "Found " + ", ".join(f"{n} {w}{'s' if n > 1 else ''}" for w, n in counts.items()) + "."
