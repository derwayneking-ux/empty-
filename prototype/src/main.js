// KING GILE: AFTER DARK — browser gameplay test (NOT the final game).
// The full game is planned in Unreal Engine 5.8 (docs/project-definition.md §12).
// This build tests movement, cameras, honest enemy AI, hiding, doors and saving.
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import * as SkeletonUtils from 'three/examples/jsm/utils/SkeletonUtils.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { buildLevelData, areaName, isOutdoors } from './level.js';
import { buildWorld, updateDoorVisual } from './world.js';
import { NavGrid, lineOfSight } from './nav.js';
import { NoiseBus, audibility, LOUD, HEARING_THRESHOLD } from './noise.js';
import { Audio } from './audio.js';
import { Player, STAND_HEIGHT } from './player.js';
import { Stalker } from './stalker.js';
import { SAVE_VERSION, migrate, writeSave, readSave } from './save.js';
import { castSegment, resolveCylinder, clamp, angleDiff } from './geom.js';
import { createGallery } from './gallery.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const TEST = params.has('test');
const isTouch = matchMedia('(pointer: coarse)').matches || 'ontouchstart' in window;

const settings = { sens: 1, fov: 72, headBob: 0.6, volume: 0.85, quality: params.get('q') || (isTouch ? 'low' : 'high'), debug: params.has('debug'), invertY: false, captions: true };
try { Object.assign(settings, JSON.parse(localStorage.getItem('kg_settings') || '{}')); } catch { /* storage blocked */ }
if (params.get('q')) settings.quality = params.get('q');
const saveSettings = () => { try { localStorage.setItem('kg_settings', JSON.stringify(settings)); } catch { /* fine */ } };

// ---------------- renderer ----------------
const canvas = $('view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: settings.quality !== 'low', powerPreference: 'high-performance', preserveDrawingBuffer: TEST });
renderer.setPixelRatio(Math.min(devicePixelRatio, settings.quality === 'low' ? 1 : 1.5));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
const scene = new THREE.Scene();
scene.fog = new THREE.FogExp2(0x07090c, 0.055);
const camera = new THREE.PerspectiveCamera(settings.fov, 1, 0.05, 600);

const composer = new EffectComposer(renderer);
const renderPass = new RenderPass(scene, camera); composer.addPass(renderPass);
const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.55, 0.5, 0.82);
if (settings.quality !== 'low') composer.addPass(bloom);
const grade = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, time: { value: 0 }, danger: { value: 0 }, flash: { value: 0 } },
  vertexShader: 'varying vec2 vUv;void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
  fragmentShader: `uniform sampler2D tDiffuse;uniform float time,danger,flash;varying vec2 vUv;
    float h(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233))+time*7.)*43758.5453);}
    void main(){vec2 c=vUv-.5;float r=dot(c,c);float ab=.0015+.004*danger;
      vec3 col=vec3(texture2D(tDiffuse,vUv+c*ab).r,texture2D(tDiffuse,vUv).g,texture2D(tDiffuse,vUv-c*ab).b);
      float l=dot(col,vec3(.299,.587,.114));col=mix(col,vec3(l),.18+.35*danger);
      col*=vec3(.96,1.,1.04);col*=1.-smoothstep(.12,.62,r)*(.75+.2*danger);
      col+=(h(vUv*vec2(1920.,1080.))-.5)*(.006+.07*l)*col/max(l,.02);col+=vec3(.6,.02,.02)*flash;
      gl_FragColor=vec4(col,1.);}`,
});
composer.addPass(grade);
composer.addPass(new OutputPass());

function resize() {
  const w = innerWidth, h = innerHeight;
  renderer.setSize(w, h, false); composer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
  bloom.resolution.set(w / 2, h / 2);
}
addEventListener('resize', resize); resize();

// ---------------- game ----------------
const level = buildLevelData();
const g = { scene, level, noise: new NoiseBus(), audio: new Audio(), settings, t: 0, objective: 'find_power', state: 'boot', notesRead: false, power: false, checkpointText: null };
window.__kg = g; g.cameraObj = camera;
const W = buildWorld(scene, level, settings.quality);
g.world = W; g.doors = W.doors;
g.nav = new NavGrid(level);
g.player = new Player(g); g.stalker = new Stalker(g);

// flashlight (a tool with a cost: it makes you easier to see)
const flash = new THREE.SpotLight(0xfff0d8, 45, 24, 0.5, 0.55, 1.6);
flash.map = W.cookie; flash.castShadow = true; flash.shadow.mapSize.set(settings.quality === 'low' ? 512 : 1024, settings.quality === 'low' ? 512 : 1024);
flash.shadow.camera.near = 0.2; flash.shadow.bias = -0.0006; flash.shadow.normalBias = 0.02;
scene.add(flash, flash.target);
// third-person readability fill: presentation only (lightAt() ignores it, so the stalker cannot see by it)
const fill = new THREE.PointLight(0xb8c4d8, 0, 3.2, 2); scene.add(fill);

// props state
const bottles = level.bottles.map((b, i) => ({ id: b.id, state: 'ground', pos: new THREE.Vector3(b.pos[0], b.pos[1], b.pos[2]), vel: new THREE.Vector3(), mesh: W.bottles[i] }));
const barrels = level.barrels.map((b, i) => ({ id: b.id, pos: new THREE.Vector3(b.pos[0], 0, b.pos[1]), vel: new THREE.Vector3(), mesh: W.barrels[i], solid: null, hitCD: 0 }));
for (const b of barrels) { b.solid = { min: [0, 0, 0], max: [0, 0.9, 0], tag: 'prop', enabled: true }; level.solids.push(b.solid); syncBarrelSolid(b); }
function syncBarrelSolid(b) { b.solid.min = [b.pos.x - 0.26, 0, b.pos.z - 0.26]; b.solid.max = [b.pos.x + 0.26, 0.9, b.pos.z + 0.26]; }
g.bottles = bottles; g.barrels = barrels;

