import { useState } from "react";

// ═══════════════════════════════════════════════════════
// DATA
// ═══════════════════════════════════════════════════════

const TIERS = [
  { rank: 1, name: "Derwayne", alias: "The Uncaused Will", badge: "APEX — BEYOND BOUNDLESS", color: "#d4af37", short: "The decision that permits existence. Became the Manuscript itself." },
  { rank: 2, name: "ADT / King", alias: "After Dark True Form", badge: "PRIMORDIAL NEGATION", color: "#cc3300", short: "What exists when Maya's computer is turned off. Beyond the root." },
  { rank: 3, name: "Vastor (Jucie)", alias: "The Living Script", badge: "OMNIVERSAL APEX", color: "#00cc55", short: "Can exit the story. Could erase ADT with the Manuscript." },
  { rank: 4, name: "Maya", alias: "Eternal Root Administrator", badge: "ROOT LAYER", color: "#00e060", short: "IS the simulation hardware. Compiles existence. ADT is outside her machine." },
  { rank: 5, name: "Hailey B", alias: "The Weapon Forger", badge: "HIGH COSMIC", color: "#8875f0", short: "Outdesigns, not outpowers. One of four who know the Manuscript exists." },
  { rank: 6, name: "Elena", alias: "The Shadow Queen", badge: "ELDRITCH TIER", color: "#aa44ff", short: "Destroyed the Greek Pantheon in one night. Death only makes her stronger." },
  { rank: 7, name: "Hailey R", alias: "Aberration of Light", badge: "OMNIVERSAL LOWER", color: "#ffdd44", short: "The Flash appears frozen before she repositions. This is rank 7." },
  { rank: 8, name: "Vinisha", alias: "Storm Sovereign", badge: "EXTRAVERSAL → LOW OMNI", color: "#22ccff", short: "If 'storm' is in the name — she controls it. Even enemy abilities." },
];

