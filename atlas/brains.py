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
    ({"inbox", "unrea", "triag", "email", "mail", "draft"}, ["email_triage", "email_unread", "email_draft"]),
    ({"watch", "show", "learn", "stop"}, ["watch_me_start", "watch_me_stop"]),
    ({"phone", "mobil"}, ["send_to_phone"]),
    ({"notif"}, ["notifications_read"]),
    ({"gpu", "graph", "card", "vram"}, ["gpu_status"]),
    ({"away", "desk", "prese"}, ["at_desk"]),
    ({"go", "conti", "resum", "took"}, ["control_resume"]),
    ({"sandb", "untru", "suspi"}, ["sandbox_run"]),
    ({"wake", "peer", "deskt", "lapto", "other", "compu"}, ["wake_computer", "peer_ask", "peer_list", "peer_add", "peer_pair"]),
    ({"meeti", "teams", "zoom", "join", "call"}, ["meeting_join"]),
    ({"gguf", "fine", "train", "model"}, ["local_model_import"]),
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
    ({"wiki", "encyc", "biogr", "histo", "who", "facts", "tell"}, ["encyclopedia", "web_search", "library_search"]),
    ({"offli", "libra", "keep", "downl", "inter"}, ["library_save", "library_search", "library_list"]),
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
    ({"year", "yearl", "annua", "wrapp"}, ["yearly_review"]),
    ({"meeti", "minut", "lectu", "class", "trans", "capti", "zoom", "teams", "notes"}, ["meeting_notes", "files_list"]),
    ({"whene", "trigg", "autom", "every", "inbox", "arriv"}, ["trigger_add", "trigger_list", "trigger_remove", "workflow_run"]),
    ({"compe", "swot", "marke", "prici", "suppl", "custo", "busin"}, ["research_report"]),
    ({"criti", "feedb", "hones", "revie", "edito", "draft", "poem", "lyric", "song", "scrip", "pitch"}, ["critique"]),
    ({"style", "voice", "sound", "like"}, ["style_learn", "write_like_me"]),
    ({"post", "posts", "tweet", "insta", "faceb", "linke", "socia", "tikto", "threa", "blues", "capti", "hasht"},
     ["social_drafts"]),
    ({"launc", "relea", "promo", "blurb", "press", "premi"}, ["launch_kit", "social_drafts"]),
    ({"cover", "thumb", "artwo", "poste", "image", "pictu", "graph"}, ["cover_make"]),
    ({"ebook", "epub", "kindl", "publi", "book", "manus", "novel"}, ["ebook_make", "cover_make", "prepublish_check"]),
    ({"audio", "audib", "narra", "read", "aloud", "voice", "voices", "recor", "podca", "cast"},
     ["audiobook_make", "script_read", "voices_list"]),
    ({"site", "websi", "page", "form", "price", "compa", "order", "book", "brows", "login", "signu", "regis", "fill"},
     ["browser_open", "browser_read", "browser_click", "browser_fill", "browser_compare"]),
    ({"folde", "explo", "downl", "deskt", "docum", "open"}, ["explorer_open", "document_open"]),
    ({"spoti", "song", "artis", "album", "podca", "playl"}, ["spotify_search", "media_control"]),
    ({"go", "visit", "addre", "url", "edge", "chrom", "tab"}, ["browser_go", "browser_open"]),
    ({"recei", "form", "handw", "card", "invoi", "bill", "scan"}, ["receipt_scan", "form_read", "ocr_read"]),
    ({"githu", "issue", "pull", "relea", "repo", "bug", "pr"}, ["github_issues", "github_pulls", "github_releases",
                                                                 "github_issue_read", "github_issue_create", "github_comment", "github_repos"]),
    ({"proje", "worki", "switc", "client", "campa"}, ["project_switch", "project_leave", "project_list"]),
    ({"did", "happe", "yeste", "week", "monda", "tuesd", "wedne", "thurs", "frida", "satur", "sunda", "ago", "recal"},
     ["episode_day", "conversations_search"]),
    ({"skill", "teach", "learn", "demo", "share", "workf", "again", "same", "repea"},
     ["skill_from_demo", "skill_export", "skill_import", "workflow_run", "workflow_save"]),
    ({"recor", "scree", "captu", "demo", "tutor"}, ["screen_record", "screen_capture"]),
    ({"video", "clip", "clips", "movie", "film", "mp4", "tikto", "reels", "short", "verti", "trim", "cut", "edit",
      "ffmpe", "youtu", "foota"}, ["video_edit", "video_info", "video_understand", "software_install"]),
    ({"trans", "dub", "dubbi", "langu", "spani", "frenc", "portu", "creol", "germa", "itali", "chine", "japan",
      "hindi", "arabi", "dutch", "russi", "korea"}, ["translate_doc"]),
    ({"short", "shortc", "hotke", "keybo", "keys", "how", "where", "menu", "excel", "word", "outlo", "notep", "teams",
      "explo", "brows", "chrom", "edge"}, ["app_tips"]),
    ({"note", "notes", "obsid", "vault", "jot", "daily", "logse", "joplin", "notio"},
     ["notes_search", "notes_read", "notes_add"]),
    ({"music", "bed", "backg", "mix", "duck", "podca", "intro", "jingl", "sound"}, ["music_under", "files_list"]),
    ({"trans", "recor", "dicta", "wav", "audio", "speec", "offli", "capti", "subti", "srt"},
     ["transcribe_offline", "captions_make", "meeting_notes"]),
    ({"light", "lamp", "switc", "fan", "therm", "heat", "air", "aircon", "devic", "smart", "home", "scene", "tv",
      "turn", "dim", "brigh"}, ["home_devices", "home_control"]),
    ({"music", "song", "play", "pause", "track", "volum", "louder", "quiet", "mute", "skip"}, ["media_control"]),
    ({"clipb", "copie", "copy", "paste", "copied"}, ["clipboard_history", "clipboard_copy"]),
    ({"photo", "pictu", "image", "camer", "scree", "receip", "saw", "seen", "snaps"}, ["pictures_find", "ocr_read"]),
    ({"ocr", "text", "scan", "scann", "receip", "sign", "handw"}, ["ocr_read", "files_list"]),
    ({"analy", "data", "csv", "sprea", "excel", "total", "avera", "colum", "sheet", "stats", "numbe"}, ["data_analyse", "doc_read"]),
    ({"remem", "learn", "memor"}, ["doc_remember", "memory_save"]),
    ({"froze", "frozen", "stuck", "respo", "hang", "hung", "kill", "force", "crash"}, ["apps_not_responding", "app_end", "app_open"]),
    ({"popup", "pop", "dialo", "promp", "box", "messa", "sure", "click", "press", "butto"}, ["popups_list", "ui_elements", "ui_press"]),
    ({"windo", "side", "snap", "arran", "layou", "maxim", "minim", "half", "stack", "split"},
     ["windows_list", "window_arrange", "window_layout"]),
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


