# Source audit, round 2 (2026-11-29)

This updates §2 of `docs/project-definition.md`. That document said the Seven Pillars notes, the compendium and Jucie were missing. They have now arrived. This file records what they settle, what they still leave open, and the new conflicts they raise. **Nothing here is resolved silently.** Every conflict below waits for the creator.

Labels used: **[CREATOR]** = stated in a creator file. **[INTERPRETATION]** = my reading of creator material. **[PROPOSAL]** = new idea, needs approval.

## New sources received

| # | File | Type | What it contributes | Authority | In repo |
| --- | --- | --- | --- | --- | --- |
| S9 | `visualization.html` → `sources/seven-pillars-style-notes.html` | Creator style notes | **The Seven Pillars.** 7 pillars, named techniques, the Reading Layer, the roster (heights, builds, backgrounds), target atlas, training curriculum, 5 video series, documentation standard | Creator, binding for combat | Yes |
| S10 | `AFTER_DARK_v141-1.html` (21 MB) | Lore compendium ("The Living Archive v139/v141") | Full power profiles for Derwayne (Author), Maya, Elena, Vinisha, Daniel, Hailey B, Hailey R, Matthew Prime, ADT; creatures; locations; rankings; an embedded 10-chapter pixel RPG | Creator lore. Canon for the antagonists' powers where it states them | No (too large). sha256 `df7574a0…b60d5` |
| S11 | `AfterDarkCodex-3.jsx` → `sources/AfterDarkCodex-3.jsx` | Lore codex (React) | 8-tier hierarchy, ADT/King, Vastor, The Last Thing, Filer, 5 continuity fixes | Creator lore, summarised | Yes |
| S12 | `Jucie.txt` / `Jucie.pdf` (same text, 25,241 words) → `sources/Jucie.txt` | Horror story | Beast 97 / 98 / 99 saga, Determine, Akaza, Ambika, Derwayne's origin as Determine's son, Vastor | Creator story | Yes |
| S13 | `after-dark-part1.mp4`, `after-dark-part2.mp4` (2 min each) | AFTER DARK film, Chapters 3B–4B | Character colour coding, tone, Beast 97 line "I am the child of Vastor" | Creator film | No (binary). Reviewed by frame sampling only |
| S14 | `CLAUDE.md` | Handoff rules | Standing rules for this build | Binding | Yes (root) |
| S15 | `caveman-main.zip`, `superpowers-main.zip` | Claude Code plugins | Tooling, not game content | — | No. See note at the end |
| S16 | `sources/images/refs-2026-11-29/invader_board_and_twins.jpg` | Invader roster board + Twins panel | Visual reference for Hailey R, Hailey B, Maya, Elena, Vinisha and Author Derwayne (`INV_DerwayneAuthor`), with titles and ability lists | Creator board | Yes (copy) |
| S17 | `sources/images/refs-2026-11-29/energy_green_blue_fighter.jpg` | Green/blue energy fighter | Creator: "Matthew has the green and blue glow, remove it for now." Colour and motion reference only. The body is heavily muscular, so it is NOT Matthew's build (rule 8) | Creator upload | Yes (copy) |
| S18 | `sources/images/refs-2026-11-29/hands_blue_white_energy.jpg`, `hands_purple_energy.jpg` | Energy-in-hands images | Look references for late-game magic (baby blue, purple). Late tracks only (rules 10, 16, 17) | Creator upload | Yes (copy) |

## What S9–S13 settle (or partly settle)

| Item from §2 / §18 | Status now | Source |
| --- | --- | --- |
| D5 Seven Pillars Style Notes | **Received.** Moves extracted into `data/moves.csv` with tags | S9 |
| D6 Heights | **Partly.** Derwayne 5'3" (160 cm), Hailey "HR" 5'3" (160 cm), Matthew 6' (183 cm). Start heights only; final heights still missing. Face, hair, clothing still missing | S9 roster |
| D7 Each friend's fighting profile | **Received**, and it differs from the brief's "remembered notes" (see C12) | S9 roster and "Seven Pillars Guidance" |
| D9 "SCS" | **Still open.** S9 says Derwayne's background is "Dan jitsu rye karate". It may be what "SCS" referred to, or not | S9 |
| D11 Is "Hailey HR" the ally Hailey? | **Supported by source:** S9 lists "Hailey 'HR'" as the third member of the style, alongside Derwayne and Matthew. Still needs the creator's yes, and she stays separate from Hailey R | S9 |
| D10 Full power sheets | **Partly.** S10 has full profiles for Maya, Elena, Vinisha, Hailey B, Hailey R and the Author Derwayne. But the specific items the brief cites are **not in S10**: "The Ripping", "No More Light", "THE UNDEFINED VARIABLE", "Eternal Blue Eclipse", "Golden Law", "Purple-Eyed State", "Ceiling of All Existence" all return zero matches. Those must be in newer sheets not yet sent | S10 |
| Second antagonist Derwayne | **Still nothing.** No second sheet in S10–S13. Jucie's Derwayne becomes "King Derwayne" who writes a new multiverse, which matches the Author, not a second person (see C15) | S10, S12 |

## New conflicts (continuing the C-numbers in §2)

