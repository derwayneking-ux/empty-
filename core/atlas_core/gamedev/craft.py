"""A Minecraft crafting planner: turn a goal ("a diamond pickaxe") into ordered mine, craft and smelt steps.

The approach follows JARVIS-1 (CraftJarvis, "Open-World Multi-task Agents with Memory-Augmented Multimodal Language
Models", 2023): a goal becomes a list of sub-goals {goal: {item: n}, type: mine|craft|smelt}, each with the tool and
station it needs, and plans that worked are remembered and offered again. The recipe table and the planner are Atlas's
own (JARVIS-1's code carries no licence, so none of it is used). Recipes follow Java Edition 1.20; Bedrock differs in
a few places.

Planning works like a bill of materials: demand flows from the goal down to raw materials in an order where every
consumer of an item is counted before the item itself, so each item is made in one batch, then the steps are listed
raw-materials-first. Tools and stations (crafting table, furnace) count once and are not used up.
"""

from __future__ import annotations

import difflib
import json
import math
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EDITION = "Java Edition 1.20"


@dataclass(frozen=True)
class Recipe:
    how: str                      # mine | collect | craft | smelt
    makes: int = 1                # items per craft, or per block mined
    needs: tuple[tuple[str, int], ...] = ()
    table: bool = False           # needs a crafting table (3x3 grid)
    tool: str = ""                # least tool that mines the block
    source: str = ""              # where it comes from ("" when the item names it)
    note: str = ""
    verb: str = ""                # Chop, Dig... (default Mine or Collect)


def _c(makes: int, table: bool = True, **needs: int) -> Recipe:
    return Recipe("craft", makes, tuple(needs.items()), table)


def _m(source: str, tool: str = "", makes: int = 1, note: str = "", verb: str = "Mine") -> Recipe:
    return Recipe("mine", makes, (), False, tool, source, note, verb)


def _g(source: str, note: str = "") -> Recipe:
    return Recipe("collect", 1, (), False, "", source, note, "Collect")


def _s(item: str) -> Recipe:
    return Recipe("smelt", 1, ((item, 1),))


