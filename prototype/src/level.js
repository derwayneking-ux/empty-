// Greybox layout: the Intake (sealed wing) and the Transit Yard.
// Region names come from docs/project-definition.md §5 (provisional, proposal P3).
// Units are metres. x east, z south, y up.
import { box } from './geom.js';

export const H = 3.2; // Intake ceiling height

export function buildLevelData() {
  const S = []; // solids
  const W = (x0, z0, x1, z1, tag = 'wall', y0 = 0, y1 = H) => { const b = box(x0, y0, z0, x1, y1, z1, tag); S.push(b); return b; };

  // ---------- THE INTAKE (x 0..40, z 0..15.8) ----------
  W(-0.3, -0.3, 40.3, 0);            // north outer
  W(-0.3, 0, 0, 15.8);               // west outer
  W(-0.3, 15.5, 40.3, 15.8);         // south outer
  W(40, 0, 40.3, 8.05);              // east facade (exit door gap z 8.05..9.45)
  W(40, 9.45, 40.3, 15.8);
  // corridor north wall with door gaps at x 3..4.2, 11..12.2, 29..30.2
  W(0, 7.5, 3, 7.8); W(4.2, 7.5, 11, 7.8); W(12.2, 7.5, 29, 7.8); W(30.2, 7.5, 40, 7.8);
  // room dividers
  W(7, 0, 7.3, 7.5); W(15, 0, 15.3, 7.5); W(26, 0, 26.3, 7.5); W(33, 0, 33.3, 7.5);
  // machine block between corridor C1 and service passage C2, two links
  W(0, 10, 2, 13); W(4, 10, 36, 13); W(38, 10, 40, 13);
  // squeeze point in C2: narrowing plus a low duct you must crouch under
  W(18, 13, 20.5, 14.4, 'wall');
  W(18, 14.4, 20.5, 15.5, 'duct', 1.15, H);

  // furniture (low = can be vaulted / stood on, blocks AI)
  W(0.4, 0.5, 2.4, 1.5, 'low', 0, 0.55);     // bed, wake room
  W(5.0, 1.0, 6.2, 1.8, 'low', 0, 0.8);      // table with the note
  W(8.0, 0.3, 9.0, 6.6, 'wall', 0, 2.2);     // storage shelving
  W(10.6, 0.3, 14.6, 1.1, 'wall', 0, 2.2);
  W(19.4, 8.05, 21.6, 8.75, 'low', 0, 0.9);  // gurney narrowing the corridor
  W(27.0, 0.4, 28.4, 1.4, 'low', 0, 1.05);   // power-room bench
  W(31.6, 0.4, 32.7, 2.2, 'wall', 0, 2.4);   // breaker cabinet

  // ---------- THE TRANSIT YARD (x 40..80, z -10..30) ----------
  const F = 4.0; // fence height
  W(40, -10.3, 80.3, -10, 'wall', 0, F);
  W(40, 30, 80.3, 30.3, 'wall', 0, F);
  W(40, -10, 40.3, 0, 'wall', 0, F);
  W(40, 15.8, 40.3, 30, 'wall', 0, F);
  W(80, -10, 80.3, 8, 'wall', 0, F);
  W(80, 12, 80.3, 30, 'wall', 0, F);
  const gate = W(80, 8, 80.3, 12, 'gate', 0, F);
  // exit lane past the gate
  W(80.3, 7.7, 86, 8, 'wall', 0, F); W(80.3, 12, 86, 12.3, 'wall', 0, F); W(86, 7.7, 86.3, 12.3, 'wall', 0, F);

  const buses = [[47, -6], [47, 14], [56, 2], [56, 18], [65, -8], [65, 10]];
  for (const [x, z] of buses) W(x, z, x + 2.6, z + 11, 'vehicle', 0, 3.0);
  const crates = [[52, 8], [53.2, 9.6], [61, -2], [70, 24], [74, 6], [44, 21], [60.5, 15.5], [75, 15]];
  for (const [x, z] of crates) W(x, z, x + 1.1, z + 1.1, 'low', 0, 1.1);
  W(72, -9.6, 78, -6.6, 'vehicle', 0, 2.6);   // shipping container
  W(42, -9.6, 46, -3.5, 'low', 0, 1.2);       // loading dock (vault onto it)

  // ---------- DOORS ----------
  // hinge: the jamb the panel rotates around. axis: which axis the closed panel lies along.
  const doors = [
    { id: 'door_wake', hinge: [3.0, 7.65], len: 1.2, axis: 'x', openSign: -1, open: false },
    { id: 'door_storage', hinge: [11.0, 7.65], len: 1.2, axis: 'x', openSign: -1, open: false },
    { id: 'door_power', hinge: [29.0, 7.65], len: 1.2, axis: 'x', openSign: -1, open: false },
    { id: 'door_exit', hinge: [40.15, 8.05], len: 1.4, axis: 'z', openSign: 1, open: false },
  ];

  // ---------- HIDING PLACES ----------
  const lockers = [
    { id: 'locker_storage', pos: [13.1, 1.75], facing: Math.PI },      // faces into room (+z)
    { id: 'locker_service', pos: [30.5, 15.1], facing: 0 },            // against south wall, faces -z
    { id: 'locker_yard', pos: [77.4, 29.55], facing: 0 },
  ];
  for (const l of lockers) {
    l.box = W(l.pos[0] - 0.45, l.pos[1] - 0.3, l.pos[0] + 0.45, l.pos[1] + 0.3, 'locker', 0, 2.0);
  }

  // ---------- INTERACTABLES ----------
  const note = { id: 'note_wake', pos: [5.6, 0.82, 1.4], read: false,
    title: 'Clipboard, half torn',
    text: 'Shift log. Breakers for the yard gate are in the power room, east end of this corridor.\n' +
          'Do NOT run in the halls. It hears footsteps through two walls.\n' +
          'If you see it standing still, it has already seen you.\n\n' +
          '[Prototype test text. Not story canon.]' };
  const powerSwitch = { id: 'switch_power', pos: [32.1, 1.3, 2.25], on: false };

  const bottles = [
    { id: 'bottle_1', pos: [6.0, 0.8, 1.2] }, { id: 'bottle_2', pos: [9.6, 0, 9.6] },
    { id: 'bottle_3', pos: [25, 0, 14.8] }, { id: 'bottle_4', pos: [44.8, 1.2, -5] },
  ];
  const barrels = [
    { id: 'barrel_1', pos: [16.5, 9.4] }, { id: 'barrel_2', pos: [35.2, 8.0] },
    { id: 'barrel_3', pos: [54, -3] }, { id: 'barrel_4', pos: [63, 26] }, { id: 'barrel_5', pos: [9.6, 14.7] },
  ];

  // ---------- LIGHTS (used by renderer AND by the stalker's sight model) ----------
  const lights = [
    { id: 'l_wake', pos: [3.5, 2.9, 3.6], color: 0xcfe3ff, power: 1.0, range: 7, flicker: 0.35, zone: 'intake' },
    { id: 'l_c1a', pos: [6, 3.0, 8.75], color: 0xd8ecff, power: 1.0, range: 9, flicker: 0.0, zone: 'intake' },
    { id: 'l_c1b', pos: [20, 3.0, 8.75], color: 0xd8ecff, power: 0.8, range: 8, flicker: 0.6, zone: 'intake' },
    { id: 'l_c1c', pos: [34, 3.0, 8.75], color: 0xd8ecff, power: 1.0, range: 9, flicker: 0.1, zone: 'intake' },
    { id: 'l_c2', pos: [22, 2.7, 14.3], color: 0xff2a1a, power: 0.6, range: 10, flicker: 0.0, zone: 'intake' },
    { id: 'l_c2b', pos: [33, 2.7, 13.35], color: 0xff3020, power: 0.5, range: 9, flicker: 0.15, zone: 'intake' },
    { id: 'l_power', pos: [29.5, 2.9, 3.8], color: 0xffe2b0, power: 0.7, range: 7, flicker: 0.0, zone: 'intake' },
    { id: 'l_sodium1', pos: [52, 5.5, -8.5], color: 0xffa24a, power: 1.4, range: 16, flicker: 0.05, zone: 'yard' },
    { id: 'l_sodium2', pos: [70, 5.5, 28.5], color: 0xffa24a, power: 1.4, range: 16, flicker: 0.0, zone: 'yard' },
    { id: 'l_sodium3', pos: [58, 5.5, 15.5], color: 0xffa24a, power: 1.1, range: 14, flicker: 0.2, zone: 'yard' },
    { id: 'l_flood', pos: [62, 7.5, 9], color: 0xeaf2ff, power: 2.2, range: 30, flicker: 0.0, zone: 'yard', needsPower: true },
  ];

  // ---------- AI ----------
  const patrol = [
    [60, -4], [74, 2], [72, 20], [62, 27], [52, 24], [44, 12], [44.5, 8.75],
    [36, 8.75], [22, 9.3], [6, 8.75], [3, 11.5], [10, 14.3], [24, 14.8], [37, 12], [38, 8.75], [44.5, 8.75], [52, 0],
  ];

  const spawn = { player: [3.5, 0, 4.2, Math.PI], stalker: [60, 0, -4] };
  const exitZone = { min: [80.4, 8], max: [86, 12] };
  const areas = [
    { name: 'The Intake — wake room', min: [0, 0], max: [7, 7.5] },
    { name: 'The Intake — storage', min: [7, 0], max: [15, 7.5] },
    { name: 'The Intake — power room', min: [26, 0], max: [33, 7.5] },
    { name: 'The Intake — corridor', min: [0, 7.5], max: [40, 10] },
    { name: 'The Intake — service passage', min: [0, 10], max: [40, 15.8] },
    { name: 'The Transit Yard', min: [40, -10], max: [80, 30] },
  ];

  return { solids: S, gate, doors, lockers, note, powerSwitch, bottles, barrels, lights, patrol, spawn, exitZone, areas,
    bounds: { minx: -1, maxx: 87, minz: -11, maxz: 31 } };
}

export function areaName(level, x, z) {
  for (const a of level.areas) if (x >= a.min[0] && x <= a.max[0] && z >= a.min[1] && z <= a.max[1]) return a.name;
  return 'Outside the gate';
}

export function isOutdoors(x, z) { return x > 40.15; }