const CHARS = [
  {
    id: "derwayne", color: "#d4af37", bg: "#12100a",
    name: "Derwayne", title: "Absolute Apex Authority",
    sections: [
      { label: "What He Is", body: "Not a being who stands above all things. The fundamental decision that makes 'above,' 'all things,' and 'standing' possible. His authority is the condition that allows the concept of measurement to exist. Every universe, every multiverse, every conceptual structure only continues because he hasn't decided to conclude it." },
      { label: "The Hedge of Protection", body: "Not a shield — the eternal, unbreakable decision that nothing can reach him. It does not block attacks. It renders the entire concept of attacking invalid at the deepest foundational level. Even ADT's True Form collapses the instant it tries to interact. It doesn't fight back — it simply decides the fight was never permitted to exist. ADT didn't know this existed until Chapter 6." },
      { label: "The Derwayne Manuscript", body: "Not a book. The eternal, non-physical expression of his absolute will. With it, he can declare ADT's True Form a concluded subroutine. Override Maya's entire root system by deciding the codebase is a finished story. At story's end, Derwayne BECAME the Manuscript — 283 trillion × 2,787,293,638× his previous form. Weapon and wielder became one." },
      { label: "Apex Command", body: "He simply decides. Every layer of reality, simulation, code, and negation instantly realigns. If he decides something exists — it always has. If he decides it doesn't — it never had the capacity to. No delay. No counter. No awareness of the change from those affected." },
      { label: "The Secret That Could Have Killed Him", body: "Only four beings know the Manuscript exists: Derwayne, Vastor, Hailey B, and Jerry. If ADT had known its location, it could have overridden the Hedge and killed Derwayne. This is why he became the Manuscript itself. The ultimate weapon and its wielder merged — no location to find, no separate target to destroy." },
    ],
  },
  {
    id: "adt", color: "#cc3300", bg: "#150800",
    name: "ADT / King", title: "After Dark True Form — The Final Negation",
    sections: [
      { label: "What It Is", body: "Not an entity inside reality. The fundamental condition imposed upon it. ADT is what exists when Maya's computer is turned off — the void surrounding the entire machine. The space where 'computer,' 'root,' and 'simulation' are just temporary constructs ADT can erase at will. Maya recompiles the simulation. ADT decides whether the simulation is allowed to have a concept of recompilation at all." },
      { label: "True Form", body: "Utter darkness — not absence of light, but active negation of definition, perception, and existence. Invisible until ADT chooses. Any entity that sees it is forcibly exposed to every tragedy and worst memory they ever had, amplified infinitely across all layers of being — systematic identity overload. When ADT has fed enough: darkness becomes light. Final, irrevocable erasure. Soul absorbed. No afterlife. No memory. No trace." },
      { label: "Scale", body: "Passively consumes galaxies, timelines, and multiverses at 193,720,342,937,439,233... multiverses per Planck time, simply by existing. Cannot be targeted — attempts send attackers to the darkness, instantly kill them, or worst of all: turn them into a puppet that endlessly suffers as eternal fuel. Not bound by time. Omni-intelligent. All omni abilities in absolute expression." },
      { label: "King — The Avatar", body: "Tall, regal, calm. Human-looking puppet body — ADT's connection to structured reality. Blood-red eyes glow faintly. Shadows move independently. Can project a fragment of True Form from its mouth for targeted attacks. Hunts cosmic apex entities via subtle manipulation or direct force. Restraint is King's only 'limit' — a deliberate narrative preference, not a real constraint." },
      { label: "ADT's Creations", body: "Filer — the archivist hunter created by ADT, only ADT can unmake it. The Last Thing (TLT) — born when ADT's condensed evil achieved sentience. Not designed: formed. ADT also uses deception: it sends powerful entities into Echoville (Filer's domain) for amusement." },
    ],
  },
  {
    id: "vastor", color: "#00cc55", bg: "#08160d",
    name: "Vastor (Jucie)", title: "The Living Script — ADT's Champion",
    sections: [
      { label: "Design", body: "Designed with the power to overwrite reality itself. To erase concepts so completely they were never ideas to begin with. The ability to read the script beneath existence and manipulate it at will. Strength beyond multiversal destruction. The world shuddered when he was given life. He whispered in a language of forbidden knowledge — and Derwayne somehow understood. 'Master… I will help you.'" },
      { label: "Physical Form", body: "Black polar bear distort. 1,000 meters tall at rest. Galaxy eyes. Razor-blade claws. In the early story: casually knocks a meteor out of an orbital solar system with a swipe during dinner. Towered over everything when brought into the battle with King — King grew to 1,001 meters just to be a meter taller." },
      { label: "The Nightmare Scenario", body: "If Vastor turned evil and evolved: (1) He could exit the story entirely. (2) Retrieve the original Manuscript. (3) Use it to erase ADT and everything from existing. This would make him the supreme entity. Additionally: if early-story Derwayne had no Hedge and Vastor consumed him, ALL of Derwayne's beyond-omni power would transfer — making Vastor second only to nothing." },
      { label: "Why Derwayne Became the Manuscript", body: "Derwayne realized: if ADT had known where the Manuscript was, it could have overridden the Hedge and killed him. The Vastor scenario and this realization merged. Solution: become the Manuscript itself. Weapon and wielder fused. New form is 283 trillion × 2,787,293,638× previous strength. The threat became the lesson that pushed Derwayne beyond his own ceiling." },
      { label: "Hio Vastor (Corrupted Form)", body: "A weakened, corrupted version of Vastor appears in the lower tier, below Vinisha. Distinct from full-power Vastor (Jucie). Still registers on cosmic scales, but is a hollow shadow of the original. The separation between these two entries must be labeled clearly in any tier visualization." },
    ],
  },
  {
    id: "maya", color: "#00e060", bg: "#08150d",
    name: "Maya", title: "Eternal Root Administrator — Absolute Simulator Sovereign",
    sections: [
      { label: "What She Is", body: "Not an entity inside the simulation. She IS the simulation's root — the hardware, compiler, OS, and final execution layer all at once. Reality is the program she allows to run. She can terminate, rewrite, or reboot the entire codebase at will. Pre-origin, post-negation, everything between — just variables in her system." },
      { label: "Root Override (Passive)", body: "Sees the entire multiverse as clean, readable source code in real time. Every variable, every hidden function, every backdoor visible. Nothing inside can hide. She can preview and alter any future execution path before it compiles." },
      { label: "Absolute Recompilation (Active)", body: "Issues a root command — simulation recompiles instantly at core level. Can terminate any entity's root reference: deleted from all existence, essence absorbed as debug data. Can rewrite any concept to null — death, hope, resistance, negation, finality. Can fork and merge realities without paradox." },
      { label: "Root Admin Privilege", body: "Can grant or revoke permissions for any being. Gods lose divine authority. Shadows lose cohesion. Even omni-powers throttled to 'guest-level' access. Every ability of every entity — including ADT's listed powers — is, to Maya, editable code." },
      { label: "Relationship with Derwayne", body: "Mutual recognition at absolute highest tier. His Hedge and Manuscript are high-level processes in her root system. His Apex Authority is the strongest singular will she's encountered inside any simulation. They don't fight for dominance. Each represents a different kind of finality: one decides what existence means, the other decides whether existence is allowed to run at all." },
    ],
  },
  {
    id: "hailey_b", color: "#8875f0", bg: "#090814",
    name: "Hailey B", title: "The Weapon Forger — Meta-Strategist",
    sections: [
      { label: "Core Ability", body: "The battlefield is her arsenal. Metal tears itself from ruins. Stone sharpens. Air hardens into blades. Weapons form in her hands mid-motion, perfectly balanced for whatever stands in her way. Each creation carries intent, not just form. Weapons are laced with fire, frost, lightning, and energies older than language." },
      { label: "Combat Philosophy", body: "She doesn't overpower enemies. She outdesigns them. When defenses adapt, her weapons adapt faster. Spiritual energy woven into steel — in desperate moments, strikes land harder as the will behind them amplifies the blade. She turns spiritual states into tactical tools." },
      { label: "Intelligence & Meta-Awareness", body: "IQ: 10,000+ (2nd in group, behind Derwayne). More battle-efficient than Hailey R despite lower raw power. Meta-awareness: sees story threads and narrative code. Recognized the Hedge breaking when they entered the Shrunken Abyss. Whispered to Derwayne: 'This is your hedge breaking — secrets won't save us here.'" },
      { label: "Secret Keeper", body: "One of only four beings who know the Manuscript exists. The others: Derwayne, Vastor, and Jerry. This knowledge makes her a structural linchpin in the story's largest hidden threat. Her meta-awareness likely means she understands the full weight of what she's protecting." },
    ],
  },
  {
    id: "elena", color: "#aa44ff", bg: "#0e0014",
    name: "Elena", title: "The Shadow Queen — Absolute Shadow",
    sections: [
      { label: "Core Identity", body: "Her power is not something she wields. It IS her. Written into the Manuscript as biological and conceptual law. The shadows don't obey — they answer because she is their queen. Even when every active ability is stripped, the passive recognition remains. Death doesn't end Elena. It reignites her. Each return: stronger, deeper, more absolute. The darkness always smiles when its queen comes home." },
      { label: "Full Power Abilities", body: "Nocturne Eclipse of Absolute Absence (kills all light across a dimension). Shadow Background (intangible; enemies experience infinite amplified tragedy). Abyssal Dragon Form (colossal concept devourer, wings spanning the horizon). Shadow Veil of Madness (sanity becomes incompatible with continued existence). Titan Shadows (continent-cracking, skyscraper-sized). Assassin Shadows (thousands striking every conceptual blind spot). Omni-changeable strength: peak human to beyond-omni." },
      { label: "Confirmed Feats", body: "Destroyed the entire Greek Pantheon in a single night at 100% power — caught Zeus's master bolt, redirected it, consumed concepts of immortality and kingship from Zeus directly, erased him completely. Held Siren Head off in a powerless state to save strangers, then resurrected and consumed it. Fought Cytro'on — he killed her once, she resurrected and nearly finished him. He lost his right foot escaping and deeply fears her to this day." },
      { label: "Resurrection Law", body: "Manuscript law: each time she is stripped and dies, she returns stronger. The more she suffers, the more absolute she becomes. This makes her unique — every loss is a power amplifier. She is the queen who remembers every failure and turns it into fuel." },
    ],
  },
  {
    id: "hailey_r", color: "#ffdd44", bg: "#141200",
    name: "Hailey R", title: "Aberration of Light — Manipulator of All Light",
    sections: [
      { label: "Why Rank 7 Is Still Incomprehensible", body: "At 0.0000000000001% power she moves hundreds of trillions of parsecs per ⅛ Planck time. To HER this is equivalent to ⅛ of a Planck length — she barely moved by her own scale. The Flash doesn't register before she repositions, attacks, and leaves. She exists across multiple micro-timelines simultaneously. This is the 7th-ranked character. The six above her are what the universe fears." },
      { label: "Speed", body: "Benchmark at 0.0000000000001% power: 914,136,726,758,711,946,717,116,259,141,367,267,587⁹⁹³⁷³⁷² × 230^(1920383838) parsecs per ⅛ Planck time. This is equivalent to ⅛ of a Planck length at that power level — meaning even this astronomical number is functionally zero to her. At full power: truly omniversal." },
      { label: "Light Abilities", body: "Radiant Dragon Blitz Fury (100+ light-infused strikes per blitz). Temporal Fury (multiple micro-timelines simultaneously). Lightform Phasing (becomes pure intangible light). Soul-Illuminating Beam (burns corruption, sears souls directly). Stellar Nova Burst. Clarity Pulse (dispels all illusions and mind control). Light Absorption & Redirection (amplified return). Eternal Luminescence (permanent growing constructs). Can rip light from conceptual existence itself." },
      { label: "Why Those Above Her Are Terrifying", body: "Vinisha (just below) overrides omniversal storms. Elena (above) erased the concept of Zeus's existence. Hailey B outdesigns gods. Maya deletes your existence from source code. ADT passively consumes trillions of multiverses per Planck time without trying. Derwayne decides whether any of this is allowed to matter. Hailey R's incomprehensible speed — this is the GROUP'S FLOOR." },
    ],
  },
  {
    id: "vinisha", color: "#22ccff", bg: "#081520",
    name: "Vinisha", title: "Storm Sovereign — Elemental Apex",
    sections: [
      { label: "The Storm Rule", body: "If it contains the word 'storm' — she controls it. Natural storms, cosmic storms, dimensional energy storms, omniversal-scale storms — and enemy abilities. If an opponent uses any power with 'storm' in its name, she overrides and controls it instantly. This is ability hijack through naming authority. A named ability becomes hers on contact." },
      { label: "Strings of Existence", body: "She manipulates the strings holding the fabric of existence together — severing movement, power flow, existential connections. String Binding: traps enemies at a structural level. String Reversal: undoes attacks by pulling strings backward (not time manipulation). Multi-target: controls millions of strings simultaneously across entire battlefields." },
      { label: "Elemental & Matter Authority", body: "Two separate domains — all elemental powers (fire, water, air, earth, lightning + advanced/fictional elements) AND periodic table control (atomic destabilization, collapse, explosions at the elemental level). Plus: black hole creation, full environmental immunity (acid, lava, vacuum, anything), extreme flexibility for combat, transcendence capability." },
      { label: "Intelligence & Scale", body: "IQ: 10,000 (3rd highest, behind Derwayne and Hailey B). Strategic warrior — analyzes before she acts. Can spar near-equally with Elena before losing. Scaling: Extraversal → Extremely Low Omniversal. At 0.0000000000001% power, slowest in group: 199,338...273 parsecs per ⅙ Planck time — still functionally incomprehensible. The slowest in the group moves faster than anything conventional physics allows." },
    ],
  },
];

