---
name: unreal-scene-builder
description: Use when the user wants Atlas to build or change something in their open Unreal Editor (place actors, lights, blueprints, materials, a level layout) through the Unreal bridge.
license: Proprietary (part of Atlas)
metadata:
  atlas:
    tools: [unreal_status, unreal_find, unreal_describe, unreal_run]
---

# Build in Unreal, one checked step at a time

Atlas reaches the Unreal Editor through one of two editor plugins: EngineWire (MCP over HTTP on port 3000) or the
UnrealMCP plugin from unreal-engine-mcp (TCP on port 55557). `unreal_status` says which one is answering.

## Steps

1. **Check the link.** Call `unreal_status`. If neither bridge answers, stop and tell the user what to open or
   install (the status result says which), instead of guessing.
2. **Say the plan in one short list** before changing anything: what will be created or changed, and where
   (level, folder, names). Ask only if a choice really changes the result.
3. **Find the exact capability.** Call `unreal_find` with two to four plain words ("spawn actor", "point light",
   "create blueprint"). Then `unreal_describe` the one you will use, so the parameters are exactly right.
4. **Run one change at a time** with `unreal_run`. Every change goes to the user for approval; deletes always do.
   Give actors clear names so you can find them again.
5. **Verify.** After each change, read the result back (for example list or find the actors you made). Report what
   the editor actually shows, not what you intended.
6. **Finish** with what now exists, what failed, and how to undo it (Ctrl+Z in the editor undoes most changes).

## Rules

- Never delete or overwrite the user's assets unless they asked for exactly that.
- Positions are in centimetres, Unreal's unit. Z is up.
- If a call fails, read the error, fix the parameters once, and try again. After a second failure, stop and explain.
