// Player controller: movement, crouch, sprint, vault, footsteps, animation and
// the two camera systems (first person from the eyes, third person on a spring arm).
// Body = TEMPORARY stand-in (Mixamo "X Bot"), scaled to protagonist stage-1
// height 160 cm from data/height_stages.csv. Not Derwayne's real model.
import * as THREE from 'three';
import { resolveCylinder, groundHeight, lowestCeiling, castSegment, clamp, angleDiff } from './geom.js';
import { LOUD } from './noise.js';

export const STAND_HEIGHT = 1.60;   // data/height_stages.csv PC_Derwayne stage 1
const CROUCH_HEIGHT = 1.0, RADIUS = 0.28;
const SPEED = { crouch: 1.35, walk: 2.3, run: 5.4, exhausted: 3.1 };
const STAMINA_MAX = 7;

export class Player {
  constructor(game) {
    this.g = game;
    const [x, y, z, yaw] = game.level.spawn.player;
    this.pos = new THREE.Vector3(x, y, z);
    this.vel = new THREE.Vector3();
    this.yaw = yaw; this.pitch = 0; this.bodyYaw = yaw;
    this.crouch = false; this.crouchT = 0; this.height = STAND_HEIGHT;
    this.stamina = STAMINA_MAX; this.exhausted = false; this.running = false;
    this.grounded = true; this.stepAcc = 0; this.vault = null;
    this.hiddenIn = null; this.flashlight = true; this.holding = null;
    this.view = 'third'; this.bob = 0; this.speedNow = 0;
    this.fpEye = new THREE.Vector3(); this.camPos = new THREE.Vector3(); this.armLen = 2.4;
  }

