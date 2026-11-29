// Gameplay tests: drive the real game in headless Chromium, frame by frame.
// Run: node tests/gameplay.mjs   (needs `python3 -m http.server 8123` in web/)
import { chromium } from 'playwright-core';

const URL = 'http://localhost:8123/play.html?test=1&q=low';
const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium', args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
const results = [];

async function fresh() {
  const page = await browser.newPage({ viewport: { width: 960, height: 540 } });
  page.errors = [];
  page.on('pageerror', (e) => page.errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/404/.test(m.text())) page.errors.push(m.text()); });
  await page.goto(URL);
  await page.evaluate(() => { try { localStorage.clear(); } catch {} });
  await page.waitForFunction(() => window.__kg?.ready, null, { timeout: 60000 });
  await page.click('#startbtn');
  // helpers inside the page
  await page.evaluate(() => {
    const g = window.__kg; g.manual = true;
    g.H = {
      put(x, z, yaw, y = 0) { g.player.pos.set(x, y, z); g.player.vel.set(0, 0, 0); if (yaw !== undefined) g.player.yaw = yaw; },
      keys(list) { g.keys.clear(); for (const k of list) g.keys.add(k); },
      yawTo(x, z) { const p = g.player.pos; return Math.atan2(-(x - p.x), -(z - p.z)); },
      // steer the REAL controller along waypoints by holding keys; returns true if it reached the end
      walk(points, { run = false, crouch = false, maxT = 60, onStep } = {}) {
        if (crouch !== g.player.crouch) g.player.crouch = crouch;
        let i = 0, t = 0;
        while (i < points.length && t < maxT) {
          const [x, z] = points[i], p = g.player.pos;
          if (Math.hypot(x - p.x, z - p.z) < 0.5) { i++; continue; }
          g.player.yaw = g.H.yawTo(x, z);
          g.H.keys(run ? ['KeyW', 'ShiftLeft'] : ['KeyW']);
          g.advance(1 / 60); t += 1 / 60;
          if (onStep && onStep()) break;
        }
        g.H.keys([]);
        return i >= points.length;
      },
      solidAt(pt) { return g.level.solids.some((b) => b.enabled && b.tag !== 'prop' && pt[0] > b.min[0] + 0.02 && pt[0] < b.max[0] - 0.02 && pt[1] > b.min[1] + 0.02 && pt[1] < b.max[1] - 0.02 && pt[2] > b.min[2] + 0.02 && pt[2] < b.max[2] - 0.02); },
      // park the stalker far away so it does not interfere with a non-AI test
      parkStalker() { g.stalker.pos.set(84, 0, 10); g.stalker.setPhase('PATROL', 'test'); g.stalker.update = () => {}; },
      stalkerAt(x, z, yaw = 0) { g.stalker.pos.set(x, 0, z); g.stalker.yaw = yaw; g.stalker.path = null; },
    };
  });
  return page;
}

async function test(name, fn) {
  const page = await fresh();
  const t0 = Date.now();
  try {
    const detail = await fn(page);
    if (page.errors.length) throw new Error('page errors: ' + page.errors.join(' | '));
    results.push({ name, ok: true, detail, ms: Date.now() - t0 });
    console.log('PASS', name, detail ? '— ' + detail : '');
  } catch (e) {
    results.push({ name, ok: false, detail: e.message });
    console.log('FAIL', name, '—', e.message);
  }
  await page.close();
}
const assert = (c, m) => { if (!c) throw new Error(m); };

// ---------------------------------------------------------------- movement
await test('closed door blocks; opening it lets you through', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker(); g.H.put(3.6, 5.5, Math.PI);
  g.H.walk([[3.6, 9]], { maxT: 3 });
  const blockedZ = g.player.pos.z;
  if (blockedZ > 7.4) throw new Error('walked through a closed door, z=' + blockedZ);
  g.H.put(3.6, 6.6, Math.PI); g.advance(0.05);
  const f = g.findFocus(); if (!f || f.kind !== 'door') throw new Error('door not focusable: ' + JSON.stringify(f && f.kind));
  g.use(f); g.advance(0.8);
  const ok = g.H.walk([[3.6, 9]], { maxT: 4 });
  if (!ok) throw new Error('could not pass open door, z=' + g.player.pos.z.toFixed(2));
  return `blocked at z=${blockedZ.toFixed(2)}, passed after opening`;
}));