RECIPES: dict[str, Recipe] = {
    # wood
    "log": _m("trees", note="any kind of wood; by hand, an axe is faster", verb="Chop"),
    "planks": _c(4, False, log=1),
    "stick": _c(4, False, planks=2),
    "crafting_table": _c(1, False, planks=4),
    "wooden_pickaxe": _c(1, planks=3, stick=2),
    "wooden_axe": _c(1, planks=3, stick=2),
    "wooden_shovel": _c(1, planks=1, stick=2),
    "wooden_sword": _c(1, planks=2, stick=1),
    "wooden_hoe": _c(1, planks=2, stick=2),
    "chest": _c(1, planks=8),
    "ladder": _c(3, stick=7),
    "bowl": _c(4, planks=3),
    "door": _c(3, planks=6),
    "boat": _c(1, planks=5),
    "fence": _c(3, planks=4, stick=2),
    "sign": _c(3, planks=6, stick=1),
    # stone
    "cobblestone": _m("stone", "wooden_pickaxe"),
    "stone_pickaxe": _c(1, cobblestone=3, stick=2),
    "stone_axe": _c(1, cobblestone=3, stick=2),
    "stone_shovel": _c(1, cobblestone=1, stick=2),
    "stone_sword": _c(1, cobblestone=2, stick=1),
    "stone_hoe": _c(1, cobblestone=2, stick=2),
    "furnace": _c(1, cobblestone=8),
    "stone": _s("cobblestone"),
    "coal": _m("coal ore", "wooden_pickaxe"),
    "torch": _c(4, False, coal=1, stick=1),
    "charcoal": _s("log"),
    # iron
    "raw_iron": _m("iron ore", "stone_pickaxe"),
    "iron_ingot": _s("raw_iron"),
    "iron_pickaxe": _c(1, iron_ingot=3, stick=2),
    "iron_axe": _c(1, iron_ingot=3, stick=2),
    "iron_shovel": _c(1, iron_ingot=1, stick=2),
    "iron_sword": _c(1, iron_ingot=2, stick=1),
    "iron_hoe": _c(1, iron_ingot=2, stick=2),
    "iron_helmet": _c(1, iron_ingot=5),
    "iron_chestplate": _c(1, iron_ingot=8),
    "iron_leggings": _c(1, iron_ingot=7),
    "iron_boots": _c(1, iron_ingot=4),
    "bucket": _c(1, iron_ingot=3),
    "shears": _c(1, False, iron_ingot=2),
    "shield": _c(1, planks=6, iron_ingot=1),
    "rail": _c(16, iron_ingot=6, stick=1),
    "minecart": _c(1, iron_ingot=5),
    # gold and redstone
    "raw_gold": _m("gold ore", "iron_pickaxe"),
    "gold_ingot": _s("raw_gold"),
    "redstone": _m("redstone ore", "iron_pickaxe", 4, "4 or 5 per ore"),
    "compass": _c(1, iron_ingot=4, redstone=1),
    "clock": _c(1, gold_ingot=4, redstone=1),
    "piston": _c(1, planks=3, cobblestone=4, iron_ingot=1, redstone=1),
    "redstone_torch": _c(1, False, redstone=1, stick=1),
    "golden_apple": _c(1, gold_ingot=8, apple=1),
    # diamond
    "diamond": _m("diamond ore (deep underground, Y -50 to -64 is best)", "iron_pickaxe"),
    "diamond_pickaxe": _c(1, diamond=3, stick=2),
    "diamond_axe": _c(1, diamond=3, stick=2),
    "diamond_shovel": _c(1, diamond=1, stick=2),
    "diamond_sword": _c(1, diamond=2, stick=1),
    "diamond_hoe": _c(1, diamond=2, stick=2),
    "diamond_helmet": _c(1, diamond=5),
    "diamond_chestplate": _c(1, diamond=8),
    "diamond_leggings": _c(1, diamond=7),
    "diamond_boots": _c(1, diamond=4),
    "obsidian": _m("", "diamond_pickaxe", note="pour water on still lava to make it"),
    "enchanting_table": _c(1, book=1, diamond=2, obsidian=4),
    # gathered
    "sand": _m("", note="by hand; a shovel is faster", verb="Dig"),
    "glass": _s("sand"),
    "sugar_cane": _g("", "it grows at the edge of water"),
    "paper": _c(3, sugar_cane=3),
    "leather": _g("cows (0 to 2 each)"),
    "book": _c(1, False, paper=3, leather=1),
    "bookshelf": _c(1, planks=6, book=3),
    "wheat": _g("fully grown wheat crops"),
    "bread": _c(1, wheat=3),
    "apple": _g("oak or dark oak leaves (rare drop)"),
    "string": _g("spiders or cobwebs"),
    "feather": _g("chickens"),
    "flint": _g("gravel (a chance per block)"),
    "bow": _c(1, stick=3, string=3),
    "arrow": _c(4, flint=1, stick=1, feather=1),
    "wool": _g("sheep (use shears for more)"),
    "bed": _c(1, wool=3, planks=3),
}

TIERS = {"wooden": 1, "golden": 1, "stone": 2, "iron": 3, "diamond": 4, "netherite": 5}
STATIONS = ("crafting_table", "furnace")
FUELS = {"coal": 8.0, "charcoal": 8.0, "planks": 1.5, "log": 1.5}  # items smelted per fuel item