g.setDoor = (door, open, by = 'player', sound) => {
  if ((door.target > 0.5) === open) return;
  door.target = open ? 1 : 0;
  const d = door.def, mid = door.def.axis === 'x' ? [d.hinge[0] + d.len / 2, 1, d.hinge[1]] : [d.hinge[0], 1, d.hinge[1] + d.len / 2];
  const kind = sound || (open ? 'door_open' : 'door_close');
  g.noise.emit(kind, mid, LOUD[kind] || 14, by);
};

// ---------------- the stalker's window onto the player ----------------
let justHid = null;
const probe = {
  chest: () => { const p = g.player; return [p.pos.x, p.pos.y + p.height * 0.62, p.pos.z]; },
  head: () => { const p = g.player; return [p.pos.x, p.pos.y + p.height * 0.93, p.pos.z]; },
  hidden: () => (g.player.hiddenIn ? g.player.hiddenIn.id : null),
  justHid: () => justHid,
  velocity: () => [g.player.vel.x, g.player.vel.z],
  visibility: (eye) => {
    const p = g.player, base = lightAt([p.pos.x, p.pos.y + 1.1, p.pos.z]);
    let v = base * 1.15;
    if (p.flashlight) {
      v += 0.3;
      const fx = -Math.sin(p.yaw), fz = -Math.cos(p.yaw), tx = eye[0] - p.pos.x, tz = eye[2] - p.pos.z, tl = Math.hypot(tx, tz) || 1;
      if ((fx * tx + fz * tz) / tl > 0.9) v += 0.5; // the beam is pointed at it
    }
    v *= p.crouchT > 0.5 ? 0.55 : 1;
    v *= p.speedNow > 3.5 ? 1.3 : p.speedNow > 0.5 ? 1 : 0.75;
    return clamp(v, 0, 1.2);
  },
};
function lightAt(pt) {
  let L = isOutdoors(pt[0], pt[2]) ? 0.14 : 0.02;
  for (const l of W.lights) {
    if (!l.on) continue;
    const d = Math.hypot(pt[0] - l.def.pos[0], pt[1] - l.def.pos[1], pt[2] - l.def.pos[2]);
    if (d > l.def.range) continue;
    if (!lineOfSight(level.solids, l.def.pos, pt, (b) => b.tag === 'prop')) continue;
    L += l.def.power * l.flick * Math.pow(1 - d / l.def.range, 1.5) * 0.9;
  }
  return clamp(L, 0, 1);
}
g.lightAt = lightAt;

// ---------------- input ----------------
const keys = new Set();
const inp = { moveX: 0, moveZ: 0, lookX: 0, lookY: 0, run: false, crouchPressed: false, vaultPressed: false, usePressed: false, throwPressed: false };
let mouseDX = 0, mouseDY = 0;
addEventListener('keydown', (e) => {
  if (e.repeat) return;
  keys.add(e.code);
  if (g.state === 'reading' && (e.code === 'KeyE' || e.code === 'Escape' || e.code === 'Space')) { closeNote(); return; }
  if (g.state !== 'play') { if (e.code === 'Escape' && g.state === 'paused') resume(); return; }
  if (e.code === 'KeyC' || e.code === 'ControlLeft') inp.crouchPressed = true;
  if (e.code === 'Space') inp.vaultPressed = true;
  if (e.code === 'KeyE') inp.usePressed = true;
  if (e.code === 'KeyG' || e.code === 'KeyQ') inp.throwPressed = true;
  if (e.code === 'KeyV') toggleView();
  if (e.code === 'KeyF') toggleFlash();
  if (e.code === 'F3' || e.code === 'Backquote') { settings.debug = !settings.debug; e.preventDefault(); }
  if (e.code === 'F5') { doSave('Saved.'); e.preventDefault(); }
  if (e.code === 'F9') { doLoad(); e.preventDefault(); }
  if (e.code === 'Escape') pause();
});
addEventListener('keyup', (e) => keys.delete(e.code));
addEventListener('mousemove', (e) => { if (document.pointerLockElement === canvas || (g.state === 'play' && (e.buttons & 1))) { mouseDX += e.movementX; mouseDY += e.movementY; } });
canvas.addEventListener('click', () => { if (g.state === 'play' && !isTouch) canvas.requestPointerLock?.()?.catch?.(() => {}); });
let hadLock = false;
document.addEventListener('pointerlockchange', () => { if (document.pointerLockElement) { hadLock = true; return; } if (hadLock && g.state === 'play' && !isTouch && !TEST) pause(); });

