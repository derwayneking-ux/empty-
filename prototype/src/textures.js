// Procedural PBR textures generated at load (albedo + roughness + normal).
// TEMPORARY greybox materials: they exist so lighting reads correctly, not as final art.
import * as THREE from 'three';
import { rng } from './geom.js';

function valueNoise(size, seed) {
  const r = rng(seed), g = new Float32Array(size * size);
  for (let i = 0; i < g.length; i++) g[i] = r();
  return (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
    const s = (t) => t * t * (3 - 2 * t);
    const at = (i, j) => g[((j % size + size) % size) * size + ((i % size + size) % size)];
    const a = at(xi, yi), b = at(xi + 1, yi), c = at(xi, yi + 1), d = at(xi + 1, yi + 1);
    const u = s(xf), v = s(yf);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  };
}
function fbm(n, x, y, oct, base) {
  let v = 0, amp = 0.5, f = base, norm = 0;
  for (let o = 0; o < oct; o++) { v += amp * n(x * f, y * f); norm += amp; amp *= 0.5; f *= 2; }
  return v / norm;
}

function makeSet(size, seed, fn) {
  const cv = document.createElement('canvas'); cv.width = cv.height = size;
  const ctx = cv.getContext('2d'), img = ctx.createImageData(size, size);
  const rc = document.createElement('canvas'); rc.width = rc.height = size;
  const rctx = rc.getContext('2d'), rimg = rctx.createImageData(size, size);
  const h = new Float32Array(size * size);
  const n1 = valueNoise(64, seed), n2 = valueNoise(64, seed * 7 + 3);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const o = fn(x / size, y / size, n1, n2); // {r,g,b,rough,h} 0..1
    const i = (y * size + x) * 4;
    img.data[i] = o.r * 255; img.data[i + 1] = o.g * 255; img.data[i + 2] = o.b * 255; img.data[i + 3] = 255;
    const rr = o.rough * 255; rimg.data[i] = rr; rimg.data[i + 1] = rr; rimg.data[i + 2] = rr; rimg.data[i + 3] = 255;
    h[y * size + x] = o.h;
  }
  ctx.putImageData(img, 0, 0); rctx.putImageData(rimg, 0, 0);
  // normal map from height (Sobel)
  const nc = document.createElement('canvas'); nc.width = nc.height = size;
  const nctx = nc.getContext('2d'), nimg = nctx.createImageData(size, size);
  const H = (x, y) => h[((y + size) % size) * size + ((x + size) % size)];
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const dx = (H(x + 1, y) - H(x - 1, y)) * 3.0, dy = (H(x, y + 1) - H(x, y - 1)) * 3.0;
    const l = Math.hypot(dx, dy, 1), i = (y * size + x) * 4;
    nimg.data[i] = (-dx / l * 0.5 + 0.5) * 255; nimg.data[i + 1] = (dy / l * 0.5 + 0.5) * 255; nimg.data[i + 2] = (1 / l * 0.5 + 0.5) * 255; nimg.data[i + 3] = 255;
  }
  nctx.putImageData(nimg, 0, 0);
  const tex = (c, srgb) => { const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 4; if (srgb) t.colorSpace = THREE.SRGBColorSpace; return t; };
  return { map: tex(cv, true), roughnessMap: tex(rc, false), normalMap: tex(nc, false) };
}

