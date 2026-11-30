// Anime-style dressing for the temporary Mixamo rig: cel shading, ink outline, hair, eyes, outfit colours.
// TEMPORARY: these are code-built stand-ins on a shared mannequin, not sculpted character models.
import * as THREE from 'three';

let gradient = null;
function toonGradient() {
  if (gradient) return gradient;
  const d = new Uint8Array([70, 70, 70, 255, 150, 150, 150, 255, 255, 255, 255, 255]); // 3 bands
  gradient = new THREE.DataTexture(d, 3, 1, THREE.RGBAFormat);
  gradient.minFilter = gradient.magFilter = THREE.NearestFilter; gradient.needsUpdate = true;
  return gradient;
}
const toon = (color, extra = {}) => new THREE.MeshToonMaterial({ color, gradientMap: toonGradient(), ...extra });

function regionOf(bone) {
  const n = bone.replace(/^mixamorig:?/, '');
  if (/Head|Neck|Eye/.test(n)) return 'skin';
  if (/Hand/.test(n)) return 'hands';
  if (/ForeArm/.test(n)) return 'sleeve';
  if (/^(Left|Right)Arm$/.test(n)) return 'upper';
  if (/Arm|Shoulder|Spine/.test(n)) return 'top';
  if (/Foot|Toe/.test(n)) return 'shoes';
  return 'pants'; // Hips, UpLeg, Leg
}

function colourFor(look, region) {
  let c = region === 'upper' ? (look.upper ?? look.top) : look[region];
  if (c === 'skin') c = look.skin;
  if (region === 'skin') c = look.skin;
  return new THREE.Color(c);
}

// Paint each vertex by the bone that moves it most, so outfit zones follow the skeleton.
function paintBody(mesh, look, dim) {
  const g = mesh.geometry = mesh.geometry.clone();
  const si = g.attributes.skinIndex, sw = g.attributes.skinWeight, bones = mesh.skeleton.bones;
  const col = new Float32Array(si.count * 3), c = new THREE.Color();
  // the top of the torso near the neck reads as a collar: use the accent colour there
  for (let i = 0; i < si.count; i++) {
    let best = 0, w = -1;
    for (let k = 0; k < 4; k++) { const wk = sw.getComponent(i, k); if (wk > w) { w = wk; best = si.getComponent(i, k); } }
    c.copy(colourFor(look, regionOf(bones[best].name))).multiplyScalar(dim);
    col[i * 3] = c.r; col[i * 3 + 1] = c.g; col[i * 3 + 2] = c.b;
  }
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
}

function outlineFor(mesh, width) {
  const m = new THREE.MeshBasicMaterial({ color: 0x07060a, side: THREE.BackSide });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace('#include <skinning_vertex>',
      `#include <skinning_vertex>\n  transformed += normalize(objectNormal) * ${width.toFixed(4)};`);
  };
  const o = new THREE.SkinnedMesh(mesh.geometry, m);
  o.bind(mesh.skeleton, mesh.bindMatrix); o.frustumCulled = false; o.castShadow = false; o.name = 'outline';
  return o;
}

// ---- hair (head-bone local units are centimetres; +y up the head, +z out of the face) ----
function cone(r, h, mat) { const g = new THREE.ConeGeometry(r, h, 6); g.translate(0, h / 2, 0); return new THREE.Mesh(g, mat); }
function aim(obj, from, dir) { obj.position.copy(from); obj.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()); return obj; }

