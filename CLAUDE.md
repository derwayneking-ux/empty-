# King Gile: After Dark — standing rules for Claude Code

This file is the handoff from the design work (done in Claude chat) to the build (done here). Read it fully before touching the project. The creator is the bridge between the two sides and the final judge of how the game looks and feels.

Full design document: `docs/project-definition.md` (exported from the Claude Doc "King Gile: After Dark — Project Definition"). Section numbers below (§) refer to that document. If the file is missing, ask the creator to export it. Do not reconstruct it from memory.

## 1. What this project is

A large, fully 3D survival-horror adventure. The protagonist is a separate version of **Derwayne**, searching for his friends **Hailey** and **Matthew** after an unknown apocalypse. The world is large but purposeful, with connected regions (§5). Horror is psychological, environmental and aggressive, with occasional jumpscares. Jumpscares are never the only tool (§10).

**Status: nothing is implemented yet.** The design document is Stage A and B of the roadmap (§14). Your first job is Milestone 1 (section 8 below), once the blocking questions in section 10 are answered.

## 2. Non-negotiable creative rules

These come from the creator's own brief. If a task seems to conflict with any of them, stop and ask. Never choose silently.

Rules 1 to 15 use the same numbers as the creator's original brief, and the design document cites them by those numbers (for example, "rule 8" is Matthew's build). Rules 16 to 18 come from the creator's later additions.