| # | Conflict | Sources | Working assumption until the creator decides |
| --- | --- | --- | --- |
| C11 | **Matthew's build.** Rule 8: "must not be heavily muscular, lean or ordinary". S9: "Matthew — 6', thick, strong … THE ANCHOR", weight class 100–130 | Brief rule 8 vs S9 | Rule 8 wins for the model, because the brief states it as non-negotiable. "Thick" is read as solid/heavy-set frame, not bodybuilder muscle. **Needs a creator answer** |
| C12 | **Matthew's style.** Brief: boxing, wrestling, low kicks. S9: kendo background, "bad kicks", elbows and throws are his pillar, Spin 'Em Down is his signature | Brief vs S9 | S9 is the creator's own style file, so the move data follows S9. Boxing/wrestling stay unlisted until confirmed |
| C13 | **Hailey's role.** Brief: "striker-grappler, finishes through pressure". S9 agrees in spirit (durability, yank/pull control, "finishes through anything", weak kicks, does not throw) | Brief vs S9 | No real conflict. S9 detail is used |
| C14 | **The Invaders are a friend group in the lore.** In S10 and the film (S13) Derwayne, Maya (his sister), Vinisha (Maya's best friend), Elena, Hailey B and Hailey R travel and fight *together*, and the film ends in a group hug. The brief makes them antagonists ("Invaders") | Brief vs S10, S13 | The game treats them as Invaders, as the brief says. **Ask:** are the game's Invaders the same people turned hostile, other versions of them, or does the game hide their relationship as part of the mystery? |
| C15 | **Jucie's Derwayne = the Author?** Jucie: Determine's prodigy son, builds Beast 99, ends as "King Derwayne" who "wrote the first word of a new multiverse". S10 says the Author "created Vastor from a torn page" and became the Manuscript | S12 vs S10 | Read as the Author's origin. **Not** used as the second antagonist Derwayne. `INV_DerwayneSecond` stays empty |
| C16 | **Who made Beast 97?** Jucie: Determine engineered it. Film: "I am the child of Vastor … born from Vastor, shown to After Dark, enslaved, defeated once by a girl named Ambika" | S12 vs S13 | Recorded only. Not needed until Beast 97 is used |
| C17 | **Hailey and Vinisha in Jucie** are scientists (Hailey "bespectacled"). Vinisha there "manipulates the speed of light"; in S10 she is storm/elemental | S12 vs S10 | S10 used for Invader Vinisha. Jucie's versions recorded only |
| C18 | **Vinisha's intelligence and rank.** S10 profile: "4000 IQ, second only to Derwayne". S11 and S10 rankings: "10,000 IQ, 3rd". Rankings also disagree between S10 (Maya 3rd, no Vastor) and S11 (Vastor 3rd, Maya 4th) | S10 vs S11 | Recorded only. Not gameplay-relevant yet |
| C19 | **"Matthew" in the lore.** S10 has Matthew Prime / Originblade / Everforge — a cosmic sovereign, Derwayne's rival, Elena's enemy. He is **not** the ally Matthew from S9 | S10 vs S9 | Separate person. If he ever enters the game he gets his own record ID (e.g. `LORE_MatthewPrime`) and never shares anything with `ALLY_Matthew` |
| C20 | **Major lore entities not in the brief:** ADT / After Dark True Form and its avatar King, Vastor (and corrupted Hio Vastor), The Last Thing, Filer, Daniel, Beasts 97–100, Determine, Akaza, Ambika | S10, S11, S12 | None added to the game. The Author's sheet mentions an "ADT-level distinction", so ADT probably matters. **Ask** which, if any, belong in the game |
| C21 | **The Seven Pillars as named in S9 vs the brief's pillar list.** S9 pillar order differs between its header (Punches, Legs/Kicks, Footwork, Ground Work, Tackling/Entries, Counters & Parries, Elbows & Knees) and its "Guidance" section (Punching, Kicking, Footwork, Elbows, Grappling & Throws, Conditioning & Stamina, The Mind) | Inside S9 | Both lists recorded in `data/pillars.csv`. Header list used as the primary key. **Ask** which is current |

## Safety note on the Target Atlas (S9)

S9 already lists prohibited targets: "neck sides, kidneys, eyes, base of skull and throat remain prohibited targets, documented but never trained." This is about real-life training. Inside the game, moves aim where S9 says the technique aims (e.g. Flick and Hammer "head or throat"). The real-world training rule is kept in the data as a note so it stays visible, and nothing in this project gives real-world instruction beyond what the creator wrote.

## Conflicts from S16–S18 (2026-11-29)

- **C22.** On the S16 board, Hailey R and Elena wear long gown-like outfits. Rule 18 says they are not to be drawn in dresses (for the AFTER DARK film). Not resolved; waiting on **D8**.
- **C23.** S17 is the creator's Matthew colour reference, but the figure is heavily muscular. Rule 8 wins for his body: only the colour and motion are used. Creator instruction: remove the glow for now (powers are out of scope for Milestone 1 anyway).
- **C24.** S16 and S17 are anime-styled. The plan assumes realistic (**D4**). This is evidence for D4, not a decision.
- **Hailey HR (ally):** S16 shows only the antagonist twins. No image of the ally Hailey has been supplied (**D6**, **D11**).
- **Second antagonist Derwayne:** S16 shows only the Author Derwayne. `INV_DerwayneSecond` stays empty (**D10**).

## Questions added to §18

- **D16** (C11) Matthew: is he heavy-set, lean, or ordinary? What does "thick" mean for his model?
- **D17** (C14) Are the game's Invaders the same people as the friend group in the lore, other versions, or a mystery?
- **D18** (C20) Which lore entities, if any, belong in the game (ADT/King, Vastor, The Last Thing, Filer, Beasts 97–100, Daniel)?
- **D19** (C21) Which pillar list is current?
- **D20** Final heights for Derwayne and Hailey, and how many height stages.
- **D10** still open for: The Ripping, No More Light, THE UNDEFINED VARIABLE, Eternal Blue Eclipse, Golden Law, Purple-Eyed State, Ceiling of All Existence, and the second antagonist Derwayne.

## Plugins (S15)

The `/plugin` commands in the message are typed into **your own Claude Code terminal**; this cloud session cannot run them. I did not unpack or install the zip files.