function buildHair(look) {
  const grp = new THREE.Group(), H = look.hair, mat = toon(H.color), streak = H.streak ? toon(H.streak) : mat;
  const cap = new THREE.Mesh(new THREE.SphereGeometry(10.6, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.56), mat);
  cap.position.set(0, 9.6, 0.4); cap.scale.set(1.0, 1.05, 1.08); grp.add(cap);
  const V = (x, y, z) => new THREE.Vector3(x, y, z);
  if (H.style === 'spiky') {
    const spikes = [[0, 1, -0.6, 13], [0.6, 0.8, -0.5, 11], [-0.6, 0.8, -0.5, 11], [0.9, 0.3, -0.4, 9], [-0.9, 0.3, -0.4, 9],
      [0.3, 0.6, 0.8, 9], [-0.3, 0.6, 0.8, 9], [0, 0.4, 1, 8], [0.7, 0.2, 0.6, 7], [-0.7, 0.2, 0.6, 7], [0, 0.2, -1, 10]];
    for (const [x, y, z, h] of spikes) grp.add(aim(cone(3.6, h, mat), V(x * 6, 13 + y * 3, z * 6), V(x, y, z)));
    for (const s of [-1, 1]) grp.add(aim(cone(2.4, 7, mat), V(s * 9.5, 8, 3), V(s * 0.3, -1, 0.4))); // sideburn locks
    for (const s of [-3, 0, 3]) grp.add(aim(cone(2.8, 7, mat), V(s, 15, 8.5), V(s * 0.06, -0.55, 1))); // fringe
  } else if (H.style === 'curly') {
    const g = new THREE.SphereGeometry(3.4, 8, 6);
    for (let i = 0; i < 44; i++) {
      const t = (i / 44) * Math.PI * 2 * 3.1, y = 6 + (i % 9) * 1.6, r = 10.5 - Math.max(0, y - 14) * 0.6;
      const p = new THREE.Mesh(g, (i % 5 === 0) ? streak : mat); p.position.set(Math.cos(t) * r, y + 2.5, Math.sin(t) * r * 1.05 - 0.8);
      if (p.position.z > 7 && p.position.y < 13) continue; // keep the face clear
      grp.add(p);
    }
  } else { // long / ponytail
    for (const s of [-3, 0, 3]) grp.add(aim(cone(3, 8, mat), V(s, 15.5, 8.6), V(s * 0.07, -0.6, 1)));
    for (const s of [-1, 1]) grp.add(aim(cone(3.2, H.style === 'long' ? 30 : 14, s > 0 ? streak : mat), V(s * 9.5, 10, 3.5), V(s * 0.12, -1, 0.08)));
    if (H.style === 'long') {
      for (let i = -4; i <= 4; i++) {
        const m = (Math.abs(i) % 3 === 1) ? streak : mat;
        grp.add(aim(cone(4.2, 44 + (4 - Math.abs(i)) * 2, m), V(i * 2.3, 12, -7.5 + Math.abs(i) * 0.4), V(i * 0.05, -1, -0.18)));
      }
    } else {
      const tie = new THREE.Mesh(new THREE.TorusGeometry(2.2, 0.9, 6, 12), toon(look.accent)); tie.position.set(0, 16, -9.5); grp.add(tie);
      for (let i = -1; i <= 1; i++) grp.add(aim(cone(3.6, 30, mat), V(i * 1.2, 16, -10.5), V(i * 0.08, -1, -0.45)));
    }
  }
  if (H.band) {
    const bm = toon(H.band);
    const band = new THREE.Mesh(new THREE.TorusGeometry(11.1, 0.9, 6, 32), bm); band.position.set(0, 10.8, 0.6); band.rotation.x = Math.PI / 2 - 0.22; band.scale.set(1, 1.08, 1); grp.add(band);
    for (const s of [-1, 1]) { const t = new THREE.Mesh(new THREE.BoxGeometry(2.2, 18, 0.5), bm); t.position.set(s * 2.2, 2.5, -12.0); t.rotation.set(0.3, 0, s * 0.18); grp.add(t); }
  }
  return grp;
}

function buildFace(look, bones) {
  const grp = new THREE.Group();
  const white = toon(0xf4f1ee), iris = toon(look.eyes, { emissive: new THREE.Color(look.eyes), emissiveIntensity: 0.25 }), black = toon(0x08070a);
  for (const s of [-1, 1]) {
    const e = new THREE.Group(); e.position.set(s * 3.4, 7.2, 9.6);
    const sc = new THREE.Mesh(new THREE.CircleGeometry(1.9, 16), white); sc.scale.set(1.0, 1.25, 1); e.add(sc);
    const ir = new THREE.Mesh(new THREE.CircleGeometry(1.3, 16), iris); ir.position.set(-s * 0.15, -0.1, 0.05); ir.scale.set(0.9, 1.25, 1); e.add(ir);
    const pu = new THREE.Mesh(new THREE.CircleGeometry(0.55, 12), black); pu.position.set(-s * 0.15, -0.05, 0.1); pu.scale.set(1, 1.3, 1); e.add(pu);
    const hl = new THREE.Mesh(new THREE.CircleGeometry(0.35, 8), new THREE.MeshBasicMaterial({ color: 0xffffff })); hl.position.set(s * 0.45, 0.6, 0.15); e.add(hl);
    const lid = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.55, 0.4), black); lid.position.set(0, 2.2, 0.1); lid.rotation.z = -s * 0.12; e.add(lid);
    const brow = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.6, 0.6), toon(look.hair.color)); brow.position.set(0, 3.9, -0.1); brow.rotation.z = s * 0.15; e.add(brow);
    e.rotation.y = s * 0.28; grp.add(e);
  }
  const mouth = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.35, 0.3), toon(0x5a2a26)); mouth.position.set(0, 1.0, 9.8); grp.add(mouth);
  return grp;
}

