"""Choose which tools a request needs, so each model call stays small.

Sending all ~70 tool descriptions costs about 6,000 tokens per call. On Groq's free and developer plans the
gpt-oss models allow 8,000 tokens a minute, so the full list alone used most of a minute's budget and the next
call had to wait. Atlas now sends a small core set, the groups the request clearly needs, and a `more_tools`
tool the model can call when it finds it needs a group it wasn't given.

The choice only limits what the model is offered. Every call is still checked by the approval policy, whatever
tools were offered.
"""

from __future__ import annotations

import re
from typing import Any

from .security import Risk
from .tools import Tool, ToolResult, _obj

CORE = {"current_time", "remember", "recall", "more_tools", "web_research"}

# What each group is for, in the words the model sees when it asks for more.
GROUPS: dict[str, str] = {
    "files": "read, search, write and delete files in your folders; restore deleted files and earlier versions; tidy the Downloads folder; find duplicate files; compare two documents",
    "system": "run allowed commands, lock/sleep/restart/shut down the PC, computer and battery information, clear old temporary files, check the internet connection",
    "tasks": "the to-do list",
    "calendar": "calendar events and the morning briefing time",
    "memory": "remember, recall and forget facts; save notes",
    "email": "read email, and send it after approval",
    "everyday": "timers, play music, media and volume keys, weather, conversions, focus sessions, clipboard history",
    "lists": "the shopping list and other named lists",
    "daily": "news headlines, the evening wrap-up, and what you missed",
    "personal": "phone calls (the call card), the phone book (contacts with numbers and emails) and birthdays",
    "routines": "saved routines like 'good morning'",
    "web": "answer questions from the web (web_research), read a web page or a YouTube video from its link",
    "money": "log money spent or earned and see spending by category",
    "habits": "log habits and see streaks",
    "learning": "study cards and quizzes (learning coach)",
    "finance": "stock, fund, index, crypto and commodity prices, labelled live, delayed or closed",
    "computer": "see the screen and control apps: open, click, type, keys, windows",
    "browser": "Atlas's own web browser: search, open pages, read, click, fill forms",
    "travel": "flight search with live prices, times, stops and sources (never books)",
    "thinking": "council_debate: several different AI brains debate a question or red-team a plan, then a short verdict",
    "watch": "watch a web page, a price or a flight fare and alert only when it really changes",
    # No description on purpose: every description rides along in more_tools on every request, which counts against
    # the free per-minute limit (+160 tokens a call for these four). Their names, in more_tools' list of groups, say
    # enough; the rules below pick them for the usual wording.
    "skills": "",
    "gamedev": "",
    "unreal": "",
    "mcp": "",
}