_ALIASES = {
    "wood": "log", "logs": "log", "oak_log": "log", "wood_log": "log", "tree": "log",
    "plank": "planks", "wooden_planks": "planks", "wood_planks": "planks", "oak_planks": "planks",
    "sticks": "stick", "table": "crafting_table", "workbench": "crafting_table", "crafting_bench": "crafting_table",
    "iron": "iron_ingot", "iron_ingots": "iron_ingot", "gold": "gold_ingot", "gold_ingots": "gold_ingot",
    "diamonds": "diamond", "torches": "torch", "cobble": "cobblestone", "iron_ore": "raw_iron", "gold_ore": "raw_gold",
    "golden_ingot": "gold_ingot", "oak_door": "door", "wooden_door": "door", "oak_boat": "boat", "oak_fence": "fence",
    "oak_sign": "sign", "white_wool": "wool", "white_bed": "bed", "redstone_dust": "redstone",
    "wooden_pick": "wooden_pickaxe", "stone_pick": "stone_pickaxe", "iron_pick": "iron_pickaxe",
    "diamond_pick": "diamond_pickaxe", "enchantment_table": "enchanting_table",
}
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "dozen": 12, "stack": 64, "a_stack_of": 64}


class PlanError(ValueError):
    pass


UNCOUNTABLE = {"cobblestone", "stone", "coal", "charcoal", "redstone", "sand", "glass", "paper", "leather", "string",
               "wheat", "bread", "obsidian", "wool", "flint", "raw_iron", "raw_gold", "sugar_cane", "planks", "shears"}


def say(n: int, item: str) -> str:
    """'3 iron ingots', '16 torches', '1 crafting table', '5 cobblestone'."""
    name = "plank" if item == "planks" and n == 1 else item.replace("_", " ")
    if n != 1 and item not in UNCOUNTABLE:
        name += "es" if name.endswith(("ch", "sh", "x", "s")) else "s"
    return f"{n} {name}"


def item_name(raw: str, strict: bool = True) -> str:
    """'Diamond Pickaxes' -> 'diamond_pickaxe'. Unknown items raise PlanError, or come back as written when not strict
    (an inventory can hold things the planner has no recipe for, such as a netherite pickaxe)."""
    s = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    s = re.sub(r"^minecraft_", "", s)
    for cand in (s, s[:-1] if s.endswith("s") else "", s[:-2] if s.endswith("es") else ""):
        if cand and cand in RECIPES:
            return cand
        if cand and cand in _ALIASES:
            return _ALIASES[cand]
    if not strict and s:
        return s
    close = difflib.get_close_matches(s, list(RECIPES), n=3, cutoff=0.75) if s else []  # spelling slips first
    close += [k for k in sorted(RECIPES) if s and (s in k or k in s) and k not in close]
    hint = f" Did you mean {', '.join(close[:4]).replace('_', ' ')}?" if close else ""
    raise PlanError(f"I don't have a recipe for {raw.strip()!r}.{hint}")


def parse_items(spec: Any, strict: bool = True) -> Counter:
    """{'stick': 2} or '2 iron pickaxes and 16 torches' -> Counter."""
    out: Counter = Counter()
    if not spec:
        return out
    if isinstance(spec, dict):
        for k, v in spec.items():
            try:
                n = int(v)
            except (TypeError, ValueError):
                raise PlanError(f"{k}: the count must be a whole number") from None
            if n < 0 or n > 100000:
                raise PlanError(f"{k}: the count must be between 0 and 100000")
            if n:
                out[item_name(str(k), strict)] += n
        return out
    for part in re.split(r",|;|\+|\band\b|\n", str(spec)):
        part = part.strip().lower()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*x?\s+(.+)$", part)
        m2 = re.match(r"^(.+?)\s*x\s*(\d+)$", part)
        if m:
            n, name = int(m.group(1)), m.group(2)
        elif m2:
            name, n = m2.group(1), int(m2.group(2))
        else:
            first, _, rest = part.partition(" ")
            if first in _WORDS and rest:
                n, name = _WORDS[first], re.sub(r"^(stacks?\s+)?of\s+", "", rest)
                if rest.startswith("stack"):
                    n = 64 * (_WORDS.get(first, 1) or 1)
            else:
                n, name = 1, part
        if n > 100000:
            raise PlanError(f"{name}: {n} is too many")
        out[item_name(name, strict)] += n
    return out