// Size of the body part a bone moves most, in that bone's local units.
function measureBone(meshes, bone) {
  let best = null;
  for (const mesh of meshes) {
    const bi = mesh.skeleton.bones.indexOf(bone); if (bi < 0) continue;
    const g = mesh.geometry, si = g.attributes.skinIndex, sw = g.attributes.skinWeight, pos = g.attributes.position;
    const M = new THREE.Matrix4().multiplyMatrices(mesh.skeleton.boneInverses[bi], mesh.bindMatrix);
    const box = new THREE.Box3(), v = new THREE.Vector3(); let n = 0;
    for (let i = 0; i < si.count; i++) {
      let b = 0, w = -1; for (let k = 0; k < 4; k++) { const wk = sw.getComponent(i, k); if (wk > w) { w = wk; b = si.getComponent(i, k); } }
      if (b !== bi) continue; v.fromBufferAttribute(pos, i).applyMatrix4(M); box.expandByPoint(v); n++;
    }
    if (n > 20 && (!best || n > best.n)) best = { n, box };
  }
  return best && best.box;
}

// Clothing pieces fitted to the measured body part.
function addPieces(look, meshes, bones) {
  for (const pc of look.pieces || []) {
    const mat = toon(pc.color);
    const sides = pc.bone.includes('*') ? ['Left', 'Right'].map((s) => pc.bone.replace('*', s)) : [pc.bone];
    for (const bn of sides) {
      const bone = bones[bn]; if (!bone) continue;
      const box = measureBone(meshes, bone); if (!box) continue;
      const c = box.getCenter(new THREE.Vector3()), sz = box.getSize(new THREE.Vector3());
      const r = Math.max(sz.x, sz.z) / 2;
      let m;
      if (pc.type === 'wrap') { // band around a limb, from..to along its long axis (0..1)
        const ax = sz.x >= sz.y && sz.x >= sz.z ? 'x' : sz.y >= sz.z ? 'y' : 'z';
        const cross = ['x', 'y', 'z'].filter((a) => a !== ax).map((a) => sz[a]);
        const rr = Math.max(...cross) / 2, len = sz[ax];
        const a0 = box.min[ax] + len * pc.from, a1 = box.min[ax] + len * pc.to;
        m = new THREE.Mesh(new THREE.CylinderGeometry(rr * 1.04, rr * 1.06, a1 - a0, 14, 1, true), mat); m.material.side = THREE.DoubleSide;
        m.position.copy(c); m.position[ax] = (a0 + a1) / 2;
        if (ax === 'x') m.rotation.z = Math.PI / 2; else if (ax === 'z') m.rotation.x = Math.PI / 2;
      } else if (pc.type === 'ring') { // collar, hood roll, belt, headband
        m = new THREE.Mesh(new THREE.TorusGeometry(r * (pc.scale || 1.05), r * (pc.thick || 0.18), 8, 24), mat);
        m.rotation.x = Math.PI / 2; m.scale.set(1, (sz.z / sz.x) || 1, 1);
        m.position.set(c.x, box.min.y + sz.y * (pc.at ?? 0.5), c.z + r * (pc.back || 0));
      } else if (pc.type === 'tails') { // headband tails / jacket tails hanging back
        m = new THREE.Group();
        for (const s of [-1, 1]) { const t = new THREE.Mesh(new THREE.BoxGeometry(r * 0.35, sz.y * (pc.len || 0.8), r * 0.06), mat);
          t.position.set(c.x + s * r * 0.25, box.min.y + sz.y * (pc.at ?? 0.5) - sz.y * (pc.len || 0.8) / 2, box.min.z - r * 0.05); t.rotation.x = 0.25; t.rotation.z = s * 0.12; m.add(t); }
      }
      if (m) { m.traverse((o) => { if (o.isMesh) o.castShadow = true; }); bone.add(m); }
    }
  }
}

