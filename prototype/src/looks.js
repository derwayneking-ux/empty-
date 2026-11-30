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
    note: 'PROVISIONAL design. No appearance reference yet (D6). Separate from both antagonist Derwaynes.',
    hair: { style: 'spiky', color: 0x1b1714 }, eyes: 0x6a4a2e, skin: 0xb98563,
    top: 0x2f3a33, sleeve: 0x2f3a33, hands: 'skin', pants: 0x2b2d33, shoes: 0x1a1a1c, accent: 0x6b5a3a,
    build: { armXZ: 1.0 },
  },
  ALLY_Hailey: {
    name: 'Hailey (ally, "Hailey HR")', side: 'Protagonist side', height: 1.60, heightSrc: 'data/height_stages.csv (S9)',
    note: 'PROVISIONAL design. Kept visibly different from the twins Hailey R and Hailey B (rule 5). No reference yet (D6, D11).',
    hair: { style: 'ponytail', color: 0x2a1b14 }, eyes: 0x4f7fa6, skin: 0xe2b694,
    top: 0x5b6d7c, sleeve: 'skin', hands: 'skin', pants: 0x2d3340, shoes: 0x3a2c22, accent: 0xa9c8e8,
    build: { armXZ: 0.9, shoulderX: 0.9 },
  },
  ALLY_Matthew: {
    name: 'Matthew (ally)', side: 'Protagonist side', height: 1.83, heightSrc: 'data/height_stages.csv (S9)',
    note: 'Lean build (rule 8). Green/blue glow removed for now, as the creator asked. Hair from the creator\'s colour reference; rest PROVISIONAL.',
    hair: { style: 'spiky', color: 0x111318 }, eyes: 0x3f7a7a, skin: 0xe8c3a6,
    top: 0x1d3b3a, sleeve: 0x1d3b3a, hands: 'skin', pants: 0x26282d, shoes: 0x202022, accent: 0x2f6f8f,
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