def _tool_ok(need: str, have: Counter) -> bool:
    tier, _, kind = need.partition("_")
    want = TIERS.get(tier, 1)
    return any(n > 0 and k.endswith("_" + kind) and TIERS.get(k.split("_", 1)[0], 0) >= want for k, n in have.items())


def _is_tool(item: str) -> bool:
    return item.rsplit("_", 1)[-1] in ("pickaxe", "axe", "shovel", "sword", "hoe")


@dataclass
class Plan:
    goal: Counter
    steps: list[dict[str, Any]] = field(default_factory=list)
    raw: Counter = field(default_factory=Counter)        # what to mine or collect
    leftover: Counter = field(default_factory=Counter)   # made but not used up
    keeps: list[str] = field(default_factory=list)       # tools and stations made on the way
    used: Counter = field(default_factory=Counter)       # taken from the inventory
    fuel: str = "coal"

    def to_json(self) -> dict[str, Any]:
        return {"goal": dict(self.goal), "edition": EDITION, "fuel": self.fuel, "steps": self.steps, "raw": dict(self.raw),
                "leftover": dict(self.leftover), "keeps": self.keeps, "from_inventory": dict(self.used)}

    def text(self) -> str:
        goal = ", ".join(say(n, k) for k, n in self.goal.items())
        if not self.steps:
            return f"You already have everything for {goal}."
        lines = [f"Plan for {goal} ({EDITION} recipes, {len(self.steps)} steps):"]
        lines += [f"{i}. {s['text']}" for i, s in enumerate(self.steps, 1)]
        if self.raw:
            lines.append("Gather in total: " + ", ".join(say(n, k) for k, n in self.raw.items()) + ".")
        if self.used:
            lines.append("Uses from your inventory: " + ", ".join(say(n, k) for k, n in self.used.items()) + ".")
        if self.keeps:
            lines.append("You keep: " + ", ".join(k.replace("_", " ") for k in self.keeps) + ".")
        if self.leftover:
            lines.append("Left over: " + ", ".join(say(n, k) for k, n in self.leftover.items()) + ".")
        return "\n".join(lines)


def _requirements(item: str, fuel: str) -> list[str]:
    """Everything that may have to exist before this item can be made: ingredients, tool, station, fuel."""
    r = RECIPES[item]
    out = [ing for ing, _ in r.needs]
    if r.tool:
        out.append(r.tool)
    if r.how == "craft" and r.table:
        out.append("crafting_table")
    if r.how == "smelt":
        out.append("furnace")
        if RECIPES[fuel].how != "smelt":  # charcoal cannot be made to burn for itself: it must already be owned
            out.append(fuel)
    return out


def _order(goal: list[str], fuel: str) -> list[str]:
    """Items reachable from the goal, each after everything that consumes or needs it (DFS post-order, reversed)."""
    seen: set[str] = set()
    post: list[str] = []
    stack: set[str] = set()

    def visit(item: str) -> None:
        if item in seen:
            return
        if item in stack:
            raise PlanError(f"the recipes for {item} loop back on themselves")
        stack.add(item)
        for dep in _requirements(item, fuel):
            visit(dep)
        stack.discard(item)
        seen.add(item)
        post.append(item)

    for g in goal:
        visit(g)
    return post[::-1]  # consumers first