_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("files", re.compile(r"\b(files?|folders?|documents?|docs?|pdfs?|downloads|audio|recordings?|voice ?notes?|mp3|m4a|wav|desktop folder|spreadsheet|save (it|this|that) (as|to)|rename|txt|csv|docx?|xlsx?|duplicates?|compare|what changed|differences?|redact\w*|private details|personal info\w*|sensitive|vault|my notes|knowledge|restore|undelete|undo|bring back|put back|earlier version|previous version|deleted)\b", re.I)),
    ("system", re.compile(r"\b(command|terminal|powershell|cmd|cpu|ram|disk space|battery|system info|process(es)?|uptime|temp(orary)? files|free up (some )?space|clean ?up|junk files|slow (pc|computer|laptop)|internet|wi-?fi|network|connection|offline|reach (groq|openrouter|gemini|claude|anthropic|the (internet|server|brains?))|lock|shut ?down|turn off the (pc|computer|laptop)|restart|reboot|sleep|sign (me )?out|log (me )?off)\b", re.I)),
    ("tasks", re.compile(r"\b(to-?dos?|task list|my list|add .{1,40} to (my )?list|mark .{1,40} (as )?done)\b", re.I)),
    ("calendar", re.compile(r"\b(calendar|meetings?|appointments?|schedule|agenda|events?|what'?s on|briefing|am i (free|busy)|what am i doing|my day)\b", re.I)),
    ("memory", re.compile(r"\b(remember|forget|notes?|my (favou?rite|preference)|what did i (tell|say)|do you know my)\b", re.I)),
    ("email", re.compile(r"\b(e-?mails?|inbox|mail|unread|reply to|send (it|that|this|them|those) to|forward (it|that|this))\b", re.I)),
    ("everyday", re.compile(r"\b(timers?|minutes?|seconds?|alarm|music|play|pause|resume|skip|next (song|track)|previous (song|track)|volume|louder|quieter|mute|songs?|weather|rain|temperature|forecast|focus|clipboard|copied|paste|convert|like outside|turn (it|the (volume|music|sound)) (up|down)|how many \w+ (in|is)|in (usd|ttd|eur|gbp|cad|miles|km|celsius|fahrenheit))\b", re.I)),
    ("personal", re.compile(r"\b(call|ring|phone|numbers?|contacts?|mom|mum|dad|wife|husband|brother|sister|text|birthdays?|bday)\b", re.I)),
    ("routines", re.compile(r"\b(routines?|good morning|good night|bedtime|morning routine|schedule[ds]?|later today|tonight)\b|\bat \d{1,2}(:\d\d)? ?(am|pm)\b", re.I)),
    ("web", re.compile(r"(https?://|www\.)|\b(link|youtube|youtu\.be|video|article|summari[sz]e)\b", re.I)),
    ("lists", re.compile(r"\b(shopping|groceries|grocery|(need|have|got) to buy|on (the|my) list|lists?)\b", re.I)),
    ("daily", re.compile(r"\b(news|headlines|wrap.?up|how did (my|the) day go|end of (the )?day|what did i (do|get done|miss)|catch me up|anything i missed|while i was (away|out|gone))\b", re.I)),
    ("money", re.compile(r"\b(spent|spend|spending|paid|earned|what did i buy|budget|expenses?|money|cost me|\$\d|\d+ ?(ttd|usd|tt|dollars))\b", re.I)),
    ("habits", re.compile(r"\b(habits?|streaks?|i (walked|ran|exercised|meditated|read|worked out|drank)|workout|exercise)\b", re.I)),
    ("learning", re.compile(r"\b(study|quiz|flash ?cards?|learn|teach me|revise|practi[cs]e (my|some))\b", re.I)),
    ("finance", re.compile(r"\b(stocks?|shares?|ticker|market|nasdaq|dow|s&p|bitcoin|btc|ethereum|crypto|price of (gold|oil)|trading at)\b", re.I)),
    ("computer", re.compile(r"\b(open|launch|start|close|click|type|press|window|apps?|screen|switch to|minimi[sz]e|maximi[sz]e|scroll|notepad|word|excel|settings|button|desktop)\b", re.I)),
    ("thinking", re.compile(r"\b(debate|second opinion|red[- ]?team|devil'?s advocate|poke holes|weak (points|spots)|critique|stress[- ]test (this|my|the) (plan|idea)|what could go wrong|council|ask (the )?other (brains|models|ais?))\b", re.I)),
    ("watch", re.compile(r"\b(watch|monitor|keep an eye on|track|alert me|let me know|tell me) (when|if|the|this|that|for|on|it|price|fares?|page)|\b(price (drops?|alert|watch)|watch(es|list)?\b|watching|monitoring)", re.I)),
    ("travel", re.compile(r"\b(flights?|fly(?:ing)? (?:to|from)|fares?|airfares?|airlines?|plane tickets?|airports?|trip to|travel to|(cheapest|fastest|best) way to (get|go) to)\b", re.I)),
    # Only for really driving a web page. Plain questions ("latest news", "stock prices", "who is") are answered by
    # web_research, which is always offered: pulling in 12 browser tools for them cost ~1,500 tokens on every call
    # and was a big part of hitting the free per-minute limit (26 Nov).
    ("skills", re.compile(r"\b(skills?|brainstorm\w*|debug\w*|root cause|tdd|test[- ]driven|(write|make) (me )?(a |an |the )?(implementation )?plan|code review|review (my|this|the) (code|pr|diff|changes)|terse|caveman|ultra ?(terse|cave|mode)|talk(ing)? style|(shorter|briefer) (answers|replies)|fewer words|less wordy|normal mode|talk normal(ly)?)\b", re.I)),
    ("gamedev", re.compile(r"\b(game ?dev\w*|game (engines?|design|jams?|ideas?|projects?|prototypes?|art|assets?|audio|music|frameworks?)|(make|making|build|building) (a|my) game|indie games?|unity|godot|game ?maker|pixel art|sprites?|tile ?maps?|tilesets?|level (design|editor)s?|shaders?|sfml|blender|minecraft|crafting|craft (a|an|me|some|\d+)|smelt\w*|pickaxe|diamonds?|redstone|enchanting|tech(nology)? map)\b", re.I)),
    ("unreal", re.compile(r"\b(unreal|ue ?[45]|blueprints?|enginewire|unrealmcp|actors? in (the|my) level|(spawn|place) (a |an |the )?(point )?(light|actor|cube|camera|mesh))\b", re.I)),
    ("mcp", re.compile(r"\b(mcp|model context protocol|mcp servers?)\b", re.I)),
    ("browser", re.compile(r"\b(website|web ?site|web ?page|browser|browse|google it|in google|sign ?in|log ?in|fill (in|out)|forms?|tabs?|open (the |that |this )?(page|site|link)|click (on )?(the )?(link|button)|amazon|ebay|add to cart|checkout|book (a|the) (table|room|hotel)|screenshot of (the |that )?(page|site))\b", re.I)),
]

MODE_GROUPS = {"research": {"browser", "web"}, "engineering": {"files", "system"}}


def groups_for(text: str, mode: str = "") -> set[str]:
    found = {g for g, rx in _RULES if rx.search(text or "")}
    found |= MODE_GROUPS.get(mode, set())
    return found


def select(tools: dict[str, Tool], groups: set[str]) -> list[Tool]:
    """The core tools plus every tool in the chosen groups, in registration order."""
    return [t for t in tools.values() if t.name in CORE or t.category in groups]


def more_tools_tool(available: set[str]) -> Tool:
    names = [g for g in GROUPS if g in available]
    listing = "; ".join(f"{g}: {GROUPS[g]}" for g in names if GROUPS[g])
    plain = [g for g in names if not GROUPS[g]]
    if plain:
        listing += ("; " if listing else "") + ", ".join(plain)

    async def run(a: dict[str, Any]) -> ToolResult:
        asked = [g.strip().lower() for g in (a.get("groups") or []) if isinstance(g, str)]
        good = [g for g in asked if g in available]
        bad = [g for g in asked if g not in available]
        if not good:
            return ToolResult(False, f"No such group. Groups: {', '.join(names)}.", {})
        msg = f"Added: {', '.join(good)}. Those tools are available from your next step."
        if bad:
            msg += f" Not available: {', '.join(bad)}."
        return ToolResult(True, msg, {"add_groups": good})

    return Tool(
        "more_tools",
        "Ask for more tools when the ones you have can't do the job. Groups: " + listing + ".",
        # No "enum" of group names: the description already lists them, and a second copy cost ~70 tokens on every
        # request against the free per-minute limit. run() checks the names and answers a wrong one with the list.
        _obj({"groups": {"type": "array", "items": {"type": "string"}}}, ["groups"]),
        lambda a: Risk.READ, run, "meta")