// Head size in head-bone local units, from the vertices the Head bone moves most.
function measureHead(meshes, head) {
  let best = null;
  for (const mesh of meshes) {
    const bi = mesh.skeleton.bones.indexOf(head); if (bi < 0) continue;
    const g = mesh.geometry, si = g.attributes.skinIndex, sw = g.attributes.skinWeight, pos = g.attributes.position;
    const M = new THREE.Matrix4().multiplyMatrices(mesh.skeleton.boneInverses[bi], mesh.bindMatrix);
    const box = new THREE.Box3(), v = new THREE.Vector3(); let n = 0;
    for (let i = 0; i < si.count; i++) {
      let b = 0, w = -1; for (let k = 0; k < 4; k++) { const wk = sw.getComponent(i, k); if (wk > w) { w = wk; b = si.getComponent(i, k); } }
      if (b !== bi) continue; v.fromBufferAttribute(pos, i).applyMatrix4(M); box.expandByPoint(v); n++;
    }
    if (n > 50 && (!best || n > best.n)) { const size = box.getSize(new THREE.Vector3()); best = { n, c: box.getCenter(new THREE.Vector3()), r: Math.max(size.x, size.z) / 2 * 1.04 }; }
  }
  return best;
}

// Dress a cloned Mixamo root. Returns handles the caller may need (bones, extras to animate).
export function dressAnime(root, look) {
  const bones = {}; root.traverse((o) => { if (o.isBone) bones[o.name.replace(/^mixamorig:?/, '')] = o; });
  const meshes = []; root.traverse((o) => { if (o.isSkinnedMesh) meshes.push(o); });
  meshes.forEach((mesh, i) => {
    mesh.geometry.computeBoundingBox();
    const isSurface = mesh.geometry.boundingBox.max.y > 1.7 || meshes.length === 1;
    paintBody(mesh, look, isSurface ? 1.0 : 0.8);
    mesh.material = toon(0xffffff, { vertexColors: true });
    mesh.castShadow = true; mesh.receiveShadow = true; mesh.frustumCulled = false;
    mesh.parent.add(outlineFor(mesh, isSurface ? 0.012 : 0.009));
  });
  const b = look.build || {};
  if (b.armXZ && b.armXZ !== 1) for (const s of ['Left', 'Right']) for (const p of ['Arm', 'ForeArm']) bones[s + p]?.scale.set(b.armXZ, 1, b.armXZ);
  if (b.shoulderX) for (const s of ['Left', 'Right']) bones[s + 'Shoulder']?.scale.set(1, b.shoulderX, 1);
  addPieces(look, meshes, bones);
  const extras = { spin: [] };
  if (bones.Head) {
    // fit the hair/face kit (designed for a 10.6 cm head centred at 0,9.6,0.4) to this rig's real head
    const kit = new THREE.Group(); kit.add(buildHair(look)); kit.add(buildFace(look, bones));
    const fit = measureHead(meshes, bones.Head);
    if (fit) { const k = fit.r / 10.6; kit.scale.setScalar(k); kit.position.copy(fit.c).sub(new THREE.Vector3(0, 9.6, 0.4).multiplyScalar(k)); }
    bones.Head.add(kit);
    if (look.halo) {
      const halo = new THREE.Group(); halo.position.set(0, 12, -16);
      const m = new THREE.MeshBasicMaterial({ color: new THREE.Color(look.halo).multiplyScalar(2.2), toneMapped: false, transparent: true, opacity: 0.85 });
      halo.add(new THREE.Mesh(new THREE.TorusGeometry(19, 0.5, 6, 64), m));
      const inner = new THREE.Mesh(new THREE.TorusGeometry(13, 0.3, 6, 48), m); halo.add(inner);
      for (let i = 0; i < 12; i++) { const r = new THREE.Mesh(new THREE.BoxGeometry(0.4, 6, 0.4), m); const a = i / 12 * Math.PI * 2; r.position.set(Math.cos(a) * 16, Math.sin(a) * 16, 0); r.rotation.z = a + Math.PI / 2; halo.add(r); }
      bones.Head.add(halo); extras.spin.push({ obj: inner, speed: 0.4, axis: 'z' });
    }
  }
  if (look.orbs && bones.Spine2) {
    const ring = new THREE.Group(); ring.position.set(0, 0, 0);
    const m = new THREE.MeshBasicMaterial({ color: new THREE.Color(look.orbs.color).multiplyScalar(2.5), toneMapped: false });
    for (let i = 0; i < look.orbs.count; i++) { const o = new THREE.Mesh(new THREE.SphereGeometry(3.2, 12, 8), m); const a = i / look.orbs.count * Math.PI * 2; o.position.set(Math.cos(a) * 38, 4 + i * 6, Math.sin(a) * 38); ring.add(o); }
    bones.Spine2.add(ring); extras.spin.push({ obj: ring, speed: 0.8 });
  }
  return { bones, extras };
}

export function tickExtras(extras, dt) { for (const s of extras.spin) s.obj.rotation[s.axis || 'y'] += dt * s.speed; }
