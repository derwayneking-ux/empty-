"""Scoring for the public benchmark samples in tests/benchmarks (idea A147): GSM8K maths word problems answered by
Atlas itself (with its calculator), and Berkeley Function-Calling Leaderboard questions answered by a brain directly
with the benchmark's own function definitions. The same samples and the same scoring for every brain, so brains can
be compared fairly inside Atlas. They are small samples: not official benchmark scores.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent.parent / "tests" / "benchmarks"


def load(name: str, folder: Path = HERE) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (folder / name).read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- GSM8K
def last_number(text: str) -> str | None:
    """The final number in a reply ("... so she makes $18." -> "18"), without thousands separators."""
    found = re.findall(r"-?\d[\d,]*(?:\.\d+)?", (text or "").replace("\u2212", "-"))
    if not found:
        return None
    n = found[-1].replace(",", "")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n


def gsm_correct(reply: str, gold: str) -> bool:
    got = last_number(reply)
    try:
        return got is not None and abs(float(got) - float(gold)) < 1e-6
    except ValueError:
        return False


GSM_ASK = ("{q}\n\nWork it out (use the calculator for the arithmetic) and end your reply with the line "
           "'ANSWER: <number>'.")


def gsm_reply_number(reply: str) -> str:
    m = re.search(r"ANSWER:\s*\$?\s*(-?[\d,]*\.?\d+)", reply or "", re.I)
    return m.group(1) if m else reply


# ---------------------------------------------------------------- BFCL (simple)
def _fix(schema: Any) -> Any:
    """BFCL writes Python-style types ("dict", "float", "tuple", "any"): turn them into JSON Schema."""
    if isinstance(schema, dict):
        out = {k: _fix(v) for k, v in schema.items()}
        t = out.get("type")
        if t == "dict":
            out["type"] = "object"
        elif t == "float":
            out["type"] = "number"
        elif t == "tuple":
            out["type"] = "array"
        elif t == "any":
            out.pop("type")
        return out
    if isinstance(schema, list):
        return [_fix(x) for x in schema]
    return schema


def tool_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:64]


def bfcl_tools(functions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The benchmark's functions as tool specs (dots are not allowed in tool names) and the way back to their names."""
    specs, names = [], {}
    for f in functions:
        safe = tool_name(f["name"])
        names[safe] = f["name"]
        specs.append({"name": safe, "description": f.get("description", ""), "parameters": _fix(f["parameters"])})
    return specs, names


def _same(got: Any, allowed: Any) -> bool:
    if isinstance(allowed, str) and isinstance(got, str):
        return got.strip().lower() == allowed.strip().lower()
    if isinstance(allowed, bool) or isinstance(got, bool):
        return got is allowed
    if isinstance(allowed, (int, float)) and isinstance(got, (int, float)):
        return abs(float(got) - float(allowed)) < 1e-9
    if isinstance(allowed, (int, float)) and isinstance(got, str):
        try:
            return abs(float(got) - float(allowed)) < 1e-9
        except ValueError:
            return False
    if isinstance(allowed, list) and isinstance(got, (list, tuple)):
        return len(allowed) == len(got) and all(_same(g, a) for g, a in zip(got, allowed))
    if isinstance(allowed, dict) and isinstance(got, dict):
        return set(allowed) == set(got) and all(_same(got[k], allowed[k]) for k in allowed)
    return got == allowed


def bfcl_correct(name: str, args: dict[str, Any], ground_truth: list[dict[str, Any]]) -> tuple[bool, str]:
    """BFCL's AST check, simplified: the right function; every parameter's value is one of the allowed ones; a
    parameter whose allowed values include "" may be left out; no parameter that is not in the answer key."""
    for option in ground_truth:
        (want, params), = option.items()
        if name != want:
            continue
        extra = [k for k in args if k not in params]
        if extra:
            return False, f"unexpected parameter {extra[0]}"
        for p, allowed in params.items():
            if p not in args:
                if "" not in allowed:
                    return False, f"missing {p}"
                continue
            if not any(_same(args[p], a) for a in allowed if a != "" or args[p] == ""):
                return False, f"{p}={json.dumps(args[p])[:60]}"
        return True, "right call"
    return False, f"called {name or 'nothing'}"
