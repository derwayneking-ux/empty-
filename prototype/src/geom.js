// Axis-aligned boxes, segment casts and circle-vs-box collision.
// Everything that blocks movement, sight or sound is an AABB in `world.solids`.

export function box(minx, miny, minz, maxx, maxy, maxz, tag = 'wall') {
  return { min: [minx, miny, minz], max: [maxx, maxy, maxz], tag, enabled: true };
}

// Slab test. Returns entry t in [0,1] or Infinity. p0/p1 are [x,y,z].
export function segBox(p0, p1, b) {
  let tmin = 0, tmax = 1;
  for (let a = 0; a < 3; a++) {
    const d = p1[a] - p0[a];
    if (Math.abs(d) < 1e-9) {
      if (p0[a] < b.min[a] || p0[a] > b.max[a]) return Infinity;
    } else {
      let t1 = (b.min[a] - p0[a]) / d, t2 = (b.max[a] - p0[a]) / d;
      if (t1 > t2) { const t = t1; t1 = t2; t2 = t; }
      if (t1 > tmin) tmin = t1;
      if (t2 < tmax) tmax = t2;
      if (tmin > tmax) return Infinity;
    }
  }
  return tmin;
}

// First hit along a segment. `skip(box)` lets callers ignore some boxes.
export function castSegment(solids, p0, p1, skip) {
  let best = Infinity, hit = null;
  for (const b of solids) {
    if (!b.enabled || (skip && skip(b))) continue;
    const t = segBox(p0, p1, b);
    if (t < best) { best = t; hit = b; }
  }
  return { t: best, box: hit };
}

// How many distinct solid boxes a segment passes through (for sound occlusion).
export function countCrossings(solids, p0, p1, skip) {
  let n = 0;
  for (const b of solids) {
    if (!b.enabled || (skip && skip(b))) continue;
    if (b.tag === 'prop' || b.tag === 'low') continue; // small props barely block sound
    if (segBox(p0, p1, b) <= 1) n++;
  }
  return n;
}

// Push a vertical cylinder (x,z,radius, y range) out of boxes. Mutates pos.
export function resolveCylinder(solids, pos, radius, y0, y1, skip) {
  let hitAny = false;
  for (let iter = 0; iter < 4; iter++) {
    let moved = false;
    for (const b of solids) {
      if (!b.enabled || (skip && skip(b))) continue;
      if (b.max[1] <= y0 || b.min[1] >= y1) continue;
      const cx = Math.max(b.min[0], Math.min(pos.x, b.max[0]));
      const cz = Math.max(b.min[2], Math.min(pos.z, b.max[2]));
      let dx = pos.x - cx, dz = pos.z - cz;
      const d2 = dx * dx + dz * dz;
      if (d2 >= radius * radius) continue;
      if (d2 > 1e-10) {
        const d = Math.sqrt(d2), push = radius - d;
        pos.x += (dx / d) * push; pos.z += (dz / d) * push;
      } else {
        // centre inside the box: push out along the shallowest side
        const pen = [pos.x - b.min[0], b.max[0] - pos.x, pos.z - b.min[2], b.max[2] - pos.z];
        const i = pen.indexOf(Math.min(...pen));
        if (i === 0) pos.x = b.min[0] - radius; else if (i === 1) pos.x = b.max[0] + radius;
        else if (i === 2) pos.z = b.min[2] - radius; else pos.z = b.max[2] + radius;
      }
      moved = hitAny = true;
    }
    if (!moved) break;
  }
  return hitAny;
}

// Highest walkable top under a circle whose top is at or below maxY.
export function groundHeight(solids, x, z, radius, maxY, skip) {
  let g = 0;
  for (const b of solids) {
    if (!b.enabled || (skip && skip(b))) continue;
    if (b.max[1] > maxY) continue;
    if (x + radius * 0.6 < b.min[0] || x - radius * 0.6 > b.max[0]) continue;
    if (z + radius * 0.6 < b.min[2] || z - radius * 0.6 > b.max[2]) continue;
    if (b.max[1] > g) g = b.max[1];
  }
  return g;
}

export function lowestCeiling(solids, x, z, radius, fromY, skip) {
  let c = Infinity;
  for (const b of solids) {
    if (!b.enabled || (skip && skip(b))) continue;
    if (b.min[1] < fromY - 0.01) continue;
    if (x + radius < b.min[0] || x - radius > b.max[0]) continue;
    if (z + radius < b.min[2] || z - radius > b.max[2]) continue;
    if (b.min[1] < c) c = b.min[1];
  }
  return c;
}

export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const lerp = (a, b, t) => a + (b - a) * t;
export function angleDiff(a, b) {
  let d = (b - a) % (Math.PI * 2);
  if (d > Math.PI) d -= Math.PI * 2;
  if (d < -Math.PI) d += Math.PI * 2;
  return d;
}

// Small seeded RNG so tests are repeatable.
export function rng(seed) {
  let s = seed % 2147483647; if (s <= 0) s += 2147483646;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}