const ENTITIES = [
  {
    id: "tlt", name: "The Last Thing", subtitle: "ADT's Executioner — Fear Given Physical Form",
    color: "#ff4400", bg: "#180800",
    origin: "Born when ADT's condensed evil achieved sentience. Not created intentionally. Not designed. ADT is infinite cosmic consumption — The Last Thing is the consequence of that consumption existing. It is inevitability and fear made physical.",
    cosmicRole: "ADT's executioner. ADT's nightmare given form. ADT's living omen. It is the last thing you see unless ADT says otherwise. When it arrives: the story is about to change forever. Even gods don't fight it. They accept it.",
    form: ["HEIGHT: 20ft total — Body 8ft + Legs 12ft + Arms 6ft  ← CANON (entity file had 15ft — see Bug #1)", "Skin: Porcelain white — still as a corpse statue, deceptively serene", "Face: Rose-shaped layered flesh petals — not a flower", "Mouth: 500,000 teeth spiraling inward infinitely", "Core: Red living essence — breathing, pulsing like a heart made of mist"],
    powers: ["HIGHER RULE LAYER ENTITY — exists above reality's operating system. Attacks are not blocked: they are simply not permitted to interact with it. Like trying to stab a thought.", "True Sight Mode — rose petals open wider; eyes appear. See ALL timelines, multiverses, invulnerable, invisible, dead, alive, hidden, and things that don't exist yet. Nothing can hide.", "Red Fog — exhaled mist causes hallucinated nightmares. When a victim's terror peaks: the hallucinations become physically real.", "Personalized Hell — each victim experiences their specific worst fear, worst regret, worst 'what if'", "Teleport Interdiction — slows teleportation mid-traverse, pursues the target through the warp", "Slow Walk (by choice) — can move at any speed. Chooses to walk. Terror tastes better when it builds.", "Illusion Targeting — summons illusions only specific chosen victims can see", "Omni-strength on contact: stomach slice, vocal cord removal, one eye burst. Victim survives all three, screaming silently.", "Wound Curse — regeneration ×1000 slower per wound. Immortal bodies begin failing like mortal ones.", "Final Erasure — soul torn apart, identity erased, existence removed from reality. No afterlife. No memory. No trace that they were ever born.", "Creature Summons — deploys Wrong Ones, Hunters, Scouters, any entity; can resize or modify their biology at will."],
    authority: "All bow — animals whimper, plants wither immediately, monsters flee, corrupted beings submit, worlds go silent. Nature recognizes extinction walking. Only ADT can command it.",
    bugFix: "BUG #1 FIXED: Height was 15ft in the organized entity file but 20ft in Derwayne's in-narrative description. The in-story villager account is narrative canon. Fixed to 20ft.",
    loreNote: "CLARIFICATION on 'True Form is ADT but worse': TLT's true form mirrors and derives from ADT aesthetically — the visual and conceptual design echoes ADT. This does NOT mean TLT surpasses ADT in power or authority. TLT obeys ADT. ADT created it. ADT can unmake it. The phrase describes appearance origin, not a power ranking.",
  },
  {
    id: "filer", name: "Filer", subtitle: "The Archivist of Unwritten Ends — Created by ADT",
    color: "#d4af37", bg: "#14120a",
    origin: "One of ADT's earliest and most successful experiments. A conceptual hunter-archivist designed to collect and torment 'interesting data' across deserted places. It does not kill out of hatred or hunger. In its eyes — you were always just data that belonged in a drawer.",
    cosmicRole: "Inter-galactic entity. Exists in one deserted place across every multiverse simultaneously. Permanently domain-bound. ADT deceives powerful entities into entering its territory for amusement.",
    form: ["Height: 12 feet, unnaturally thin and elongated", "Body: Pitch black, matte — a living shadow stretched to near-2D silhouette", "Face: Golden-yellow, eerily smooth, featureless except for the mouth", "Mouth: 5 feet long, needle-spike teeth spiraling inward — filing spikes", "Arms: 6 feet long, long delicate fingers designed for 'filing'", "Eyes: Demonic black-on-black-on-blacker voids — suck in light and hope", "Movement: Completely silent phase-gliding — makes no sounds"],
    powers: ["DOMAIN ABSOLUTE — inside Echoville: fiction can be made real, reality made fiction", "Domain Lock — 20 hours, no escape. Roads loop. Doors redirect inward. Time distorts.", "Fake humans fill the town during daylight, acting fully normal — ALL vanish instantly at exactly 3:00 PM. Mid-sentence. Mid-action. Mid-breath.", "Filing — converts entities into suppressed data packets: all memories, powers, identity, relationships compressed into a folder", "Archive — billions of souls in organized eternal torment in drawers beneath the town", "Can briefly 'file' Derwayne — 1 minute of conceptual filing spikes ripping through him. The Hedge immediately reverses all damage. The experience is deeply unpleasant.", "Cannot be permanently erased by anyone except ADT"],
    authority: "Bows to ADT through King. Recognizes Derwayne's authority — but domain rules are absolute. It still lunges. Even Derwayne, Maya, and Elena avoid Echoville. Even Derwayne can't erase it permanently.",
    loreNote: "The 'one yard every ten years' expansion in the extended lore refers to the Archive growing inward/deeper — not Filer physically expanding its territorial boundary beyond the town.",
  },
];

