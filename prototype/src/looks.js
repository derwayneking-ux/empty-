// Character looks for the browser prototype (anime style, creator answer to D4 on 2026-11-29).
// Source labels per CLAUDE.md §3:
//   BOARD    = taken from the creator's Invader board (sources/images/refs-2026-11-29/invader_board_and_twins.jpg)
//   CREATOR  = stated by the creator in chat or data files
//   PROVISIONAL = my placeholder until the creator supplies references (D6). Change freely.
// All bodies share the temporary Mixamo rig: that is a prototype exception to build check 1,
// not a final asset decision.

export const LOOKS = {
  PC_Derwayne: {
    name: 'Derwayne (protagonist)', side: 'Protagonist', height: 1.60, heightSrc: 'data/height_stages.csv (S9)',
    note: 'PROPOSED design (creator asked me to design him, 2026-11-30). Charcoal hooded jacket over a deep-violet shirt: the violet hints at his late-game purple magic. Brown eyes, so nothing echoes the Author Derwayne\'s purple eyes (rule 3, D13).',
    hair: { style: 'spiky', color: 0x16110f }, eyes: 0x5a3b22, skin: 0xa8734f,
    top: 0x2a2b31, sleeve: 0x2a2b31, hands: 'skin', pants: 0x30343a, shoes: 0x17171a, accent: 0x5b2e8f,
    pieces: [
      { type: 'ring', bone: 'Neck', color: 0x2a2b31, at: 0.25, scale: 1.35, thick: 0.38, back: -0.25 }, // hood rolled at the neck
      { type: 'ring', bone: 'Spine2', color: 0x5b2e8f, at: 0.82, scale: 0.98, thick: 0.08 },             // violet shirt collar
      { type: 'wrap', bone: '*ForeArm', color: 0x5b2e8f, from: 0.78, to: 0.9 },                           // violet cuff lining
      { type: 'ring', bone: 'Hips', color: 0x1c1c1f, at: 0.85, scale: 1.02, thick: 0.1 },                 // belt
      { type: 'wrap', bone: '*Leg', color: 0x1c1d21, from: 0.0, to: 0.22 },                               // boot tops
    ],
    build: { armXZ: 0.96 },
  },
  ALLY_Hailey: {
    name: 'Hailey (ally, "Hailey HR")', side: 'Protagonist side', height: 1.60, heightSrc: 'data/height_stages.csv (S9)',
    note: 'PROPOSED design (creator asked me to design her, 2026-11-30). Baby-blue jacket (her magic colour), white top, dark trousers, high ponytail. Deliberately unlike the twins: no long wavy hair, no white bodysuit, no red (rule 5).',
    hair: { style: 'ponytail', color: 0x3a2416 }, eyes: 0x4b7fae, skin: 0xe6bd9c,
    top: 0x8fc3e6, sleeve: 0x8fc3e6, hands: 'skin', pants: 0x2a2f3b, shoes: 0xc9ced4, accent: 0x9fd0f0,
    pieces: [
      { type: 'wrap', bone: '*ForeArm', color: 0xd7dde3, from: 0.82, to: 0.92 },             // light cuffs
      { type: 'wrap', bone: '*Foot', color: 0x9fd0f0, from: 0.55, to: 0.75 },                // shoe stripe
    ],
    build: { armXZ: 0.9, shoulderX: 0.9 },
  },
  ALLY_Matthew: {
    name: 'Matthew (ally)', side: 'Protagonist side', height: 1.83, heightSrc: 'data/height_stages.csv (S9)',
    note: 'From the creator\'s green-and-blue picture: messy black hair, dark teal sleeveless top, blue hand wraps, green-blue eyes. Kept lean, not the picture\'s muscles (rule 8). Energy glow off until his late-game magic.',
    hair: { style: 'spiky', color: 0x0e1116, band: 0x1f8a6c }, eyes: 0x2fb39a, skin: 0xeac7ab,
    top: 0x15474a, upper: 'skin', sleeve: 'skin', hands: 'skin', pants: 0x1d2326, shoes: 0x16181a, accent: 0x2fb39a,
    pieces: [
      { type: 'wrap', bone: '*ForeArm', color: 0x6fb6e0, from: 0.45, to: 0.98 },            // blue hand wraps
    ],
    build: { armXZ: 0.86 },
  },
  INV_HaileyR: {
    name: 'Hailey R — The Photon', side: 'Invader', height: 1.68, heightSrc: 'not sourced (placeholder)',
    note: 'BOARD: long dark hair with blue light, white/silver, photon orbs. No dress (rule 18): bodysuit and trousers.',
    hair: { style: 'long', color: 0x141a2e, streak: 0x3a5cff }, eyes: 0x7fb0ff, skin: 0xeccbb5,
    top: 0xd9dde6, sleeve: 0xd9dde6, hands: 'skin', pants: 0xb9bfcc, shoes: 0x8a90a0, accent: 0x6fa0ff,
    orbs: { color: 0x9cc4ff, count: 3 }, build: { armXZ: 0.88, shoulderX: 0.9 },
  },
  INV_HaileyB: {
    name: 'Hailey B — The Meta Editor', side: 'Invader', height: 1.68, heightSrc: 'not sourced (placeholder)',
    note: 'BOARD: long dark hair with red, black outfit, red thread motif. Twin of Hailey R; separate record.',
    hair: { style: 'long', color: 0x160d10, streak: 0xb3122a }, eyes: 0xc0223a, skin: 0xeccbb5,
    top: 0x15131a, sleeve: 0x15131a, hands: 'skin', pants: 0x1c1820, shoes: 0x100e12, accent: 0xc0223a,
    build: { armXZ: 0.88, shoulderX: 0.9 },
  },
  INV_DerwayneAuthor: {
    name: 'Derwayne — The Author of Everything', side: 'Invader', height: 1.80, heightSrc: 'not sourced (placeholder)',
    note: 'BOARD: dark curly hair, dark coat, purple sigil halo, purple eyes (Purple-Eyed State). Not the protagonist (rule 3).',
    hair: { style: 'curly', color: 0x120f12 }, eyes: 0x9a4dff, skin: 0x6b4630,
    top: 0x17121f, sleeve: 0x17121f, hands: 'skin', pants: 0x17121f, shoes: 0x0e0c10, accent: 0x8a3dff,
    halo: 0x8a3dff, build: { armXZ: 1.0 },
  },
};

export const GALLERY_ORDER = ['PC_Derwayne', 'ALLY_Hailey', 'ALLY_Matthew', 'INV_HaileyR', 'INV_HaileyB', 'INV_DerwayneAuthor'];
