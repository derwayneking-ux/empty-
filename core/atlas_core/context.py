"""Keep every model request inside the brain's budget without losing the task.

Before this, a task's whole history went to the model on every turn: each web page read (up to 12,000 or 24,000
characters) stayed in full, and the last 20 chat messages rode along with every spoken request. On Groq's free plan
(8,000 tokens a minute per model) one page read was enough to break the limit, and the task failed.

`fit` trims a copy of the messages, never the task's saved state, in this order until the request fits:
1. older tool results are cut down to the parts most relevant to the task (word-overlap scoring, no model call);
2. earlier chat messages are shortened, then the oldest are dropped;
3. every tool result, newest included, is cut to its most relevant parts;
4. long assistant notes are shortened.
The system prompt, the person's current request and the newest tool call/result pairs are always kept, and the
untrusted-content markers around web text survive trimming.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

from .providers.base import Message, ToolSpec

CHARS_PER_TOKEN = 3.6  # conservative for English mixed with JSON; Groq counts a little lower than this estimate
_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = set("the and for with that this from have are was were you your our its but not all any can will would about into "
            "than then them they their there what when which who how use using also more most some such only just".split())
_UNTRUSTED = re.compile(r"(?s)^(.*?<untrusted_content[^>]*>\n?)(.*?)(\n?</untrusted_content>.*)$")
NOTE = "[Atlas trimmed this to the parts most relevant to the task; {n:,} characters left out]"


def estimate_tokens(messages: list[Message], tools: list[ToolSpec] | None = None) -> int:
    chars = sum(len(m.content or "") + sum(len(tc.raw_arguments or json.dumps(tc.arguments)) + len(tc.name) for tc in m.tool_calls) + 12
                for m in messages)
    chars += sum(len(t.name) + len(t.description) + len(json.dumps(t.parameters)) + 20 for t in tools or [])
    chars += 1000 * sum(len(m.images) for m in messages)
    return int(chars / CHARS_PER_TOKEN) + 8


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def focus(text: str, query: str, max_chars: int) -> str:
    """The parts of `text` most relevant to `query`, in their original order, within max_chars.

    The opening lines (title, address) are always kept. Paragraphs are scored by how many of the query's words they
    contain, with numbers and dates counted extra, since those are usually what a research answer needs."""
    if len(text) <= max_chars:
        return text
    m = _UNTRUSTED.match(text)
    if m:
        head, inner, tail = m.groups()
        room = max(200, max_chars - len(head) - len(tail))
        return head + focus(inner, query, room) + tail
    max_chars = max(200, max_chars)
    note_room = 90
    lead = text[: min(300, max_chars // 4)]
    rest = text[len(lead):]
    chunks = [c for c in re.split(r"\n\s*\n|\n(?=[-*#\d])|(?<=[.!?])\s{2,}", rest) if c.strip()]
    if len(chunks) < 4:  # one long block: cut it into sentence groups so scoring still has something to choose from
        sents = re.split(r"(?<=[.!?])\s+", rest)
        chunks = [" ".join(sents[i:i + 3]) for i in range(0, len(sents), 3)]
    q = _words(query)
    scored = []
    for i, c in enumerate(chunks):
        w = _words(c)
        score = len(w & q) * 3 + len(re.findall(r"\d", c)) * 0.05 + (0.5 if i < 3 else 0)
        scored.append((score, i, c))
    budget = max_chars - len(lead) - note_room
    keep: set[int] = set()
    used = 0
    for score, i, c in sorted(scored, key=lambda t: (-t[0], t[1])):
        piece = c if len(c) <= 700 else c[:700] + "…"
        if used + len(piece) + 2 > budget:
            continue
        keep.add(i)
        used += len(piece) + 2
    parts = [lead.rstrip()]
    last = -1
    for i, c in enumerate(chunks):
        if i in keep:
            if i != last + 1:
                parts.append("…")
            parts.append(c if len(c) <= 700 else c[:700] + "…")
            last = i
    out = "\n".join(parts)
    return out + "\n" + NOTE.format(n=max(0, len(text) - len(out)))


def _objective_index(msgs: list[Message]) -> int:
    for i in range(len(msgs) - 1, 0, -1):
        m = msgs[i]
        if m.role == "user" and not (m.content or "").startswith("["):
            return i
    return 1 if len(msgs) > 1 else 0


def fit(messages: list[Message], tools: list[ToolSpec] | None, budget: int, focus_on: str = "") -> tuple[list[Message], dict[str, Any]]:
    """Return (messages that fit `budget` tokens, a short report of what was trimmed). Copies; never mutates."""
    msgs = [replace(m, tool_calls=list(m.tool_calls), images=list(m.images)) for m in messages]
    before = estimate_tokens(msgs, tools)
    report: dict[str, Any] = {"before": before, "budget": budget, "trimmed": []}
    if before <= budget:
        report["after"] = before
        return msgs, report
    obj = _objective_index(msgs)
    query = focus_on or (msgs[obj].content if msgs else "")

    def size() -> int:
        return estimate_tokens(msgs, tools)

    tool_idx = [i for i, m in enumerate(msgs) if m.role == "tool"]
    history = [i for i in range(1, obj) if msgs[i].role in ("user", "assistant") and not msgs[i].tool_calls]

    def shrink(indices: list[int], cap: int, label: str) -> None:
        for i in indices:
            if len(msgs[i].content or "") > cap:
                msgs[i].content = focus(msgs[i].content, query, cap)
                report["trimmed"].append(f"{label} {i}")

    # 1. older tool results (all but the newest two)
    shrink(tool_idx[:-2], 1500, "older result")
    if size() > budget:
        shrink(tool_idx[:-2], 600, "older result")
    # 2. earlier chat: shorten, then drop oldest
    if size() > budget:
        for i in history:
            if len(msgs[i].content) > 400:
                msgs[i].content = msgs[i].content[:400] + " …[shortened]"
        report["trimmed"].append("chat history shortened")
    dropped = 0
    while size() > budget and history:
        i = history.pop(0)
        msgs[i].content = ""
        dropped += 1
    if dropped:
        msgs = [m for j, m in enumerate(msgs) if not (j < obj and j > 0 and m.role in ("user", "assistant") and not m.tool_calls and m.content == "")]
        report["trimmed"].append(f"{dropped} earlier chat messages left out")
        tool_idx = [i for i, m in enumerate(msgs) if m.role == "tool"]
    # 3. every tool result, newest included, sharing what room is left
    if size() > budget and tool_idx:
        other = estimate_tokens([m for m in msgs if m.role != "tool"], tools)
        room_chars = int(max(budget - other, 200 * len(tool_idx)) * CHARS_PER_TOKEN)
        newest = tool_idx[-1]
        share_new = max(800, int(room_chars * 0.5))
        share_old = max(300, int((room_chars - share_new) / max(1, len(tool_idx) - 1)))
        shrink([newest], share_new, "newest result")
        shrink(tool_idx[:-1], share_old, "result")
    # 4. long assistant notes and anything else still too large
    if size() > budget:
        for m in msgs[1:]:
            if m.role == "assistant" and len(m.content or "") > 600:
                m.content = m.content[:600] + " …[shortened]"
    if size() > budget:
        shrink(tool_idx, 300, "result")
    report["after"] = size()
    return msgs, report