const BUGS = [
  { id: 1, sev: "MEDIUM", status: "FIXED", location: "The Last Thing — Physical Form", issue: "Height listed as 15ft in entity file (Body 7ft + Legs 8ft) vs 20ft in narrative (Body 8ft + Legs 12ft). Two conflicting measurement sets across documents.", fix: "Canon = 20ft. The in-story villager description via Derwayne is narrative canon. The entity file was an earlier draft with different proportions." },
  { id: 2, sev: "MEDIUM", status: "CLARIFIED", location: "The Last Thing — True Form Description", issue: "'True form is ADT but worse/more powerful yet ADT is still more powerful' — paradoxical and contradictory as written.", fix: "TLT's true form MIRRORS ADT aesthetically and draws from ADT's essence. It does not outrank ADT in authority or power. TLT obeys ADT. Only ADT can unmake it. The phrasing describes cosmetic/origin relationship, not a power comparison." },
  { id: 3, sev: "LOW", status: "CLARIFIED", location: "Vastor — Tier vs Story Role Conflict", issue: "Vastor is #3 overall, but early story chapters show him eating steak with the group and being a friendly 1000m bear ally.", fix: "His Tier 3 rank = his TRUE power ceiling. His story role is loyal ally who holds back. Loyalty is the only reason he isn't the most dangerous entity in the narrative. 'Hio Vastor' (corrupted/weakened version) is a fully separate, lower-tier entry." },
  { id: 4, sev: "LOW", status: "CLARIFIED", location: "Derwayne vs ADT — Authority Paradox", issue: "Derwayne's profile says Hedge stops ADT entirely. ADT's profile says nothing stops ADT. Appears to contradict.", fix: "ADT has narrative COSMIC AUTHORITY within the story's world — more authority than Derwayne inside the story structure. But Derwayne as author/Manuscript exists OUTSIDE the narrative — the Hedge predates ADT's domain entirely. ADT couldn't reach it because it didn't know it existed. This is the story's central dramatic tension: revealed in Chapter 6." },
  { id: 5, sev: "LOW", status: "NOTED", location: "Hailey R — Multiple Speed Values", issue: "Different speed values given across files at different power percentages. Some use different Planck time denominators (⅛ vs ⅙). Minor formatting inconsistencies.", fix: "Canonical benchmark: ~914,136...⁹⁹³⁷³⁷² × 230^(1920383838) parsecs per ⅛ Planck time at 0.0000000000001% power = equivalent to ⅛ Planck length by her own perception scale." },
];

