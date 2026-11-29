# King Gile: After Dark — Project Definition

Nov 29, 2026

## 1. Game identity

**King Gile: After Dark is a large, fully 3D survival-horror adventure set in the AFTER DARK universe.** A grounded young fighter, Derwayne, crosses a world broken by an event nobody understands to find his friends Hailey and Matthew. Along the way he learns that he himself is part of the mystery.

**Pitch line:** Survive the night that didn't end. Find your friends. Find out what you are.

**Five pillars. Every region, enemy, mission and ability must serve at least one:**

1. **Vulnerable, not helpless.** Derwayne fights with the creator's own martial art. Often, though, surviving means hiding, running, or reading how a threat behaves.
2. **The world tells the mystery.** The story comes through evidence, contradictions and places that change, not through long speeches.
3. **People worth losing.** The friendship between the three, plus survivors with mixed motives, gives the danger its weight.
4. **Gods walk here.** The Invaders are reality-level threats. You survive them, disrupt them and outwit them. You never out-punch them.
5. **The world remembers.** Choices, damage and discoveries stay in the world and change it.

**What it is not:** a fighting game with a dark filter, a walking simulator, an empty open world, a reel of jumpscares, or a superhero power fantasy.

**Working title:** *King Gile: After Dark* is provisional until the creator confirms it.

## 2. Source audit

**Only the written brief and one antagonist board are in hand. The character sheets, the Seven Pillars notes and the appearance references for the three friends are all missing.** Until they arrive, the plan only describes those parts and does not invent them.

### Sources received (2026-11-29)

| # | Source | Type | What it contributes | Authority |
| --- | --- | --- | --- | --- |
| S1 | Master Game Development Prompt (§1–27) | Text | The 15 creative rules, required systems, roadmap and first-task list | Creator, binding |
| S2 | Master Prompt Addendum | Text | Second Silence and Continuity Project plot, 8 acts, 5 factions, 100 situations, chase and jumpscare rules, art briefs | Its own text marks the plot as a proposal, not canon |
| S3 | The Second Silence: Expansion Directive | Text | The friends' magic colours, the power ceiling, the name "Invaders" | Creator, binding for colours and ceiling |
| S4 | The Second Silence: Master Game Expansion | Text + inspiration images | Power themes, 5-stage tables, named abilities, a second set of 100 ideas, 10 additions, a 10-phase plan | Colours are creator-stated. The named abilities are marked "proposed, not finalized" |
| S5 | Antagonist reference board (image) | Image | Names, titles, quotes and short ability lists for Hailey R, Hailey B, the Author Derwayne, Elena, Vinisha and Maya, plus the twins panel | Creator, binding visual source for the antagonists |
| S6 | Purple energy in cupped hands (image) | Image | Mood reference for Derwayne's purple magic | Mood only |
| S7 | Pale-blue wisps between two hands (image) | Image | Mood reference for Hailey's baby-blue magic | Mood only |
| S8 | Anime fighter with green and blue energy fists (image) | Image | Read as the energy reference for Matthew (blue with emerald). The figure is heavily muscular | Colour and energy motion only, **never his physique** (rule 8) |

### Known from earlier AFTER DARK work, but not attached here

- **AFTER DARK compendium** (the HTML character archive). This is probably where the full power sheets live.
- **Jucie** (a 63-page horror story, Beast 97/98/99 arc, featuring Derwayne, Vinisha, Hailey, Determine and Vastor). This existing horror material may hold canon for the game.
- **The creator's own fight videos.** The creator performs Derwayne and Hailey in them. They are the main movement reference for the Seven Pillars. They are not an appearance reference, because they use costume stand-ins.

### Missing (blocks the work listed)

- [ ] **The Seven Pillars: Style Notes.** Blocks the move list, stances and combat inputs.
- [ ] **Full power sheets** for Hailey B, Hailey R, Elena, Vinisha, Maya and the Author Derwayne. The brief cites exact figures (for example, Hailey R's power restraint and the Author's 20% form) that must come from the sheets.
- [ ] **The second antagonist Derwayne.** There is no sheet, and he is not on the board. His record stays empty.
- [ ] **Appearance references for protagonist Derwayne, Hailey and Matthew:** face, hair, clothing and build.
- [ ] **Heights:** starting height and final height for Derwayne and Hailey, plus Matthew's height.
- [ ] **Each friend's fighting-style profile.** The brief only has "remembered notes".
- [ ] **What "SCS" means** in Derwayne's Karate/SCS influences.

### Conflicts recorded (not silently resolved)

