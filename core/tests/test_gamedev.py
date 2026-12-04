"""Game development helpers: tool finder, technology map, learn guides, crafting planner and its memory."""

import asyncio
import json
from collections import Counter

import pytest

from atlas_core.gamedev import build_gamedev_tools, catalog, craft, learn
from atlas_core.security import Risk


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- tool finder


def test_tool_catalogue_shape():
    data = catalog.load_tools()
    assert len(data["tools"]) == 1039
    assert {s["license"] for s in data["sources"]} == {"CC0-1.0"}
    assert set(data["tags"]) == {"OSS", "FREE", "FREEMIUM", "PAID", "WEB", "AI"}
    for t in data["tools"]:
        assert t["name"] and t["url"].startswith(("http://", "https://")) and t["category"], t
        assert set(t.get("tags") or []) <= set(data["tags"]), t
    names = [t["name"].lower() for t in data["tools"]]
    assert len(names) == len(set(names))  # the two lists are merged without duplicates
    cats = catalog.categories()
    assert sum(c["count"] for c in cats) == 1039 and cats == sorted(cats, key=lambda c: -c["count"])


@pytest.mark.parametrize("query,expect", [
    ("pixel art", "Pixel Composer"),
    ("level editor", "LDtk"),
    ("tiles", "Tiled"),
    ("multiplayer", "Colyseus"),
    ("shaders", "Shadertoy"),
    ("sfx", "BBC Sound Effects"),
])
def test_tool_search_finds_the_obvious_tool(query, expect):
    names = [t["name"] for t in catalog.search_tools(query, limit=8)]
    assert expect in names, (query, names)


def test_tool_search_filters():
    free = catalog.search_tools("sprite", tags=["FREE"], limit=50)
    assert free and all({"FREE", "OSS"} & set(t["tags"]) for t in free)  # open source counts as free
    web = catalog.search_tools("", tags=["WEB", "FREE"], limit=100)
    assert web and all("WEB" in t["tags"] for t in web)
    audio = catalog.search_tools("", category="audio", limit=100)
    assert audio and all("audio" in (t["category"] + t.get("subcategory", "")).lower() for t in audio)
    assert len(catalog.search_tools("", limit=1000)) == 100  # capped
    assert catalog.search_tools("zzqqxxyy") == []


def test_short_words_match_whole_words_only():
    # "ai" must not match inside "maintain" or "detail"
    for t in catalog.search_tools("ai", limit=30):
        hay = " ".join([t["name"], t["category"], t.get("subcategory", ""), t["description"], *t["tags"]]).lower()
        assert catalog._has("ai", hay, catalog._tokens(hay)), t["name"]
    assert catalog._stem("networking") == "network" and catalog._stem("class") == "class" and catalog._stem("game") == "game"
    assert catalog._words("Multiplayer shaders") == ["multiplayer", "network", "shader", "render"]


# --------------------------------------------------------------------------- technology map


@pytest.mark.parametrize("query,heading", [
    ("networking", "Client Network System"),
    ("multiplayer", "Multiplayer Game Synchronization"),
    ("ui", "UI"),
    ("audio", "Sound"),
    ("shaders", "Graphic and Rendering"),
    ("game AI", "AI Assisted Game Production"),
    ("c#", "C# Language"),
    ("design patterns", "Design Patterns"),
])
def test_find_topic(query, heading):
    node, path = catalog.find_topic(query)
    assert catalog._clean(node["title"]) == heading, (query, path)
    assert path[0] == catalog.load_map()["root"]["title"] and path[-1] == node["title"]


def test_map_helpers():
    m = catalog.load_map()
    assert m["license"].startswith("MIT") and m["topics"] == 448
    root, path = catalog.find_topic("")
    assert root is m["root"] and path == [root["title"]]
    assert catalog.find_topic("zzqqxx") is None
    node, _ = catalog.find_topic("networking")
    outline = catalog.map_outline(node, 1)
    assert outline["title"] == "Client Network System" and outline["size"] > 100
    assert all("children" not in c for c in outline["children"])  # depth 1 stops there
    text = catalog.render_topic(node, depth=1)
    assert text.splitlines()[0] == "Client Network System" and "  - protocol" in text
    long = catalog.render_topic(m["root"], depth=9, max_lines=40).splitlines()
    assert len(long) == 41 and long[-1].strip().startswith("... (more below")  # 40 lines, then a note
    assert catalog._clean("2.2.1.Network and Communication") == "Network and Communication"


# --------------------------------------------------------------------------- learn guides