1. The game is **fully 3D.**
2. The protagonist is **a separate version of Derwayne**, searching for Hailey and Matthew.
3. The **two antagonist Derwaynes are antagonists, not the protagonist.** Never merge them with each other or with the protagonist.
4. Antagonist roster: Hailey B, Hailey R, Elena, Vinisha, Maya, and two antagonist Derwaynes. Keep each one's identity, abilities, appearance and differences exactly as the source sheets give them.
5. The ally Hailey (called "Hailey HR" in some notes) stays separate from the antagonists Hailey R and Hailey B, unless the creator explicitly confirms they are the same person.
6. The creator's original martial art, **The Seven Pillars**, is the foundation of protagonist-side combat. It is not generic boxing, karate or MMA.
7. Boxing is only a secondary influence or side-profile element where the sources support it. It never becomes the identity of the style.
8. **Matthew must not be heavily muscular.** He has a natural, lean or ordinary build. The bodybuilder-style energy reference image is for colour and motion only.
9. **Hailey and the protagonist Derwayne get carefully staged, gradual height increases.** No sudden jumps, no exaggeration, no sudden proportion changes. Test every stage with rig, animation, camera and collision before it is used.
10. **Telekinesis** is a late ability that starts weak and develops gradually. It is not a starting power. It is a separate track from the colour magic (conflict C2).
11. Keep the apocalypse **mysterious.** Do not turn theories into canon without approval.
12. Horror is psychological fear, disturbing imagery, aggressive encounters, environmental dread, dangerous creatures, human threats and occasional jumpscares. Jumpscares are never the only source of fear.
13. The game is large and varied, but **every region has a purpose.** No empty land that exists only to make the map look big.
14. No goofy, cheap or weightless look, and no collection of unrelated assets. Visual and animation quality stays consistent.
15. Never silently remove, rewrite or simplify a power or fighting technique the creator supplied. Preserve it and document proposed changes separately.
16. Late-game magic colours: **Derwayne purple, Hailey baby blue, Matthew blue with emerald-green stripes.**
17. Powers never replace physical fighting styles. The trio can hurt, disrupt, repel, survive and force a retreat. They must **never overpower the Invaders.**
18. Elena and Hailey R are not to be drawn in dresses (the creator's instruction for the AFTER DARK film, kept here until the creator says otherwise).

Plot items from the addendum (the Second Silence, the Continuity Project, the eight acts, factions, creature names, region names) are **proposals**, not canon (§2, §18).

## 3. Honesty rules

- Never say a feature is done unless it is implemented **and tested**.
- Never claim a look is approved from reading code. Only the creator approves how something looks, by playing the build.
- Keep three things apart in every document and commit message: **creator-established**, **design interpretation**, **new proposal.**
- Record conflicts and ask. Do not secretly resolve them.
- Do not hide unfinished systems behind menus or placeholders. Do not fill the world with low-quality assets to look further along.
- Anything that adds a story change, a new power, a new relationship, a death or an irreversible event needs an approval line first (section 9).

## 4. Characters: fixed record IDs

Code, assets, dialogue and saves use the ID, never the display name. Each record owns its own mesh, skeleton profile, voice set and ability set. Debug views show the ID next to the name. Dialogue uses IDs as speaker keys.

| Record ID | Who | Notes |
| --- | --- | --- |
| `PC_Derwayne` | Protagonist Derwayne | Playable. Lean-athletic. Gradual height stages. Purple magic and telekinesis are separate late tracks |
| `ALLY_Hailey` | Hailey (alias "Hailey HR") | Gradual height stages with no added bulk. Baby-blue magic |
| `ALLY_Matthew` | Matthew | Lean or ordinary build, never muscular. Blue magic with emerald stripes |
| `INV_HaileyR` | Hailey R | Twin of Hailey B. Light, velocity, photon orbs |
| `INV_HaileyB` | Hailey B | Twin of Hailey R. Timeline-blade, string weaving, spirit realm |
| `INV_Elena` | Elena | Shadow sovereign |
| `INV_Vinisha` | Vinisha | Elemental sovereignty. Nothing beyond the board is known |
| `INV_Maya` | Maya | Glitch look, root-level authority. Not a conventional computer villain |
| `INV_DerwayneAuthor` | Author Derwayne | Rule-setter. 20% form, self-limited |
| `INV_DerwayneSecond` | Second antagonist Derwayne | **Empty.** No sheet exists yet. Never invent one |

Full details and source status: §3. The records start as stubs. Fill only what the source states.

## 5. Engine and code rules

- **Engine: Unreal Engine 5.8**, locked for the whole project (§12). Fallback if the PC cannot run it: Godot 4. That decision belongs to the creator.
- **Gameplay logic is C++.** Blueprints stay thin (visual wiring only), because Claude Code cannot read or diff binary Blueprints.
- **Data lives in text files** in the repository (CSV or JSON), imported as DataTables: character records, moves, powers, height stages, scenarios, approvals.
- Modules talk through events and interfaces so each can be tested alone (§13): character records, movement and camera, combat, health/injury/stamina, powers, perception and noise, enemy brains, pursuit system, pacing director, scenario library, world state, inventory/interaction/dialogue/missions, audio, streaming and performance, UI and accessibility, save and load.
- Experimental UE 5.8 features (the MCP plugin, markerless motion capture, Fast Geometry Streaming) may be used, but **nothing critical may depend on them** (§15, T2).
- Support **both first-person and third-person** as real, separate camera systems, not a camera moved inside the model (§6).
- Record the source and licence terms of every third-party asset when it is added.

## 6. Checks the build must enforce (§13)

Each check must be **proven by breaking it on purpose**: feed it a deliberate violation and confirm it fails.

1. **Character separation.** Fail if two record IDs share an asset or ability.
2. **Source tags.** Every move and power has one of `CREATOR_DEFINED`, `CREATOR_INCOMPLETE`, `CLIP_INTERPRETED`, `PROPOSED`, `TECH_REQUIREMENT`. A `PROPOSED` entry fails the build unless the approvals file has a matching line.
3. **Height stages.** Each stage has its own proportions, rig scale, camera offset, collision capsule and animation set, and has passed its rig, animation, camera and collision tests. Stages change only at story gates, never mid-scene.
4. **Matthew's build.** A leanness range in his body data. Reject values outside it.
5. **Scare registry.** Every jumpscare is listed with trigger, cooldown and conditions. An unlisted scare cannot fire.
6. **World-state variables.** Fail if a variable is written and never read.
7. **Power tracks.** Telekinesis and colour magic stay separate. Telekinesis unlocks only at its late story gate.
8. **Truth ledger.** The hidden mystery data is readable only by the story system, never by AI behaviour or the pacing director.

## 7. AI and horror rules (§10, §13)

- **One noise contract.** Creatures hear what the player hears.
- No creature knows where the player is unless one of its senses tells it. No impossible player tracking.
- The **pursuit system** has seven phases: suspicion, detection, pursuit, route pressure, breaking contact, search, resolution. Every phase has an exit. A chase the player cannot escape is a bug.
- The **pacing director** chooses moments but never gives enemies information.
- Both cameras must stay usable. No forced shake or excessive motion.
- Accessibility is built from the start: subtitles, remapping, camera-shake and head-bob sliders, field-of-view control, scare-intensity options.

## 8. Milestone 1: greybox foundation (§17)

A playable grey-box Intake-to-Transit-Yard corridor with a stand-in body, both cameras, one honest enemy, save and load, and the checks running. No final art.

Build order:

1. Environment check: confirm the creator's Windows PC meets Epic's recommended specs and that UE 5.8 with its C++ tools is installed. Create the project in version control with this file at its root.
2. Data pipeline: text files for character records, moves, powers, height stages, scenarios. Stub records only, no invented canon.
3. Build checks, first version (section 6 above).
4. Character controller with both cameras. Walk, run, crouch, vault. One height stage with capsule and camera offset read from data.
5. Interaction: one door, one switch, one note, one hiding place, usable in both views.
6. Perception and one enemy: sight and hearing through the noise contract. A stand-in Stalker working through the pursuit phases on the navigation mesh, with a debug view of what it senses. It can lose the player and give up.
7. Save and load: versioned format. Restores position, door state, objective and enemy state.
8. Greybox corridor with a loop, a squeeze point and a place to break line of sight.
9. Debug tools and a performance baseline on the creator's PC.
10. The report (section 11).

Done means: controller and cameras work with no clipping; the enemy never reacts to something none of its senses detected (proved by a test); every pursuit phase can be entered and left, with a working escape; save mid-chase and reload gives the same state, and an old save either loads or says clearly it cannot; every build check fails on a deliberate violation and passes on clean data; a frame-time baseline is recorded.

**Out of scope for Milestone 1:** final character models, Seven Pillars combat, hit reactions beyond a basic test, telekinesis and colour magic, music, the real horror sequence, final art. Each waits on source material or approvals.

## 9. Approvals

The creator's answers go in `data/approvals.md`, one line each: date, decision, and the record or system affected. A build check reads it. Do not create approval lines yourself, and do not treat a working default as an approval.

## 10. Questions that block work (§18)

Before Milestone 1: **D1** engine confirmed; **D2** the PC's specs and whether UE 5.8 is installed; **D3** repository location and Claude Code on that PC.

Before art and combat: **D4** realistic or anime style (the plan assumes realistic); **D5** the Seven Pillars Style Notes; **D6** appearance references and heights for Derwayne, Hailey and Matthew; **D7** each friend's fighting profile; **D8** confirm no dresses for Elena and Hailey R; **D9** what "SCS" means.

Before story and antagonist work: **D10** full power sheets and the second Derwayne's sheet; **D11** Hailey HR identity; **D12** telekinesis and purple magic as two tracks; **D13** whether the purple connection between the protagonist and the Author Derwayne is deliberate; **D14** Collapse versus Second Silence naming; **D15** Maya's tone.

If you hit one of these, stop that part of the work, say which question blocks it, and carry on with anything that is not blocked.

## 11. Report format after each session

Always report in four lists:

- **Complete:** implemented and tested, with how it was tested.
- **Incomplete:** started, with what is missing.
- **Broken:** failing, with the failure.
- **Waiting for source:** blocked on a question or file from the creator, naming which one.

Add: checks run and their results; anything that needs the creator to look at the screen (you cannot approve looks); any conflict with the rules above.

## 12. Game quality checklist (keep updated)

- [ ] No two record IDs share assets or abilities.
- [ ] Every move and power has a source tag, and every `PROPOSED` item has an approval line.
- [ ] Height stages tested for rig, animation, camera and collision.
- [ ] Matthew's proportions inside his leanness range.
- [ ] Both camera views usable with no clipping or forced shake.
- [ ] Enemies behave fairly: honest senses, every pursuit phase has an exit.
- [ ] Every scare is in the registry.
- [ ] Saves work across major story changes, and old saves load or say why not.
- [ ] Missions completable. Required characters appear in the right places. Story state consistent.
- [ ] Performance within the recorded budget.
- [ ] Audio correctly placed in space.
- [ ] Nothing hidden behind menus or placeholders. A written list of what is complete, incomplete, broken and waiting.

## 13. Working conventions

- Commit small and often, with messages that say what changed and which rule or milestone step it serves.
- Run the build checks before every report.
- Never delete the creator's files. Work on copies of source material.
- When unsure whether something is canon, treat it as a proposal and ask.
