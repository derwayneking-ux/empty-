"""Intelligence modes and the heuristic mode router."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Mode(str, Enum):
    FAST = "fast"
    DEEP = "deep"
    RESEARCH = "research"
    ENGINEERING = "engineering"
    AGENT = "agent"
    AUTONOMOUS = "autonomous"
    LEARNING = "learning"
    EMERGENCY = "emergency"


@dataclass(frozen=True)
class ModeProfile:
    role: str          # model role
    plan: bool         # write an explicit plan first
    verify: bool       # run a verification pass before answering
    guidance: str      # extra system guidance
    available: bool    # usable in this build
    note: str = ""


PROFILES: dict[Mode, ModeProfile] = {
    Mode.FAST: ModeProfile("fast", False, False, "Answer directly and briefly, like a quick spoken reply. Use tools when the request needs them (to-dos, calendar, email, memory, calls, apps, files, the web), then answer in one or two sentences.", True),
    Mode.DEEP: ModeProfile("reasoning", True, True, "Think the problem through. Follow your plan, observe tool results, and reconsider when something fails.", True),
    Mode.RESEARCH: ModeProfile(
        "reasoning", True, True,
        "Investigate carefully. Start with web_research (it searches, reads several pages and returns passages with "
        "numbered sources); run it again with sharper queries if a part is still unanswered, and use the browser only "
        "for pages that need clicking or forms. Use several independent sources, note concrete numbers and dates, and "
        "cite each fact [n] with its web address. "
        "Separate facts you observed from things you recall, and say how sure you are.",
        True, "Searches and reads the web in Atlas's own browser; findings can be presented on the Live HUD as blocks.",
    ),
    Mode.ENGINEERING: ModeProfile("coding", True, True, "Act as a careful software engineer. Read before you change; prefer small verifiable steps.", True),
    Mode.AUTONOMOUS: ModeProfile("reasoning", True, True, "Work independently within your permissions. Stop and report when blocked.", True),
    Mode.AGENT: ModeProfile("reasoning", True, True, "Split the job into its parts and hand independent parts to the specialist agents with delegate.", True,
                            "The Strategy agent splits the job and hands parts to the ten specialist agents, which work at the same time."),
    Mode.LEARNING: ModeProfile("reasoning", True, True, "", False, "Reusable skill learning is planned for phase 8."),
    Mode.EMERGENCY: ModeProfile("fast", False, False, "", True, "Stops all running work."),
}

_CODE = re.compile(r"\b(code|bug|function|python|typescript|javascript|refactor|compile|stack ?trace|repo|unit test|api endpoint|script)\b", re.I)
_RESEARCH = re.compile(r"\b(research|investigate|compare|sources?|evidence|pros and cons|analy[sz]e|report on)\b", re.I)
_ACTION = re.compile(r"\b(create|write|make|build|organi[sz]e|find|search|delete|move|rename|run|plan|fix|set up|install|summari[sz]e)\b", re.I)


# Questions whose answer lives on the web right now (fares, prices, availability). These need tools, a plan and a
# check, not a one-line reply from memory: "check flights to Miami and the prices" used to go to FAST and get "I can't".
_LIVE = re.compile(r"\b(flights?|fares?|airfares?|airlines?|plane tickets?|hotels?|accommodation|car rental|"
                   r"cheapest|lowest price|best price|price (?:of|for)|prices (?:of|for)|how much (?:is|are|does|do) .{0,40}(?:cost|ticket|flight|hotel)|"
                   r"in stock|availability|deals? on)\b", re.I)

_MULTISTEP = re.compile(r"\b(and then|after that|step by step|plan (?:out|my)|organi[sz]e (?:all|my)|for each|every file)\b", re.I)


def route(text: str) -> Mode:
    """Transparent heuristic router. The user can always pick a mode explicitly.

    Speed matters most: everyday requests ("remind me", "call", "what's on today", "open Spotify") go to FAST, which
    still uses tools but skips the separate planning and checking passes. DEEP is for long, multi-step jobs."""
    if _CODE.search(text) and len(text.split()) > 6:
        return Mode.ENGINEERING
    if _RESEARCH.search(text) or _LIVE.search(text):
        return Mode.RESEARCH
    words = len(text.split())
    if words <= 30 and not _MULTISTEP.search(text):
        return Mode.FAST
    return Mode.DEEP