FIND = "tools_find"


def lean_tools(specs: list[dict[str, Any]], text: str, keep: list[str] = (), limit: int = 40) -> list[dict[str, Any]]:
    """For the big brains: the tools that fit this message, and one more, tools_find, which lists the name of every
    other tool so the brain can ask for any of them (they are added within the same answer). Far fewer words go with
    each message, and no tool is out of reach."""
    chosen = pick_tools(specs, text, limit=limit, keep=keep)
    others = sorted(t["name"] for t in specs if not any(t is c for c in chosen))
    if not others:
        return chosen
    find = {"name": FIND, "description": "Get more tools for this request. Other tools exist: " + ", ".join(others)
            + ". Give the names you need (or words describing them) and they are added at once.",
            "parameters": {"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string"}},
                                                            "need": {"type": "string"}}}}
    return [*chosen, find]


def found_tools(specs: list[dict[str, Any]], offered: list[dict[str, Any]], args: dict[str, Any]) -> list[dict[str, Any]]:
    """The tools a tools_find call asked for, by name or by words, that were not offered yet (at most 12)."""
    have = {t["name"] for t in offered}
    names = [str(n).strip() for n in (args.get("names") or []) if isinstance(n, str)]
    picked = [t for t in specs if t["name"] in names and t["name"] not in have]
    need = str(args.get("need") or " ".join(n for n in names if n not in {t["name"] for t in specs}))
    if need.strip():  # by words: the best matches among the tools not offered yet
        want = _stems(need)
        scored = []
        for t in specs:
            if t["name"] in have or t in picked:
                continue
            hit = len(want & _stems(t["name"].replace("_", " "))) * 3 + len(want & _stems(t["description"]))
            if hit:
                scored.append((-hit, t["name"], t))
        picked += [t for _, _, t in sorted(scored, key=lambda x: (x[0], x[1]))[:8]]
    return picked[:12]


def kind_of(text: str) -> str:
    return "deep" if len(text) > 400 or _DEEP.search(text) else "fast"


