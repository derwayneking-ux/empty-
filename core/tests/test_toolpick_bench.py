"""A small benchmark for the tool picker, scored the way Microsoft's TaskBench scores tool choice (recall and
precision of the chosen tool groups against hand-labelled answers).

The labels are our own judgement of which groups each request really needs. A miss (a needed group not offered)
is the costly mistake: the brain then has to spend a step on more_tools, or answers without the tool. An extra
group only costs tokens. So recall must stay high, and every miss is printed by name when it doesn't.
"""

import pytest

from atlas_core.toolpick import GROUPS, groups_for

# (request, groups it needs). Phrased the way the person talks to Atlas, Trinidad spellings and all.
CASES: list[tuple[str, set[str]]] = [
    ("what's the weather in Port of Spain tomorrow", {"everyday"}),
    ("play some soca music", {"everyday"}),
    ("set a timer for 10 minutes", {"everyday"}),
    ("convert 100 usd to ttd", {"everyday"}),
    ("add milk and bread to my shopping list", {"lists"}),
    ("what's on my calendar today", {"calendar"}),
    ("am I free on Friday afternoon", {"calendar"}),
    ("read my unread emails", {"email"}),
    ("call Mom", {"personal"}),
    ("when is my brother's birthday", {"personal"}),
    ("remember that my car insurance renews in March", {"memory"}),
    ("what did I tell you about my car insurance", {"memory"}),
    ("find my pdf about the land lease", {"files"}),
    ("tidy up my downloads folder", {"files"}),
    ("how much battery do I have left", {"system"}),
    ("is the internet down", {"system"}),
    ("how is Apple stock doing", {"finance"}),
    ("price of bitcoin right now", {"finance"}),
    ("find me a cheap flight from Port of Spain to Miami", {"travel"}),
    ("watch the price of that flight and alert me when it drops", {"watch", "travel"}),
    ("open notepad and type hello", {"computer"}),
    ("fill in the sign up form on that website", {"browser"}),
    ("summarise this youtube video https://youtu.be/abc", {"web"}),
    ("catch me up on what I missed", {"daily"}),
    ("give me today's news headlines", {"daily"}),
    ("I spent 250 dollars on groceries", {"money", "lists"}),
    ("log that I walked today", {"habits"}),
    ("quiz me on my spanish flash cards", {"learning"}),
    ("run my good morning routine", {"routines"}),
    ("add call the bank to my to-do list", {"tasks", "personal"}),
    ("email my brother the meeting time on my calendar", {"email", "calendar"}),
    ("check the news, add a dentist appointment on Friday and email my sister", {"daily", "calendar", "email"}),
    # Looser everyday wording, written before the picker was changed. All four of these were missed on 28 Nov.
    ("what's it like outside", {"everyday"}),
    ("turn it up", {"everyday"}),
    ("cheapest way to get to Miami", {"travel"}),
    ("what did I buy last week", {"money"}),
    ("ring my mother", {"personal"}),
    ("text my wife I'm running late", {"personal"}),
    ("is it going to rain later", {"everyday"}),
    ("how much did I spend this month", {"money"}),
    # Combined in from other projects (Dec 2026): skill packs and talk styles, game development, Unreal, MCP.
    ("help me brainstorm a name for my bakery", {"skills"}),
    ("talk like a caveman from now on", {"skills"}),
    ("switch to ultra terse replies", {"skills"}),
    ("find me a free pixel art editor", {"gamedev"}),
    ("which game engine should I use for a 2d platformer", {"gamedev"}),
    ("how do I craft a diamond pickaxe in minecraft", {"gamedev"}),
    ("is unreal connected", {"unreal"}),
    ("spawn a point light in my unreal level", {"unreal"}),
    ("what tools does my mcp server have", {"mcp"}),
]


def score():
    hit = needed = offered = 0
    misses = []
    for text, want in CASES:
        got = groups_for(text)
        hit += len(want & got)
        needed += len(want)
        offered += len(got)
        if want - got:
            misses.append((text, sorted(want - got)))
    return hit / needed, (hit / offered if offered else 0.0), misses


def test_labels_only_use_real_groups():
    for text, want in CASES:
        assert want <= set(GROUPS), text


def test_tool_picker_recall_and_precision():
    recall, precision, misses = score()
    print(f"\ntool picker: recall {recall:.0%}, precision {precision:.0%}, {len(CASES)} requests")
    for text, missing in misses:
        print(f"  missed {missing} for: {text}")
    assert recall >= 0.9, misses
    # Extra groups cost tokens on Groq's free per-minute limit, so keep them in check too.
    assert precision >= 0.6


if __name__ == "__main__":  # python tests/test_toolpick_bench.py prints the report
    r, p, m = score()
    print(f"recall {r:.0%}, precision {p:.0%}")
    for t, g in m:
        print("missed", g, "for:", t)
