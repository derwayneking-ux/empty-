// Builds the visible world from level data. Collision lives in level.solids; this
// file only makes it look right. All geometry here is TEMPORARY greybox art.
import * as THREE from 'three';
import { H } from './level.js';
import { makeTextures, flashlightCookie } from './textures.js';
import { box } from './geom.js';

// Box geometry with UVs in world metres / scale, so textures never stretch.
function worldBox(b, scale = 2) {
  const [x0, y0, z0] = b.min, [x1, y1, z1] = b.max;
  const pos = [], nor = [], uv = [], idx = [];
  const face = (corners, n, uvf) => {
    const base = pos.length / 3;
    for (const c of corners) { pos.push(...c); nor.push(...n); uv.push(...uvf(c)); }
    idx.push(base, base + 1, base + 2, base, base + 2, base + 3);
  };
  const s = 1 / scale;
  face([[x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1]], [1, 0, 0], (c) => [-c[2] * s, c[1] * s]);
  face([[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]], [-1, 0, 0], (c) => [c[2] * s, c[1] * s]);
  face([[x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0]], [0, 1, 0], (c) => [c[0] * s, -c[2] * s]);
  face([[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], [0, -1, 0], (c) => [c[0] * s, c[2] * s]);
  face([[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], [0, 0, 1], (c) => [c[0] * s, c[1] * s]);
  face([[x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0]], [0, 0, -1], (c) => [-c[0] * s, c[1] * s]);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  return g;
}

function merge(geoms) {
  let n = 0; for (const g of geoms) n += g.attributes.position.count;
  const P = new Float32Array(n * 3), N = new Float32Array(n * 3), U = new Float32Array(n * 2), I = [];
  let o = 0;
  for (const g of geoms) {
    P.set(g.attributes.position.array, o * 3); N.set(g.attributes.normal.array, o * 3); U.set(g.attributes.uv.array, o * 2);
    for (const i of g.index.array) I.push(i + o);
    o += g.attributes.position.count;
  }
  const m = new THREE.BufferGeometry();
  m.setAttribute('position', new THREE.BufferAttribute(P, 3)); m.setAttribute('normal', new THREE.BufferAttribute(N, 3)); m.setAttribute('uv', new THREE.BufferAttribute(U, 2));
  m.setIndex(I); m.computeBoundingSphere();
  return m;
}

function textSprite(text, color, w = 256, h = 64) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const x = c.getContext('2d'); x.fillStyle = '#100'; x.fillRect(0, 0, w, h);
  x.fillStyle = color; x.font = 'bold 44px Arial'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(text, w / 2, h / 2 + 2);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

export function buildWorld(scene, level, quality) {
  const T = makeTextures(quality === 'low' ? 128 : 256);
  const mat = (set, opts = {}) => new THREE.MeshStandardMaterial({ map: set.map, roughnessMap: set.roughnessMap, normalMap: set.normalMap, normalScale: new THREE.Vector2(0.6, 0.6), ...opts });
  const M = {
    paint: mat(T.paint), concrete: mat(T.concrete), tile: mat(T.tile, { roughness: 1 }), asphalt: mat(T.asphalt),
    metal: mat(T.metal, { metalness: 0.3 }), ceiling: mat(T.ceiling), wood: mat(T.wood),
    dark: new THREE.MeshStandardMaterial({ color: 0x1b1d20, roughness: 0.6, metalness: 0.6 }),
    glass: new THREE.MeshStandardMaterial({ color: 0x050607, roughness: 0.08, metalness: 0.9 }),
    locker: new THREE.MeshStandardMaterial({ color: 0x4b5157, roughness: 0.45, metalness: 0.7, normalMap: T.metal.normalMap }),
    door: new THREE.MeshStandardMaterial({ color: 0x5d625c, roughness: 0.5, metalness: 0.4, map: T.paint.map, normalMap: T.paint.normalMap }),
    gate: new THREE.MeshStandardMaterial({ color: 0x2c2f31, roughness: 0.4, metalness: 0.8 }),
  };
  const groups = {};
  const add = (key, b) => { (groups[key] ||= []).push(worldBox(b, key === 'tile' || key === 'asphalt' ? 2 : 2.5)); };
  for (const s of level.solids) {
    if (s.tag === 'locker' || s.tag === 'gate' || s.tag === 'door') continue;
    const out = s.min[0] >= 40;
    if (s.tag === 'vehicle') add('metal', s);
    else if (s.tag === 'low') add(out ? 'wood' : 'dark', s);
    else if (s.tag === 'duct') add('dark', s);
    else add(out ? 'concrete' : (s.max[0] - s.min[0] > 3 && s.max[2] - s.min[2] > 2 ? 'concrete' : 'paint'), s);
  }
  // floors and ceiling (render-only boxes)
  add('tile', box(-0.3, -0.2, -0.3, 40.3, 0, 15.8));
  add('asphalt', box(40.3, -0.2, -10.3, 86.3, 0, 30.3));
  add('ceiling', box(-0.3, H, -0.3, 40.3, H + 0.3, 15.8));
  add('concrete', box(39.9, H, -0.3, 40.4, H + 1.4, 15.8)); // facade parapet
  for (const [key, list] of Object.entries(groups)) {
    const m = new THREE.Mesh(merge(list), M[key]);
    m.receiveShadow = true; m.castShadow = key !== 'tile' && key !== 'asphalt' && key !== 'ceiling';
    scene.add(m);
  }

  // ----- detail: ceiling pipes, bus windows/wheels, lamp posts, signage -----
  const pipeG = new THREE.CylinderGeometry(0.07, 0.07, 40, 8); pipeG.rotateZ(Math.PI / 2);
  for (const [y, z] of [[2.85, 7.95], [2.7, 8.1], [2.9, 13.3]]) { const p = new THREE.Mesh(pipeG, M.dark); p.position.set(20, y, z); p.castShadow = true; scene.add(p); }
  for (const s of level.solids) if (s.tag === 'vehicle' && s.max[2] - s.min[2] > 8) {
    const cx = (s.min[0] + s.max[0]) / 2, cz = (s.min[2] + s.max[2]) / 2, len = s.max[2] - s.min[2];
    const win = new THREE.Mesh(new THREE.BoxGeometry(2.64, 0.75, len - 1.4), M.glass); win.position.set(cx, 2.05, cz); scene.add(win);
    const wg = new THREE.CylinderGeometry(0.5, 0.5, 2.7, 14); wg.rotateZ(Math.PI / 2);
    for (const dz of [-len / 2 + 1.8, len / 2 - 2]) { const w = new THREE.Mesh(wg, M.dark); w.position.set(cx, 0.45, cz + dz); scene.add(w); }
  }
  for (const L of level.lights) if (L.zone === 'yard') {
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.12, L.pos[1], 8), M.dark);
    pole.position.set(L.pos[0], L.pos[1] / 2, L.pos[2]); pole.castShadow = true; scene.add(pole);
  }
  const exitSign = new THREE.Mesh(new THREE.PlaneGeometry(0.7, 0.18), new THREE.MeshBasicMaterial({ map: textSprite('EXIT', '#ff3b2f') }));
  exitSign.position.set(39.85, 2.55, 8.75); exitSign.rotation.y = -Math.PI / 2; scene.add(exitSign);

  // ----- lights -----
  const lights = [];
  const tubeMat = (color) => new THREE.MeshStandardMaterial({ color: 0x111111, emissive: color, emissiveIntensity: 3 });
  for (const L of level.lights) {
    const pl = new THREE.PointLight(L.color, 0, L.range, 1.6);
    pl.position.set(...L.pos); scene.add(pl);
    let fixture;
    if (L.zone === 'intake') {
      fixture = new THREE.Mesh(new THREE.BoxGeometry(L.id === 'l_c2' ? 0.25 : 1.2, 0.05, 0.18), tubeMat(L.color));
      fixture.position.set(L.pos[0], L.id === 'l_c2' ? L.pos[1] : H - 0.03, L.pos[2]);
    } else {
      fixture = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.15, 0.35), tubeMat(L.color));
      fixture.position.set(...L.pos);
    }
    scene.add(fixture);
    lights.push({ def: L, light: pl, fixture, on: !L.needsPower, level: 0, flick: 1, seed: Math.random() * 100 });
  }
  const moon = new THREE.DirectionalLight(0x8fa6d6, 1.1);
  moon.position.set(90, 60, -30); moon.target.position.set(60, 0, 10); scene.add(moon, moon.target);
  if (quality !== 'low') {
    moon.castShadow = true; moon.shadow.mapSize.set(1024, 1024);
    Object.assign(moon.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, near: 1, far: 200 });
    moon.shadow.bias = -0.0008;
  }
  const hemi = new THREE.HemisphereLight(0x2a3448, 0x0a0908, 0.45); scene.add(hemi);

  // sky dome + moon
  const sky = new THREE.Mesh(new THREE.SphereGeometry(400, 24, 12), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: {}, vertexShader: 'varying vec3 v;void main(){v=normalize(position);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader: 'varying vec3 v;float h(vec3 p){return fract(sin(dot(p,vec3(12.9898,78.233,45.164)))*43758.5453);}void main(){float y=clamp(v.y,0.,1.);vec3 c=mix(vec3(.035,.04,.05),vec3(.006,.008,.014),pow(y,.6));float s=step(.9985,h(floor(v*300.)))*smoothstep(.1,.5,y);c+=vec3(s*.6);gl_FragColor=vec4(c,1.);}',
  }));
  scene.add(sky);
  const moonDisc = new THREE.Mesh(new THREE.CircleGeometry(9, 32), new THREE.MeshBasicMaterial({ color: 0xc9d4ee, fog: false }));
  moonDisc.position.set(300, 180, -100); moonDisc.lookAt(0, 0, 0); scene.add(moonDisc);

  // ----- doors -----
  const doors = level.doors.map((d) => {
    const pivot = new THREE.Group(); pivot.position.set(d.hinge[0], 0, d.hinge[1]);
    const panel = new THREE.Mesh(new THREE.BoxGeometry(d.len, 2.15, 0.06), M.door);
    panel.position.set(d.len / 2, 1.075, 0); panel.castShadow = panel.receiveShadow = true;
    const knob = new THREE.Mesh(new THREE.SphereGeometry(0.035, 8, 6), M.dark); knob.position.set(d.len - 0.12, 1.0, 0.05);
    panel.add(knob); pivot.add(panel);
    if (d.axis === 'z') pivot.rotation.y = -Math.PI / 2; // closed panel lies along +z
    pivot.userData.closedRot = pivot.rotation.y;
    scene.add(pivot);
    // collision box (closed position); swapped when open
    const solid = box(0, 0, 0, 0, 2.15, 0, 'door'); level.solids.push(solid);
    const st = { def: d, pivot, panel, solid, angle: 0, target: 0 };
    setDoorSolid(st);
    return st;
  });

  // ----- gate -----
  const gateMesh = new THREE.Mesh(new THREE.BoxGeometry(0.12, 4, 4), M.gate);
  gateMesh.position.set(80.15, 2, 10); gateMesh.castShadow = true; scene.add(gateMesh);
  for (let k = 0; k < 9; k++) { const bar = new THREE.Mesh(new THREE.BoxGeometry(0.16, 4, 0.06), M.dark); bar.position.set(0, 0, -2 + k * 0.5); gateMesh.add(bar); }

  // ----- lockers -----
  const lockerMeshes = level.lockers.map((l) => {
    const g = new THREE.Group(); g.position.set(l.pos[0], 0, l.pos[1]); g.rotation.y = l.facing;
    const body = new THREE.Mesh(new THREE.BoxGeometry(0.9, 2.0, 0.6), M.locker); body.position.y = 1.0; body.castShadow = body.receiveShadow = true; g.add(body);
    const door = new THREE.Mesh(new THREE.BoxGeometry(0.84, 1.9, 0.03), M.locker); door.position.set(0, 1.0, -0.31); g.add(door); g.userData.door = door; g.userData.body = body;
    for (let k = 0; k < 6; k++) { const slat = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.025, 0.02), M.dark); slat.position.set(0, 1.55 + k * 0.05, -0.33); g.add(slat); }
    scene.add(g);
    return g;
  });

  // ----- note, switch -----
  const noteMesh = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.01, 0.32), new THREE.MeshStandardMaterial({ color: 0xd8d2c0, roughness: 0.9 }));
  noteMesh.position.set(...level.note.pos); noteMesh.rotation.y = 0.4; scene.add(noteMesh);
  const sw = new THREE.Group(); sw.position.set(...level.powerSwitch.pos);
  const swBox = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.5, 0.15), M.locker); sw.add(swBox);
  const lever = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.3, 0.06), new THREE.MeshStandardMaterial({ color: 0x8a1d12, roughness: 0.5 }));
  lever.geometry.translate(0, 0.15, 0); lever.position.set(0, 0, 0.1); lever.rotation.x = 0.7; sw.add(lever);
  const swLamp = new THREE.Mesh(new THREE.SphereGeometry(0.03, 8, 6), new THREE.MeshStandardMaterial({ color: 0x000000, emissive: 0xff2200, emissiveIntensity: 2 }));
  swLamp.position.set(0.12, 0.18, 0.08); sw.add(swLamp);
  scene.add(sw);

  // ----- bottles & barrels -----
  const bottleGeo = new THREE.CylinderGeometry(0.035, 0.04, 0.26, 8);
  const bottleMat = new THREE.MeshStandardMaterial({ color: 0x2f5a32, roughness: 0.1, metalness: 0.1, transparent: true, opacity: 0.85 });
  const bottles = level.bottles.map((b) => { const m = new THREE.Mesh(bottleGeo, bottleMat); m.position.set(b.pos[0], b.pos[1] + 0.13, b.pos[2]); m.castShadow = true; scene.add(m); return m; });
  const barrelGeo = new THREE.CylinderGeometry(0.3, 0.3, 0.9, 16);
  const barrelMat = new THREE.MeshStandardMaterial({ color: 0x3b4a5c, roughness: 0.5, metalness: 0.6, normalMap: T.metal.normalMap, map: T.metal.map });
  const barrels = level.barrels.map((b) => { const m = new THREE.Mesh(barrelGeo, barrelMat); m.position.set(b.pos[0], 0.45, b.pos[1]); m.castShadow = m.receiveShadow = true; scene.add(m); return m; });

  // ----- dust in the air (visible in light) -----
  const dustN = quality === 'low' ? 300 : 900, dp = new Float32Array(dustN * 3);
  for (let i = 0; i < dustN; i++) { dp[i * 3] = Math.random() * 40; dp[i * 3 + 1] = Math.random() * 3; dp[i * 3 + 2] = Math.random() * 15.5; }
  const dg = new THREE.BufferGeometry(); dg.setAttribute('position', new THREE.BufferAttribute(dp, 3));
  const dust = new THREE.Points(dg, new THREE.PointsMaterial({ size: 0.02, color: 0x9aa3ad, transparent: true, opacity: 0.55, depthWrite: false }));
  scene.add(dust);

  return { M, lights, doors, gateMesh, lockerMeshes, noteMesh, sw, lever, swLamp, bottles, barrels, dust, moon, cookie: flashlightCookie() };
}