def test_guides():
    ids = [g["id"] for g in learn.GUIDES]
    assert ids == ["unreal-enginewire", "unreal-flopperam", "blender-to-unreal", "gameframework-ellanjiang",
                   "gameframework-flipwebapps", "sfml-book", "gamedevmind", "tool-finder"]
    for g in learn.GUIDES:
        assert g["title"] and g["summary"] and g["sections"] and g["source"].startswith("https://github.com/")
        assert g["license"], g["id"]
        text = learn.render(g)
        assert g["title"] in text and f"licence: {g['license']}" in text
        pub = learn.public(g)
        assert json.loads(json.dumps(pub)) == pub and pub["sections"][0]["items"]
    assert learn.find_guide("sfml-book")["id"] == "sfml-book"
    assert learn.find_guide("blender")["id"] == "blender-to-unreal"
    assert learn.find_guide("unity framework")["id"] == "gameframework-ellanjiang"
    assert learn.find_guide("zzz") is None
    # the licences that limit reuse are spelled out, not hidden
    assert "GPL" in learn.find_guide("blender-to-unreal")["license"]
    assert "commercial" in learn.find_guide("sfml-book")["license"]


# --------------------------------------------------------------------------- crafting planner


def test_say_and_parse():
    assert craft.say(1, "planks") == "1 plank" and craft.say(2, "planks") == "2 planks"
    assert craft.say(16, "torch") == "16 torches" and craft.say(2, "compass") == "2 compasses"
    assert craft.say(5, "cobblestone") == "5 cobblestone" and craft.say(1, "crafting_table") == "1 crafting table"
    assert craft.parse_items("2 iron pickaxes and 16 torches") == Counter({"iron_pickaxe": 2, "torch": 16})
    assert craft.parse_items("arrows x 8") == Counter({"arrow": 8})
    assert craft.parse_items("a stack of torches") == Counter({"torch": 64})
    assert craft.parse_items("two stacks of cobblestone") == Counter({"cobblestone": 128})
    assert craft.parse_items("an iron pickaxe; 3 Oak Logs") == Counter({"iron_pickaxe": 1, "log": 3})
    assert craft.parse_items({"stick": "2", "coal": 0}) == Counter({"stick": 2})
    assert craft.parse_items("") == Counter()
    with pytest.raises(craft.PlanError, match="whole number"):
        craft.parse_items({"stick": "lots"})
    with pytest.raises(craft.PlanError, match="too many"):
        craft.parse_items("200000 sticks")
    assert craft.parse_items("diamond pick") == Counter({"diamond_pickaxe": 1})  # a common short name
    with pytest.raises(craft.PlanError, match="Did you mean iron sword\\?"):
        craft.parse_items("iron sord")
    with pytest.raises(craft.PlanError, match="Did you mean diamond pickaxe, "):
        craft.parse_items("diamond pickax")
    # an inventory may hold things there is no recipe for
    assert craft.parse_items("1 netherite pickaxe", strict=False) == Counter({"netherite_pickaxe": 1})


def test_plan_from_scratch():
    p = craft.plan("1 diamond pickaxe")
    assert len(p.steps) == 14
    assert dict(p.raw) == {"log": 3, "cobblestone": 11, "raw_iron": 3, "coal": 1, "diamond": 3}
    assert p.keeps == ["crafting_table", "wooden_pickaxe", "stone_pickaxe", "furnace", "iron_pickaxe"]
    assert dict(p.leftover) == {"planks": 1}
    # every step can be done when its turn comes: gathered first, tools before the blocks that need them
    made: Counter = Counter()
    for s in p.steps:
        assert s["type"] in ("mine", "craft", "smelt", "gather") and s["text"]
        if s.get("tool"):
            assert craft._tool_ok(s["tool"], made), s
        if s.get("station"):
            assert made[s["station"]], s
        made.update(s["goal"])
    assert made["diamond_pickaxe"] == 1
    text = p.text()
    assert text.startswith("Plan for 1 diamond pickaxe (Java Edition 1.20 recipes, 14 steps):")
    assert "Left over: 1 plank." in text and "You keep: crafting table, wooden pickaxe" in text