  attachModel(gltf, cloneFn) {
    const root = cloneFn(gltf.scene);
    root.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; o.frustumCulled = false;
      o.material = o.material.clone(); o.material.color = new THREE.Color(o.name === 'Mesh' ? 0x6b6f74 : 0x2a2c2f); o.material.roughness = 0.6; o.material.metalness = 0.1; } });
    this.model = root;
    this.mixer = new THREE.AnimationMixer(root);
    const clip = (n) => THREE.AnimationClip.findByName(gltf.animations, n);
    const strip = (c) => { c = c.clone(); c.tracks = c.tracks.filter((t) => !t.name.endsWith('.scale')); return c; };
    this.act = {};
    for (const n of ['idle', 'walk', 'run']) { const a = this.mixer.clipAction(strip(clip(n))); a.play(); a.setEffectiveWeight(n === 'idle' ? 1 : 0); this.act[n] = a; }
    const sneak = strip(clip('sneak_pose')); THREE.AnimationUtils.makeClipAdditive(sneak);
    this.act.sneak = this.mixer.clipAction(sneak); this.act.sneak.blendMode = THREE.AdditiveAnimationBlendMode; this.act.sneak.play(); this.act.sneak.setEffectiveWeight(0);
    this.bones = {}; root.traverse((o) => { if (o.isBone) this.bones[o.name.replace(/^mixamorig:?/, '')] = o; });
    // measure native height, scale to 1.60 m
    this.mixer.update(0); root.updateMatrixWorld(true);
    const top = new THREE.Vector3(); this.bones.HeadTop_End.getWorldPosition(top);
    root.scale.setScalar(STAND_HEIGHT / top.y);
    this.g.scene.add(root);
  }

  eyeHeight() { return this.height * 0.92; }

  update(dt, inp) {
    const g = this.g;
    if (this.hiddenIn) { this.updateHidden(dt, inp); return; }
    // look
    this.yaw -= inp.lookX; this.pitch = clamp(this.pitch - inp.lookY, -1.3, 1.25);
    // crouch toggle with headroom check
    if (inp.crouchPressed) this.crouch = !this.crouch;
    const ceil = lowestCeiling(g.level.solids, this.pos.x, this.pos.z, RADIUS, this.pos.y + 0.3);
    this.forcedCrouch = !this.crouch && this.crouchT > 0.5 && ceil - this.pos.y < STAND_HEIGHT + 0.05;
    const wantCrouch = this.crouch || this.forcedCrouch;
    this.crouchT = clamp(this.crouchT + (wantCrouch ? dt : -dt) * 5, 0, 1);
    this.height = STAND_HEIGHT + (CROUCH_HEIGHT - STAND_HEIGHT) * this.crouchT;

    if (this.vault) { this.updateVault(dt); this.updateAnim(dt, 1.6); return; }

    // movement relative to view
    let mx = inp.moveX, mz = inp.moveZ; const ml = Math.hypot(mx, mz); if (ml > 1) { mx /= ml; mz /= ml; }
    const fwd = [-Math.sin(this.yaw), -Math.cos(this.yaw)], right = [Math.cos(this.yaw), -Math.sin(this.yaw)];
    const dir = [fwd[0] * -mz + right[0] * mx, fwd[1] * -mz + right[1] * mx];
    const moving = Math.hypot(dir[0], dir[1]) > 0.05;
    this.running = inp.run && moving && !wantCrouch && !this.exhausted;
    if (this.running) { this.stamina -= dt; if (this.stamina <= 0) { this.stamina = 0; this.exhausted = true; } }
    else { this.stamina = Math.min(STAMINA_MAX, this.stamina + dt * (moving ? 0.6 : 1.2)); if (this.exhausted && this.stamina > STAMINA_MAX * 0.45) this.exhausted = false; }
    const speed = wantCrouch ? SPEED.crouch : this.running ? SPEED.run : (inp.run && this.exhausted ? SPEED.exhausted : SPEED.walk);
    const target = [dir[0] * speed, dir[1] * speed];
    const accel = moving ? 14 : 18;
    this.vel.x += (target[0] - this.vel.x) * Math.min(1, accel * dt);
    this.vel.z += (target[1] - this.vel.z) * Math.min(1, accel * dt);

    const prev = this.pos.clone();
    this.pos.x += this.vel.x * dt; this.pos.z += this.vel.z * dt;
    const skip = (b) => b.tag === 'duct' && this.height < 1.12;
    resolveCylinder(g.level.solids, this.pos, RADIUS, this.pos.y + 0.36, this.pos.y + this.height, skip);
    // ground & gravity (steps up to 0.36 m)
    const gh = groundHeight(g.level.solids, this.pos.x, this.pos.z, RADIUS, this.pos.y + 0.36);
    if (gh >= this.pos.y - 0.01) { if (!this.grounded && this.vel.y < -4) this.noise('land', LOUD.land); this.pos.y = gh; this.vel.y = 0; this.grounded = true; }
    else { this.vel.y -= 18 * dt; this.pos.y = Math.max(gh, this.pos.y + this.vel.y * dt); this.grounded = this.pos.y <= gh + 1e-4; if (this.grounded) { if (this.vel.y < -4) this.noise('land', LOUD.land); this.vel.y = 0; } }
    const moved = Math.hypot(this.pos.x - prev.x, this.pos.z - prev.z);
    this.speedNow = moved / Math.max(dt, 1e-4);

    // footsteps -> the noise contract
    if (this.grounded) {
      this.stepAcc += moved;
      const stride = wantCrouch ? 0.55 : this.running ? 1.15 : 0.72;
      if (this.stepAcc >= stride) {
        this.stepAcc -= stride;
        const kind = wantCrouch ? 'step_crouch' : this.running ? 'step_run' : 'step_walk';
        this.noise(kind, LOUD[kind]);
      }
    }
    if (inp.vaultPressed) this.tryVault(fwd);

    // body faces travel direction in third person, view direction in first person
    if (this.view === 'first') this.bodyYaw = this.yaw;
    else if (moving) this.bodyYaw += angleDiff(this.bodyYaw, Math.atan2(-dir[0], -dir[1])) * Math.min(1, dt * 10);
    this.updateAnim(dt, this.speedNow);
  }

  noise(kind, loud) { this.g.noise.emit(kind, [this.pos.x, this.pos.y + 0.05, this.pos.z], loud, 'player'); }

  tryVault(fwd) {
    const g = this.g;
    for (const b of g.level.solids) {
      if (!b.enabled || b.tag === 'door') continue;
      const top = b.max[1] - this.pos.y;
      if (top < 0.4 || top > 1.35) continue;
      // probe 0.45 / 0.8 / 1.15 m ahead at knee height
      const inFront = [0.45, 0.8, 1.15].some((k) => { const px = this.pos.x + fwd[0] * k, pz = this.pos.z + fwd[1] * k; return px >= b.min[0] - 0.05 && px <= b.max[0] + 0.05 && pz >= b.min[2] - 0.05 && pz <= b.max[2] + 0.05; });
      if (!inFront) continue;
      const near = Math.abs(fwd[0]) > Math.abs(fwd[1]) ? (fwd[0] > 0 ? b.min[0] - this.pos.x : this.pos.x - b.max[0]) : (fwd[1] > 0 ? b.min[2] - this.pos.z : this.pos.z - b.max[2]);
      // land on top, or on the far side if the object is thin
      const depth = Math.abs(fwd[0]) > Math.abs(fwd[1]) ? b.max[0] - b.min[0] : b.max[2] - b.min[2];
      const dist = Math.max(0, near) + (depth < 1.3 ? depth + 0.55 : 0.7);
      const end = new THREE.Vector3(this.pos.x + fwd[0] * dist, 0, this.pos.z + fwd[1] * dist);
      end.y = depth < 1.3 ? groundHeight(g.level.solids, end.x, end.z, RADIUS, this.pos.y + 0.3) : b.max[1];
      const head = lowestCeiling(g.level.solids, end.x, end.z, RADIUS, end.y + 0.1);
      if (head - end.y < 1.1) continue;
      const blocked = castSegment(g.level.solids, [this.pos.x, b.max[1] + 0.5, this.pos.z], [end.x, b.max[1] + 0.5, end.z]).t <= 1;
      if (blocked) continue;
      this.vault = { from: this.pos.clone(), to: end, apex: b.max[1] + 0.35, t: 0 };
      this.noise('vault', LOUD.vault);
      return true;
    }
    return false;
  }
  updateVault(dt) {
    const v = this.vault; v.t = Math.min(1, v.t + dt / 0.55);
    const t = v.t, s = t * t * (3 - 2 * t);
    this.pos.x = v.from.x + (v.to.x - v.from.x) * s; this.pos.z = v.from.z + (v.to.z - v.from.z) * s;
    const base = v.from.y + (v.to.y - v.from.y) * s;
    this.pos.y = Math.max(base, base + Math.sin(Math.PI * Math.min(1, t * 1.2)) * (v.apex - Math.max(v.from.y, v.to.y)));
    if (t >= 1) { this.pos.copy(v.to); this.vault = null; this.vel.set(0, 0, 0); }
  }

  updateHidden(dt, inp) {
    const L = this.hiddenIn;
    // inside a locker you can only peek through the slats
    this.yaw -= inp.lookX;
    const out = L.facing; // the locker door faces local -z, which is camera yaw = facing
    this.yaw = out + clamp(angleDiff(out, this.yaw), -0.6, 0.6);
    this.pitch = clamp(this.pitch - inp.lookY, -0.4, 0.4);
    this.speedNow = 0; this.vel.set(0, 0, 0);
    this.updateAnim(dt, 0);
  }

  updateAnim(dt, speed) {
    if (!this.mixer) return;
    const w = this.act;
    const walkW = clamp(speed / SPEED.walk, 0, 1) * (1 - clamp((speed - SPEED.walk) / (SPEED.run - SPEED.walk), 0, 1));
    const runW = clamp((speed - SPEED.walk) / (SPEED.run - SPEED.walk), 0, 1);
    const idleW = 1 - clamp(speed / 0.6, 0, 1);
    const sum = walkW + runW + idleW || 1;
    w.idle.setEffectiveWeight(idleW / sum); w.walk.setEffectiveWeight(walkW / sum); w.run.setEffectiveWeight(runW / sum);
    // match stride to ground speed to limit foot sliding (X Bot walk ~1.5 m/s, run ~4.2 m/s at 1.6 m)
    w.walk.timeScale = clamp(speed / 1.35, 0.6, 1.8); w.run.timeScale = clamp(speed / 4.6, 0.7, 1.4);
    w.sneak.setEffectiveWeight(this.crouchT);
    this.mixer.update(dt);
    const m = this.model;
    m.position.copy(this.pos); m.position.y -= this.crouchT * 0.12;
    m.rotation.y = this.bodyYaw + Math.PI;
    m.visible = !this.hiddenIn;
    // procedural: head and spine follow where the player looks
    const look = this.view === 'first' ? 0 : clamp(angleDiff(this.bodyYaw, this.yaw), -1.0, 1.0);
    if (this.bones.Neck) { this.bones.Neck.rotation.y += look * 0.5; this.bones.Neck.rotation.x += -this.pitch * 0.35; }
    if (this.bones.Spine2) this.bones.Spine2.rotation.x += -this.pitch * 0.2;
    // first person: hide the head so the camera never sees inside it
    const hs = this.view === 'first' ? 0.0001 : 1; if (this.bones.Head) this.bones.Head.scale.setScalar(hs);
  }

  // Camera rigs. Returns true if the third-person arm had to shorten.
  updateCamera(cam, dt, settings) {
    const g = this.g;
    if (this.speedNow > 0.3 && this.grounded) this.bob += dt * this.speedNow * 2.6; else this.bob *= 0.9;
    const bobAmt = settings.headBob * (this.view === 'first' ? 0.035 : 0.012);
    const eye = new THREE.Vector3(this.pos.x, this.pos.y + this.eyeHeight() + Math.sin(this.bob * 2) * bobAmt, this.pos.z);
    if (this.hiddenIn || this.view === 'first') {
      const f = new THREE.Vector3(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
      eye.addScaledVector(f, this.hiddenIn ? -0.05 : 0.14);
      if (this.hiddenIn) eye.y = this.pos.y + 1.55;
      cam.position.copy(eye);
      cam.rotation.set(this.pitch, this.yaw, Math.sin(this.bob) * bobAmt * 0.6, 'YXZ');
      return false;
    }
    const pivot = new THREE.Vector3(this.pos.x, this.pos.y + this.eyeHeight() * 0.96, this.pos.z);
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(this.pitch * 0.85, this.yaw, 0, 'YXZ'));
    const want = new THREE.Vector3(0.42, 0.12, 2.5).applyQuaternion(q).add(pivot);
    // spring arm: never through walls
    const hit = castSegment(g.level.solids, pivot.toArray(), want.toArray(), (b) => b.tag === 'low' && b.max[1] < pivot.y - 0.2);
    let len = 1;
    if (hit.t <= 1) len = Math.max(0, hit.t - 0.2 / pivot.distanceTo(want));
    this.armLen += (len - this.armLen) * Math.min(1, dt * (len < this.armLen ? 30 : 4));
    let pos = pivot.clone().lerp(want, Math.min(this.armLen, len));
    const inside = (c) => g.level.solids.some((b) => b.enabled && b.tag !== 'prop' && c.x > b.min[0] && c.x < b.max[0] && c.y > b.min[1] && c.y < b.max[1] && c.z > b.min[2] && c.z < b.max[2]);
    if (inside(pos)) pos = pivot.clone();
    cam.position.copy(pos);
    cam.rotation.set(this.pitch * 0.85, this.yaw, 0, 'YXZ');
    // too close: fade to first-person-like view by hiding the body
    this.model.visible = pivot.distanceTo(pos) > 0.55;
    return len < 0.98;
  }
}