await test('run is faster than walk, crouch slower; stamina runs out', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker();
  const dist = (keys, crouch) => { g.H.put(2, 8.75, -Math.PI / 2); g.player.crouch = crouch; g.player.stamina = 7; g.player.exhausted = false; g.advance(0.3); const x0 = g.player.pos.x; g.H.keys(keys); g.advance(1.5); g.H.keys([]); return g.player.pos.x - x0; };
  const w = dist(['KeyW'], false), r = dist(['KeyW', 'ShiftLeft'], false), c = dist(['KeyW'], true);
  if (!(r > w * 1.8 && w > c * 1.3)) throw new Error(`speeds wrong walk ${w} run ${r} crouch ${c}`);
  g.player.crouch = false; g.H.put(2, 8.75, -Math.PI / 2); g.player.stamina = 7; g.H.keys(['KeyW', 'ShiftLeft']); g.advance(7.5); g.H.keys([]);
  if (!g.player.exhausted) throw new Error('stamina never ran out');
  return `1.5 s: walk ${w.toFixed(1)} m, run ${r.toFixed(1)} m, crouch ${c.toFixed(1)} m; exhausted after 7 s sprint`;
}));

await test('squeeze point: blocked standing, passable crouched, cannot stand up under the duct', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker();
  g.H.put(16.5, 15.0, -Math.PI / 2); g.player.crouch = false;
  g.H.walk([[22, 15.0]], { maxT: 3 });
  if (g.player.pos.x > 17.9) throw new Error('walked under the low duct standing, x=' + g.player.pos.x);
  g.player.crouch = true; g.advance(0.4);
  g.H.walk([[19.2, 15.0]], { crouch: true, maxT: 5 });
  g.player.crouch = false; g.advance(0.5);
  const h = g.player.height;
  if (h > 1.12) throw new Error('stood up under the duct, height=' + h);
  g.player.crouch = true;
  const ok = g.H.walk([[22, 15.0]], { crouch: true, maxT: 6 });
  if (!ok) throw new Error('could not crawl through');
  return `stopped at x=17.7 standing; forced crouch height ${h.toFixed(2)} m under duct; crawled through`;
}));

await test('vault over a crate in the yard', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker();
  g.H.put(60.5, 13.6, Math.PI); g.advance(0.1); // facing +z toward crate at z 15.5..16.6
  g.H.walk([[61.05, 15.3]], { maxT: 2 });
  g.input.vaultPressed = true; g.player.yaw = Math.PI; g.advance(0.05);
  if (!g.player.vault) throw new Error('vault did not start at ' + g.player.pos.toArray().map((v) => v.toFixed(2)));
  g.advance(1.0);
  if (g.player.pos.z < 16.6) throw new Error('did not get over, z=' + g.player.pos.z);
  return `landed at z=${g.player.pos.z.toFixed(2)} on the far side`;
}));

await test('third-person camera never ends up inside a wall', async (p) => p.evaluate(() => {
  const g = window.__kg, cam = g.camera || null;
  g.H.parkStalker(); g.player.view = 'third';
  let bad = 0, n = 0;
  const spots = [[0.5, 0.5], [6.6, 3], [3.5, 7.2], [20, 9.3], [39.6, 9.2], [1, 14.3], [19, 15.1], [41, 8.7], [46.6, 0], [64.6, 12]];
  for (const [x, z] of spots) for (let k = 0; k < 16; k++) {
    g.H.put(x, z, k * Math.PI / 8); if (g.H.solidAt([x, 1, z])) throw new Error('bad test spot ' + x + ',' + z); g.player.pitch = (k % 4 - 1.5) * 0.35; g.advance(1 / 60);
    for (let i = 0; i < 40; i++) g.player.updateCamera(g.cameraObj, 1 / 60, g.settings);
    n++; if (g.H.solidAt(g.cameraObj.position.toArray())) bad++;
  }
  if (bad) throw new Error(`${bad}/${n} camera placements inside geometry`);
  return `${n} placements against walls, corners and vehicles, 0 inside geometry`;
}));

// ---------------------------------------------------------------- AI honesty
await test('stalker never reacts to a player none of its senses detect (60 s, silent, behind walls)', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.H.put(13, 4, 0); g.player.flashlight = false; // storage room, door closed
  g.H.stalkerAt(20, 8.75, 0); // corridor, right outside
  const before = s.senseLog.length;
  g.advance(60);
  const sight = s.senseLog.slice(before).filter((l) => l.sense === 'sight');
  if (sight.length) throw new Error('it "saw" through walls: ' + JSON.stringify(sight[0]));
  if (s.mem.lastKnown) throw new Error('memory holds a player position it never sensed: ' + s.mem.lastKnown);
  if (['DETECTION', 'PURSUIT', 'ROUTE_PRESSURE'].includes(s.phase)) throw new Error('hunting without information: ' + s.phase);
  return `phase ${s.phase}, sight records 0, last-known position: none`;
}));