| # | Conflict | Where it comes from | Working assumption until the creator decides |
| --- | --- | --- | --- |
| C1 | Is the Second Silence the original apocalypse, or a second event after it? | S2 calls the first event "The Collapse" and the Second Silence a new phenomenon. S4 lists "The Second Silence" as one of the survivors' names for the apocalypse itself | Follow S2: the Collapse came first and the Second Silence is happening now. Survivors who use one name for both are part of the mystery |
| C2 | Are telekinesis and Derwayne's purple magic the same power? | S1 makes telekinesis his late-game ability. S3 and S4 give him purple distortion magic | Build them as two separate ability tracks, so either answer works |
| C3 | Matthew's energy image shows a bodybuilder | S8 against rule 8 | Use the image for colour and motion only |
| C4 | Realistic or anime 3D? | S1 asks for realistic presentation (skin that doesn't look like plastic). S5–S8 and the AFTER DARK film are in anime style | Realistic, because S1 says so repeatedly. Needs confirmation |
| C5 | Costumes for Elena and Hailey R | S5 shows them in gowns. For the AFTER DARK film, the creator asked that they not be drawn in dresses | No dresses until the creator confirms |
| C6 | Two sets of titles | S1 against S5 (for example, "Root Administrator" against "The Glitch") | Not a real conflict: each name is an alias on one record (see §3) |
| C7 | Maya's tone | S1 says she must not become a conventional computer-themed villain. S5's "Reality is just code" leans that way | Glitch is how she looks. Root-level authority is who she is |
| C8 | How many antagonist Derwaynes? | S1 says two. S5 shows one. S3 says "Derwayne(s)" | Two records. The second stays blank until his sheet arrives |
| C9 | Two lists of 100 ideas that overlap | S2 against S4 | Merged into one library with duplicates removed (§11) |
| C10 | "Hailey HR" against "Hailey" for the ally | Rule 5 against the rest of the brief | One ally record called Hailey, with "Hailey HR" as an alias. It never shares an ID with Hailey R |

## 3. Character identity table

**The cast has three Haileys and three Derwaynes, so every character gets a fixed record ID.** Code, assets, dialogue and saves refer to the ID, never to the display name.

| Record ID | Name and aliases | Side | Role | Defining rules | Source status |
| --- | --- | --- | --- | --- | --- |
| `PC_Derwayne` | Derwayne | Protagonist (playable) | Searching for Hailey and Matthew. His origin is a mystery | Lean-athletic build. Gradual height stages. Late-game purple magic (distortion). Late-game telekinesis (C2) | Appearance and fighting profile missing |
| `ALLY_Hailey` | Hailey (alias "Hailey HR") | Protagonist side | Friend with her own storyline | Striker-grappler: pressure, durability, finishing (from remembered notes). Gradual height stages with no added bulk. Baby-blue magic (preservation) | Appearance and profile missing |
| `ALLY_Matthew` | Matthew | Protagonist side | Friend, the "grinder" | **Lean or ordinary build, never muscular.** Boxing, wrestling, low kicks, adapts in the moment. Blue magic with emerald stripes (adaptation) | Appearance and profile missing |
| `INV_HaileyR` | Hailey R: The Photon, Aberration of Light, Ruler of Light, Sovereign of Radiance and Velocity | Antagonist (Invader) | Twin of Hailey B, and protective of her | Warm and caretaking. Light, velocity, photon orbs, micro-shifts in time, light constructs. *No More Light* has been used twice | On the board. Full sheet missing |
| `INV_HaileyB` | Hailey B: The Meta Editor, String Weaver and Spirit Realm Traveler, Sovereign of Souls and Narrative Foundation | Antagonist (Invader) | Twin of Hailey R | Quiet, elegant, brutal. Timeline-blade, string weaving, spirit-realm travel, meta edits, thread rewrite, The Ripping | On the board. Full sheet missing |
| `INV_Elena` | Elena: The Shadow Queen, Absolute Shadow Queen | Antagonist (Invader) | Shadow sovereign | Absolute shadow control, shadow constructs, abyssal dragon form, conceptual erasure. Blue Moon and Tenth Moon lead to Eternal Blue Eclipse | On the board. Full sheet missing |
| `INV_Vinisha` | Vinisha: The Elemental Crown | Antagonist (Invader) | Unknown beyond the board | Elemental sovereignty, storm sculpting, all elements, field control. **Nothing beyond what the board shows** | Board only. Sheet missing |
| `INV_Maya` | Maya: The Glitch, Root Administrator | Antagonist (Invader) | Architect of reality's structure | Root access, debugging, systems override, reality fractures. Ascended state: THE UNDEFINED VARIABLE | On the board. Full sheet missing |
| `INV_DerwayneAuthor` | Derwayne: The Author of Everything, Creator, Golden Law, Ceiling of All Existence | Antagonist (Invader) | Rule-setter | Declares and edits reality. 20% form, self-limited (the other 80% is unknown). Hedge of Protection, Purple-Eyed State, Manuscript absorption | On the board. Full sheet missing |
| `INV_DerwayneSecond` | Unknown | Antagonist | Unknown | **Kept empty.** Never merged with the Author or with the protagonist | Nothing supplied |

**Canon taken from the board:** Hailey R and Hailey B are twins ("One light. One blood. Two paths. Forever sisters.").

**Rules for keeping them separate (enforced in the build):**

1. Each record owns its own mesh, skeleton profile, voice set and ability set. A build check fails if any asset or ability is shared across two IDs without an approved exception.
2. Debug views always show the record ID next to the name.
3. Dialogue uses IDs as speaker keys, so a line written for Hailey R can never play on the ally Hailey.

**Open question:** the protagonist's magic is purple, and so is the Author Derwayne's look on the board. Is that a deliberate connection? Until the creator answers, the two use clearly different shades (the protagonist's violet with a white core, against the Author's gold-and-purple Golden Law), and the game implies no link.

## 4. Narrative premise

**Derwayne wakes in a dangerous place after an unknown stretch of time, in a world that something enormous has changed, and sets out to find Hailey and Matthew.** The personal search slowly opens into a larger one: what happened to the world, who the Invaders are, and why Derwayne exists at all.

*The Second Silence and the Continuity Project come from S2 and are proposals, not canon. Everything below is written so it can be changed.*

### What the player knows, and what stays open

- **Known from the start:** something catastrophic happened, people are missing, Derwayne's friends are out there, and the world is dangerous.
- **Held back:** what caused the catastrophe, whether it happened once or several times, what the Invaders want, what happened to the friends, and where Derwayne comes from.
- **Never confirmed without creator approval:** that Derwayne was created or reconstructed, any shared motive among the Invaders, and the true cause of the Collapse.

### How the mystery is kept honest

1. **A hidden truth ledger.** The writers keep a private list of possible answers, each marked *unapproved* or *approved*. The game never contradicts an approved truth. It may contradict an unapproved one on purpose.
2. **Every clue is tagged** with the explanations it supports or weakens: H1, *reconstructed by the Continuity Project*; H2, *existed before the Collapse*; H3, *something tied to the Invaders*. Until Act VI, at least two explanations must stay believable.
3. **One answer, one new question.** Each act settles at least one old question and raises one new one.
4. **The immediate goal is always clear.** The player always knows what to do next, even when they don't know why the world is like this.

### Eight-act story spine (proposal)

| Act | Title | Personal stakes | Mystery advance | What it opens up |
| --- | --- | --- | --- | --- |
| I | The Wake Signal | Survive, find shelter, follow a radio that says his name | His name appears in a record dated *before* the event that supposedly made him | Movement, stealth, the first chase, the first creature |
| II | The Living Ruins | First real traces of Hailey and Matthew | Survivors recognise him. Some fear him | Settlements, factions, trading, the first big faction decision |
| III | The Things That Remember | A voice from his past imitated by an entity | A location that repeats. Part of the Continuity Project. The aftermath of an Invader, seen but not met | The evidence board, a deeper fighting style |
| IV | The Friends Have Their Own Story | Separate reunions with Hailey and with Matthew. Neither reunion is clean | The friends have discoveries of their own, and they contradict each other | Playing alongside the friends. First accidental power flickers |
| V | The Second Silence | Settlements evacuate, turn hostile or vanish | The Silence is not a natural disaster. The Invaders become active | Regions change and routes are lost |
| VI | The Origin Beneath the World | Learning the truth about his creation in stages | Two believable explanations that cannot both be true | Weak, unreliable telekinesis. The first deliberate use of magic |
| VII | The Fractured World | Protecting people from forces they cannot beat | The Invaders' influences clash. Their motives may differ | Combined trio abilities. The first time they *interrupt* an Invader's objective |
| VIII | The Choice Beyond Survival | What the world should become | Some answers given. Something larger is shown to be coming | Endings decided by everything the player has done, not by a single good-or-evil meter |

**The reunion changes the adventure; it does not end it.** Once the three are together, Acts V to VIII are their shared fight against the Second Silence and the Invaders. Their powers never let them overpower an Invader.

## 5. World structure

**The world has nine connected regions around one hub city, plus two sealed facilities (the Intake and the Door Beneath the World), all linked underneath by a tunnel network that turns into shortcuts.** Each region adds at least one new mechanic, has its own look and sound, and changes on a revisit. Region names are provisional.

*(Region map diagram: see the Claude Doc. It shows The Intake leading through the Transit Yard to the Stopped City, the Underways linking every region, and the Door Beneath the World below everything.)*

The Intake leads out through the Transit Yard to the hub, the Stopped City. The Underways link every region and turn into shortcuts as the player opens them. The Door Beneath the World lies under everything. Region names are provisional, and the map shows how the regions relate, not where they sit on a real map.

| Region | Identity (look and sound) | Story purpose | New mechanic it teaches | Acts | Changes on revisit |
| --- | --- | --- | --- | --- | --- |
| **The Intake** | Sealed medical-industrial wing. Humming fluorescents, still-working machines with no operators | Where Derwayne wakes. The first Continuity Project clue | Stealth, inspecting objects, the first chase | I, VI | Deeper levels open in Act VI. The rooms he woke in have changed |
| **The Transit Yard** | Bus and rail depot. Rows of vehicles, a maintenance pit | The way out into the world. The scale of the outside becomes clear | Traversal during a chase: climb, squeeze through, break line of sight | I, V | A partly working train keeps a schedule nobody understands |
| **The Stopped City** (hub) | Dense streets where every clock shows a different time. Apartments, a market, a parking structure, a radio tower | The central hub. The Beacon Line tower. Factions meet here | Vertical routes, human encounters, faction trust | II–VIII | Blackouts, faction control and Second Silence damage change routes |
| **The Gatehouse** (settlement) | Walled survivor town at the city's edge. Warning bells, workshops | Safety, trading, people to protect. Home to the Beacon Line and the Ledger | Resting, trading, the consequence system | II–VIII | Thriving, overrun, relocated or lost, depending on choices |
| **The Quiet Streets** | Empty suburbs with abandoned routines. A school full of recordings. A village that "remembers" its residents | Hailey has been protecting survivors here | Mimics, sound tricks, protecting other people | II–IV, VII | Her shelter's fate follows the player's choices |
| **The Works** | Warehouses, machinery, security gates, generators | Breakers territory. Matthew's fight trail starts here | Power and generator choices, machinery hazards, closing gates | II–V | Power restored or left off changes enemies and access |
| **The Underways** | Drains, maintenance tunnels, flooded passages | Links every region. Signals in Hailey's voice from different years | Water, darkness, how sound travels, shortcuts | I–VIII | Flood levels, new shortcuts, a sealed door that eventually opens |
| **The Wildwood** | Forest and ridges. Weather, fog, ranger stations | Matthew's route. Evidence of a sealed site | Weather, visibility, being tracked outdoors | III–VI | The weather turns unnatural. Storm damage opens and closes routes |
| **The Quiet Ward** | Hospital and research campus | Records of the Continuity Project. A capture attempt on Derwayne | Records, choices about evidence, being detained | III–VI | Depends on whether the Ward trusts, studies or hunts him |
| **The Fracture** | Region with unstable borders where space folds | Two Invader influences that don't agree with each other | Rules that change, spotting inconsistencies | V–VII | Its borders move after major story events |
| **The Door Beneath the World** | The vast structure under everything | Where the origin is revealed and the endgame happens | Telekinesis puzzles, using powers together | VI–VIII | (Endgame) |

**Rules for how regions connect:**

- **Gates are physical or story-based, never invisible walls.** Examples: drain a tunnel by restoring a generator, repair a bridge, earn a faction pass.
- **The Underways turn into shortcuts** as the player opens them, so returning to a region gets faster over time.
- **Big landmarks stay visible from far away** (the radio tower, the Works' smokestacks, the Fracture's broken skyline), so the player can build a mental map.
- **Loading is hidden behind elevators, tunnels and heavy doors,** never a loading screen in the middle of a chase.

## 6. Gameplay loop

**The game runs on five nested loops, from second-to-second reading of the world up to the endings.** Each loop feeds the next one up, so the small choices the player makes add up to the big outcomes.

| Timescale | Loop | What the player does | What it feeds |
| --- | --- | --- | --- |
| Seconds | **Read and react** | Listen, look, move, choose: hide, run, fight, sneak or distract | Encounter outcome. Noise and light reach the AI |
| Minutes | **Encounter** | Suspicion, then detection, then a fight or pursuit, then breaking contact, then the enemy searches, then it resolves | Injuries, supplies used, world state (doors, damage), how wary that creature is |
| 30–60 min | **Expedition** | Leave a safe place with a goal, explore, find evidence, supplies and routes, deal with an event, then return or push on | New routes and shortcuts, clues, supplies, region state |
| Hours | **Chapter** | Main mission plus optional leads, faction requests, and traces of the friends | Faction trust, how the settlement is doing, unlocks, how much of the mystery is understood |
| Whole game | **Campaign** | Eight acts, two reunions, power awakenings, Invader events | Endings, what each region ends up like, how the trio's relationships stand |

### Rules for the loop

- **Most encounters offer at least two ways through:** fight, avoid, distract, negotiate or escape. A few are deliberately fight-only or escape-only, and the game sets them up so the player can tell.
- **Health and injury are separate.** Health is how much more you can take. An injury (arm, leg, ribs, exhaustion) changes how you move and fight until you treat it. A minor injury fades on its own. A serious one needs supplies or rest. None of them lock the player out of play.
- **Supplies are scarce but never a chore.** Medical supplies, food (used for recovery, not a hunger meter), batteries and tools. *Proposal:* no hunger or thirst meters. Cold and heat only apply in specific regions, as part of how that region is designed.
- **Getting better means new things you can do, not bigger numbers.** Fighting techniques get smoother with use and with training at safe places. Stamina, recovery, moving quietly and handling injuries improve. A late-game punch is better because it is better timed and better placed, not because it does three times the damage.
- **Powers come late, in stages, and are unreliable at first** (§7). Each friend has five stages. Telekinesis has four. Stages are tied to story events, not to an experience bar.
- **Height stages follow the story.** Derwayne's and Hailey's model stages change only at approved act breaks, never during play (§13).
- **Both camera views are first-class.** The player can switch between first and third person outside scripted moments. A few sequences lock the view on purpose, and the game hints at why.
- **Dying sends the player back to the last checkpoint with the world as it was saved.** Choices and lost characters don't reset. A repeated death in the same spot never adds extra punishment.

## 7. The Seven Pillars in 3D, and the trio's powers

**Combat is a style-neutral 3D frame that the Seven Pillars fill in, one move record at a time, each copied from the creator's own notes or videos with its source shown.** Until the Style Notes arrive, the frame has placeholder moves clearly marked `PLACEHOLDER`. Nothing gets the creator's name unless it came from the creator.

### Source-status tags (every move carries one)

| Tag | Meaning |
| --- | --- |
| `CREATOR_DEFINED` | Written by the creator and clearly defined |
| `CREATOR_INCOMPLETE` | Written by the creator but unfinished. Kept as it is, with the gaps listed |
| `CLIP_INTERPRETED` | Shown in a reference video. The interpretation is written down and waits for approval |
| `PROPOSED` | A design addition waiting for approval. Never presented as part of the creator's style |
| `TECH_REQUIREMENT` | Needed by the engine (for example, a recovery step), not a technique |

### What each move record holds

The creator's exact name for the move, its pillar or pillars, its source tag and reference (file and line, or video and timestamp), which characters use it, the stance it starts and ends in, its range band, the timing of each phase (anticipation, active, contact, follow-through, recovery), the reaction it causes, its stamina cost, its cancel windows, any interpretation notes, and its approval state.

### Pipeline from the creator's style to the game

1. **Extract.** Every named technique, stance, transition and principle from the Style Notes goes into the move table, using the creator's own wording.
2. **Review.** The creator confirms names, tags and character variations.
3. **Capture.** The creator's fight videos become animation using Epic's [MetaHuman Animator Markerless Motion Capture plugin](https://dev.epicgames.com/documentation/metahuman/metahuman-animation-from-mono-video-capture-in-unreal-engine), which turns ordinary single-camera video into full-body animation in Unreal Engine 5.8. It is still experimental, so a fallback is planned (§15).
4. **Clean up.** Fix the feet, the contact points and the timing. Set phase markers on the animation timeline.
5. **Test in the engine** against real enemies, then compare **side by side with the source clip.** The creator approves or sends it back.

### The combat frame (style-neutral until the notes arrive)

- **Range bands:** out of reach, kicking, punching, clinch. Ground fighting only if the Style Notes include it.
- **Footwork and balance:** stance width, weight on each foot, and centre of mass over the feet. A missed heavy strike shifts balance and leaves an opening.
- **Hit reactions** depend on direction, body area and force. Small hits are blended animation with a little physics. Ragdoll is used only for knockdowns and deaths.
- **Defence:** guard, footwork evasion, counters and clinch escapes, but **only the forms the Style Notes support.** Anything else is a marked placeholder.
- **Fatigue and injury** slow movement, lengthen recovery and narrow the cancel windows.
- **Different enemy bodies react differently:** humans, large creatures and abnormal anatomy each have their own reaction profile.
- **The environment is part of the fight:** walls, doors, railings, tight spaces, height differences and improvised objects.

### Each friend's identity (from remembered notes, to be checked against the Style Notes)

| Character | Role | Influences named in the brief | Physical rule |
| --- | --- | --- | --- |
| Derwayne | Opens the fight | Technical, fast, built on movement. Karate/SCS | Lean-athletic |
| Matthew | Grinds the opponent down | Boxing, wrestling, low kicks, adapting | Lean or ordinary. **Never bulky** |
| Hailey | Finishes | Striker-grappler, pressure, durability | Natural build, no added muscle |

All three are built on the Seven Pillars. Boxing stays a secondary influence and never becomes the identity of the style.

### The trio's late-game powers (colours set by the creator, abilities proposed)

The powers **add to, interact with and sometimes interfere with** the fighting style. They never replace it. A power attaches to a phase of an existing move (on contact, on evade, on recovery) and can misfire under stress or injury.

| Stage | Derwayne: purple, distortion | Hailey: baby blue, preservation | Matthew: blue with emerald stripes, adaptation |
| --- | --- | --- | --- |
| 1 | An accidental flicker during an emergency | Appears on its own when she protects someone | Streaks appear during hard physical effort |
| 2 | Limited effects that interrupt some threats | Limited protection, senses some abnormalities | Short bursts on purpose |
| 3 | More consistent. Can interact with abnormalities | Steadies allies. More dependable defence | Boosts movement. Interrupts some manifestations |
| 4 | Briefly distorts hostile effects and structures | Shields against dangerous effects in the environment | Redirects momentum |
| 5 | Indirect resistance to some Invaders, together with the others | Strong support without cancelling an Invader's power | Contributes to large-scale resistance |

The ability names in S4 (for example Violet Pulse, Blue Veil, Emerald Surge) stay tagged `PROPOSED`.

**The ceiling:** at their peak, the three can hurt, disrupt or repel an Invader, survive an encounter with one, or force it to retreat. They can never defeat, erase or overpower one.

### Telekinesis: four stages, Derwayne only

1. **Accident.** A small object moves. The player may not be sure it happened.
2. **First control.** He can move a light object a short distance, only while concentrating and still.
3. **Intermediate.** He can move chosen objects in the environment to make distractions or solve small puzzles.
4. **Advanced.** He can move heavier objects and some mechanisms, but stress, pain, exhaustion and interruptions still break it.

Telekinesis never solves a fight, a crossing or a puzzle on its own. How it relates to the purple magic is open question C2.

## 8. The Invaders: encounter design that respects the sheets

**No Invader is ever a health bar to empty.** Each one has a horror identity and a way of changing the rules of a space, and their encounters are about surviving, escaping, protecting someone, finding out the truth or interrupting what they are doing. Their powers stay exactly as the sheets describe. The protagonist's weakness creates the danger, not any shrinking of theirs.

### Six ways an Invader can appear

1. **Rumour.** Survivors, recordings and graffiti talk about them.
2. **Aftermath.** The player arrives after they have left. The place shows the scale of what happened.
3. **Witness.** They are seen at a distance and don't notice the player.
4. **Influence.** Their power changes the rules of an area while they are elsewhere.
5. **Encounter.** They are present. The goal is to survive, escape, protect someone, recover something or interrupt them.
6. **Message.** They communicate something that may be true, a lie, or impossible to understand.

**Pacing rule:** each Invader moves through rumour, then aftermath, then witness, then encounter, before any late-game resistance. Only one Invader is physically present per chapter, except in planned clash events (the Fracture, Act VII). Nothing assumes they share a motive.

| Invader | Horror identity | How their power changes play (translation, not a reduction) | Suits | Never |
| --- | --- | --- | --- | --- |
| **Hailey R** | Warmth that becomes frightening | Distance and timing stop being reliable: afterimages, doors that open a moment before they are touched, light that leads somewhere. *No More Light* appears only as a past event, seen in its aftermath | The Photon event, a witnessed act of destruction, an intervention nobody can explain | Generic energy blasts. Cruelty just to show power |
| **Hailey B** | Being hunted by something that edits reality | Continuity horror: an object whose history has changed, a note that rewrites itself, a corridor that has been "edited", visible threads. The Ripping is shown in its aftermath | The rewritten encounter, finding proof of what was changed | A loud, ordinary villain. Flashy attacks as her main tool |
| **Elena** | Shadow that changes what space is | Shadows act as doors and walls. Visibility flips: a flashlight can make things worse. The player's own shadow lags behind. The Blue Moon in the sky raises the threat across a region | Shadow Domain navigation. Her abyssal dragon form as a distant giant | Shadow as plain dark smoke or black particles |
| **Vinisha** | The balance of nature, enforced | Weather in places it shouldn't be, terrain and fields that rearrange, elemental crises to survive using the landscape and timing | The elemental disturbance, a region left marked | **Anything beyond the board** until her sheet arrives |
| **Maya** | Reality treated as a system she can administer | Object properties get edited, a region behaves as if it has been patched, the trio's powers stop working under her anti-power systems, and the player must tell real information from planted information | The glitching region, the false victory | A hacker cliché. Ever touching the player's real saves, settings or files |
| **Author Derwayne** | The rules themselves are his | Golden Law encounters: he declares a law for the encounter (*proposal:* for example, "no one in this room may run") and the goal must be met under it | The impossible confrontation, the broken rules | A martial-arts boss fight |
| **Second Derwayne** | Unknown | A slot is reserved in Acts V–VII | — | Being merged with the Author or the protagonist |

**Limits on the Invaders come only from** the sheets, the situation (an objective, a self-imposed restraint, a target elsewhere), or a rule the creator supplies. Any new limit is a proposal and goes on the approval list (§18).

## 9. Creatures and the human world

**There are eight creature families, each with its own senses, hunting cycle and counterplay, plus five human factions with real internal splits.** Every creature below is an original *proposal*. The test for each one: can the player learn it, and does it feel fair once they have?

### Creature families

| Family | Proposed creature | Senses | Behaviour cycle | How the player beats it | Home region |
| --- | --- | --- | --- | --- | --- |
| Stalker | **Hollowpace**: tall, thin, keeps pace at the edge of the light | Good sight in dim light, weak hearing | Watch, shadow, test (knocks, moves an object), then strike if the player is hurt and alone, or back off | Keep it in view, use light, stay with others | Stopped City, Quiet Streets |
| Mimic | **Callers**: small things that live inside walls and vents | Hearing | Record sounds and play them back with one detail wrong (the echo, a word, a loop) | Listen for the flaw. Check against the radio or a friend | Quiet Streets, the school |
| Territorial | **Warden**: large and armoured, guards one machine | Vibration, changes in machinery | Patrols a border marked with scratches and arranged objects. Never leaves it | Learn the border. Use machinery noise to distract it | The Works |
| Unstable | **Flicker**: a body slightly out of sync with the world | Sight, in short bursts | Short jitter-jumps. Always signalled about half a second ahead by static and warped light | Read the signal and step aside | Underways, the Fracture |
| Predator | **Drowner** (water) and **Runners** (packs) | Ripples, and the scent of injury | Search, detect, stalk, strike, drag, feed, retreat | Move slowly in water. Water and smoke break a pack's trail | Underways, Wildwood |
| Dormant | **Sleepers**: look like debris, statues or bodies | One fixed trigger per type (light on them, touch nearby, a voice) | Inactive until the trigger. Always foreshadowed by small clues | Spot the clue and avoid the trigger | Everywhere, used sparingly |
| Uncanny human | **The Returned**: people back from a disappearance, "unchanged" | Ordinary | Stand too still, repeat routines, answer a beat too late. Hostile only if the routine is broken | Tell them apart from the Unmoored. Don't interrupt their routine | Settlements, Quiet Streets |
| Major entity | **The Tall One** (a giant on the horizon that moves when nobody is looking). **The Keeper** (guards the Intake and is later understood differently). **The Choir** (a mass of Callers) | Unique to each | Each has its own encounter structure. Not every one is killed | Escape, avoid, watch, understand | Unique to each |

**Rules:** no creature knows where the player is unless one of its senses tells it. Imitations of the friends' voices are saved for story moments. Each family looks distinct in silhouette, movement and sound, not just in texture.

### Human factions (names provisional, from S2)

| Faction | Wants | Offers the player | Danger | Internal split | Base |
| --- | --- | --- | --- | --- | --- |
| **The Beacon Line** | To link the settlements and guide survivors | Radio leads on the friends, safe routes | Its leaders may be hiding something about the signals | Rescuers against the leaders who control the signals | Radio tower, the Gatehouse |
| **The Ledger** | Accurate records and controlled sharing | Trading, records, possibly files on Derwayne | Will withhold aid to stay in control | Archivists against rationers | The Gatehouse |
| **The Breakers** | Control of routes and salvage | Vehicles, repairs, armed escort | Brutal tolls. Takes captives | Traders against raiders | The Works |
| **The Quiet Ward** | To study abnormal conditions | Medicine, analysis of Derwayne's symptoms | May try to contain or study him | Healers against researchers | The Quiet Ward |
| **The Unmoored** | Acceptance and safety | Insight into the Second Silence | Feared and hunted by others | Hiding against organising | Scattered |

**Human behaviour types:** peaceful survivor, scavenger or thief, protector, hostile fighter, panicker, manipulator, someone who mistakes Derwayne for a threat, someone holding information, someone who has adapted in a disturbing way. People track morale, how suspicious they are of the player and what they have heard about him. They can flee, surrender, lie, bargain, or remember what the player did.

## 10. Horror pacing, lighting and audio

**Most of the fear comes from creature behaviour, darkness you can still find your way through, and sound you can trust.** Authored scares are rare, logged, and never repeated.

### Pacing

- **Every chapter follows a tension shape:** quiet, then unease, then dread, then an event, then uncertain aftermath, then relief. After a loud encounter, the player often can't tell for a while whether it is really over.
- **Scare registry.** Every authored scare is a logged entry: ID, which of the 10 jumpscare forms it uses, its setup, trigger and aftermath, and where it is placed. A build check rejects the same form used twice in a row in one region. *Proposal:* at most one authored jumpscare per expedition.
- **Scares have consequences:** the player gives away their position, drops an item, loses a route or finds a clue. A scripted scare that can't be avoided never punishes the player.
- **The pacing director only chooses moments.** It tracks a pressure value (recent danger, time since the last threat, time spent hiding) and opens or closes windows for events. It never moves a creature into view, tells it where the player is, or overrides a good hiding spot.

### Lighting

- **Dark you can still read.** Every region has a minimum brightness for navigation. Important objects are found through placement, contrast and sound, never by blanket brightness.
- **The flashlight is a tool with a cost:** it uses batteries, some creatures are drawn to it, and in Elena's areas it can make things worse.
- **Each region has its own light:** cold flickering fluorescents in the Intake, failing orange streetlights in the city, moonlight and fog in the Wildwood. Each is a starting proposal for the art team to test.
- **Many dynamic lights** (flashlights, flares, sparking machinery) use MegaLights, which is [production-ready in Unreal Engine 5.8](https://www.unrealengine.com/news/unreal-engine-5-8-is-now-available).

### Audio

- **One noise contract.** Creatures "hear" the same events the player hears, at the same loudness and through the same walls. If the player can hear it, so can they, and the other way round.
- **Sound behaves like real space:** walls muffle sound, rooms have their own echo, and footsteps change by surface. A sound behind two walls sounds like it.
- **Silence is an event.** The background sound drops out on purpose, then one sound that doesn't belong breaks the quiet.
- **Music does not announce every threat.** It uses adaptive layers driven by the encounter state, and some of the most frightening scenes have no music at all.
- **The mimic sound system** plays back recorded and authored lines with one deliberate flaw, so a careful player can learn to catch it.
- **Every major sound is tested on headphones and on speakers.** There is an optional headphone mode with 3D (HRTF) audio.

### Comfort and accessibility (not optional)

No extreme flashing. Sliders for camera shake, head bob and motion blur. Field-of-view control. Subtitles with size, background and the direction of important sounds. Volume per channel. Brightness and gamma calibration. Remappable controls. Horror should never depend on making the player feel physically sick.

## 11. Story structure and the scenario library

**The two lists of 100 ideas become one library of candidate events, stored as data. Each event has requirements, exclusions, outcomes and a test.** No playthrough sees every event. Some exclude each other, and many only unlock after earlier choices.

### Merging the two lists

Events keep their source IDs: `A##` for the Addendum (S2) and `E##` for the Expansion (S4). Overlapping pairs become one entry that carries both IDs, for example the flooded tunnel (A24 and E32), the forest pursuit (A25 and E35), and the face in the window (A32 and E41).

| Unified category | From S2 | From S4 | Main use |
| --- | --- | --- | --- |
| Opening and discovery | A1–A10 | E1–E10 | Acts I–III main missions, the mystery |
| Human encounters and factions | A11–A20 | E21–E30 | Faction missions, settlement state |
| Chases | A21–A30 | E31–E40 | Built on the reusable pursuit system (§13) |
| Sudden and psychological horror | A31–A40 | E41–E50 | The scare registry (§10) |
| Survival and environment | A41–A50 | E51–E60 | World events, region conditions |
| Moral decisions | A51–A60 | E61–E70 | The consequence system |
| The friends | A61–A70 | E11–E20 | Companion missions, reunions |
| Powers and telekinesis | A83–A85, A95 | E71–E80 | Power stages (§7) |
| Invaders | A71–A80 | E81–E90 | Invader arcs (§8) |
| Late game and endings | A81–A82, A86–A94, A96–A100 | E91–E100 | Act VI–VIII, ending conditions |

### What each event record holds

IDs, title, type (main, optional, authored-random, world event, chase, discovery, companion, faction, Invader, ending condition), region, the act window it can appear in, required world state, the events it rules out, its outcomes, the world-state values it changes, and an acceptance test. Examples of requirements from the brief: the evacuation dilemma needs the player to have helped that settlement. The capture attempt needs Derwayne's origin to be partly revealed. The hidden ending needs a set of specific clues from several regions, not just a count of items.

### World-state variables (the consequence system)

| Group | Variables |
| --- | --- |
| Relationships | Trust with Hailey, trust with Matthew, how the trio gets along |
| Factions | Trust with each of the five factions |
| Regions | Stability, the settlement's population and safety, available resources, routes lost or opened |
| Knowledge | Evidence collected, shared, protected or destroyed. How much of the origin is revealed |
| People | Who was rescued, left behind or lost |
| Creatures | Key creatures killed, escaped or avoided |
| Powers | How stable each friend's power is. Telekinesis stage |
| Invaders | Each Invader's attention on the trio. Regions they have marked |

**Every variable must have something the player can see.** A build check flags any variable that is written but never read, which would be a choice that does nothing. Small choices change local events. Big choices change later missions, relationships and endings.

### Endings

The endings proposed in S2 are **The Witness**, **The Shelter**, **The Severance** and **The Unwritten Path**, plus the hidden **The Last Record**. Each one comes from a combination of relationships, faction trust, region states, evidence and key choices. All of them can end with S4's "The Next Silence" hook, which sets up a continuation without making the main ending meaningless.

## 12. Engine recommendation

**Recommendation: Unreal Engine 5.8, built C++-first and data-driven, locked to 5.8 for the whole project, provided the creator's PC meets Epic's recommended specs.** If it doesn't, Godot 4 is the fallback, at a real cost to fidelity and animation tools.

### Why Unreal Engine 5.8 fits this particular brief

| Need in the brief | What UE 5.8 provides |
| --- | --- |
| Gradual height stages with correct proportions | MetaHuman body tools. In 5.8, Mesh to MetaHuman can conform bodies as well as heads ([UE 5.8 release post](https://www.unrealengine.com/news/unreal-engine-5-8-is-now-available)) |
| The creator's fighting style from his own videos | The [markerless motion capture plugin](https://dev.epicgames.com/documentation/metahuman/metahuman-animation-from-mono-video-capture-in-unreal-engine) turns single-camera video into body animation. It is experimental, new in 5.8, and Windows only |
| Grounded movement and physical hit reactions | Motion matching, Motion Warping, physics-driven animation. Control Rig Physics moves to Beta in 5.8 |
| A large connected world | World Partition, HLODs, and the experimental Fast Geometry Streaming plugin |
| Believable AI | AI Perception, StateTree and Behavior Trees, EQS, Smart Objects, Navigation |
| Atmospheric lighting | Lumen, and MegaLights (production-ready in 5.8) for many dynamic lights |
| Building it with Claude Code | 5.8 adds an experimental MCP plugin that lets AI models connect to the engine and project, with access to Blueprints, assets, levels, materials and meshes ([UE 5.8 release post](https://www.unrealengine.com/news/unreal-engine-5-8-is-now-available)) |

**Stability:** Epic calls 5.8 the last planned major UE5 release, with bug-fix support continuing ([UE 5.8 release post](https://www.unrealengine.com/news/unreal-engine-5-8-is-now-available)). UE6 early access is targeted for the end of 2027 ([GameDev.net](https://gamedev.net/news/everything-you-need-to-know-from-state-of-unreal-2026-unreal-engine-6-unreal-engine-58-and-1bn-paid-to-uefn-devs-r4002/)). Locking to 5.8 gives a fixed target. Moving to UE6 can be judged later.

### The costs, stated plainly

- **Hardware.** Epic recommends Windows 11, 32 GB RAM, a DirectX 12 GPU with 8 GB or more of VRAM. Lumen needs an NVIDIA RTX 2000 series, AMD RX 6000 series, Intel Arc or newer ([Epic hardware specs](https://dev.epicgames.com/documentation/unreal-engine/hardware-and-software-specifications-for-unreal-engine?lang=en-US)).
- **Blueprints are binary files**, so Claude Code can't read or diff them like code. Game logic therefore lives in C++. Blueprints stay thin (visuals, wiring). Data lives in CSV and JSON files in the repository that import into DataTables. The MCP plugin covers editor-side tasks, but it is experimental, so nothing critical depends on it.
- **Claude Code has to run on the Windows PC that has Unreal installed.** It cannot build or test the game from a phone or from this chat.
- **Several key tools are experimental** (markerless capture, the MCP plugin, Fast Geometry Streaming). Each one has a fallback (§15).

### The alternatives

| Engine | Strengths here | Weaknesses here | Verdict |
| --- | --- | --- | --- |
| Unreal Engine 5.8 | Everything in the table above | Heavy hardware. Binary Blueprints | **Recommended** |
| Godot 4 | Everything is text, so Claude Code can write whole scenes. Runs on modest hardware. Free | No MetaHuman, no built-in motion matching or markerless capture, weaker large-world streaming, lower visual ceiling | Fallback if the PC can't run UE5 |
| Unity 6 | C#, big asset store | No clear advantage over UE for this brief's character, animation and world needs | Not recommended |

## 13. Modular technical architecture

The architecture has one job beyond making the game run: **it makes the creator's rules hard to break by accident.** Gameplay logic is C++ with thin Blueprints (§12). Everything the creator might change or approve (moves, powers, scenarios, character stats, height stages) is data in text files. Modules talk through events and interfaces, so each one can be tested alone.

### The modules

| Module | Owns | Must never |
| --- | --- | --- |
| **Character records** | Record IDs, rig, height stage, ability list, appearance data | Share a mesh, rig, ability or move list between two record IDs |
| **Movement and camera** | Locomotion, vaulting, crouch, first- and third-person cameras, camera collision | Change speed or capsule size without reading the current height stage |
| **Combat** | The Seven Pillars move set, stances, hit detection, hit reactions | Contain a move whose source tag is missing (§7) |
| **Health, injury, stamina** | Body state, lingering injuries, fatigue | Reset injuries silently on a checkpoint |
| **Powers** | Telekinesis track and colour-magic track, kept as two separate tracks | Let any power replace a physical technique, or let the trio overpower the Invaders |
| **Perception and noise** | Sight, hearing, scent, the one noise contract | Let a creature hear something the player did not |
| **Enemy brains** | Creature behaviours, human faction logic, Invader encounter logic | Read the hidden truth ledger or the player's exact position without perception |
| **Pursuit system** | The 7 phases from suspicion to resolution | Skip phases, or end a chase with no way to break contact |
| **Pacing director** | Chooses when a scare, a quiet stretch or a pursuit happens | Grant any enemy information |
| **Scenario library** | Event records with requirements, exclusions, outcomes, tests (§11) | Fire an event with no listed test |
| **World state** | Variables, region state, persistence | Write a variable nothing reads |
| **Inventory, interaction, dialogue, missions** | Items, doors, notes, conversations, objectives | Hard-code story lines into code |
| **Audio** | Music layers, ambience, the scare registry's sound cues | Fire a stinger the registry does not list |
| **Streaming and performance** | World Partition cells, HLODs, a frame-time budget monitor | Let a region ship over its budget |
| **UI and accessibility** | HUD, menus, subtitles, remapping, scare-intensity options | Be added last |
| **Save and load** | Versioned save format, migration between versions | Load a save it cannot migrate without saying so |

### Rules the build enforces

These run as automated checks, so a mistake fails the build instead of reaching the creator's eyes.

1. **Character separation.** Every record ID (protagonist Derwayne, each antagonist Derwayne, Hailey HR, Hailey R, Hailey B, and so on) owns its own assets and abilities. The check fails if two IDs reference the same asset or ability entry.
2. **Source tags.** Every move and power carries one of `CREATOR_DEFINED`, `CREATOR_INCOMPLETE`, `CLIP_INTERPRETED`, `PROPOSED`, `TECH_REQUIREMENT`. A `PROPOSED` entry cannot ship without an approval line in §18.
3. **Height stages.** Every stage has its own proportions, rig scale, camera offset, collision capsule and animation set. Each stage must pass the rig, animation, camera and collision tests before it can be used. Stages change only at story gates, never mid-scene.
4. **Matthew's build.** His body data carries a leanness range, and the check rejects any value outside it.
5. **Scare registry.** Every jumpscare is listed with its trigger, its cooldown and its trigger conditions. An unlisted scare cannot fire.
6. **Variables read and written.** The build fails if a world-state variable is written and never read.
7. **Power tracks.** Telekinesis and the colour magic stay separate. Telekinesis unlocks only at its late story gate.
8. **Truth ledger.** The hidden mystery data is readable only by the story system, never by AI behaviour or the pacing director.

### Pursuit system, in one line

Suspicion, detection, pursuit, route pressure, breaking contact, search, resolution. Every phase has an exit, because a chase the player cannot escape is a bug, not horror.

### What the creator gets from this design

Changing a move, a scenario or a height stage means editing a data file and rerunning the checks. It never means hunting through code. The same files are what Claude Code reads and what the creator approves (§18).

## 14. Production roadmap

The game stays at full planned scope. The roadmap builds it in stages so that each stage proves the foundation the next one stands on. Staging is not shrinking. These are the seven stages from the creator's brief (A to G), with the evidence each must show before the next begins.

| Stage | What happens | Gate to leave the stage |
| --- | --- | --- |
| **A. Source audit and creative bible** | Collect and register every source. Separate canon, preferences, incomplete ideas and proposals (§2) | The missing-source list (§2) is answered or explicitly parked, and §18 is answered for the items that block design |
| **B. Full design documentation** | Game design, story bible, character bible, antagonist and power reference, combat design, region map, creature and faction catalogues, AI architecture, pacing, audio, art direction, performance targets | Each document cites its sources. The creator approves the character and combat documents |
| **C. Technical foundations** | Engine project, input, character controller, **both camera perspectives**, animation pipeline, interaction, streaming approach, AI foundations, audio structure, save architecture, debug tools. This is the first implementation milestone (§17) | The milestone's tests pass and the creator has seen the greybox build running |
| **D. Representative vertical slice** | A polished section that shows the quality of the whole game (§16) | Every acceptance criterion in §16 is marked complete, incomplete, broken or waiting. The creator approves the look by playing it |
| **E. Expand using validated systems** | Regions, creatures, human encounters, missions, combat styles, animation sets, antagonist sequences, progression. Each region adds something new instead of reskinning an old encounter | Each region passes its own checks (§13) before the next is started |
| **F. Integration, optimization, polish** | Test everything as connected systems: missions completable, story state consistent, identities never confused, height stages working, Matthew's proportions accurate, techniques keeping their input and animation logic, saves surviving major story changes, performance within target | The integration checklist is clean, with no unlisted exceptions |
| **G. Final quality assurance** | Repeated full playthroughs. Log bugs, broken animations, unfair encounters, unclear objectives, visual inconsistencies, audio faults, performance drops, narrative contradictions | An explicit list of what is complete, incomplete, broken, or waiting for source material. Nothing is hidden behind menus or placeholders |

### Where we are

Stage A is in progress. This document is the Stage A and B starting point: sources audited, the creative framework laid out, and the questions the creator must answer listed in §18. Nothing has been implemented, so nothing is claimed as built.

### Who does what

| Who | Responsible for | Cannot do |
| --- | --- | --- |
| **The creator** | Approvals (§18), missing source material, canon decisions, playing builds, visual approval, filming reference fight videos | Is not asked to write code |
| **Claude in chat** | Design documents, data files for moves and scenarios, review of Claude Code's reports against this document and the rules in §13 | Cannot build or run the game |
| **Claude Code** | Engine project, C++ systems, data import, automated checks, builds and test reports, on the creator's Windows PC | Cannot approve how anything looks. It reports what the tests show, and the creator judges the screen |

Every handoff from Claude Code uses the same report format: **complete, incomplete, broken, waiting for source.** No feature is called finished unless it is implemented and tested, and no look is called approved from reading code.

There are no calendar dates here on purpose. How long each stage takes depends on the creator's hours, the PC, and how fast approvals arrive, so dates would be made up. The gates are what matter.

## 15. Risk register

Weights (High, Medium) are my own judgment of how much damage the risk would do if it happened and nothing had been prepared. Each risk has a prevention and, where one exists, a fallback.

### Creative and artistic risks

| # | Risk | Weight | Prevention and fallback |
| --- | --- | --- | --- |
| A1 | **Canon gets invented.** Missing sources (§2) get filled with guesses that harden into story | High | Source tags on every move, power and scene. `PROPOSED` entries cannot ship without approval (§13, §18). Ask rather than choose |
| A2 | **Characters get mixed up.** The two antagonist Derwaynes merge with each other or with the protagonist. Hailey HR blurs into Hailey R or Hailey B | High | Record-ID separation check in the build (§13). Hailey HR stays separate until the creator says otherwise (§2, C10) |
| A3 | **Combat feels generic.** It drifts toward boxing, karate or MMA instead of the Seven Pillars | High | The Seven Pillars Style Notes are still missing (§2). Until they arrive, no combat is final. Creator playtests each combat gate. Reference videos feed the animation (§7) |
| A4 | **Matthew's body drifts** toward the heavily muscular energy-image (§2, C3) | Medium | Leanness range checked in the build. The energy image is a colour and motion reference only |
| A5 | **Height stages look wrong.** Hailey or Derwayne's growth shows as a visible jump, stretched limbs or camera and collision faults | High | Small staged increases, each tested for rig, animation, camera and collision before it is used. Stages change only at story gates |
| A6 | **The look turns cheap or inconsistent**, including goofy creatures | High | Settle realistic versus anime first (§2, C4, §18). Build reference boards before modelling. Creator approves each region's look by playing it |
| A7 | **Horror becomes jumpscares only**, or chases become unfair | High | Scare registry with cooldowns, a pursuit system where every phase has an exit, the noise contract, and a pacing director that never gives enemies information (§10, §13) |
| A8 | **The trio overpower the Invaders**, or powers replace the physical styles | High | Powers can hurt, disrupt, repel and force a retreat, never defeat the Invaders outright. Build check keeps the telekinesis and colour-magic tracks separate (§7, §13) |
| A9 | **The mystery gets answered by accident** and theories become canon | Medium | Hidden truth ledger readable only by the story system. Theories H1 to H3 stay hypotheses until approved |

### Technical risks

| # | Risk | Weight | Prevention and fallback |
| --- | --- | --- | --- |
| T1 | **The PC cannot run UE 5.8** well | High | Check the creator's specs against Epic's recommendations first (§12). Fallback: Godot 4, with lower fidelity and no MetaHuman |
| T2 | **Experimental features fail or change**: markerless motion capture, the MCP plugin, Fast Geometry Streaming | Medium | Nothing critical depends on them. Fallbacks: hand-keyed animation from the creator's reference videos instead of the capture plugin, Claude Code working through C++ and data files instead of the MCP plugin, standard World Partition streaming instead of Fast Geometry Streaming |
| T3 | **UE5 is end-of-line** and UE6 changes things | Medium | Lock to 5.8 for the whole project and decide on UE6 only after the vertical slice (§12) |
| T4 | **Claude Code cannot read binary Blueprints** | Medium | Gameplay logic in C++. Data in text files. Blueprints kept thin (§12, §13) |
| T5 | **Performance falls apart** in a large open world with many dynamic lights | Medium | A frame-time budget per region, HLODs, a performance monitor in the build (§13). A region over budget does not ship |
| T6 | **Saves break** across major story changes or updates | Medium | Versioned save format with migration and a save test in every stage gate (§13, §16) |
| T7 | **Both camera perspectives are not both supported.** First person becomes a camera moved inside the model | Medium | First-person animation, body visibility, camera collision, hand placement and interaction distance are built as dedicated work in Stage C (§17) |

### Production risks

| # | Risk | Weight | Prevention and fallback |
| --- | --- | --- | --- |
| P1 | **Scope swallows the project.** The slice is mistaken for the whole game, or the whole game is attempted at once | High | Stage gates (§14). The slice is representative, not the final content plan |
| P2 | **Nobody can see the result.** Claude Code cannot judge how the game looks, and Claude in chat cannot run it | High | Creator plays every visual gate. Screenshots and recordings can be reviewed in chat. No look is called approved from code alone |
| P3 | **The creator is the bottleneck** as the bridge for every question | Medium | Questions are batched in §18 with a default marked for each. Work continues on everything that is not blocked |
| P4 | **Asset rights are unclear** for any third-party or marketplace asset | Medium | Record the source and licence terms of every outside asset when it is added. Check before anything ships |

## 16. Vertical slice acceptance criteria

The vertical slice is a **representative section of the full game**, used to test the design and the pipeline. It is not the final content plan and not permission to shrink the project (§14, Stage D).

### Proposed slice (needs the creator's approval, §18)

**Act I, from waking in the Intake to leaving the Transit Yard** (§4, §5). It covers the first four things the game must get right: moving through a frightening place, the first chase, the first creature, and reading the world by sound and light.

- **Objective:** follow the radio signal that says his name, out of the Intake and across the Transit Yard to its far gate.
- **Enemy:** one **Hollowpace**-type Stalker (§9), with good sight in dim light and weak hearing. It is a good test because it must watch, test, and only then strike, and it needs honest perception.
- **Horror sequence:** the first chase, through the Yard's vehicle rows and maintenance pit.
- **Conclusion:** the gate opens onto the edge of the Stopped City and the radio gives its next line. The slice ends with a question, not a cliffhanger that needs content the slice does not have.

### Criteria

Every criterion is marked **complete, incomplete, broken or waiting for source** when the slice is reviewed (§14). Nothing is hidden behind a menu or a placeholder.

| # | Criterion | How it is shown |
| --- | --- | --- |
| 1 | **The protagonist's real 3D model** at his first approved height stage, rigged, clothed, with correct proportions | Creator approves the model by looking at it in the build. The model is not claimed approved from code. Waiting on appearance references (§2) |
| 2 | **Both perspectives, built properly.** First person has its own animation, body visibility, camera collision, hand placement and interaction distance. Third person stays clear of walls and keeps threats readable | Played in both views through the whole slice. No clipping, no forced shake. Views may lock only where the sequence says why (§6) |
| 3 | **A real environment.** The Intake and the Transit Yard, with the look and sound described in §5, not blank greybox | Creator walks it. Landmarks, lighting and sound match the region table |
| 4 | **Real exploration and interaction.** Doors, switches, inspectable objects, one note or clue, one place to hide | Each interaction works in both perspectives and survives save and load |
| 5 | **One fully working enemy** with sight, hearing, last-known-position behaviour, searching, losing the target and pathfinding | Debug view shows what it perceives. It never tracks the player without a sense telling it. It can lose him and give up (§13) |
| 6 | **A meaningful horror sequence** with lighting, sound and pacing working together | The chase passes through all 7 phases and has an exit. The player is never unsure what to do. Every scare is in the registry |
| 7 | **A sample of the original combat system.** Input, timing, movement, hit detection, contact response, recovery, stamina and enemy reaction all tested | Uses only moves with a source tag. Missing Seven Pillars notes (§2) mean this stays **waiting** for its final form, and the slice says plainly what is placeholder |
| 8 | **A physical hit reaction** that responds to where and how hard the hit lands | Seen in play and in a recorded test. Applied to the player and the enemy |
| 9 | **A soundscape that responds to play.** Music layers, ambience and positional sound react to the player's noise and the enemy's state | The one noise contract holds. Sounds come from the right place |
| 10 | **Save and reload.** Quit mid-slice, reload, and the state is right | Doors, injuries, enemy state, the objective and the position all restore. The save format is versioned (§13) |
| 11 | **A clear objective and a clear end** | A fresh player can tell what to do next at every point and knows when the slice is over |
| 12 | **Performance within a stated budget** on the creator's PC | Frame time measured and recorded, not guessed (§15, T5) |
| 13 | **The checks pass.** Character separation, source tags, height-stage data, scare registry and the variable check all run clean (§13) | The build report shows each check and its result |

### What the slice must not do

- Claim anything as finished that is only implemented, or approved that is only read from code.
- Fill the world with low-quality assets to look further along than it is.
- Introduce any power, relationship, death or story fact not in the approved list (§18).
- Give the protagonist a telekinesis or colour-magic ability. Neither exists at this point in the story (§7).

## 17. First concrete implementation milestone

**Milestone 1: the greybox foundation.** A playable grey-box version of the Intake-to-Transit-Yard corridor with a stand-in body, both cameras, one enemy that perceives honestly, working save and load, and the build checks from §13 running. No final art. This is Stage C (§14), and it is what Claude Code should start on once the blocking items in §18 are answered.

### Why this is the right first milestone

- **It needs nothing that is still missing.** The Seven Pillars notes, the appearance references and the realistic-versus-anime decision (§2, C4) all block art and combat, but none of them blocks this milestone.
- **It tests the risky foundations first**, while changing them is cheap: the data pipeline, both camera perspectives, honest enemy perception, versioned saves, and whether the creator's PC runs the engine well (§15: T1, T4, T6, T7).
- **It puts the creator's rules into the build before any content exists.** Character separation, source tags, the variable check and the scare registry are far easier to start with than to bolt on later (§13).
- **The creator can play it.** A grey chase that feels tense and fair is a better sign than any amount of finished art that feels wrong (§15, P2).

### Build order

1. **Environment check.** Confirm the creator's Windows PC meets Epic's recommended specs (§12) and that Unreal Engine 5.8 and its C++ tools are installed. Create the project in version control, with the handoff file at its root.
2. **Data pipeline.** Text files for character records, moves, powers, height stages and scenarios, imported into the engine as data tables. Stub records only, with no invented canon (§3).
3. **Build checks, first version.** Character separation, source-tag presence, the variable read/write check, and the scare registry (empty at this point).
4. **Character controller with both cameras.** Walk, run, crouch, vault. A third-person camera that handles walls, and a first-person camera built as its own thing (§6). One height stage, with the capsule and camera offset read from data.
5. **Interaction.** One door, one switch, one note, one hiding place. Each usable in both views.
6. **Perception and one enemy.** Sight and hearing driven by the one noise contract. A stand-in Stalker with the pursuit phases from suspicion to resolution, working on the navigation mesh, with a debug view showing what it senses. It can lose the player and give up.
7. **Save and load.** Versioned format. Restores position, door state, objective and enemy state.
8. **The greybox corridor.** A few rooms and a yard section that gives the chase something to use: a loop, a squeeze point, a place to break line of sight.
9. **Debug tools and a performance baseline.** Enemy state view, noise visualizer, frame-time capture on the creator's PC.
10. **The report**, in the standard format: complete, incomplete, broken, waiting for source (§14).

### Done means

| Test | What passes |
| --- | --- |
| Controller | Movement, camera collision and interaction work in both views, with no clipping through walls and no forced shake |
| Perception | The enemy never reacts to something none of its senses detected. It follows last-known position, searches, and gives up. A test script proves it |
| Pursuit | Every phase can be entered and left, and the chase has a working escape |
| Save | Save mid-chase, reload, and the state matches. A deliberately old save either loads or says clearly that it cannot |
| Checks | Each build check fails when fed a deliberate violation (two records sharing an asset, an unread variable, an untagged move) and passes on clean data |
| Performance | A recorded frame-time baseline exists for the creator's PC |

The checks are tested by breaking them on purpose. A check that has never failed has not been proven to work.

### Deliberately left out

Final character models, the Seven Pillars combat, hit reactions beyond a basic test, telekinesis and colour magic, music, the real horror sequence, and any final art. Each depends on source material or approvals still outstanding (§18), and each belongs to Stage D (§16).

## 18. Decisions waiting on the creator

This is the approval list. Anything marked as a proposal in this document stays a proposal, and cannot ship, until it has an answer here. **A short reply is enough**, for example "D4 realistic, D8 yes, P1 to P3 approved". Where I list a working default, it only says what the plan assumes in the meantime. It never counts as an approval.

### A. Needed before Claude Code starts (Milestone 1, §17)

| # | Question | Working default |
| --- | --- | --- |
| D1 | Is Unreal Engine 5.8 the engine, with Godot 4 as the fallback (§12)? | UE 5.8, if D2 shows the PC can run it |
| D2 | What are the PC's specs: Windows version, GPU model, RAM, VRAM? Is Unreal 5.8 installed? | Nothing assumed. Epic's recommended specs are in §12 |
| D3 | Which folder or repository will hold the project, and is Claude Code set up on that PC? | A new project repository, with the handoff file at its root |

### B. Needed before art and combat (Stage D, §16)

| # | Question | Working default |
| --- | --- | --- |
| D4 | Realistic or anime-style 3D (C4)? | Realistic, because the brief asks for it repeatedly |
| D5 | **The Seven Pillars: Style Notes.** Please send them | Combat stays unfinished and tagged `CREATOR_INCOMPLETE` |
| D6 | Appearance references for Derwayne, Hailey and Matthew (face, hair, clothing, build), plus start and final heights for Derwayne and Hailey and a height for Matthew | Stand-in bodies only. Nothing claimed as approved |
| D7 | A fighting-style profile for each friend | Only the remembered notes in §3 |
| D8 | Elena and Hailey R: no dresses (C5)? | No dresses |
| D9 | What does "SCS" stand for in Derwayne's Karate/SCS influences? | Left blank in the record |

### C. Needed before story and antagonist work

| # | Question | Working default |
| --- | --- | --- |
| D10 | The power sheets for Hailey B, Hailey R, Elena, Vinisha, Maya and the Author Derwayne, and a sheet for the second antagonist Derwayne (or confirmation he has none yet) (C8) | Records keep only what the board shows. The second Derwayne stays empty |
| D11 | Is ally "Hailey HR" the same person as the ally Hailey, and separate from Hailey R (C10)? | One ally record, with HR as an alias, never sharing an ID with Hailey R |
| D12 | Are telekinesis and the purple magic two separate powers (C2)? | Two separate tracks |
| D13 | Is it deliberate that the protagonist's magic and the Author Derwayne's look are both purple? | No link implied. Different shades |
| D14 | Does the Collapse come first, with the Second Silence as a later event (C1)? | Yes. Plot items from the addendum stay proposals |
| D15 | Is Maya a glitch in look but root authority in who she is (C7)? | Yes |

### D. Proposals that need a yes, a no or a change

All of these stay proposals until answered. None ships without approval.

| # | Proposal | Where |
| --- | --- | --- |
| P1 | The vertical slice: Act I, from the Intake to the edge of the Stopped City, with a Hollowpace-type Stalker | §16 |
| P2 | The eight-act story spine | §4 |
| P3 | The nine regions and two sealed facilities, and their names (provisional) | §5 |
| P4 | The eight creature families and five human factions, with names | §9 |
| P5 | How the Invaders are encountered, and the power ceiling's application | §8 |
| P6 | The power stages and ability names that the source marks as "proposed, not finalized" | §7 |
| P7 | The five endings, including the hidden one, and the "Next Silence" hook | §11 |
| P8 | The roadmap, the milestone order and the team split | §14, §17 |

### How approvals are kept

Approved answers go into an approvals file in the project repository, one line each, with the date and the record or system they affect. A build check reads it: any entry tagged `PROPOSED` that has no matching line fails the build. Story changes, new powers, new relationships, deaths and irreversible events need a line here before they exist in the game.

The hidden-truth ledger (§4) is separate. Its entries are never approved by default. They only become approved when the creator says so.