def available(s: Settings) -> list[str]:
    return [p for p in PROVIDERS if s.key_for(p)]


def model_for(s: Settings, provider: str) -> str:
    return s.model if (s.model and provider == s.provider) else PROVIDERS[provider]["model"]


def usable(s: Settings) -> list[str]:
    """The brains Atlas may ask now: offline, only the local one."""
    have = available(s)
    return [p for p in have if p == "ollama"] if getattr(s, "offline", False) else have


def _order(s: Settings, text: str) -> list[str]:
    speed = getattr(s, "speed", "balanced")
    if speed == "fast":
        return FASTEST_FIRST
    if speed == "best":
        return STRONGEST_FIRST
    return STRONGEST_FIRST if kind_of(text) == "deep" else FASTEST_FIRST


def route(s: Settings, text: str) -> str | None:
    """The brain for this message: the one you chose, or (Automatic) the best fit you have a key for."""
    have = usable(s)
    if not have:
        return None
    if s.provider in have:
        return s.provider
    return next(p for p in _order(s, text) if p in have)


def backups(s: Settings, text: str, first: str) -> list[str]:
    """The brain for this message, then the others you have, in the order that suits it: who answers when a brain
    does not."""
    return [first] + [p for p in _order(s, text) if p in usable(s) and p != first]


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
    have = usable(s)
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
    have = usable(s)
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


# --------------------------------------------------------------------------- try a brain before switching to it

TRIAL_TOOL = {"name": "calculate", "description": "Work out an arithmetic expression exactly.",
              "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}


async def trial(s: Settings, provider: str, model: str = "") -> dict[str, Any]:
    """Three short checks of a brain, before you switch to it: a plain answer, using a tool the way Atlas needs, and
    following an exact instruction. Nothing is saved and no tool of yours runs (the calculator here is Atlas's own)."""
    import time

    from .builtin import calculate

    if provider not in PROVIDERS:
        raise llm.LLMError("Unknown AI brain.")
    key, model = s.key_for(provider), model or PROVIDERS[provider]["model"]
    if not key:
        raise llm.LLMError(f"{label(provider)} has no key yet.")
    kind = PROVIDERS[provider]["kind"]
    checks: list[dict[str, Any]] = []
    start = time.perf_counter()

    async def one(name: str, run) -> None:
        t = time.perf_counter()
        try:
            ok, detail = await run()
        except llm.LLMError as exc:
            ok, detail = False, f"did not answer ({short_reason(str(exc))})"
        checks.append({"name": name, "ok": ok, "detail": detail[:200], "seconds": round(time.perf_counter() - t, 1)})

    async def plain():
        r = await llm.complete(provider, key, model, "", [llm.user_message(
            "What is the capital of France? Answer with one word.")], [])
        return "paris" in r.text.lower(), r.text.strip()

    async def tool_use():
        q = llm.user_message("Use the calculate tool to work out 48271 * 913, then tell me the result.")
        r = await llm.complete(provider, key, model, "Use tools when asked.", [q], [TRIAL_TOOL])
        call = next((c for c in r.tool_calls if c.name == "calculate"), None)
        if call is None:
            return False, "did not use the tool: " + (r.text.strip() or "(no answer)")
        try:
            result = str(calculate(str(call.arguments.get("expression", ""))))
        except Exception as exc:  # noqa: BLE001 - a bad expression is the brain's mistake
            return False, f"sent the tool something it could not work out: {exc}"
        history = [q, r.assistant_message, *llm.tool_results_messages(kind, [(call, result, False)])]
        r2 = await llm.complete(provider, key, model, "Use tools when asked.", history, [TRIAL_TOOL])
        digits = r2.text.replace(",", "").replace(" ", "")
        return "44071423" in digits, r2.text.strip() or "(no answer after the tool)"

    async def exact():
        r = await llm.complete(provider, key, model, "", [llm.user_message(
            "Reply with exactly the word READY in capital letters and nothing else.")], [])
        return r.text.strip().strip(".!\"'`") == "READY", r.text.strip()

    await one("a plain answer", plain)
    await one("using a tool", tool_use)
    await one("following an exact instruction", exact)
    passed = sum(c["ok"] for c in checks)
    return {"provider": provider, "label": label(provider), "model": model, "checks": checks, "passed": passed,
            "total": len(checks), "seconds": round(time.perf_counter() - start, 1),
            "verdict": ("Ready to use." if passed == len(checks) else
                        "Usable, with care." if passed == len(checks) - 1 else "Not ready for Atlas's work.")}
