"""Deterministic TEST DOUBLE for automated tests and UI end-to-end tests.

This is not intelligence and is never used unless ASSISTANT_LLM_PROVIDER=scripted is set
explicitly. When active, /api/health reports `test_provider: true` and the UI shows a
"TEST PROVIDER" banner, so it can't be mistaken for a real model.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from .base import LLMResponse, Message, ToolCall, ToolSpec

Responder = Callable[[list[Message], list[ToolSpec] | None, bool], LLMResponse]


def reply(content: str = "", calls: list[tuple[str, dict[str, Any]]] | None = None) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=[
            ToolCall(id=f"call_{i}", name=n, arguments=a, raw_arguments=json.dumps(a))
            for i, (n, a) in enumerate(calls or [])
        ],
        model="scripted",
        provider="scripted",
    )


class ScriptedProvider:
    """Plays back queued responses; falls back to a keyword responder when the queue is empty."""

    name = "scripted"

    def __init__(self, script: list[LLMResponse | Responder] | None = None):
        self.script: list[LLMResponse | Responder] = list(script or [])
        self.calls: list[dict[str, Any]] = []

    def push(self, *items: LLMResponse | Responder) -> None:
        self.script.extend(items)

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: list[ToolSpec] | None = None,
        temperature: float = 0.3,
        json_mode: bool = False,
        on_text: Any = None,
    ) -> LLMResponse:
        self.calls.append({"messages": [m.to_dict() for m in messages], "tools": [t.name for t in tools or []], "json": json_mode})
        if self.script:
            item = self.script.pop(0)
            resp = item(messages, tools, json_mode) if callable(item) else item
        else:
            resp = keyword_responder(messages, tools, json_mode)
        if on_text is not None and resp.content:
            for word in re.split(r"(?<=\s)", resp.content):  # stream it word by word, like a real model
                on_text(word)
        return resp


TEST_CREATION = """```html
<!-- title: Test creation -->
<!doctype html><html><head><meta charset="utf-8"><title>Test creation</title></head>
<body style="background:#020611;color:#7fe3ff;font:20px monospace;display:grid;place-items:center;height:100vh;margin:0">
<div id="t">TEST PROVIDER CREATION</div><script>document.getElementById('t').dataset.ok='1'</script>
</body></html>
```"""


def keyword_responder(messages: list[Message], tools: list[ToolSpec] | None, json_mode: bool) -> LLMResponse:
    system = messages[0].content if messages and messages[0].role == "system" else ""
    if "PLANNER" in system:
        return reply(json.dumps({"steps": ["Understand the request", "Act with tools if needed", "Verify"], "uncertainty": "low"}))
    if "You are CREATOR" in system:
        return reply(TEST_CREATION)
    if "You are REPORTER" in system:
        return reply(json.dumps({
            "title": "Test report", "summary": "Made by the scripted test provider, not a real model.",
            "blocks": [
                {"kind": "stat", "title": "Blocks", "value": "3", "caption": "Test data"},
                {"kind": "chart", "title": "Test chart", "items": [{"label": "A", "value": 3}, {"label": "B", "value": 1}]},
                {"kind": "note", "title": "Note", "text": "This report comes from the scripted test provider."},
            ],
        }))
    if "You are BRIEFER" in system:
        has_mail = "[0] " in (messages[-1].content if messages else "")
        return reply(json.dumps({
            "spoken": "[test provider] Test briefing. Nothing here came from a real model.",
            "mood": "Test data only.",
            "drafts": [{"email": 0, "subject": "Re: test", "body": "Test reply from the scripted provider.", "why": "test"}] if has_mail else [],
            "left_for_you": [],
        }))
    if "You are CALLDESK" in system:
        return reply(_calldesk(messages))
    if "playing the CALLER" in system:
        return reply("[test provider] Hi, it's Marcus. I was hoping to catch up.")
    if "VERIFIER" in system:
        return reply(json.dumps({"complete": True, "confidence": 0.9, "issues": []}))
    last = messages[-1]
    if last.role != "tool":
        last = next((m for m in reversed(messages) if m.role == "user"), last)
    if last.role == "tool":
        return reply(f"Done. Tool result: {last.content[:200]}")
    m = re.search(r"write (?:a )?file (\S+) (?:with|containing) (.+)", last.content, re.I)
    if m and tools:
        return reply("", [("fs_write", {"path": m.group(1), "content": m.group(2)})])
    m = re.search(r"\b(?:call|ring|phone)\s+(.+?)(?:\s+(?:about|to say)\s+(.+?))?[.!?]*$", last.content, re.I)
    if m and tools and any(t.name == "phone_call" for t in tools):
        return reply("", [("phone_call", {"who": m.group(1), "purpose": m.group(2) or ""})])
    if re.search(r"\blist (my )?workspace\b", last.content, re.I) and tools:
        return reply("", [("fs_list", {"path": "."})])
    return reply(f"[test provider] You said: {last.content[:200]}")


def _calldesk(messages: list[Message]) -> str:
    """A rule-of-thumb call screener for tests: obvious spam ends the call, emergencies ask to put through."""
    last = next((m.content for m in reversed(messages) if m.role == "user"), "")
    low = last.lower()
    name = re.search(r"(?:this is|it's|my name is|i'm)\s+([A-Z][a-z]+)", last)
    st = {"caller_name": name.group(1) if name else None, "relationship": "unknown", "reason": "", "urgency": "normal",
          "wants": "message", "callback_time": None, "callback_number": None, "message": None, "suggest": "ask_more", "end_call": False}
    if re.search(r"warranty|account is locked|gift card|verification code|won a prize|bank details", low):
        st |= {"relationship": "spam", "reason": "a sales or scam call", "suggest": "end_spam", "end_call": True}
        say = "[test provider] No thanks. I can't share codes or account details. Goodbye."
    elif re.search(r"home address|street address|when he'll be alone|when will .* return", low):
        st |= {"reason": "requests private address and schedule information", "suggest": "take_message", "message": "Caller requested private information."}
        say = "[test provider] I can't share private details or the owner's schedule, but I can take a message."
    elif re.search(r"wrong number", low):
        st |= {"reason": "caller dialled the wrong number", "suggest": "end_spam", "end_call": True}
        say = "[test provider] No problem. I can't confirm personal details; you may have the wrong number. Take care."
    elif re.search(r"maya from the school office", low):
        st |= {"caller_name": "Maya", "relationship": "business", "reason": "school meeting moved to Friday at 3", "message": "Maya from the school office says the meeting moved to Friday at 3. Callback number provided.", "suggest": "take_message"}
        say = "[test provider] Thanks, Maya. I'll note that the school meeting moved to Friday at 3 and pass the message along."
    elif re.search(r"ridiculous|called three times|nobody answers", low):
        st |= {"reason": "caller is frustrated about unanswered calls", "suggest": "take_message", "end_call": True}
        say = "[test provider] I can hear you're frustrated. I can't promise a transfer, but I can take a message. Goodbye."
    elif re.search(r"hospital|emergency|hurt|fell|accident", low):
        st |= {"relationship": "family", "reason": "a family emergency", "urgency": "emergency", "wants": "talk_now", "suggest": "put_through"}
        say = "[test provider] I'm so sorry. I'm trying to reach them right now. Is this the best number for you?"
    elif "privately]: end the call" in low:
        st |= {"end_call": True}
        say = "[test provider] Thanks for calling. Goodbye."
    elif "call back" in low or "call me back" in low:
        st |= {"wants": "callback", "callback_time": "after 5", "suggest": "callback", "reason": "wants a call back"}
        say = "[test provider] Sure, I'll pass on that you'd like a call back after 5."
    elif "(silence)" in low:
        say = "[test provider] Hello, are you still there?"
    else:
        st |= {"reason": last.split(":", 1)[-1].strip()[:60]}
        say = f"[test provider] Got it. What's it about?"
    return f"{say}\n###\n{json.dumps(st)}"
