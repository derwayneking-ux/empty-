"""Emergency numbers the call assistant may mention. Atlas never dials them and never claims it has.

Defaults are per country with the source and the date they were checked. ATLAS_EMERGENCY_NUMBERS replaces
the list ("Police=999; Fire=990"), and an unknown country falls back to "the local emergency number".
"""

from __future__ import annotations

import re
from typing import Any

PROFILES: dict[str, dict[str, Any]] = {
    "TT": {
        "country": "Trinidad and Tobago",
        "numbers": [
            {"service": "Police", "number": "999"},
            {"service": "Fire", "number": "990"},
            {"service": "Ambulance", "number": "811"},
            {"service": "ODPM (disaster management)", "number": "511"},
            {"service": "TEMA (Tobago emergency management)", "number": "211"},
        ],
        "source": "Ministry of Health, Emergency Contacts (health.gov.tt, page updated May 2024)",
        "checked": "2026-11-25",
    },
    "US": {"country": "United States", "numbers": [{"service": "Emergency", "number": "911"}], "source": "", "checked": ""},
    "CA": {"country": "Canada", "numbers": [{"service": "Emergency", "number": "911"}], "source": "", "checked": ""},
    "GB": {"country": "United Kingdom", "numbers": [{"service": "Emergency", "number": "999"}], "source": "", "checked": ""},
}

_SPOKEN = ("Police", "Fire", "Ambulance", "Emergency")  # the ones worth saying to a caller in a hurry


def parse_custom(text: str) -> list[dict[str, str]]:
    if re.fullmatch(r"\s*\d{2,6}\s*", text or ""):
        return [{"service": "Emergency", "number": text.strip()}]
    out = []
    for part in re.split(r"[;,\n]+", text or ""):
        m = re.match(r"\s*([^=:]+?)\s*[=:]\s*([\d+ -]{2,20})\s*$", part)
        if m:
            out.append({"service": m.group(1).strip()[:40], "number": re.sub(r"\s+", "", m.group(2))})
    return out


def profile(settings: Any) -> dict[str, Any]:
    country = (getattr(settings, "country", "") or "").upper()
    custom = parse_custom(getattr(settings, "emergency_numbers", "") or "")
    if custom:
        return {"code": country, "country": PROFILES.get(country, {}).get("country", country), "numbers": custom,
                "source": "your settings", "checked": "", "custom": True}
    base = PROFILES.get(country)
    if not base:
        return {"code": country, "country": country, "numbers": [], "source": "", "checked": "", "custom": False}
    return {**base, "code": country, "custom": False}


def spoken(settings: Any) -> str:
    """How the call assistant says it: '999 for police, 990 for fire, or 811 for an ambulance'."""
    nums = [n for n in profile(settings)["numbers"] if n["service"] in _SPOKEN] or profile(settings)["numbers"][:3]
    if not nums:
        return "the local emergency number"
    if len(nums) == 1:
        return nums[0]["number"]
    words = {"Ambulance": "an ambulance"}
    bits = [f"{n['number']} for {words.get(n['service'], n['service'].lower())}" for n in nums]
    return ", ".join(bits[:-1]) + ", or " + bits[-1]