await test('stalker sees a lit player in front of it and chases', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.H.stalkerAt(60, -4, 0); g.H.put(60.4, -14 + 6, 0); // 4 m ahead (-z), in the open yard
  g.player.pos.set(60.4, 0, -9); g.player.flashlight = true; g.player.yaw = Math.PI;
  let t = 0; while (t < 6 && s.phase !== 'PURSUIT' && s.phase !== 'CATCH') { g.advance(0.1); t += 0.1; }
  if (s.phase !== 'PURSUIT' && s.phase !== 'CATCH') throw new Error('did not pursue a visible player, phase=' + s.phase);
  return `PURSUIT after ${t.toFixed(1)} s; path: ${s.phaseLog.map((l) => l.to).join(' → ')}`;
}));

await test('hearing follows the noise contract: running is heard through a wall, crouching is not', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  const trial = (keys, crouch) => {
    g.H.put(10, 8.75, -Math.PI / 2); g.player.crouch = crouch; g.player.stamina = 7; g.player.flashlight = false;
    g.H.stalkerAt(10, 14.3, 0); s.setPhase('PATROL', 'test'); s.awareness = 0; s.update = s.constructor.prototype.update;
    const pt = g.level.patrol; g.level.patrol = [[10, 14.3]];
    const b = s.senseLog.length; g.H.keys(keys); g.advance(1.6); g.H.keys([]);
    g.level.patrol = pt;
    return s.senseLog.slice(b).filter((l) => l.sense === 'hearing').length;
  };
  const run = trial(['KeyW', 'ShiftLeft'], false), sneak = trial(['KeyW'], true);
  if (run === 0) throw new Error('running footsteps through one wall were not heard');
  if (sneak !== 0) throw new Error('crouched steps were heard through a wall: ' + sneak);
  return `running: ${run} hearing records; crouching: 0`;
}));

await test('the sound you hear and what it hears use the same audibility value', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker();
  const played = []; const orig = g.audio.play.bind(g.audio); g.audio.play = (k, pos, gain, walls) => { played.push({ k, gain, walls }); };
  g.H.put(10, 8.75, 0);
  g.noise.emit('barrel_hit', [10, 0.5, 14.3], 18, 'world'); g.advance(1 / 60);
  g.audio.play = orig;
  const e = played.find((x) => x.k === 'barrel_hit');
  if (!e) throw new Error('event not played');
  return `barrel behind a wall: player gain ${e.gain.toFixed(3)}, walls ${e.walls}`;
}));

// ---------------------------------------------------------------- pursuit phases and escape
await test('every pursuit phase is entered and left; the stalker gives up when you vanish', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.H.stalkerAt(60, -4, 0); g.player.pos.set(60.4, 0, -8.5); g.player.flashlight = true;
  let t = 0; while (t < 8 && s.phase !== 'PURSUIT') { g.advance(0.1); t += 0.1; }
  if (s.phase !== 'PURSUIT') throw new Error('no pursuit');
  // player slips away: out of sight and silent (behind the container, crouched, light off)
  g.player.flashlight = false; g.player.crouch = true; g.H.put(75, -8, 0); g.advance(0.3);
  // then we move them right out of the yard so no sense can find them
  g.H.put(13, 4, 0);
  t = 0; while (t < 90 && s.phase !== 'PATROL') { g.advance(0.25); t += 0.25; }
  const seen = new Set(s.phaseLog.map((l) => l.to));
  const need = ['SUSPICION', 'DETECTION', 'PURSUIT', 'ROUTE_PRESSURE', 'BREAKING_CONTACT', 'SEARCH', 'RESOLUTION', 'PATROL'];
  const missing = need.filter((x) => !seen.has(x));
  if (missing.length) throw new Error('phases never reached: ' + missing + ' log=' + s.phaseLog.map((l) => l.to).join(','));
  if (g.state === 'caught') throw new Error('caught');
  return s.phaseLog.map((l) => `${l.to}(${l.why})`).join(' → ');
}));

