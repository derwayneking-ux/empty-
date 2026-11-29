// THE NOISE CONTRACT (CLAUDE.md §7): one function decides how loud a sound is
// at a listener. The player's speakers and the stalker's ears both use it, so a
// creature hears exactly what the player could hear, through the same walls.
import { countCrossings, clamp } from './geom.js';

export const WALL_DAMPING = 0.45; // each solid between source and listener keeps 45% of the reach

// loudness = radius in metres at which the sound fades to nothing in open air.
export function audibility(solids, src, listener, loudness) {
  const dx = src[0] - listener[0], dy = src[1] - listener[1], dz = src[2] - listener[2];
  const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
  if (d > loudness) return { level: 0, walls: 0, dist: d };
  const walls = countCrossings(solids, src, listener);
  const reach = loudness * Math.pow(WALL_DAMPING, walls);
  return { level: clamp(1 - d / reach, 0, 1), walls, dist: d };
}

export const HEARING_THRESHOLD = 0.04;

// Loudness table, in metres. One place to tune; the debug view draws these radii.
export const LOUD = {
  step_crouch: 2.5, step_walk: 8, step_run: 17, land: 12,
  door_open: 14, door_close: 16, door_slam: 26,
  switch: 34, gate: 45, bottle_break: 24, bottle_bounce: 10,
  barrel_bump: 9, barrel_hit: 18, locker: 7, vault: 9, pickup: 3,
};

export class NoiseBus {
  constructor() { this.events = []; this.t = 0; this.log = []; }
  emit(kind, pos, loudness, source) {
    const e = { kind, pos: [pos[0], pos[1], pos[2]], loudness, source, t: this.t };
    this.events.push(e);
    this.log.push(e); if (this.log.length > 60) this.log.shift();
    return e;
  }
  drain() { const e = this.events; this.events = []; return e; }
}