// touch: left stick, right-side look, buttons
const touch = { stick: null, look: null, sx: 0, sz: 0, runHeld: false };
if (isTouch) {
  document.body.classList.add('touch');
  const zone = $('touchzone'), knob = $('knob'), base = $('stickbase');
  zone.addEventListener('touchstart', (e) => {
    for (const t of e.changedTouches) {
      if (t.clientX < innerWidth * 0.45 && !touch.stick) { touch.stick = { id: t.identifier, x: t.clientX, y: t.clientY }; base.style.left = t.clientX - 60 + 'px'; base.style.top = t.clientY - 60 + 'px'; base.hidden = false; }
      else if (!touch.look) touch.look = { id: t.identifier, x: t.clientX, y: t.clientY };
    }
    e.preventDefault();
  }, { passive: false });
  zone.addEventListener('touchmove', (e) => {
    for (const t of e.changedTouches) {
      if (touch.stick && t.identifier === touch.stick.id) {
        let dx = t.clientX - touch.stick.x, dy = t.clientY - touch.stick.y; const l = Math.hypot(dx, dy), m = 55;
        if (l > m) { dx *= m / l; dy *= m / l; }
        touch.sx = dx / m; touch.sz = dy / m; knob.style.transform = `translate(${dx}px,${dy}px)`;
      } else if (touch.look && t.identifier === touch.look.id) {
        mouseDX += (t.clientX - touch.look.x) * 2.2; mouseDY += (t.clientY - touch.look.y) * 2.2; touch.look.x = t.clientX; touch.look.y = t.clientY;
      }
    }
    e.preventDefault();
  }, { passive: false });
  const end = (e) => { for (const t of e.changedTouches) { if (touch.stick && t.identifier === touch.stick.id) { touch.stick = null; touch.sx = touch.sz = 0; knob.style.transform = ''; base.hidden = true; } if (touch.look && t.identifier === touch.look.id) touch.look = null; } };
  zone.addEventListener('touchend', end); zone.addEventListener('touchcancel', end);
  const btn = (id, fn, holdFn) => { const b = $(id); b.addEventListener('touchstart', (e) => { e.preventDefault(); e.stopPropagation(); b.classList.add('down'); fn?.(); holdFn?.(true); }, { passive: false }); b.addEventListener('touchend', (e) => { e.preventDefault(); b.classList.remove('down'); holdFn?.(false); }); };
  btn('b_run', null, (v) => { touch.runHeld = v; });
  btn('b_crouch', () => { inp.crouchPressed = true; });
  btn('b_use', () => { inp.usePressed = true; });
  btn('b_vault', () => { inp.vaultPressed = true; });
  btn('b_throw', () => { inp.throwPressed = true; });
  btn('b_view', () => toggleView());
  btn('b_light', () => toggleFlash());
  btn('b_pause', () => pause());
}
function readInput(dt) {
  const k = (c) => keys.has(c);
  inp.moveX = (k('KeyD') || k('ArrowRight') ? 1 : 0) - (k('KeyA') || k('ArrowLeft') ? 1 : 0) + touch.sx;
  inp.moveZ = (k('KeyS') || k('ArrowDown') ? 1 : 0) - (k('KeyW') || k('ArrowUp') ? 1 : 0) + touch.sz;
  inp.run = k('ShiftLeft') || k('ShiftRight') || touch.runHeld || (isTouch && Math.hypot(touch.sx, touch.sz) > 0.97 && touch.runHeld);
  const s = 0.0022 * settings.sens;
  inp.lookX = mouseDX * s; inp.lookY = mouseDY * s * (settings.invertY ? -1 : 1); mouseDX = mouseDY = 0;
}
function clearEdges() { inp.crouchPressed = inp.vaultPressed = inp.usePressed = inp.throwPressed = false; }

function toggleView() { if (g.player.hiddenIn) return; g.player.view = g.player.view === 'first' ? 'third' : 'first'; toast(g.player.view === 'first' ? 'First person' : 'Third person'); }
function toggleFlash() { g.player.flashlight = !g.player.flashlight; g.noise.emit('pickup', g.player.pos.toArray(), 2, 'player'); }

// ---------------- interaction ----------------
let focus = null;
function findFocus() {
  const p = g.player, f = new THREE.Vector3(); camera.getWorldDirection(f);
  const eye = new THREE.Vector3(p.pos.x, p.pos.y + p.eyeHeight(), p.pos.z);
  let best = null, bestScore = 0;
  const consider = (kind, obj, pt, label, range = 1.9) => {
    const to = new THREE.Vector3(pt[0] - eye.x, pt[1] - eye.y, pt[2] - eye.z), d = to.length();
    if (d > range) return;
    const flat = new THREE.Vector3(to.x, 0, to.z).normalize(), ff = new THREE.Vector3(-Math.sin(p.yaw), 0, -Math.cos(p.yaw));
    const dot = flat.dot(ff); if (dot < 0.55) return;
    if (!lineOfSight(level.solids, eye.toArray(), pt, (b) => b.tag === 'door' || b.tag === 'locker' || b.tag === 'prop' || (b.tag === 'low' && b.max[1] < 1.2))) return;
    const score = dot * 2 - d * 0.5; if (score > bestScore) { bestScore = score; best = { kind, obj, label }; }
  };
  if (p.hiddenIn) return { kind: 'locker', obj: p.hiddenIn, label: 'Leave hiding place' };
  for (const d of g.doors) { const s = d.solid; consider('door', d, [(s.min[0] + s.max[0]) / 2, 1.1, (s.min[2] + s.max[2]) / 2], d.target > 0.5 ? 'Close door' : 'Open door'); }
  for (const L of level.lockers) consider('locker', L, [L.pos[0] - Math.sin(L.facing) * 0.35, 1.1, L.pos[1] - Math.cos(L.facing) * 0.35], 'Hide in locker');
  consider('note', level.note, level.note.pos, 'Read');
  if (!g.power) consider('switch', level.powerSwitch, level.powerSwitch.pos, 'Pull breaker');
  if (!p.holding) for (const b of bottles) if (b.state === 'ground') consider('bottle', b, b.pos.toArray(), 'Pick up bottle', 1.7);
  return best;
}
function use(f) {
  const p = g.player;
  if (!f) return;
  if (f.kind === 'door') g.setDoor(f.obj, !(f.obj.target > 0.5), 'player');
  if (f.kind === 'note') { openNote(); g.notesRead = true; }
  if (f.kind === 'switch') pullSwitch();
  if (f.kind === 'bottle') { f.obj.state = 'held'; p.holding = f.obj; g.noise.emit('pickup', f.obj.pos.toArray(), LOUD.pickup, 'player'); }
  if (f.kind === 'locker') {
    const L = f.obj;
    if (p.hiddenIn) {
      p.hiddenIn = null;
      p.pos.set(L.pos[0] - Math.sin(L.facing) * 0.85, 0, L.pos[1] - Math.cos(L.facing) * 0.85);
      g.noise.emit('locker', [L.pos[0], 1, L.pos[1]], LOUD.locker, 'player');
    } else {
      p.hiddenIn = L; p.pos.set(L.pos[0], 0, L.pos[1]); p.yaw = L.facing; p.pitch = 0; p.crouch = false;
      justHid = L.id;
      const e = g.noise.emit('locker', [L.pos[0], 1, L.pos[1]], LOUD.locker, 'player'); e.lockerId = L.id;
    }
  }
}
function pullSwitch() {
  g.power = true; level.powerSwitch.on = true; W.lever.rotation.x = -0.7; W.swLamp.material.emissive.setHex(0x22ff44);
  g.noise.emit('switch', level.powerSwitch.pos, LOUD.switch, 'player');
  for (const l of W.lights) if (l.def.needsPower) l.on = true;
  g.gateOpenAt = g.t + 1.8;
  setObjective('reach_gate'); doSave(null, true);
  caption('[A heavy breaker slams. Somewhere outside, a gate grinds open.]');
}