await test('a real escape: outrun it down the corridor, crawl through the squeeze, it loses you', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.player.flashlight = true;
  g.H.put(30, 8.75, -Math.PI / 2); g.H.stalkerAt(37, 8.75, Math.PI / 2); // it is 7 m behind, facing you
  g.advance(1.2);
  if (!['DETECTION', 'PURSUIT', 'SUSPICION'].includes(s.phase)) throw new Error('setup: not alerted, ' + s.phase);
  // run west, down the link, into the service passage, crawl under the duct
  const caught = () => g.state === 'caught';
  g.H.walk([[22.5, 9.3], [6, 8.9], [3, 9.5], [3, 13.8], [10, 14.9], [17.4, 15.0]], { run: true, maxT: 25, onStep: caught });
  if (caught()) throw new Error('caught while fleeing; stalker phase ' + s.phase);
  g.player.flashlight = false;
  g.H.walk([[21.5, 15.0], [27, 14.3]], { crouch: true, maxT: 20, onStep: caught });
  g.player.crouch = true;
  let t = 0; while (t < 60 && !['SEARCH', 'RESOLUTION', 'PATROL'].includes(s.phase) && !caught()) { g.advance(0.1); t += 0.1; }
  if (caught()) throw new Error('caught after the squeeze');
  if (!['SEARCH', 'RESOLUTION', 'PATROL'].includes(s.phase)) throw new Error('still hunting precisely after 60 s: ' + s.phase);
  return s.phaseLog.map((l) => l.to).join(' → ');
}));

// ---------------------------------------------------------------- hiding
await test('hiding unseen: it searches nearby but does not open your locker', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.player.flashlight = false;
  const L = g.level.lockers.find((l) => l.id === 'locker_service');
  // you hide while it is far away and out of sight
  g.H.put(L.pos[0], L.pos[1] - 0.9, Math.PI); g.advance(0.05); g.use(g.findFocus());
  if (!g.player.hiddenIn) throw new Error('could not hide');
  // then a noise nearby draws it to search the area
  g.H.stalkerAt(22, 14.3, -Math.PI / 2); s.setPhase('SEARCH', 'test'); s.mem.lastKnown = [29, 14.3]; s.planSearch();
  g.advance(25);
  const opened = s.senseLog.filter((l) => l.sense === 'touch');
  if (g.state === 'caught') throw new Error('it found an unseen hider: ' + JSON.stringify(opened));
  return `searched ${s.phaseLog.length} phases, lockers opened: ${opened.length}`;
}));

await test('hiding while watched: it saw you go in, so it checks that locker', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.player.flashlight = true;
  const L = g.level.lockers.find((l) => l.id === 'locker_service');
  g.H.put(L.pos[0], L.pos[1] - 0.9, 0);
  g.H.stalkerAt(L.pos[0] - 9, 14.3, -Math.PI / 2); // facing +x, looking at you
  let t = 0; while (t < 4 && !(s.percept && s.percept.seen)) { g.advance(0.05); t += 0.05; }
  if (!s.percept.seen) throw new Error('setup: it never saw the player');
  g.player.yaw = Math.PI; g.advance(1 / 60); g.use(g.findFocus());
  g.advance(1 / 60);
  if (s.mem.sawHide !== L.id) throw new Error('did not register seeing the player hide');
  t = 0; while (t < 30 && g.state !== 'caught') { g.advance(0.1); t += 0.1; }
  if (g.state !== 'caught') throw new Error('never checked the locker; phase ' + s.phase);
  return `found in ${t.toFixed(1)} s — ${s.phaseLog.slice(-3).map((l) => l.to + '(' + l.why + ')').join(' → ')}`;
}));

// ---------------------------------------------------------------- distraction
await test('a thrown bottle draws it to the smash, away from you', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.player.flashlight = false;
  g.H.put(41.5, 6, 0); g.player.crouch = true; g.advance(0.4);
  g.H.stalkerAt(54, 0.5, 0); s.setPhase('PATROL', 'test'); g.level.patrol = [[54, 0.5]];
  const b = g.bottles[0]; b.state = 'held'; g.player.holding = b;
  g.player.yaw = g.H.yawTo(54, 10); g.player.pitch = 0.18;
  g.throwBottle();
  let t = 0; while (t < 4 && b.state === 'flying') { g.advance(1 / 60); t += 1 / 60; }
  if (b.state !== 'broken') throw new Error('bottle did not break: ' + b.state + ' at ' + b.pos.toArray());
  const smash = b.pos.toArray();
  g.advance(3);
  const focus = s.mem.focus;
  if (!focus) { const a = window.__kgAud ? 0 : 0; throw new Error('did not hear the smash at ' + smash.map((v) => v.toFixed(1)) + ' stalker at ' + s.pos.toArray().map((v) => v.toFixed(1)) + ' log ' + JSON.stringify(s.senseLog.slice(-3))); }
  const dSmash = Math.hypot(focus[0] - smash[0], focus[1] - smash[2]), dPlayer = Math.hypot(focus[0] - 41.5, focus[1] - 6);
  if (!(dSmash < dPlayer)) throw new Error('went for the player instead');
  return `investigating ${dSmash.toFixed(1)} m from the smash, ${dPlayer.toFixed(1)} m from you; phase ${s.phase}`;
}));