export function makeTextures(size = 256) {
  const T = {};
  T.concrete = makeSet(size, 11, (u, v, n1, n2) => {
    const a = fbm(n1, u, v, 5, 6), b = fbm(n2, u, v, 3, 2), pits = n1(u * 160, v * 160) > 0.93 ? -0.18 : 0;
    const c = 0.42 + 0.22 * a - 0.12 * b + pits * 0.3;
    const stain = Math.max(0, b - 0.55) * 0.6;
    return { r: c * 0.92 - stain * 0.2, g: c * 0.95 - stain * 0.25, b: c * 1.0 - stain * 0.35, rough: 0.8 + 0.15 * a, h: a * 0.6 + pits };
  });
  T.paint = makeSet(size, 23, (u, v, n1, n2) => { // institutional green-grey paint: small chips, drips, grime
    const a = fbm(n1, u, v, 5, 7), chips = fbm(n2, u, v, 5, 14) > 0.7;
    const drip = Math.max(0, fbm(n2, u * 9, v * 0.35, 3, 4) - 0.55) * 2.2;
    const base = chips ? [0.36, 0.35, 0.33] : [0.42, 0.49, 0.46];
    const k = 0.82 + 0.28 * a - drip * 0.35;
    return { r: base[0] * k, g: base[1] * k, b: base[2] * k, rough: chips ? 0.92 : 0.6 + 0.2 * a - drip * 0.2, h: chips ? 0.15 : 0.38 + a * 0.08 };
  });
  T.tile = makeSet(size, 37, (u, v, n1, n2) => { // 4x4 lino tiles per texture repeat (0.5 m each at 2 m repeat)
    const tu = (u * 4) % 1, tv = (v * 4) % 1, grout = tu < 0.03 || tv < 0.03;
    const id = Math.floor(u * 4) + Math.floor(v * 4) * 4, tone = 0.9 + 0.1 * ((id * 7919) % 13) / 13;
    const dirt = fbm(n1, u, v, 5, 4), wet = fbm(n2, u, v, 3, 2);
    const c = grout ? 0.14 : (0.58 * tone - dirt * 0.25);
    return { r: c * 0.95, g: c * 0.97, b: c * 0.9, rough: grout ? 0.95 : (wet > 0.6 ? 0.18 : 0.5 + dirt * 0.3), h: grout ? 0 : 0.5 };
  });
  T.asphalt = makeSet(size, 53, (u, v, n1, n2) => {
    const a = fbm(n1, u, v, 6, 8), crack = Math.abs(fbm(n2, u, v, 4, 3) - 0.5) < 0.012;
    const puddle = fbm(n2, u + 0.3, v, 3, 1.5) > 0.63;
    const c = crack ? 0.04 : 0.13 + 0.1 * a;
    return { r: c, g: c, b: c * 1.05, rough: puddle ? 0.06 : 0.9, h: crack ? 0 : a * 0.5 };
  });
  T.metal = makeSet(size, 71, (u, v, n1, n2) => { // dirty cream bus paint with rust streaks
    const a = fbm(n1, u, v, 4, 6), streak = fbm(n2, u * 6, v * 0.6, 3, 3), rust = streak > 0.6 || a > 0.72;
    const base = rust ? [0.32, 0.17, 0.09] : [0.62, 0.6, 0.52];
    const k = 0.75 + 0.3 * a;
    return { r: base[0] * k, g: base[1] * k, b: base[2] * k, rough: rust ? 0.95 : 0.45, h: rust ? 0.2 + a * 0.3 : 0.4 };
  });
  T.ceiling = makeSet(size, 89, (u, v, n1) => {
    const tu = (u * 2) % 1, tv = (v * 2) % 1, seam = tu < 0.02 || tv < 0.02;
    const a = fbm(n1, u, v, 5, 9), water = Math.max(0, a - 0.6) * 2.5;
    const c = seam ? 0.22 : 0.5 + a * 0.12 - water * 0.12;
    return { r: c, g: c * (1 - water * 0.08), b: c * (1 - water * 0.2), rough: 0.9, h: seam ? 0 : 0.5 };
  });
  T.wood = makeSet(size, 97, (u, v, n1) => {
    const g = fbm(n1, u * 1, v * 12, 4, 3);
    const c = 0.3 + 0.2 * g;
    return { r: c * 1.1, g: c * 0.75, b: c * 0.5, rough: 0.7, h: g * 0.4 };
  });
  return T;
}

// Flashlight cookie: a soft, slightly uneven pool of light with a hot centre.
export function flashlightCookie() {
  const s = 128, c = document.createElement('canvas'); c.width = c.height = s;
  const x = c.getContext('2d');
  const g = x.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
  g.addColorStop(0, '#fff'); g.addColorStop(0.18, '#fff7e8'); g.addColorStop(0.4, '#b9ab94'); g.addColorStop(0.72, '#3a352c'); g.addColorStop(1, '#000');
  x.fillStyle = g; x.fillRect(0, 0, s, s);
  const g2 = x.createRadialGradient(s * 0.54, s * 0.47, 0, s * 0.54, s * 0.47, s * 0.2); g2.addColorStop(0, 'rgba(255,255,255,0.35)'); g2.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g2; x.fillRect(0, 0, s, s);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