def test_plan_uses_the_inventory():
    p = craft.plan("16 torches", "1 wooden pickaxe, 3 logs")
    assert [s["goal"] for s in p.steps] == [{"planks": 4}, {"stick": 4}, {"coal": 4}, {"torch": 16}]
    assert dict(p.used) == {"log": 1} and dict(p.leftover) == {"planks": 2} and dict(p.raw) == {"coal": 4}
    assert "Uses from your inventory: 1 log." in p.text()
    # with a better pickaxe, cobblestone is one step
    p = craft.plan("two stacks of cobblestone", {"netherite_pickaxe": 1})
    assert len(p.steps) == 1 and p.steps[0]["goal"] == {"cobblestone": 128}
    # nothing to do
    assert craft.plan("1 stick", "4 sticks").text() == "You already have everything for 1 stick."


def test_plan_fuels():
    p = craft.plan("iron chestplate", {"charcoal": 1})
    assert len(p.steps) == 11 and p.fuel == "charcoal" and p.used["charcoal"] == 1
    assert any(s["type"] == "smelt" for s in p.steps)
    p = craft.plan("1 iron ingot", "", fuel="planks")
    assert p.fuel == "planks" and "coal" not in p.raw


def test_bigger_plans():
    assert len(craft.plan("1 enchanting table").steps) == 20
    p = craft.plan("2 compass, 3 shears", "1 iron pickaxe")
    assert len(p.steps) == 11 and p.raw["raw_iron"] == 14 and p.leftover["redstone"] == 2


def test_plan_errors():
    with pytest.raises(craft.PlanError, match="I don't have a recipe for 'netherite pickaxe'"):
        craft.plan("netherite pickaxe")
    with pytest.raises(craft.PlanError, match="Say what to make"):
        craft.plan("")


def test_every_recipe_can_be_planned():
    for item in craft.RECIPES:
        p = craft.plan({item: 1})
        assert p.steps or item in ("air",), item
        made = Counter()
        for s in p.steps:
            made.update(s["goal"])
        assert made[item] >= 1, item


def test_plan_memory(tmp_path):
    mem = craft.PlanMemory(tmp_path / "craft_plans.json", keep=5)
    goal = Counter({"iron_pickaxe": 1})
    assert mem.recall(goal) == []
    for i in range(4):
        mem.record(goal, i % 2 == 0, f"try {i}")
    mem.record(Counter({"torch": 16}), True)
    got = mem.recall(goal)
    assert [r["note"] for r in got] == ["try 1", "try 2", "try 3"] and got[0]["goal"] == "1 iron_pickaxe"
    for _ in range(5):
        mem.record(Counter({"torch": 16}), True)
    assert mem.recall(goal) == []  # only the newest 5 are kept
    mem.path.write_text("{broken")
    assert mem.recall(goal) == []


# --------------------------------------------------------------------------- the tools


def test_gamedev_tools(tmp_path):
    tools = build_gamedev_tools(tmp_path)
    assert set(tools) == {"gamedev_tools", "gamedev_map", "gamedev_learn", "craft_plan", "craft_plan_result"}
    assert {t.category for t in tools.values()} == {"gamedev"}
    assert tools["craft_plan_result"].risk({}) == Risk.PERSONAL
    assert all(t.risk({}) == Risk.READ for n, t in tools.items() if n != "craft_plan_result")

    found = run(tools["gamedev_tools"].run({"query": "pixel art editor", "tags": ["FREE"], "limit": 3}))
    assert found.ok and len(found.data["tools"]) == 3 and "CC0" in found.output
    none = run(tools["gamedev_tools"].run({"query": "zzqqxxyy"}))
    assert none.ok and "Categories:" in none.output

    m = run(tools["gamedev_map"].run({"topic": "networking", "depth": 1}))
    assert "Client Network System" in m.output and "GameDevMind by Gong Lei, MIT" in m.output
    assert "main areas" in run(tools["gamedev_map"].run({"topic": "zzqqxx"})).output

    listed = run(tools["gamedev_learn"].run({}))
    assert len(listed.data["guides"]) == 8
    assert "ssh" not in run(tools["gamedev_learn"].run({"topic": "sfml"})).output.lower()

    plan = run(tools["craft_plan"].run({"goal": "16 torches", "inventory": "1 wooden pickaxe, 3 logs"}))
    assert plan.ok and plan.data["memory"] == [] and "Last times" not in plan.output
    noted = run(tools["craft_plan_result"].run({"goal": "16 torches", "success": True, "note": "easy"}))
    assert noted.output == "Noted: the plan for 16 torches worked."
    again = run(tools["craft_plan"].run({"goal": "16 torches"}))
    assert "Last times: worked (easy)" in again.output
    bad = run(tools["craft_plan"].run({"goal": "netherite pickaxe"}))
    assert not bad.ok and "recipe" in bad.output
