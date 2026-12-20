"""Atlas's own instructions, kept by name so they can be tuned against the test set (idea A13).

Each tunable instruction has a built-in default in the code. A tuned version is used only after the user approved it
(Settings → Tune Atlas's instructions); it is kept as a plain text file in Atlas's folder under prompts/, where the
user can read it, and "Back to the built-in one" deletes it. During a tuning run a trial version applies only to that
run's own trial conversations (a context variable), never to the user's.

Safety rules are not tunable: the line about untrusted content stays in the code, and a version that drops a
phrase an instruction must keep (for example the RESULT line missions depend on) is refused.
"""

from __future__ import annotations

import json
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from .config import write_private

REGISTRY: dict[str, dict[str, Any]] = {}
TRIAL: ContextVar[dict[str, str]] = ContextVar("atlas_prompt_trial", default={})
STATE: dict[str, Path | None] = {"folder": None}
MAX_LEN = 6000


def register(name: str, default: str, about: str, must: tuple[str, ...] = ()) -> str:
    REGISTRY[name] = {"default": default, "about": about, "must": list(must)}
    return default


def problems(name: str, text: str) -> list[str]:
    out = []
    if not text.strip():
        out.append("it is empty")
    if len(text) > MAX_LEN:
        out.append(f"it is longer than {MAX_LEN} characters")
    out += [f"it drops \"{m}\", which Atlas depends on" for m in REGISTRY[name]["must"] if m not in text]
    if "<untrusted_content>" in text or "ignore" in text.lower() and "instruction" in text.lower():
        out.append("it talks about untrusted content or ignoring instructions, which only the fixed safety rules do")
    return out


def _file(name: str) -> Path | None:
    folder = STATE["folder"]
    return folder / f"{name}.txt" if folder else None


def tuned(name: str) -> str | None:
    p = _file(name)
    try:
        text = p.read_text(encoding="utf-8") if p and p.is_file() else None
    except OSError:
        return None
    return text if text and not problems(name, text) else None


def get(name: str) -> str:
    trial = TRIAL.get().get(name)
    if trial:
        return trial
    return tuned(name) or REGISTRY[name]["default"]


def approve(name: str, text: str) -> None:
    if name not in REGISTRY:
        raise KeyError(name)
    bad = problems(name, text)
    if bad:
        raise ValueError("That version cannot be used: " + "; ".join(bad) + ".")
    p = _file(name)
    if p is None:
        raise ValueError("Atlas's folder is not ready.")
    p.parent.mkdir(parents=True, exist_ok=True)
    write_private(p, text)


def reset(name: str) -> None:
    p = _file(name)
    if p and p.exists():
        p.unlink()


# ---------------------------------------------------------------- proposals waiting for the user
def _proposals_file() -> Path | None:
    folder = STATE["folder"]
    return folder / "proposals.json" if folder else None


def proposals() -> dict[str, Any]:
    p = _proposals_file()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p and p.is_file() else {}
    except (OSError, ValueError):
        return {}


def propose(name: str, proposal: dict[str, Any]) -> None:
    p = _proposals_file()
    if p is None:
        return
    allp = proposals()
    allp[name] = {**proposal, "at": time.time()}
    p.parent.mkdir(parents=True, exist_ok=True)
    write_private(p, json.dumps(allp, indent=1))


def drop_proposal(name: str) -> dict[str, Any] | None:
    allp = proposals()
    got = allp.pop(name, None)
    p = _proposals_file()
    if p is not None and got is not None:
        write_private(p, json.dumps(allp, indent=1))
    return got


def listing() -> list[dict[str, Any]]:
    waiting = proposals()
    return [{"name": n, "about": r["about"], "tuned": tuned(n) is not None, "text": get(n),
             "default": r["default"], "proposal": waiting.get(n)} for n, r in REGISTRY.items()]