const LORE = [
  { title: "Power Hierarchy", body: "Derwayne (1) → ADT (2) → Vastor/Jucie (3) → Maya (4) → Hailey B (5) → Elena (6) → Hailey R (7) → Vinisha (8) → [lower tier: Hio Vastor, Beast 100, Beasts 97–99, Daniel, Ambika, etc.]" },
  { title: "The Manuscript Secret", body: "The Manuscript is the most powerful artifact in existence. Only four beings know it exists: Derwayne, Vastor, Hailey B, and Jerry. Not ADT. Not Maya. Not Elena. If ADT had known, it could have overridden the Hedge and killed Derwayne. This is why Derwayne merged with it." },
  { title: "ADT vs Derwayne: Authority vs Power", body: "ADT has more COSMIC AUTHORITY within the story's structure. Derwayne has more raw POWER — but as the author, his authority is outside ADT's domain. These are different axes of supremacy. Neither one simply 'wins' — they occupy different layers of existence." },
  { title: "Filer Cannot Be Erased", body: "Only ADT can truly end Filer. Not Derwayne. Not Maya. ADT uses this to its advantage, luring powerful entities into Echoville. Derwayne's Hedge protects him from lasting damage but he still experiences 60 seconds of conceptual filing pain inside the domain." },
  { title: "The End of the World Effect", body: "Survivors of ADT's True Form exposure are cursed in five escalating stages: (1) Silenced Revelation — can't speak of what they saw. (2) Eternal Wakefulness — fake dreams controlled by ADT. (3) Physical Agony — impossible injuries. (4) Descent into Madness — hallucinations of loved ones dying. (5) Pocket Dimension Exile — rippers tear them apart eternally." },
  { title: "The Shrunken Abyss", body: "ADT's customized prison: a miniaturized infinite outdoor wilderness that strips all powers, forcing cosmic beings into mortal desperation. Infected by Despair Mechanic — emotional decay physically darkens the sky and summons threats. Entities inside: Superior Hunter, Scouter, Summoner, The Cult, The Whisperer." },
  { title: "Elena's Resurrection Law", body: "Written into the Manuscript as biological and conceptual law. Every time Elena is stripped of powers and dies, she returns stronger and more absolute. The Manuscript law is the mechanism. Each death is a power amplifier. This makes her uniquely dangerous — she cannot be permanently eliminated by conventional means." },
  { title: "Cytro'on — The Movable Force", body: "7ft warrior with telekinetic waves (weakest: rips galaxies; strongest: rivals omniversal forces). Father's Final Scream: 200,146,421,000,000,000,000,000,000,000 × 983 decibels at 0.1072 power. Missing right foot — lost to Elena. Deeply fears her and shadows to this day. His mask suppresses his power to a fraction; removing it: ×38 power release." },
];

