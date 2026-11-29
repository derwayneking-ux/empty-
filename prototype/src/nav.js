// Grid navigation for the stalker, built from the same solids the player collides with.
import { segBox } from './geom.js';

export class NavGrid {
  constructor(level, cell = 0.5, radius = 0.38) {
    const b = level.bounds;
    this.cell = cell; this.ox = b.minx; this.oz = b.minz;
    this.w = Math.ceil((b.maxx - b.minx) / cell); this.h = Math.ceil((b.maxz - b.minz) / cell);
    this.cost = new Float32Array(this.w * this.h);
    this.level = level; this.radius = radius;
    this.rebuild();
  }
  rebuild() {
    const { solids } = this.level, r = this.radius, c = this.cell;
    for (let j = 0; j < this.h; j++) for (let i = 0; i < this.w; i++) {
      const x = this.ox + (i + 0.5) * c, z = this.oz + (j + 0.5) * c;
      let cost = 1;
      for (const s of solids) {
        if (!s.enabled || s.tag === 'door') continue; // the stalker opens doors
        if (x + r < s.min[0] || x - r > s.max[0] || z + r < s.min[2] || z - r > s.max[2]) continue;
        if (s.tag === 'duct') { cost = Math.max(cost, 5); continue; } // it must fold to pass: slow
        if (s.min[1] < 1.0) { cost = Infinity; break; }
      }
      this.cost[j * this.w + i] = cost;
    }
  }
  toCell(x, z) { return [Math.floor((x - this.ox) / this.cell), Math.floor((z - this.oz) / this.cell)]; }
  toWorld(i, j) { return [this.ox + (i + 0.5) * this.cell, this.oz + (j + 0.5) * this.cell]; }
  ok(i, j) { return i >= 0 && j >= 0 && i < this.w && j < this.h && this.cost[j * this.w + i] < Infinity; }
  costAt(x, z) { const [i, j] = this.toCell(x, z); return this.ok(i, j) ? this.cost[j * this.w + i] : Infinity; }

  nearestOpen(i, j) {
    if (this.ok(i, j)) return [i, j];
    for (let r = 1; r < 12; r++) for (let dj = -r; dj <= r; dj++) for (let di = -r; di <= r; di++) {
      if (Math.max(Math.abs(di), Math.abs(dj)) !== r) continue;
      if (this.ok(i + di, j + dj)) return [i + di, j + dj];
    }
    return null;
  }

  // A* with octile moves; returns smoothed world waypoints [[x,z],...] or null.
  find(ax, az, bx, bz, maxExpand = 60000) {
    let s = this.nearestOpen(...this.toCell(ax, az)), g = this.nearestOpen(...this.toCell(bx, bz));
    if (!s || !g) return null;
    const W = this.w, N = W * this.h, start = s[1] * W + s[0], goal = g[1] * W + g[0];
    const gs = new Float32Array(N).fill(Infinity), from = new Int32Array(N).fill(-1), closed = new Uint8Array(N);
    const heap = [];
    const push = (n, f) => { heap.push([f, n]); let k = heap.length - 1; while (k > 0) { const p = (k - 1) >> 1; if (heap[p][0] <= heap[k][0]) break; [heap[p], heap[k]] = [heap[k], heap[p]]; k = p; } };
    const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let k = 0; for (;;) { const l = 2 * k + 1, r = l + 1; let m = k; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === k) break; [heap[m], heap[k]] = [heap[k], heap[m]]; k = m; } } return top; };
    const hfn = (n) => { const dx = Math.abs((n % W) - g[0]), dz = Math.abs(((n / W) | 0) - g[1]); return Math.max(dx, dz) + 0.414 * Math.min(dx, dz); };
    gs[start] = 0; push(start, hfn(start));
    let expanded = 0;
    while (heap.length) {
      const [, n] = pop();
      if (closed[n]) continue; closed[n] = 1;
      if (n === goal) break;
      if (++expanded > maxExpand) return null;
      const i = n % W, j = (n / W) | 0;
      for (let dj = -1; dj <= 1; dj++) for (let di = -1; di <= 1; di++) {
        if (!di && !dj) continue;
        const ni = i + di, nj = j + dj;
        if (!this.ok(ni, nj)) continue;
        if (di && dj && (!this.ok(i + di, j) || !this.ok(i, j + dj))) continue; // no corner cutting
        const m = nj * W + ni, step = (di && dj ? 1.414 : 1) * this.cost[m];
        const ng = gs[n] + step;
        if (ng < gs[m]) { gs[m] = ng; from[m] = n; push(m, ng + hfn(m)); }
      }
    }
    if (from[goal] === -1 && goal !== start) return null;
    const cells = []; for (let n = goal; n !== -1; n = from[n]) cells.push(n);
    cells.reverse();
    const pts = cells.map((n) => this.toWorld(n % W, (n / W) | 0));
    pts[pts.length - 1] = [bx, bz];
    return this.smooth([[ax, az], ...pts]);
  }

  // Drop waypoints that a straight walk could skip (same blocking rules as the grid).
  clear(a, b) {
    const d = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.ceil(d / (this.cell * 0.5));
    for (let k = 1; k < n; k++) {
      const t = k / n, x = a[0] + (b[0] - a[0]) * t, z = a[1] + (b[1] - a[1]) * t;
      if (this.costAt(x, z) !== 1) return false;
    }
    return true;
  }
  smooth(p) {
    if (p.length < 3) return p.slice(1);
    const out = []; let a = 0;
    while (a < p.length - 1) {
      let b = p.length - 1;
      while (b > a + 1 && !this.clear(p[a], p[b])) b--;
      out.push(p[b]); a = b;
    }
    return out;
  }
}

export function lineOfSight(solids, a, b, skip) {
  for (const s of solids) {
    if (!s.enabled || (skip && skip(s))) continue;
    if (segBox(a, b, s) <= 1) return false;
  }
  return true;
}
