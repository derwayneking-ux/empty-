"""Atlas Council: several different brains argue a question over a few rounds, then one writes a short verdict.

The idea comes from brainstorm-mcp (MIT, Pranab Sarkar): one model gives one confident answer with no sign of
where it is unsure; when several disagree, the disagreement is the signal. This is a fresh version built on Atlas's
own router, so it uses the brains already set up (free Groq models, OpenRouter, Gemini, a local Ollama model) and
keeps their pacing, trimming and call log. Nothing extra is installed and no paid service is used.

What is kept from the original, and what changed:
- kept: parallel answers in each round; later rounds see every earlier answer; one seat failing doesn't stop the
  debate; three styles (freeform, red team, Socratic); the verdict has exactly three parts (Recommendation, Key
  tradeoffs, Strongest disagreement, which must not be watered down to "both have merit").
- changed: each seat is pinned to its own brain and is never quietly answered by another one, so "three brains
  agreed" really means three brains. The result says plainly when seats share a provider, or when fewer than two
  brains answered, because then it is not a real second opinion.
- changed: answers are kept short and rounds default to 2, so a debate fits the free per-minute allowances.
- dropped: the cost table of paid models, hosted/CLI modes and API keys in config files.

Read-only: nothing is sent anywhere except to the brains Atlas already uses.
"""

from __future__ import annotations

import asyncio
from typing import Any

from .providers.base import Message

STYLES = ("freeform", "redteam", "socratic")
MAX_SEATS = 4
MAX_ROUNDS = 3
HISTORY_CHARS = 6000  # all earlier answers together, so a later round stays within a free per-minute allowance
CONTEXT_CHARS = 6000
WORDS = 220  # asked-for length of each answer

_ROUND1 = {
    "freeform": "You are one of several AI brains in a short debate. Give your best, specific answer to the question.",
    "redteam": ("You are one of several AI brains in an adversarial review. Find the flaws, risks and weak assumptions "
                "in the proposal or question. Be specific: name failure cases and what would break first. Do not be "
                "agreeable; your value is finding problems the others miss."),
    "socratic": ("You are one of several AI brains in a Socratic dialogue. Ask the probing questions that expose hidden "
                 "assumptions and gaps, and where you take a position, defend it against the strongest objection."),
}
_ROUND_N = {
    "freeform": "Build on the best ideas, challenge weak reasoning, and say exactly what you agree and disagree with and why.",
    "redteam": "Attack the strongest arguments from the last round. If others found real flaws, say so and dig deeper.",
    "socratic": "Ask deeper questions based on the last round and push toward first principles.",
}
_VERDICT = ("You are the judge of a short debate between AI brains. Write exactly these three sections, in plain words "
            "a busy person can read in 30 seconds:\n\n"
            "## Recommendation\nOne clear, opinionated recommendation (2-3 sentences).\n\n"
            "## Key tradeoffs\n2-3 bullet points.\n\n"
            "## Strongest disagreement\nThe single most important point the brains still disagree on, with each "
            "side's best argument. Do NOT water it down into 'both have merit'. If they truly agreed, say so and "
            "name the assumption they all share that could be wrong.")
_VERDICT_STYLE = {
    "freeform": "",
    "redteam": "\n\nSay which criticisms were real and which were overblown; the recommendation must deal with the real risks.",
    "socratic": "\n\nSay which questions exposed real gaps and which were answered.",
}


def seats(router: Any, n: int = 3, role: str = "reasoning") -> list[tuple[str, str]]:
    """Up to n different brains that are ready now, spread over providers first (Groq, then OpenRouter, ...), then
    over models within a provider (each Groq model has its own free allowance)."""
    if getattr(router, "override", None) is not None:
        return []
    ready = [(name, model) for name, _a, model in router.candidates(role) if router._resting(name, model) <= 0]
    by_provider: dict[str, list[str]] = {}
    for name, model in ready:
        by_provider.setdefault(name, []).append(model)
    out: list[tuple[str, str]] = []
    depth = 0
    while len(out) < n and any(len(ms) > depth for ms in by_provider.values()):
        for name, ms in by_provider.items():
            if len(ms) > depth and len(out) < n:
                out.append((name, ms[depth]))
        depth += 1
    return out