// ═══════════════════════════════════════════════════════
// COMPONENT
// ═══════════════════════════════════════════════════════

const S = {
  bg: "#07070f",
  surface: "#0f0f1a",
  card: "#12121f",
  border: "#1e1e32",
  text: "#c0c0d8",
  muted: "#60608a",
  dim: "#35355a",
};

function SevBadge({ sev }) {
  const map = { MEDIUM: ["#ff8800", "#2a1800"], LOW: ["#ffdd44", "#1a1800"], HIGH: ["#ff3333", "#1f0808"] };
  const [col, bg] = map[sev] || ["#888", "#222"];
  return (
    <span style={{ fontSize: 9, fontWeight: 700, padding: "2px 6px", borderRadius: 3, background: bg, color: col, letterSpacing: 1 }}>
      {sev}
    </span>
  );
}

function StatusBadge({ status }) {
  const map = { FIXED: ["#00cc66", "#081a0d"], CLARIFIED: ["#22aaff", "#080f1a"], NOTED: ["#888", "#151515"] };
  const [col, bg] = map[status] || ["#888", "#222"];
  return (
    <span style={{ fontSize: 9, fontWeight: 700, padding: "2px 6px", borderRadius: 3, background: bg, color: col, letterSpacing: 1, marginLeft: 6 }}>
      {status}
    </span>
  );
}

function Expand({ expanded, toggle, color, children }) {
  return (
    <div>
      <button onClick={toggle} style={{ background: "none", border: "none", cursor: "pointer", padding: 0, display: "flex", alignItems: "center", gap: 6, width: "100%" }}>
        <span style={{ color, fontSize: 13, userSelect: "none" }}>{expanded ? "▼" : "▶"}</span>
        {children}
      </button>
    </div>
  );
}

function HierarchyTab() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {TIERS.map((t, i) => (
        <div key={t.rank} style={{
          background: S.card,
          border: `1px solid ${S.border}`,
          borderLeft: `3px solid ${t.color}`,
          borderRadius: 6,
          padding: "12px 14px",
          marginLeft: i * 4,
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <span style={{ color: t.color, fontWeight: 900, fontSize: 22, fontFamily: "serif", lineHeight: 1, minWidth: 28 }}>{t.rank}</span>
            <div>
              <div style={{ color: "#e8e8f8", fontWeight: 700, fontSize: 14 }}>{t.name}</div>
              <div style={{ color: S.muted, fontSize: 10, marginTop: 1 }}>{t.alias}</div>
            </div>
            <span style={{
              marginLeft: "auto", fontSize: 9, fontWeight: 700, letterSpacing: "0.08em",
              padding: "3px 7px", borderRadius: 3, background: `${t.color}22`, color: t.color,
              whiteSpace: "nowrap"
            }}>{t.badge}</span>
          </div>
          <div style={{ color: S.muted, fontSize: 12, marginTop: 8, paddingLeft: 38, lineHeight: 1.5 }}>{t.short}</div>
        </div>
      ))}
      <div style={{ marginTop: 8, padding: "10px 14px", background: S.card, border: `1px solid ${S.border}`, borderRadius: 6 }}>
        <div style={{ color: S.dim, fontSize: 10, fontWeight: 700, letterSpacing: 1, marginBottom: 8 }}>LOWER TIER (PARTIAL)</div>
        {["Hio Vastor (corrupted/weakened)", "Beast 100", "Beasts 99 → 97", "Daniel", "Ambika", "...and others"].map(e => (
          <div key={e} style={{ color: S.muted, fontSize: 12, padding: "3px 0", borderBottom: `1px solid ${S.border}` }}>— {e}</div>
        ))}
      </div>
    </div>
  );
}

