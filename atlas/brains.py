"""Choosing and combining AI brains: automatic routing, the Council, and the self-check pass.

- Routing: with the provider set to Automatic, a quick question goes to the fastest brain you have a key for, and a
  complex one (analysis, planning, code, research, long requests) to the strongest.
- Council: up to three brains answer the same question independently; the strongest then compares the answers, names
  disagreements, checks them and writes one reviewed answer.
- Self-check: an optional second pass reads a draft answer for factual and arithmetic mistakes and corrects it.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from . import llm
from .config import PROVIDERS, Settings

STRONGEST_FIRST = ["anthropic", "openai", "openrouter", "groq", "ollama"]
FASTEST_FIRST = ["groq", "ollama", "openai", "openrouter", "anthropic"]
_DEEP = re.compile(r"\b(analy[sz]|plan|research|compare|code|debug|program|essay|report|strategy|prove|derive|"
                   r"explain why|step by step|review|design|architect|optimi[sz]|mission|evaluate)", re.I)


# Brains with a small context window get the core tools plus the ones that fit the request, not all of them.
SMALL_CONTEXT = {"ollama"}
CORE_TOOLS = ["time_now", "calculate", "memory_save", "memory_list", "files_list", "files_read", "files_write",
              "web_search", "web_read", "reminder_add"]


_STOP = {"the", "and", "for", "with", "what", "whats", "that", "this", "from", "about", "into", "find", "out", "make",
         "can", "you", "your", "please", "tell", "give", "get", "use", "how", "why", "are", "was", "has", "have", "need",
         "want", "all", "any", "some", "its", "one", "now", "know", "should", "would", "could", "there", "them", "they",
         "then", "than", "also", "just", "like", "let", "show", "see", "look", "list", "new", "atlas"}
# Words that point at a kind of job, and the tools for it (so a small brain is offered the right ones)
INTENTS = [
    ({"wrong", "slow", "broke", "probl", "error", "crash", "fix", "diagn", "healt", "freez", "lag", "disk", "memor",
      "cpu", "batte", "inter", "wifi", "netwo"}, ["system_diagnose", "system_status"]),
    ({"today", "day", "calen", "sched", "agend", "meeti", "appoi", "event", "brief", "morni", "tomor"},
     ["daily_briefing", "calendar_list", "calendar_add", "reminder_list"]),
    ({"windo", "app", "click", "press", "butto", "type", "keybo", "menu", "field", "form", "check"},
     ["windows_list", "app_open", "ui_elements", "ui_press", "ui_fill", "keyboard_type"]),
    ({"tab", "tabs", "brows", "edge", "chrom"}, ["browser_tabs", "browser_tab_switch", "browser_tab_close"]),
    ({"email", "mail", "send"}, ["email_send", "contact_find", "message_draft"]),
    ({"call", "phone", "ring", "dial"}, ["call_start", "contact_find"]),
    ({"word", "docum", "pdf", "sheet", "excel", "sprea", "slide", "power", "prese"},
     ["doc_word", "doc_pdf", "doc_sheet", "doc_slides", "doc_read"]),
    ({"insta", "progr", "softw", "downl"}, ["software_search", "software_install"]),
    ({"undo", "rever", "resto", "back"}, ["undo_list", "undo_last", "files_restore"]),
    ({"resea", "sourc", "cite", "repor"}, ["research_report", "web_search"]),
    ({"missi", "proje", "objec", "plan"}, ["mission_start"]),
    ({"dupli", "organ", "tidy", "clean", "sort", "copie", "copy"}, ["files_duplicates", "files_find", "files_move",
                                                                    "files_list"]),
    ({"conta", "addre", "numbe"}, ["contact_save", "contact_find"]),
    ({"watch", "monit", "track", "chang", "alert", "notif"}, ["watch_add", "watch_list", "watch_remove"]),
    ({"remin", "remem", "alarm"}, ["reminder_add", "reminder_list"]),
    ({"weath", "rain", "tempe", "forec", "sunny", "snow", "wind", "umbre", "cold", "hot", "warm"}, ["weather"]),
    ({"curre", "excha", "dolla", "euro", "euros", "pound", "pounds", "yen", "rupee", "conve", "usd", "eur", "gbp"},
     ["currency_convert", "calculate"]),
    ({"defin", "meani", "mean", "means", "word", "synon"}, ["word_define"]),
    ({"wiki", "encyc", "biogr", "histo", "who", "facts", "tell"}, ["encyclopedia", "web_search"]),
    ({"holid", "bank"}, ["public_holidays"]),
    ({"news", "headl", "happe", "lates"}, ["news_headlines"]),
    ({"down", "outag", "status", "worki"}, ["service_status"]),
    ({"todo", "to-do", "task", "tasks", "chore", "tick"}, ["todo_add", "todo_list", "todo_done"]),
    ({"spent", "spend", "spend", "cost", "paid", "budge", "money"}, ["spend_add", "spend_report"]),
    ({"habit", "strea", "exerc", "worko", "medit", "prayed", "pray"}, ["habit_done", "habit_report"]),
    ({"idea", "ideas"}, ["idea_add", "idea_list"]),
    ({"summa", "gist", "tldr", "short", "brief"}, ["summarize"]),
    ({"journ", "diary", "dear"}, ["journal_add", "journal_read"]),
    ({"goal", "goals", "aim", "targe", "progr"}, ["goal_set", "goal_board"]),
    ({"week", "weekl", "revie", "recap"}, ["weekly_review"]),
    ({"story", "chara", "plot", "chapt", "novel", "bible", "conti", "timel", "villa", "hero", "fanta", "world"},
     ["story_add", "story_event", "story_show", "story_timeline", "story_check"]),
    ({"study", "flash", "exam", "cxc", "cape", "revis", "quiz", "pract"}, ["study_cards", "doc_read"]),
]


def _stems(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _STOP}


def intended_tools(text: str) -> list[str]:
    want = _stems(text)
    return list(dict.fromkeys(n for words, names in INTENTS if want & words for n in names))


def pick_tools(specs: list[dict[str, Any]], text: str, limit: int = 16, keep: list[str] = ()) -> list[dict[str, Any]]:
    """The tools to offer a small brain for this request: the core ones, the ones used just before (so "yes, go on"
    works), then the best keyword matches."""
    by_name = {t["name"]: t for t in specs}
    want = _stems(text)
    intended = intended_tools(text)
    chosen = [by_name[n] for n in dict.fromkeys([*CORE_TOOLS, *keep, *intended]) if n in by_name][:limit + 4]
    scored = []
    for t in specs:
        if any(t is c for c in chosen):
            continue
        name_hit = len(want & _stems(t["name"].replace("_", " "))) * 3
        desc_hit = len(want & _stems(t["description"]))
        if name_hit + desc_hit:
            scored.append((name_hit + desc_hit, t["name"]))
    for _, n in sorted(scored, key=lambda x: (-x[0], x[1]))[: max(0, limit - len(chosen))]:
        chosen.append(by_name[n])
    return chosen


def kind_of(text: str) -> str:
    return "deep" if len(text) > 400 or _DEEP.search(text) else "fast"


def available(s: Settings) -> list[str]:
    return [p for p in PROVIDERS if s.key_for(p)]


def model_for(s: Settings, provider: str) -> str:
    return s.model if (s.model and provider == s.provider) else PROVIDERS[provider]["model"]


def route(s: Settings, text: str) -> str | None:
    """The brain for this message: the one you chose, or (Automatic) the best fit you have a key for."""
    have = available(s)
    if not have:
        return None
    if s.provider in have:
        return s.provider
    order = STRONGEST_FIRST if kind_of(text) == "deep" else FASTEST_FIRST
    return next(p for p in order if p in have)


def backups(s: Settings, text: str, first: str) -> list[str]:
    """The brain for this message, then the others you have, in the order that suits it: who answers when a brain
    does not."""
    order = STRONGEST_FIRST if kind_of(text) == "deep" else FASTEST_FIRST
    return [first] + [p for p in order if p in available(s) and p != first]


def short_reason(error: str) -> str:
    e = error.lower()
    for words, said in ((("spending cap",), "your daily spending cap is reached"),
                        (("daily limit you set",), "it reached the daily limit you set"),
                        (("resting after a rate limit",), "it is resting after hitting its limit"),
                        (("429", "rate", "quota", "too many"), "busy or over its limit"),
                        (("401", "403", "key", "unauthor", "forbidden"), "its key was refused"),
                        (("timeout", "timed out", "readtimeout"), "it took too long"),
                        (("not running", "connect", "offline", "network"), "it could not be reached"),
                        (("not have the model", "not found", "404"), "the model is missing")):
        if any(w in e for w in words):
            return said
    return "an error"


def label(provider: str) -> str:
    return PROVIDERS[provider]["label"]


async def ask(s: Settings, provider: str, system: str, question: str) -> str:
    r = await llm.complete(provider, s.key_for(provider), model_for(s, provider), system,
                           [llm.user_message(question)], [])
    return r.text.strip()


CHECK_PROMPT = ("You are a careful reviewer. Read the question and the draft answer. Look for factual mistakes, wrong "
                "arithmetic, contradictions and missing parts that matter. If the draft is correct and complete, reply "
                "with exactly: OK\nOtherwise reply with the corrected full answer only, written for the user, with no "
                "commentary about the review.")


async def self_check(s: Settings, provider: str, question: str, draft: str) -> tuple[str, bool]:
    """(answer, corrected?)"""
    verdict = await ask(s, provider, CHECK_PROMPT, f"Question:\n{question}\n\nDraft answer:\n{draft}")
    if not verdict or verdict.strip().upper().rstrip(".") == "OK":
        return draft, False
    return verdict, True


JUDGE_PROMPT = ("You lead a council of AI assistants. Several members answered the same question independently. "
                "Compare their answers: where they agree, where they disagree, and which claims are wrong or "
                "unsupported (check arithmetic yourself). Then write the single best answer for the user. End with "
                "one short line starting 'Council:' saying whether the members agreed and what you corrected.")


async def council(s: Settings, system: str, question: str) -> dict[str, Any]:
    have = available(s)
    if len(have) < 2:
        raise llm.LLMError("The Council needs keys for at least two AI brains (add another in Settings).")
    members = [p for p in STRONGEST_FIRST if p in have][:3]

    async def one(p: str) -> tuple[str, str | None, str | None]:
        try:
            return p, await ask(s, p, system, question), None
        except llm.LLMError as exc:
            return p, None, str(exc)

    results = await asyncio.gather(*(one(p) for p in members))
    answers = [(p, a) for p, a, _ in results if a]
    if not answers:
        raise llm.LLMError("No council member could answer: " + "; ".join(f"{label(p)}: {e}" for p, _, e in results))
    judge = members[0] if any(p == members[0] for p, _ in answers) else answers[0][0]
    if len(answers) == 1:
        final = answers[0][1] + f"\n\nCouncil: only {label(answers[0][0])} answered, so nothing could be compared."
    else:
        listing = "\n\n".join(f"Member {i} ({label(p)}):\n{a}" for i, (p, a) in enumerate(answers, 1))
        final = await ask(s, judge, JUDGE_PROMPT, f"Question:\n{question}\n\n{listing}")
    return {"answer": final, "judge": judge, "members": [
        {"provider": p, "label": label(p), "ok": a is not None, "error": e} for p, a, e in results]}


DEBATE_PROMPT = ("You are in a debate with other AI assistants about the question below. Read their answers critically: "
                 "point out anything wrong, unsupported or missing, concede where they are right, and then give your own "
                 "revised answer. Start the revised answer with 'Revised answer:'.")


async def debate(s: Settings, system: str, question: str) -> dict[str, Any]:
    """Round 1: members answer independently. Round 2: each sees the others' answers, critiques them and revises.
    The strongest member judges the revised answers."""
    have = available(s)
    if len(have) < 2:
        raise llm.LLMError("Debate needs keys for at least two AI brains (add another in Settings).")
    members = [p for p in STRONGEST_FIRST if p in have][:3]

    async def one(p: str, sys: str, q: str) -> tuple[str, str | None]:
        try:
            return p, await ask(s, p, sys, q)
        except llm.LLMError:
            return p, None

    first = [(p, a) for p, a in await asyncio.gather(*(one(p, system, question) for p in members)) if a]
    if len(first) < 2:
        raise llm.LLMError("Fewer than two brains answered, so there was nothing to debate.")

    def others(p: str) -> str:
        return "\n\n".join(f"{label(q)} said:\n{a}" for q, a in first if q != p)

    second = [(p, a) for p, a in await asyncio.gather(*(
        one(p, DEBATE_PROMPT, f"Question:\n{question}\n\nYour first answer:\n{mine}\n\nThe others:\n{others(p)}")
        for p, mine in first)) if a]
    judge = members[0]
    listing = "\n\n".join(f"{label(p)} after the debate:\n{a}" for p, a in second)
    final = await ask(s, judge, JUDGE_PROMPT + " The members have already debated once; say what changed in the debate.",
                      f"Question:\n{question}\n\n{listing}")
    return {"answer": final, "judge": judge, "rounds": 2,
            "members": [{"provider": p, "label": label(p), "ok": any(q == p for q, _ in second), "error": None}
                        for p in members]}