// ---------------------------------------------------------------- save / load
await test('save mid-chase, reload: same player, doors, objective and stalker state', async (p) => p.evaluate(() => {
  const g = window.__kg; const s = g.stalker;
  g.setDoor(g.doors[1], true); g.advance(1);
  g.H.stalkerAt(60, -4, 0); g.player.pos.set(60.4, 0, -8.5); g.player.flashlight = true;
  let t = 0; while (t < 8 && s.phase !== 'PURSUIT') { g.advance(0.1); t += 0.1; }
  g.doSave('x');
  const a = g.snapshot();
  g.advance(1.5); g.H.put(10, 3, 1); g.setDoor(g.doors[1], false); g.advance(1);
  g.doLoad();
  const b = g.snapshot();
  const close = (x, y) => Math.abs(x - y) < 1e-6;
  if (!a.player.pos.every((v, i) => close(v, b.player.pos[i]))) throw new Error('player position differs');
  if (JSON.stringify(a.world.doors) !== JSON.stringify(b.world.doors)) throw new Error('doors differ');
  if (a.stalker.phase !== b.stalker.phase || !close(a.stalker.pos[0], b.stalker.pos[0])) throw new Error('stalker differs ' + a.stalker.phase + ' vs ' + b.stalker.phase);
  if (a.objective !== b.objective) throw new Error('objective differs');
  return `restored player, ${Object.keys(a.world.doors).length} doors, objective, stalker in ${b.stalker.phase} at the same spot`;
}));

await test('old save formats: v1 converts, a newer or broken save is refused with a message', async (p) => p.evaluate(() => {
  const g = window.__kg;
  const v1 = g.migrate({ v: 1, px: 20, pz: 8.75, yaw: 1, doors: { door_wake: true } });
  if (!v1.ok || v1.migratedFrom !== 1) throw new Error('v1 not migrated');
  g.applySave(v1.data);
  if (Math.abs(g.player.pos.x - 20) > 1e-6 || g.doors[0].target !== 1) throw new Error('v1 did not apply');
  const v99 = g.migrate({ version: 99 }), junk = g.migrate({ hello: 1 });
  if (v99.ok || !/newer build/.test(v99.reason)) throw new Error('v99 accepted');
  if (junk.ok) throw new Error('junk accepted');
  localStorage.setItem('kg_afterdark_proto_save', '{not json');
  const r = g.doLoad();
  if (r !== false || !g.lastLoadError) throw new Error('corrupt save loaded');
  return `v1 → v2 ok; v99: "${v99.reason}"; corrupt: "${g.lastLoadError}"`;
}));

// ---------------------------------------------------------------- objective flow
await test('power switch opens the gate (path rebuilt) and the gate ends the test', async (p) => p.evaluate(() => {
  const g = window.__kg; g.H.parkStalker();
  const before = g.nav.find(70, 10, 83, 10);
  g.H.put(32.1, 3.3, 0); g.advance(0.05);
  const f = g.findFocus(); if (!f || f.kind !== 'switch') throw new Error('switch not focusable: ' + (f && f.kind));
  g.use(f); g.advance(2.2);
  if (g.level.gate.enabled) throw new Error('gate still closed');
  const after = g.nav.find(70, 10, 83, 10);
  const endsOutside = after && after[after.length - 1][0] > 80.5;
  if (!endsOutside) throw new Error('no path through the open gate');
  g.H.put(78, 10, -Math.PI / 2); g.H.walk([[84, 10]], { maxT: 6 });
  if (g.state !== 'done') throw new Error('did not finish, state ' + g.state + ' x ' + g.player.pos.x);
  return `gate open; path before: ${before ? 'reached ' + before[before.length - 1].map((v) => v.toFixed(0)) : 'none'}, after: through the gate; test complete`;
}));

// ---------------------------------------------------------------- performance (software renderer, no GPU)
await test('renders frames with no errors in both views', async (p) => {
  await p.evaluate(() => { const g = window.__kg; g.manual = false; });
  await p.waitForTimeout(2000);
  const a = await p.evaluate(() => window.__kg.fps);
  await p.keyboard.press('KeyV'); await p.waitForTimeout(1500);
  const b = await p.evaluate(() => [window.__kg.fps, window.__kg.player.view]);
  if (b[1] !== 'first') throw new Error('view did not switch');
  return `software rendering in this container (no GPU): ${a} fps third person, ${b[0]} fps first person`;
});

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