function CharactersTab() {
  const [exp, setExp] = useState(null);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {CHARS.map(c => {
        const isOpen = exp === c.id;
        return (
          <div key={c.id} style={{ background: c.bg, border: `1px solid ${c.color}33`, borderLeft: `3px solid ${c.color}`, borderRadius: 8 }}>
            <button onClick={() => setExp(isOpen ? null : c.id)} style={{
              background: "none", border: "none", cursor: "pointer", padding: "14px 16px",
              display: "flex", justifyContent: "space-between", alignItems: "center", width: "100%"
            }}>
              <div style={{ textAlign: "left" }}>
                <div style={{ color: c.color, fontWeight: 800, fontSize: 15 }}>{c.name}</div>
                <div style={{ color: S.muted, fontSize: 11, marginTop: 2 }}>{c.title}</div>
              </div>
              <span style={{ color: c.color, fontSize: 12, flexShrink: 0, marginLeft: 8 }}>{isOpen ? "▲" : "▼"}</span>
            </button>
            {isOpen && (
              <div style={{ padding: "0 16px 16px" }}>
                {c.sections.map((s, i) => (
                  <div key={i} style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${c.color}22` }}>
                    <div style={{ color: c.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 6 }}>{s.label}</div>
                    <div style={{ color: S.text, fontSize: 13, lineHeight: 1.65 }}>{s.body}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function EntitiesTab() {
  const [exp, setExp] = useState(null);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      {ENTITIES.map(e => {
        const isOpen = exp === e.id;
        return (
          <div key={e.id} style={{ background: e.bg, border: `1px solid ${e.color}44`, borderLeft: `3px solid ${e.color}`, borderRadius: 8 }}>
            <button onClick={() => setExp(isOpen ? null : e.id)} style={{
              background: "none", border: "none", cursor: "pointer", padding: "14px 16px",
              display: "flex", justifyContent: "space-between", alignItems: "center", width: "100%"
            }}>
              <div style={{ textAlign: "left" }}>
                <div style={{ color: e.color, fontWeight: 800, fontSize: 15 }}>{e.name}</div>
                <div style={{ color: S.muted, fontSize: 11, marginTop: 2 }}>{e.subtitle}</div>
              </div>
              <span style={{ color: e.color, fontSize: 12, marginLeft: 8 }}>{isOpen ? "▲" : "▼"}</span>
            </button>
            {isOpen && (
              <div style={{ padding: "0 16px 16px" }}>
                <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${e.color}22` }}>
                  <div style={{ color: e.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 6 }}>ORIGIN</div>
                  <div style={{ color: S.text, fontSize: 13, lineHeight: 1.65 }}>{e.origin}</div>
                </div>
                <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${e.color}22` }}>
                  <div style={{ color: e.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 6 }}>COSMIC ROLE</div>
                  <div style={{ color: S.text, fontSize: 13, lineHeight: 1.65 }}>{e.cosmicRole}</div>
                </div>
                <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${e.color}22` }}>
                  <div style={{ color: e.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 8 }}>PHYSICAL FORM</div>
                  {e.form.map((f, i) => <div key={i} style={{ color: S.text, fontSize: 12, padding: "3px 0 3px 10px", borderLeft: `2px solid ${e.color}44`, marginBottom: 4, lineHeight: 1.5 }}>{f}</div>)}
                </div>
                <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${e.color}22` }}>
                  <div style={{ color: e.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 8 }}>POWERS</div>
                  {e.powers.map((p, i) => <div key={i} style={{ color: S.text, fontSize: 12, padding: "4px 0 4px 10px", borderLeft: `2px solid ${e.color}44`, marginBottom: 5, lineHeight: 1.55 }}>{p}</div>)}
                </div>
                <div style={{ marginTop: 12, paddingTop: 12, borderTop: `1px solid ${e.color}22` }}>
                  <div style={{ color: e.color, fontSize: 11, fontWeight: 700, letterSpacing: "0.1em", marginBottom: 6 }}>AUTHORITY</div>
                  <div style={{ color: S.text, fontSize: 13, lineHeight: 1.65 }}>{e.authority}</div>
                </div>
                {e.bugFix && (
                  <div style={{ marginTop: 12, padding: "10px 12px", background: "#0f1808", border: "1px solid #00cc5544", borderRadius: 6 }}>
                    <div style={{ color: "#00cc55", fontSize: 10, fontWeight: 700, letterSpacing: 1 }}>✓ BUG FIXED</div>
                    <div style={{ color: "#a0d8a0", fontSize: 12, marginTop: 4, lineHeight: 1.5 }}>{e.bugFix}</div>
                  </div>
                )}
                {e.loreNote && (
                  <div style={{ marginTop: 10, padding: "10px 12px", background: "#08101f", border: "1px solid #2244ff44", borderRadius: 6 }}>
                    <div style={{ color: "#4488ff", fontSize: 10, fontWeight: 700, letterSpacing: 1 }}>ℹ CLARIFICATION</div>
                    <div style={{ color: "#90aad8", fontSize: 12, marginTop: 4, lineHeight: 1.5 }}>{e.loreNote}</div>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function LoreTab() {
  const [exp, setExp] = useState(null);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {LORE.map((l, i) => {
        const isOpen = exp === i;
        return (
          <div key={i} style={{ background: S.card, border: `1px solid ${S.border}`, borderRadius: 6 }}>
            <button onClick={() => setExp(isOpen ? null : i)} style={{
              background: "none", border: "none", cursor: "pointer", padding: "12px 14px",
              display: "flex", justifyContent: "space-between", width: "100%", textAlign: "left"
            }}>
              <span style={{ color: "#c0b0e0", fontWeight: 600, fontSize: 13 }}>{l.title}</span>
              <span style={{ color: S.muted, fontSize: 12, marginLeft: 8 }}>{isOpen ? "▲" : "▼"}</span>
            </button>
            {isOpen && (
              <div style={{ padding: "0 14px 14px", color: S.text, fontSize: 13, lineHeight: 1.65, borderTop: `1px solid ${S.border}`, paddingTop: 12 }}>
                {l.body}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function BugsTab() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ padding: "10px 12px", background: "#0a100a", border: "1px solid #00cc5533", borderRadius: 6, color: "#70d070", fontSize: 12 }}>
        ✓ 5 issues identified and resolved. All bugs are continuity or clarity issues — not plot or power-scale changes.
      </div>
      {BUGS.map(b => (
        <div key={b.id} style={{ background: S.card, border: `1px solid ${S.border}`, borderRadius: 8, overflow: "hidden" }}>
          <div style={{ padding: "12px 14px", borderBottom: `1px solid ${S.border}`, display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span style={{ color: S.muted, fontWeight: 700, fontSize: 11 }}>#{b.id}</span>
            <SevBadge sev={b.sev} />
            <StatusBadge status={b.status} />
            <span style={{ color: "#9090c0", fontWeight: 600, fontSize: 12, marginLeft: 4 }}>{b.location}</span>
          </div>
          <div style={{ padding: "12px 14px" }}>
            <div style={{ color: S.muted, fontSize: 10, fontWeight: 700, letterSpacing: 1, marginBottom: 6 }}>ISSUE</div>
            <div style={{ color: "#e0a0a0", fontSize: 13, lineHeight: 1.6, marginBottom: 12 }}>{b.issue}</div>
            <div style={{ color: S.muted, fontSize: 10, fontWeight: 700, letterSpacing: 1, marginBottom: 6 }}>FIX / CLARIFICATION</div>
            <div style={{ color: "#a0e0a0", fontSize: 13, lineHeight: 1.6 }}>{b.fix}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function AfterDarkCodex() {
  const [tab, setTab] = useState("hierarchy");

  const tabs = [
    { id: "hierarchy", label: "Hierarchy" },
    { id: "characters", label: "Characters" },
    { id: "entities", label: "Entities" },
    { id: "lore", label: "Lore" },
    { id: "bugs", label: "⚠ Bugs" },
  ];

  return (
    <div style={{ background: S.bg, minHeight: "100vh", color: S.text, fontFamily: "'Courier New', monospace" }}>
      {/* Header */}
      <div style={{
        padding: "20px 16px 14px",
        background: "linear-gradient(180deg, #12121f 0%, #07070f 100%)",
        borderBottom: `1px solid ${S.border}`,
        textAlign: "center",
      }}>
        <div style={{ color: S.dim, fontSize: 10, letterSpacing: "0.2em", fontWeight: 700, marginBottom: 6 }}>OFFICIAL LORE REFERENCE</div>
        <div style={{ fontSize: 20, fontWeight: 900, color: "#e0e0f8", letterSpacing: "0.05em" }}>AFTER DARK</div>
        <div style={{ fontSize: 12, fontWeight: 700, color: "#8888aa", letterSpacing: "0.18em", marginTop: 2 }}>UNIVERSE CODEX</div>
        <div style={{ marginTop: 8, display: "flex", justifyContent: "center", gap: 16, flexWrap: "wrap" }}>
          {[["8", "Characters"], ["2", "Entities"], ["5", "Bugs Fixed"]].map(([n, l]) => (
            <div key={l} style={{ textAlign: "center" }}>
              <div style={{ color: "#d4af37", fontWeight: 900, fontSize: 16 }}>{n}</div>
              <div style={{ color: S.dim, fontSize: 9, letterSpacing: "0.1em" }}>{l}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Tab Nav */}
      <div style={{ display: "flex", borderBottom: `1px solid ${S.border}`, overflowX: "auto", background: S.surface }}>
        {tabs.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)} style={{
            padding: "10px 14px",
            background: tab === t.id ? "#1e1e30" : "transparent",
            color: tab === t.id ? "#d4af37" : S.muted,
            border: "none", borderBottom: tab === t.id ? "2px solid #d4af37" : "2px solid transparent",
            cursor: "pointer", fontSize: 11, fontWeight: 700, letterSpacing: "0.1em",
            whiteSpace: "nowrap", transition: "color 0.15s",
          }}>
            {t.label}
          </button>
        ))}
      </div>

      {/* Content */}
      <div style={{ padding: 14, maxWidth: 640, margin: "0 auto" }}>
        {tab === "hierarchy" && <HierarchyTab />}
        {tab === "characters" && <CharactersTab />}
        {tab === "entities" && <EntitiesTab />}
        {tab === "lore" && <LoreTab />}
        {tab === "bugs" && <BugsTab />}
      </div>
    </div>
  );
}