def plan(goal: Any, inventory: Any = None, fuel: str = "") -> Plan:
    """Ordered steps to make the goal from the inventory. fuel: coal (default), charcoal (only if owned), planks or log."""
    want = parse_items(goal)
    if not want:
        raise PlanError("Say what to make, for example '1 diamond pickaxe' or '16 torches'.")
    inv = parse_items(inventory, strict=False)
    fuel = item_name(fuel) if fuel else next((f for f in ("coal", "charcoal") if inv[f] > 0), "coal")
    if fuel not in FUELS:
        raise PlanError(f"{fuel.replace('_', ' ')} is not a fuel I plan with; use coal, charcoal, planks or log.")
    order = _order(list(want), fuel)
    demand: Counter = Counter(want)
    make: Counter = Counter()
    owned_fuel = 0  # charcoal burned from the inventory

    def need_once(item: str) -> None:
        """A tool or station: one is enough, and an equal or better tool already owned counts."""
        if item in STATIONS or not _tool_ok(item, inv):
            demand[item] = max(demand[item], 1)

    for item in order:
        short = max(0, demand[item] - inv[item])
        if short == 0:
            continue
        r = RECIPES[item]
        if r.how in ("mine", "collect"):
            make[item] = math.ceil(short / r.makes) * r.makes
            if r.tool:
                need_once(r.tool)
        elif r.how == "craft":
            runs = math.ceil(short / r.makes)
            make[item] = runs * r.makes
            for ing, n in r.needs:
                demand[ing] += n * runs
            if r.table:
                need_once("crafting_table")
        else:  # smelt
            make[item] = short
            demand[r.needs[0][0]] += short
            need_once("furnace")
            burn = math.ceil(short / FUELS[fuel])
            if RECIPES[fuel].how == "smelt":
                owned_fuel += burn
            else:
                demand[fuel] += burn
    if owned_fuel > inv[fuel]:  # not enough charcoal for all the smelting: plan with coal instead
        return plan(goal, inventory, "coal")

    p = Plan(Counter(want), fuel=fuel)
    for item in reversed(order):  # raw materials first, one batch per item
        n = make[item]
        if n <= 0:
            continue
        r = RECIPES[item]
        step: dict[str, Any] = {"goal": {item: n}, "type": r.how}
        if r.how in ("mine", "collect"):
            where = f"{n // r.makes} {r.source}" if r.makes > 1 else r.source
            text = f"{r.verb} {say(n, item)}" + (f" from {where}" if where else "")
            if r.tool:
                step["tool"] = r.tool
                tool = r.tool.replace("_", " ")
                text += f" with {'an' if tool[0] in 'aeiou' else 'a'} {tool} or better"
            if r.note:
                text += f" ({r.note})"
            p.raw[item] += n
        elif r.how == "craft":
            runs = n // r.makes
            ings = ", ".join(say(q * runs, k) for k, q in r.needs)
            text = f"Craft {say(n, item)} from {ings}" + (" at the crafting table" if r.table else " (the inventory grid is enough)")
            if r.table:
                step["station"] = "crafting_table"
            if item in STATIONS:
                text += ", then place it"
        else:
            burn = math.ceil(n / FUELS[fuel])
            text = f"Smelt {say(n, r.needs[0][0])} into {say(n, item)} in the furnace, burning {say(burn, fuel)}"
            step |= {"station": "furnace", "fuel": {fuel: burn}}
        step["text"] = text
        p.steps.append(step)

    for item in order:
        if item in STATIONS or _is_tool(item):
            if make[item] and item not in want:
                p.keeps.append(item)
            continue
        spare = inv[item] + make[item] - demand[item]
        if make[item] and spare > 0:
            p.leftover[item] = spare
    p.used = Counter({k: min(inv[k], demand[k]) for k in order if inv[k] > 0 and demand[k] > 0})
    if owned_fuel:
        p.used[fuel] += owned_fuel
    p.keeps.reverse()
    return p


# --------------------------------------------------------------------------- plan memory (JARVIS-1 style)


class PlanMemory:
    """Remembers how plans went, so a goal that worked before is offered with what was learned."""

    def __init__(self, path: Path, keep: int = 200):
        self.path, self.keep = path, keep

    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    @staticmethod
    def key(goal: Counter) -> str:
        return ", ".join(f"{n} {k}" for k, n in sorted(goal.items()))

    def record(self, goal: Counter, success: bool, note: str = "") -> dict[str, Any]:
        entry = {"goal": self.key(goal), "success": bool(success), "note": note.strip()[:500], "at": int(time.time())}
        rows = (self._load() + [entry])[-self.keep:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
        return entry

    def recall(self, goal: Counter) -> list[dict[str, Any]]:
        k = self.key(goal)
        return [r for r in self._load() if r.get("goal") == k][-3:]