def history(rounds: list[list[dict[str, Any]]], limit: int = HISTORY_CHARS) -> str:
    """Earlier answers for the next round; each one is cut evenly when they don't all fit."""
    answers = [a for r in rounds for a in r if a.get("text")]
    total = sum(len(a["text"]) for a in answers)
    cap = max(200, limit // max(len(answers), 1)) if total > limit else None
    parts = []
    for i, r in enumerate(rounds, 1):
        lines = [f"--- Round {i} ---"]
        for a in r:
            if not a.get("text"):
                lines.append(f"[{a['seat']}] (no answer: {a.get('error') or 'failed'})")
                continue
            t = a["text"]
            if cap and len(t) > cap:
                t = t[:cap].rstrip() + " [...cut to fit]"
            lines.append(f"[{a['seat']}]:\n{t}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _label(i: int, seat: tuple[str, str]) -> str:
    return f"Brain {chr(65 + i)} ({seat[0]}: {seat[1]})"


async def debate(router: Any, question: str, *, context: str = "", style: str = "freeform", rounds: int = 2,
                 n: int = 3, on_progress: Any = None) -> dict[str, Any]:
    """Run the debate. Returns the verdict, every round's answers, which brains sat, and honest notes."""
    style = style if style in STYLES else "freeform"
    rounds = max(1, min(int(rounds or 2), MAX_ROUNDS))
    n = max(2, min(int(n or 3), MAX_SEATS))
    log = on_progress or (lambda _msg: None)
    chosen = seats(router, n)
    if len(chosen) < 2:
        return {"ok": False, "seats": [f"{s[0]}: {s[1]}" for s in chosen], "rounds": [], "verdict": "",
                "notes": ["A debate needs at least two different brains ready, and only "
                          f"{len(chosen)} is. A second free key (OpenRouter or Gemini in Settings, AI brains), more "
                          "Groq models, or a local Ollama model would make it possible."]}
    labels = [_label(i, s) for i, s in enumerate(chosen)]
    topic = question.strip()
    if context.strip():
        topic = f"Context:\n<context>\n{context.strip()[:CONTEXT_CHARS]}\n</context>\n\nQuestion: {topic}"
    length = f" Keep it under {WORDS} words."

    async def ask(i: int, system: str, user: str, rnd: int) -> dict[str, Any]:
        name, model = chosen[i]
        try:
            resp, tried = await router.complete_on(name, model, "reasoning", [Message("system", system + length),
                                                                               Message("user", user)],
                                                   purpose=f"council r{rnd}", temperature=0.7)
        except Exception as exc:  # noqa: BLE001 - one seat failing must not stop the debate
            resp, tried = None, [{"kind": "error", "error": str(exc)[:200]}]
        if resp is None or not (resp.content or "").strip():
            why = (tried[-1].get("kind") if tried else None) or "empty answer"
            return {"seat": labels[i], "text": "", "error": "resting" if not tried else why}
        return {"seat": labels[i], "text": resp.content.strip()}

    all_rounds: list[list[dict[str, Any]]] = []
    active = list(range(len(chosen)))
    for rnd in range(1, rounds + 1):
        log(f"Round {rnd} of {rounds}: {len(active)} brains answering")
        if rnd == 1:
            system, user = _ROUND1[style], topic
        else:
            system = f"You are in round {rnd} of {rounds}. You can see every earlier answer. " + _ROUND_N[style]
            user = f"{topic}\n\n=== Earlier answers ===\n{history(all_rounds)}\n\nGive your refined answer for round {rnd}."
        got = await asyncio.gather(*(ask(i, system, user, rnd) for i in active))
        all_rounds.append(list(got))
        # A brain that gave nothing sits out the next rounds instead of using up more of its allowance.
        active = [i for i, a in zip(active, got) if a["text"]]
        if len(active) < 2:
            break

    answered = {a["seat"] for r in all_rounds for a in r if a["text"]}
    notes: list[str] = []
    if len(answered) < 2:
        notes.append(f"Only {len(answered)} brain answered, so this is one opinion, not a debate.")
    providers = {chosen[i][0] for i, lab in enumerate(labels) if lab in answered}
    if len(answered) >= 2 and len(providers) == 1:
        notes.append(f"Every brain that answered runs on {next(iter(providers))}. They are different models, so "
                     "they do disagree, but they are less independent than brains from different companies.")
    if len(all_rounds) < rounds:
        notes.append(f"The debate stopped after round {len(all_rounds)} of {rounds} because too few brains were still answering.")

    verdict = ""
    judge = None
    if answered:
        log("Writing the verdict")
        try:
            resp = await router.complete("reasoning", [
                Message("system", _VERDICT + _VERDICT_STYLE[style]),
                Message("user", f"{topic}\n\n=== The debate ===\n{history(all_rounds)}\n\nWrite the verdict.")],
                purpose="council verdict", temperature=0.2)
            verdict, judge = (resp.content or "").strip(), f"{resp.provider}: {resp.model}"
        except Exception as exc:  # noqa: BLE001
            notes.append(f"No brain could write the verdict ({str(exc)[:160]}). The answers are below.")
    return {"ok": bool(verdict) and len(answered) >= 2, "style": style, "seats": labels, "answered": sorted(answered),
            "rounds": all_rounds, "verdict": verdict, "judge": judge, "notes": notes}


def render(result: dict[str, Any]) -> str:
    """The debate as text for the chat: verdict first, then who sat, then the answers."""
    lines = []
    if result.get("verdict"):
        lines.append(result["verdict"])
    for note in result.get("notes", []):
        lines.append(f"Note: {note}")
    if result.get("seats"):
        lines.append("Brains: " + "; ".join(result["seats"]) + (f". Verdict by {result['judge']}." if result.get("judge") else ""))
    for i, r in enumerate(result.get("rounds", []), 1):
        lines.append(f"\n--- Round {i} ---")
        for a in r:
            lines.append(f"[{a['seat']}] " + (a["text"] if a["text"] else f"(no answer: {a.get('error')})"))
    return "\n\n".join(lines)


def build_council_tools(router: Any) -> dict[str, Any]:
    from .security import Risk
    from .tools import Tool, ToolResult, _obj

    async def run(a: dict[str, Any]) -> ToolResult:
        q = str(a.get("question") or "").strip()
        if not q:
            return ToolResult(False, "Say what the brains should debate.", {})
        res = await debate(router, q, context=str(a.get("context") or ""), style=str(a.get("style") or "freeform"),
                           rounds=int(a.get("rounds") or 2), n=int(a.get("brains") or 3))
        return ToolResult(res["ok"], render(res), {k: res.get(k) for k in ("style", "seats", "answered", "judge", "notes")})

    return {"council_debate": Tool(
        "council_debate",
        "Ask several different AI brains to debate a question or a plan over 1-3 rounds, then get a short verdict "
        "(recommendation, key tradeoffs, strongest disagreement). Use for a real second opinion on a decision, or "
        "style 'redteam' to find the weak points in a plan (for example a plan from another AI). Uses several model "
        "calls, so only when the person asks for a debate, second opinion, critique or red team.",
        _obj({"question": {"type": "string", "description": "The question or decision to debate."},
              "context": {"type": "string", "description": "Optional: the plan, document or facts to ground the debate."},
              "style": {"type": "string", "enum": list(STYLES)},
              "rounds": {"type": "integer", "minimum": 1, "maximum": MAX_ROUNDS},
              "brains": {"type": "integer", "minimum": 2, "maximum": MAX_SEATS}}, ["question"]),
        lambda a: Risk.READ, run, "thinking")}
