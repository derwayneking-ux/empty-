# Pipeline tools (creator uploads, 2026-11-29)

Status labels follow CLAUDE.md §3: **creator-established**, **design interpretation**, **new proposal**.

## What the creator supplied (creator-established)

| File (kept unchanged in `sources/tools/`) | What it is | Licence |
| --- | --- | --- |
| `Blender-For-UnrealEngine-Addons-release.zip` | Blender add-on that batch-exports static meshes, skeletal meshes, animations, collisions, sockets, cameras and sequencer content to Unreal Engine 4/5, in a UE folder layout | GPL-3.0 |
| `unrealcv-5.2.zip` | UnrealCV 1.1.2: UE plugin plus Python client. An outside script can move cameras and grab lit, depth and object-mask images from a running game | MIT |

The creator said "use it". Both are recorded in `data/third_party.csv` with source and licence.

## How they fit the UE 5.8 plan (design interpretation)

### Blender for Unreal Engine: character and prop export

1. **Install:** in Blender on the creator's PC, open Edit > Preferences > Add-ons > Install, and pick the `blender_for_unrealengine` folder from the zip. Do not commit it into the game project; it is a tool.
2. **Units:** metres, scale 1.0. Every character owns its own skeleton, named after its record ID (`SK_PC_Derwayne`, `SK_ALLY_Matthew`, …), so build check 1 (character separation) can see it.
3. **Export:** export each height stage as a separate skeletal mesh plus physics asset (`SK_PC_Derwayne_H1`, `_H2`, …), matching `data/height_stages.csv`. Stages never share a mesh (rule 9).
4. **Matthew:** before export, measure him against `data/body_limits.json`. Rule 8 sets the leanness range; reject anything outside it.
5. **Waiting for source:** no character is modelled until **D4** (style) and **D6** (appearance references and heights) are answered.

### UnrealCV: optional visual test harness (new proposal)

- **Purpose:** after each build, fly a camera along fixed viewpoints and save frames, so the creator can review looks and changes show up as changed images. Later it could also check "is the creature visible from here" with object masks.
- **Script:** `tools/unrealcv/route_capture.py` is written but **never run**, because no UE project exists yet.
- **Risks:**
  - It is beta.
  - This copy is built for UE 5.2, and compiling it on 5.8 is unverified.
  - Its TCP server must be **disabled in shipping builds**.
- **Rule T2:** no build check or milestone may depend on it. If it doesn't compile on 5.8, we drop it and nothing else breaks.

## Still blocked

Nothing here can be tested until **D1** (engine), **D2** (PC specs, UE 5.8 installed) and **D3** (repository and Claude Code on that PC) are answered. Neither tool runs in the cloud session.