// ---------------- props physics ----------------
function throwBottle() {
  const p = g.player, b = p.holding; if (!b) return;
  p.holding = null; b.state = 'flying';
  // aim from the player's own look direction (not the last rendered camera frame)
  const pitch = p.view === 'first' || p.hiddenIn ? p.pitch : p.pitch * 0.85;
  const dir = new THREE.Vector3(-Math.sin(p.yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(p.yaw) * Math.cos(pitch));
  b.pos.set(p.pos.x, p.pos.y + p.eyeHeight() - 0.15, p.pos.z).addScaledVector(dir, 0.4);
  b.vel.copy(dir).multiplyScalar(13).add(new THREE.Vector3(0, 2.2, 0)).add(new THREE.Vector3(p.vel.x, 0, p.vel.z).multiplyScalar(0.5));
  g.noise.emit('vault', b.pos.toArray(), 2, 'player');
}
function updateProps(dt) {
  const p = g.player;
  for (const b of bottles) {
    if (b.state === 'held') {
      const hand = p.model?.getObjectByName?.('mixamorigRightHand');
      if (hand && p.view !== 'first') { hand.getWorldPosition(b.mesh.position); } else { const d = new THREE.Vector3(); camera.getWorldDirection(d); b.mesh.position.copy(camera.position).addScaledVector(d, 0.45).add(new THREE.Vector3(0, -0.22, 0)); }
      b.pos.copy(b.mesh.position); continue;
    }
    if (b.state !== 'flying') continue;
    b.vel.y -= 14 * dt;
    const next = b.pos.clone().addScaledVector(b.vel, dt);
    const hit = castSegment(level.solids, b.pos.toArray(), next.toArray(), (x) => x.tag === 'prop' && false);
    const floor = next.y <= 0.03;
    if (hit.t <= 1 || floor) {
      const at = hit.t <= 1 ? b.pos.clone().lerp(next, hit.t) : next.setY(0.03);
      const sp = b.vel.length();
      if (sp > 7) { b.state = 'broken'; b.mesh.visible = false; g.noise.emit('bottle_break', at.toArray(), LOUD.bottle_break, 'player'); continue; }
      g.noise.emit('bottle_bounce', at.toArray(), LOUD.bottle_bounce, 'player');
      b.pos.copy(at); b.vel.multiplyScalar(-0.3); b.vel.y = Math.abs(b.vel.y) * 0.3;
      if (sp < 2) { b.state = 'ground'; b.pos.y = 0; b.vel.set(0, 0, 0); }
    } else b.pos.copy(next);
    b.mesh.position.copy(b.pos); b.mesh.rotation.x += dt * 12;
  }
  for (const b of bottles) if (b.state === 'ground') { b.mesh.position.set(b.pos.x, b.pos.y + 0.13, b.pos.z); }
  // barrels: the player shoves them; they slide, bump walls and make noise
  for (const r of barrels) {
    const dx = r.pos.x - p.pos.x, dz = r.pos.z - p.pos.z, d = Math.hypot(dx, dz);
    if (!p.hiddenIn && d < 0.62 && p.pos.y < 0.5 && d > 1e-3) {
      const into = (p.vel.x * dx + p.vel.z * dz) / d;
      if (into > 0) { r.vel.x += dx / d * into * 0.9; r.vel.z += dz / d * into * 0.9; }
      const push = 0.62 - d; r.pos.x += dx / d * push * 0.5; r.pos.z += dz / d * push * 0.5;
    }
    const sp = Math.hypot(r.vel.x, r.vel.z);
    if (sp > 0.01) {
      r.solid.enabled = false;
      const before = r.pos.clone();
      r.pos.x += r.vel.x * dt; r.pos.z += r.vel.z * dt;
      const hit = resolveCylinder(level.solids, r.pos, 0.3, 0.1, 0.9);
      r.solid.enabled = true;
      r.hitCD -= dt;
      if (hit && r.hitCD <= 0 && sp > 1.0) { r.hitCD = 0.4; g.noise.emit(sp > 2.4 ? 'barrel_hit' : 'barrel_bump', [r.pos.x, 0.5, r.pos.z], sp > 2.4 ? LOUD.barrel_hit : LOUD.barrel_bump, 'player'); r.vel.multiplyScalar(-0.25); }
      else if (r.hitCD <= 0 && sp > 1.6 && Math.random() < dt * 2) { g.noise.emit('barrel_bump', [r.pos.x, 0.5, r.pos.z], LOUD.barrel_bump * 0.7, 'player'); r.hitCD = 0.5; }
      const f = Math.max(0, 1 - dt * 2.8); r.vel.x *= f; r.vel.z *= f;
      r.mesh.position.set(r.pos.x, 0.45, r.pos.z); r.mesh.rotation.y += (r.pos.x - before.x + r.pos.z - before.z) * 2;
      syncBarrelSolid(r);
    }
  }
}

// ---------------- objectives, catch, saving ----------------
const OBJ = { find_power: 'Find the power room and restore the yard gate', reach_gate: 'Cross the Transit Yard to the gate', complete: 'Gameplay test complete' };
function setObjective(o) { g.objective = o; $('objective').textContent = OBJ[o]; flashEl($('objective')); }

function snapshot() {
  const p = g.player;
  return {
    version: SAVE_VERSION, savedAt: new Date().toISOString(), area: areaName(level, p.pos.x, p.pos.z),
    player: { pos: p.pos.toArray(), yaw: p.yaw, pitch: p.pitch, crouch: p.crouch, stamina: p.stamina, flashlight: p.flashlight, holding: p.holding ? p.holding.id : null, view: p.view, hiddenIn: p.hiddenIn ? p.hiddenIn.id : null },
    world: { doors: Object.fromEntries(g.doors.map((d) => [d.def.id, d.target > 0.5])), power: g.power, noteRead: g.notesRead,
      bottles: bottles.map((b) => ({ id: b.id, state: b.state === 'flying' ? 'ground' : b.state, pos: b.pos.toArray() })),
      barrels: barrels.map((b) => ({ id: b.id, pos: [b.pos.x, b.pos.z] })) },
    objective: g.objective, stalker: g.stalker.serialize(),
  };
}
function applySave(s) {
  const p = g.player, P = s.player;
  p.pos.fromArray(P.pos); p.yaw = P.yaw; p.pitch = P.pitch; p.crouch = P.crouch; p.stamina = P.stamina; p.flashlight = P.flashlight; p.view = P.view || 'third';
  p.vel.set(0, 0, 0); p.vault = null; p.hiddenIn = P.hiddenIn ? level.lockers.find((l) => l.id === P.hiddenIn) : null;
  for (const d of g.doors) { const o = !!s.world.doors[d.def.id]; d.target = d.angle = o ? 1 : 0; updateDoorVisual(d, 0); }
  g.power = !!s.world.power; g.notesRead = !!s.world.noteRead; level.powerSwitch.on = g.power;
  level.gate.enabled = !g.power; g.gateOpenAt = 0; W.lever.rotation.x = g.power ? -0.7 : 0.7; W.swLamp.material.emissive.setHex(g.power ? 0x22ff44 : 0xff2200);
  for (const l of W.lights) if (l.def.needsPower) l.on = g.power;
  g.nav.rebuild();
  if (s.world.bottles) for (const sb of s.world.bottles) { const b = bottles.find((x) => x.id === sb.id); if (!b) continue; b.state = sb.state; b.pos.fromArray(sb.pos); b.vel.set(0, 0, 0); b.mesh.visible = sb.state !== 'broken'; }
  p.holding = P.holding ? bottles.find((b) => b.id === P.holding) : null;
  if (s.world.barrels) for (const sb of s.world.barrels) { const b = barrels.find((x) => x.id === sb.id); if (!b) continue; b.pos.set(sb.pos[0], 0, sb.pos[1]); b.vel.set(0, 0, 0); b.mesh.position.set(b.pos.x, 0.45, b.pos.z); syncBarrelSolid(b); }
  setObjective(s.objective || 'find_power');
  if (s.stalker) g.stalker.restore(s.stalker); else { g.stalker = Object.assign(g.stalker, {}); }
}
function doSave(msg, silentCheckpoint) {
  if (g.state === 'caught') return false;
  const n = writeSave(snapshot()); g.lastSaveBytes = n;
  if (msg) toast(msg); else if (silentCheckpoint) toast('Checkpoint');
  return true;
}
function doLoad() {
  const raw = readSave();
  if (!raw) { toast('No save yet.'); return false; }
  const m = migrate(raw);
  if (!m.ok) { toast(m.reason, 5); g.lastLoadError = m.reason; return false; }
  applySave(m.data); g.state = 'play'; hide('caught'); hide('pause');
  toast(m.migratedFrom ? `Loaded (converted from save format v${m.migratedFrom}).` : 'Loaded.');
  return true;
}
g.snapshot = snapshot; g.applySave = applySave; g.doSave = doSave; g.doLoad = doLoad; g.migrate = migrate;

g.onCaught = () => {
  if (g.state !== 'play') return;
  g.state = 'caught'; g.caughtCount = (g.caughtCount || 0) + 1;
  const sp = g.stalker.pos; g.audio.play('catch', [sp.x, 1.8, sp.z], 1.2, 0);
  g.flash = 1; show('caught');
  if (!TEST) setTimeout(() => { if (g.state === 'caught') { g.state = 'play'; if (!doLoad()) location.reload(); } }, 3200);
};
g.onScare = () => { g.flash = 0.35; };

// ---------------- UI ----------------
const show = (id) => { $(id).hidden = false; }, hide = (id) => { $(id).hidden = true; };
function flashEl(el) { el.classList.remove('pulse'); void el.offsetWidth; el.classList.add('pulse'); }
let toastT = 0;
function toast(t, secs = 2.2) { const el = $('toast'); el.textContent = t; el.hidden = false; toastT = secs; }
const caps = [];
function caption(text) { if (!settings.captions) return; caps.push({ text, t: 3.5 }); if (caps.length > 3) caps.shift(); }
function dirWord(pos) {
  const p = g.player, a = angleDiff(p.yaw, Math.atan2(-(pos[0] - p.pos.x), -(pos[2] - p.pos.z)));
  return Math.abs(a) < 0.6 ? 'ahead' : Math.abs(a) > 2.4 ? 'behind' : a > 0 ? 'left' : 'right';
}
function openNote() { g.state = 'reading'; $('notetitle').textContent = level.note.title; $('notetext').textContent = level.note.text; show('note'); document.exitPointerLock?.(); }
function closeNote() { hide('note'); g.state = 'play'; if (!isTouch && !TEST) canvas.requestPointerLock?.()?.catch?.(() => {}); }
$('noteclose').onclick = closeNote;
function pause() { if (g.state !== 'play') return; g.state = 'paused'; show('pause'); document.exitPointerLock?.(); syncSettingsUI(); }
function resume() { hide('pause'); g.state = 'play'; g.audio.resume(); if (!isTouch && !TEST) canvas.requestPointerLock?.()?.catch?.(() => {}); }
$('resume').onclick = resume;
$('m_save').onclick = () => { doSave('Saved.'); };
$('m_load').onclick = () => { if (doLoad()) resume(); };
$('m_view').onclick = () => { toggleView(); };
$('m_restart').onclick = () => { try { localStorage.removeItem('kg_afterdark_proto_save'); } catch { /* fine */ } location.reload(); };
for (const [id, key, f] of [['s_sens', 'sens', parseFloat], ['s_fov', 'fov', parseFloat], ['s_bob', 'headBob', parseFloat], ['s_vol', 'volume', parseFloat]]) {
  $(id).addEventListener('input', (e) => { settings[key] = f(e.target.value); applySettings(); saveSettings(); });
}
$('s_inv').addEventListener('change', (e) => { settings.invertY = e.target.checked; saveSettings(); });
$('s_cap').addEventListener('change', (e) => { settings.captions = e.target.checked; saveSettings(); });
$('s_dbg').addEventListener('change', (e) => { settings.debug = e.target.checked; });
$('s_q').addEventListener('change', (e) => { settings.quality = e.target.value; saveSettings(); toast('Quality applies after reload.'); });
function syncSettingsUI() { $('s_sens').value = settings.sens; $('s_fov').value = settings.fov; $('s_bob').value = settings.headBob; $('s_vol').value = settings.volume; $('s_inv').checked = settings.invertY; $('s_cap').checked = settings.captions; $('s_dbg').checked = settings.debug; $('s_q').value = settings.quality; }
function applySettings() { camera.fov = settings.fov; camera.updateProjectionMatrix(); g.audio.setVolume(settings.volume); }

function start() {
  g.audio.init(); g.audio.resume(); applySettings();
  hide('title'); g.state = 'play';
  if (!isTouch && !TEST) canvas.requestPointerLock?.()?.catch?.(() => {});
  doSave(null, false);
}
$('startbtn').onclick = start;
$('charbtn').onclick = openGallery; $('gback').onclick = closeGallery;
$('gprev').onclick = () => g.gallery.next(-1); $('gnext').onclick = () => g.gallery.next(1);
{ let down = false, lx = 0; const el = $('gdrag');
  el.addEventListener('pointerdown', (e) => { down = true; lx = e.clientX; });
  addEventListener('pointerup', () => { down = false; });
  addEventListener('pointermove', (e) => { if (down && g.state === 'gallery') { g.gallery.drag(e.clientX - lx); lx = e.clientX; } }); }
addEventListener('keydown', (e) => { if (g.state !== 'gallery') return; if (e.code === 'Escape') closeGallery(); if (e.code === 'ArrowLeft') g.gallery.next(-1); if (e.code === 'ArrowRight') g.gallery.next(1); });
$('continuebtn').onclick = () => { g.audio.init(); g.audio.resume(); applySettings(); hide('title'); g.state = 'play'; if (!doLoad()) { start(); } else if (!isTouch && !TEST) canvas.requestPointerLock?.()?.catch?.(() => {}); };

// ---------------- debug view ----------------
const dbg = new THREE.Group(); scene.add(dbg);
const dbgMat = (c) => new THREE.LineBasicMaterial({ color: c, depthTest: false, transparent: true });
const coneLine = new THREE.Line(new THREE.BufferGeometry(), dbgMat(0xffee55)); dbg.add(coneLine);
const pathLine = new THREE.Line(new THREE.BufferGeometry(), dbgMat(0x55ffaa)); dbg.add(pathLine);
const lkMarker = new THREE.Mesh(new THREE.OctahedronGeometry(0.25), new THREE.MeshBasicMaterial({ color: 0xff3355, wireframe: true, depthTest: false })); dbg.add(lkMarker);
const rings = [];
function debugDraw(dt) {
  dbg.visible = settings.debug; $('debug').hidden = !settings.debug;
  if (!settings.debug) return;
  const s = g.stalker, e = [s.pos.x, 2.15, s.pos.z];
  const fov = (['PURSUIT', 'ROUTE_PRESSURE', 'DETECTION'].includes(s.phase) ? 170 : 115) * Math.PI / 360, R = 26, pts = [new THREE.Vector3(...e)];
  for (let k = -8; k <= 8; k++) { const a = s.yaw + fov * k / 8; pts.push(new THREE.Vector3(e[0] - Math.sin(a) * R, 0.1, e[2] - Math.cos(a) * R)); }
  pts.push(new THREE.Vector3(...e)); coneLine.geometry.setFromPoints(pts);
  const pp = s.path ? [new THREE.Vector3(s.pos.x, 0.15, s.pos.z), ...s.path.map((q) => new THREE.Vector3(q[0], 0.15, q[1]))] : [];
  pathLine.geometry.setFromPoints(pp.length > 1 ? pp : [new THREE.Vector3(), new THREE.Vector3()]);
  const lk = s.mem.lastKnown; lkMarker.visible = !!lk; if (lk) { lkMarker.position.set(lk[0], 1, lk[1]); lkMarker.rotation.y += dt * 2; }
  for (const r of rings) { r.t += dt; r.mesh.scale.setScalar(Math.max(0.01, r.loud * Math.min(1, r.t * 3))); r.mesh.material.opacity = Math.max(0, 0.7 - r.t * 0.6); }
  while (rings.length && rings[0].t > 1.2) { const r = rings.shift(); dbg.remove(r.mesh); r.mesh.geometry.dispose(); }
  const pc = s.percept || {};
  $('debug').textContent =
    `STALKER  phase ${s.phase} (${s.phaseT.toFixed(1)}s)\nawareness ${s.awareness.toFixed(2)}  wariness ${s.wariness.toFixed(2)}\n` +
    `sees player: ${pc.seen ? 'YES vis ' + pc.vis.toFixed(2) : 'no'}   heard this frame: ${(pc.heard || []).map((h) => h.kind).join(', ') || '-'}\n` +
    `last known: ${lk ? lk.map((v) => v.toFixed(1)).join(', ') : '-'}  saw you hide: ${s.mem.sawHide || '-'}\n` +
    `recent: ${s.phaseLog.slice(-3).map((l) => l.to + ' (' + l.why + ')').join(' → ')}\n` +
    `PLAYER  light ${lightAt([g.player.pos.x, 1.1, g.player.pos.z]).toFixed(2)}  visibility ${probe.visibility([s.pos.x, 2.1, s.pos.z]).toFixed(2)}  ${g.player.hiddenIn ? 'HIDDEN' : ''}\n` +
    `fps ${fpsShown}`;
}
function addRing(e) {
  if (!settings.debug) return;
  const m = new THREE.Mesh(new THREE.RingGeometry(0.97, 1, 48), new THREE.MeshBasicMaterial({ color: e.source === 'stalker' ? 0xff4466 : 0x66ccff, transparent: true, depthTest: false, side: THREE.DoubleSide }));
  m.rotation.x = -Math.PI / 2; m.position.set(e.pos[0], 0.08, e.pos[2]); dbg.add(m); rings.push({ mesh: m, t: 0, loud: e.loudness });
}

// ---------------- simulation step ----------------
const CAPTIONS = { stalker_step: 'Heavy footsteps', stalker_shriek: 'A shriek', stalker_click: 'Clicking', door_open: 'A door opens', door_slam: 'A door slams', locker: 'A locker rattles', gate: 'A gate grinds', barrel_hit: 'Metal clangs', bottle_break: 'Glass shatters' };
let capCD = {};
function step(dt) {
  g.t += dt; g.noise.t = g.t;
  readInput(dt);
  const p = g.player;
  if (g.state === 'play') {
    if (inp.usePressed) use(focus);
    if (inp.throwPressed) throwBottle();
    p.update(dt, inp);
  } else p.updateAnim(dt, 0);
  clearEdges();
  for (const d of g.doors) updateDoorVisual(d, dt);
  updateProps(dt);
  // the noise contract: every event is heard by the player AND offered to the stalker
  const events = g.noise.drain();
  const ear = [p.pos.x, p.pos.y + p.eyeHeight(), p.pos.z];
  for (const e of events) {
    const a = audibility(level.solids, e.pos, ear, e.loudness);
    const own = e.source === 'player' && e.kind.startsWith('step');
    g.audio.play(e.kind, e.pos, a.level * (own ? 0.45 : 1), a.walls);
    if (e.source !== 'player' && CAPTIONS[e.kind] && a.level > HEARING_THRESHOLD && (capCD[e.kind] || 0) < g.t) { capCD[e.kind] = g.t + 4; caption(`[${CAPTIONS[e.kind]} — ${dirWord(e.pos)}${a.walls ? ', behind walls' : ''}]`); }
    addRing(e);
  }
  if (g.state === 'play' || g.state === 'paused' || g.state === 'reading') g.stalker.update(dt, probe, events);
  justHid = null;
  g.stalker.animate(dt);
  // lights flicker
  for (const l of W.lights) {
    let f = 1;
    if (l.def.flicker > 0) { const n = Math.sin(g.t * 13 + l.seed) * Math.sin(g.t * 7.3 + l.seed * 2) + Math.sin(g.t * 31 + l.seed); f = n > 1.6 - l.def.flicker * 1.6 ? 0.15 : 1; if (Math.sin(g.t * 0.37 + l.seed) > 0.97) f = 0; }
    l.flick = f;
  }
  if (g.gateOpenAt && g.t >= g.gateOpenAt) { g.gateOpenAt = 0; level.gate.enabled = false; g.nav.rebuild(); g.noise.emit('gate', [80.2, 2, 10], LOUD.gate, 'world'); }
  // objective: past the gate
  if (g.objective === 'reach_gate' && p.pos.x > level.exitZone.min[0] && p.pos.z > level.exitZone.min[1] && p.pos.z < level.exitZone.max[1]) {
    setObjective('complete'); g.state = 'done'; show('done'); document.exitPointerLock?.();
    $('donestats').textContent = `Times caught: ${g.caughtCount || 0}. Stalker phase at the end: ${g.stalker.phase}.`;
  }
}

// ---------------- render frame ----------------
let fpsAcc = 0, fpsN = 0, fpsShown = 0;
function render(dt) {
  const p = g.player;
  p.updateCamera(camera, dt, settings);
  // flashlight follows the view
  const dir = new THREE.Vector3(); camera.getWorldDirection(dir);
  if (p.view === 'first' || p.hiddenIn) flash.position.copy(camera.position).add(new THREE.Vector3(0.12, -0.12, 0).applyQuaternion(camera.quaternion));
  else flash.position.set(p.pos.x + Math.cos(p.yaw) * 0.25, p.pos.y + p.height * 0.75, p.pos.z - Math.sin(p.yaw) * 0.25);
  flash.target.position.copy(camera.position).addScaledVector(dir, 12);
  flash.intensity = p.flashlight && !p.hiddenIn ? 45 * (0.96 + Math.random() * 0.04) : 0;
  fill.position.set(p.pos.x + Math.sin(p.yaw) * 0.9, p.pos.y + 1.9, p.pos.z + Math.cos(p.yaw) * 0.9);
  fill.intensity = p.view === 'third' && !p.hiddenIn ? 3.2 : 0;
  W.lockerMeshes.forEach((m, i) => { const inside = p.hiddenIn && p.hiddenIn.id === level.lockers[i].id; m.userData.door.visible = !inside; m.userData.body.visible = !inside; });
  for (const l of W.lights) {
    const want = l.on ? l.def.power * l.flick * (l.def.zone === 'yard' ? 16 : 7) : 0;
    l.light.intensity = want; l.fixture.material.emissiveIntensity = l.on ? 2.6 * l.flick + 0.05 : 0.02;
  }
  const out = isOutdoors(p.pos.x, p.pos.z);
  scene.fog.density += ((out ? 0.035 : 0.06) - scene.fog.density) * Math.min(1, dt * 1.5);
  // eye adaptation: dark places slowly become readable (presentation only, not gameplay light)
  const expo = p.hiddenIn ? 3.0 : out ? 1.7 : 1.15;
  renderer.toneMappingExposure += (expo - renderer.toneMappingExposure) * Math.min(1, dt * (TEST ? 6 : 0.8));
  // dust drifts
  const dp = W.dust.geometry.attributes.position; for (let i = 0; i < dp.count; i += 7) { dp.array[i * 3 + 1] = (dp.array[i * 3 + 1] + dt * 0.03) % 3; } dp.needsUpdate = true;
  // danger drives the grade and the heartbeat
  const s = g.stalker, d = Math.hypot(s.pos.x - p.pos.x, s.pos.z - p.pos.z);
  const danger = clamp((['PURSUIT', 'ROUTE_PRESSURE', 'DETECTION'].includes(s.phase) ? 0.9 : s.phase === 'SEARCH' || s.phase === 'BREAKING_CONTACT' ? 0.45 : s.phase === 'SUSPICION' ? 0.25 : 0) * clamp(1.4 - d / 30, 0, 1), 0, 1);
  grade.uniforms.danger.value += (danger - grade.uniforms.danger.value) * Math.min(1, dt * 2);
  grade.uniforms.time.value = g.t; g.flash = Math.max(0, (g.flash || 0) - dt * 1.5); grade.uniforms.flash.value = g.flash;
  const ear = [p.pos.x, p.pos.y + p.eyeHeight(), p.pos.z];
  const sv = audibility(level.solids, [s.pos.x, 2, s.pos.z], ear, 16 + 10 * s.agitation);
  let hum = 0; for (const l of W.lights) if (l.on && l.def.zone === 'intake') { const dd = Math.hypot(ear[0] - l.def.pos[0], ear[2] - l.def.pos[2]); hum = Math.max(hum, l.flick * clamp(1 - dd / 6, 0, 1)); }
  g.audio.setListener(ear, p.yaw);
  g.audio.update(dt, { ambience: 0.9, outdoors: out, hum, stalkerPos: [s.pos.x, 2, s.pos.z], stalkerGain: sv.level * 0.9, stalkerWalls: sv.walls, stalkerAgitation: s.agitation, danger });
  // HUD
  focus = g.state === 'play' ? findFocus() : null;
  const pr = $('prompt');
  if (focus) { pr.textContent = (isTouch ? '' : '[E] ') + focus.label; pr.hidden = false; } else pr.hidden = true;
  $('holding').hidden = !p.holding; $('holding').textContent = isTouch ? 'Bottle — tap THROW' : 'Holding a bottle — [G] to throw';
  const st = $('stamina'); st.style.width = (p.stamina / 7 * 100) + '%'; st.parentElement.style.opacity = p.stamina < 6.9 ? 1 : 0; st.classList.toggle('low', p.exhausted);
  $('slats').hidden = !p.hiddenIn;
  $('area').textContent = areaName(level, p.pos.x, p.pos.z);
  if (toastT > 0) { toastT -= dt; if (toastT <= 0) hide('toast'); }
  for (const c of caps) c.t -= dt; while (caps.length && caps[0].t <= 0) caps.shift();
  $('captions').textContent = caps.map((c) => c.text).join('\n');
  debugDraw(dt);
  composer.render(dt);
  fpsAcc += dt; fpsN++; if (fpsAcc > 0.5) { fpsShown = Math.round(fpsN / fpsAcc); fpsAcc = 0; fpsN = 0; g.fps = fpsShown; }
}

// ---------------- boot ----------------
let last = performance.now(), acc = 0;
const FIXED = 1 / 60;
function frame(now) {
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (!g.manual) {
    acc += dt; let n = 0;
    while (acc >= FIXED && n < 5) { step(FIXED); acc -= FIXED; n++; }
    if (n === 5) acc = 0;
  }
  if (g.state === 'gallery' && g.gallery) renderGallery(dt); else render(dt);
  requestAnimationFrame(frame);
}
// tests drive time directly
g.advance = (seconds) => { const n = Math.round(seconds / FIXED); for (let i = 0; i < n; i++) step(FIXED); };
g.openGallery = () => openGallery(); g.input = inp; g.keys = keys; g.use = use; g.findFocus = () => findFocus(); g.throwBottle = throwBottle; g.pullSwitch = pullSwitch; g.probe = probe;

$('loading').textContent = 'Loading body rig…';
function renderGallery(dt) {
  const w = innerWidth, h = innerHeight;
  g.gallery.update(dt, w, h);
  renderer.toneMappingExposure = 1.15; grade.uniforms.danger.value = 0;
  renderPass.scene = g.gallery.scene; renderPass.camera = g.gallery.camera;
  composer.render(dt);
  renderPass.scene = scene; renderPass.camera = camera;
}
function openGallery() { if (!g.gallery) return; g.prevState = g.state; g.state = 'gallery'; hide('title'); show('gallery'); document.body.classList.add('ingallery'); g.gallery.setFocus(-1); }
function closeGallery() { hide('gallery'); document.body.classList.remove('ingallery'); g.state = g.prevState || 'title'; if (g.state === 'title') show('title'); }
function onRig(gltf) {
  if (gltf) { g.player.attachModel(gltf, SkeletonUtils.clone); g.stalker.attachModel(gltf, SkeletonUtils.clone);
    try { g.gallery = createGallery(gltf, SkeletonUtils.clone, $('glabels')); g.gallery.onNote((t) => { $('gnote').textContent = t; }); $('charbtn').disabled = false; }
    catch (e) { g.galleryError = String(e?.message || e); console.error(e); } }
  let has = false; try { has = !!readSave(); } catch { /* fine */ }
  $('continuebtn').hidden = !has;
  $('loading').hidden = !!gltf; $('startbtn').disabled = false;
  g.state = 'title'; g.ready = true;
  setObjective('find_power');
  requestAnimationFrame((t) => { last = t; frame(t); });
}
// The rig ships as glTF JSON with the binary buffer as base64. We decode it here and rebuild a GLB in memory,
// so no data: or blob: URL is fetched (the hosted page's security policy can block those).
(async () => {
  try {
    const res = await fetch('assets/Xbot.gltf.json'); if (!res.ok) throw new Error('HTTP ' + res.status);
    const j = await res.json();
    const b64 = j.buffers[0].uri.split(',')[1]; const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    delete j.buffers[0].uri;
    let js = new TextEncoder().encode(JSON.stringify(j)); const jp = (4 - js.length % 4) % 4;
    const jsonChunk = new Uint8Array(js.length + jp).fill(0x20); jsonChunk.set(js);
    const bp = (4 - bin.length % 4) % 4, binLen = bin.length + bp;
    const total = 12 + 8 + jsonChunk.length + 8 + binLen, out = new ArrayBuffer(total), dv = new DataView(out), u8 = new Uint8Array(out);
    dv.setUint32(0, 0x46546C67, true); dv.setUint32(4, 2, true); dv.setUint32(8, total, true);
    dv.setUint32(12, jsonChunk.length, true); dv.setUint32(16, 0x4E4F534A, true); u8.set(jsonChunk, 20);
    const o = 20 + jsonChunk.length; dv.setUint32(o, binLen, true); dv.setUint32(o + 4, 0x004E4942, true); u8.set(bin, o + 8);
    new GLTFLoader().parse(out, '', onRig, (err) => { throw err; });
  } catch (err) {
    g.loadError = String(err?.message || err);
    $('loading').textContent = 'Character rig failed to load (' + g.loadError + '). You can still play; bodies are invisible.';
    onRig(null);
  }
})();
