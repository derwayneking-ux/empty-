"""Phone numbers in one form (E.164, like +18685551234), so the number Atlas shows is the number it dials.

A number typed without a country code is only completed when Atlas knows the country, never guessed: the old
code turned "868-555-1234" into "+8685551234", a different (invalid) international number.
"""

from __future__ import annotations

import re

E164 = re.compile(r"^\+[1-9]\d{6,14}$")

# Country (ISO two letters) -> (calling code, area code that 7-digit local numbers belong to, or "").
# North American Numbering Plan countries share "+1" and have one area code each, so "555 1234" is complete.
COUNTRIES: dict[str, tuple[str, str]] = {
    "TT": ("1", "868"), "JM": ("1", "876"), "BB": ("1", "246"), "BS": ("1", "242"), "GD": ("1", "473"),
    "LC": ("1", "758"), "VC": ("1", "784"), "AG": ("1", "268"), "DM": ("1", "767"), "KN": ("1", "869"),
    "US": ("1", ""), "CA": ("1", ""),
    "GB": ("44", ""), "GY": ("592", ""), "IN": ("91", ""), "VE": ("58", ""), "AU": ("61", ""),
}


class NumberError(ValueError):
    pass


def calling_code(country: str = "", override: str = "") -> tuple[str, str]:
    """The calling code (and local area code) to complete numbers with. A typed override wins over the country."""
    code = re.sub(r"\D", "", override or "")
    if code:
        cc, area = COUNTRIES.get((country or "").upper(), ("", ""))
        return code, area if cc == code else ""
    return COUNTRIES.get((country or "").upper(), ("", ""))


def normalise(number: str, country: str = "", override: str = "") -> str:
    raw = (number or "").strip()
    if not raw:
        raise NumberError("There's no phone number.")
    if re.search(r"[A-Za-z]", raw.replace("ext", "")):
        raise NumberError(f"{raw!r} isn't a phone number.")
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+") or raw.startswith("00"):
        out = "+" + (digits[2:] if raw.startswith("00") else digits)
    else:
        cc, area = calling_code(country, override)
        if not cc:
            raise NumberError("Add the country code to this number (like +1 868 555 1234): Atlas doesn't know which country it is in.")
        if cc == "1":
            if len(digits) == 7 and area:
                out = f"+1{area}{digits}"
            elif len(digits) == 10:
                out = "+1" + digits
            elif len(digits) == 11 and digits.startswith("1"):
                out = "+" + digits
            else:
                raise NumberError(f"{raw!r} doesn't look like a complete number. Numbers here have 7 or 10 digits, like 555 1234 or 868 555 1234.")
        else:
            out = "+" + cc + digits.lstrip("0")
    if not E164.match(out):
        raise NumberError(f"{raw!r} doesn't look like a complete phone number. Include the country code, like +1 868 555 1234.")
    return out


def pretty(e164: str) -> str:
    """+18685551234 -> +1 868 555 1234 (other countries keep the digits in groups of three or four)."""
    if not e164 or not e164.startswith("+"):
        return e164 or ""
    d = e164[1:]
    if d.startswith("1") and len(d) == 11:
        return f"+1 {d[1:4]} {d[4:7]} {d[7:]}"
    return "+" + " ".join(d[i:i + 3] for i in range(0, len(d), 3))


def same(a: str, b: str) -> bool:
    """The same line, ignoring formatting. Last 10 digits decide when one side lacks the country code."""
    da, db = re.sub(r"\D", "", a or ""), re.sub(r"\D", "", b or "")
    if not da or not db:
        return False
    return da == db or (min(len(da), len(db)) >= 7 and da[-10:] == db[-10:] and len(da[-10:]) >= 7 and (da.endswith(db) or db.endswith(da)))
