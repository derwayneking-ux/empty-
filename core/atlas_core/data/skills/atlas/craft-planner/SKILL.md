---
name: craft-planner
description: Use when the user asks how to get or craft an item in a Minecraft-style crafting game, or wants a step-by-step gathering and crafting plan from what they already have.
license: Proprietary (part of Atlas)
metadata:
  atlas:
    tools: [craft_plan, craft_plan_result]
---

# Crafting plans that start from the inventory

This follows the JARVIS-1 idea: break a goal into ordered sub-goals (mine, craft, smelt), each with what it needs,
and remember plans that worked.

## Steps

1. Get the goal item, how many, and what the user already has (ask once if unknown; an empty inventory is fine).
2. Call `craft_plan`. It returns ordered steps, the tools each step needs and whether a remembered plan was reused.
3. Present the steps as a numbered list. Group repeated mining ("mine 3 logs") and name the tool needed
   ("needs a stone pickaxe").
4. When the user says how it went, call `craft_plan_result` so the next plan for that goal starts from what worked.

## Rules

- The recipe book covers common survival items. If an item is not in it, say so instead of inventing a recipe.
- Quantities come from the planner. Do not round them.