export function setDoorSolid(d) {
  const { hinge, len, axis, openSign } = d.def, s = d.solid, open = d.angle > 0.35;
  const t = 0.05;
  if (axis === 'x') {
    if (!open) { s.min = [hinge[0], 0, hinge[1] - t]; s.max = [hinge[0] + len, 2.15, hinge[1] + t]; }
    else { const z1 = hinge[1] + openSign * len; s.min = [hinge[0] - t, 0, Math.min(hinge[1], z1)]; s.max = [hinge[0] + t, 2.15, Math.max(hinge[1], z1)]; }
  } else {
    if (!open) { s.min = [hinge[0] - t, 0, hinge[1]]; s.max = [hinge[0] + t, 2.15, hinge[1] + len]; }
    else { const x1 = hinge[0] + openSign * len; s.min = [Math.min(hinge[0], x1), 0, hinge[1] - t]; s.max = [Math.max(hinge[0], x1), 2.15, hinge[1] + t]; }
  }
}

export function updateDoorVisual(d, dt) {
  d.angle += (d.target - d.angle) * Math.min(1, dt * 5);
  const { axis, openSign } = d.def;
  const a = d.angle * (Math.PI / 2) * 0.95;
  // closed x-panel: rotation 0; it swings towards openSign*z. closed z-panel: -PI/2, swings towards openSign*x
  // rotating by +r turns local +x towards -z, so an x-door opening towards -z needs +a
  d.pivot.rotation.y = axis === 'x' ? -openSign * a : d.pivot.userData.closedRot + openSign * a;
  setDoorSolid(d);
}
