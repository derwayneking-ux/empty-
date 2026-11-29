// The Stalker ("Hollowpace" type, proposal P4 — a stand-in creature for testing).
// Body = TEMPORARY: the same X Bot rig, stretched and darkened. Not final art.
//
// HONESTY RULE (CLAUDE.md §7): the brain only ever learns about the player through
// perceive(). It never reads the player object. Every update of its memory is
// logged with the sense that caused it, so tests can prove there is no cheating.
import * as THREE from 'three';
import { resolveCylinder, clamp, angleDiff, rng } from './geom.js';
import { lineOfSight } from './nav.js';
import { audibility, HEARING_THRESHOLD, LOUD } from './noise.js';

export const PHASES = ['PATROL', 'SUSPICION', 'DETECTION', 'PURSUIT', 'ROUTE_PRESSURE', 'BREAKING_CONTACT', 'SEARCH', 'RESOLUTION', 'CATCH'];
const SPEED = { patrol: 1.35, investigate: 1.7, pursuit: 4.75, pressure: 4.2, breaking: 3.0, search: 1.6 };
const EYE = 2.15, FOV = THREE.MathUtils.degToRad(115), FOV_ALERT = THREE.MathUtils.degToRad(170), SIGHT_RANGE = 26;

export class Stalker {
  constructor(game, seed = 7) {
    this.g = game; this.r = rng(seed);
    const [x, , z] = game.level.spawn.stalker;
    this.pos = new THREE.Vector3(x, 0, z); this.yaw = 0; this.speedNow = 0;
    this.phase = 'PATROL'; this.phaseT = 0; this.awareness = 0; this.wariness = 0;
    this.mem = { lastKnown: null, lastSeenT: -99, lastHeardT: -99, lastVel: [0, 0], sawHide: null, focus: null };
    this.patrolIdx = 0; this.path = null; this.pathT = 0; this.goal = null;
    this.search = []; this.doorPause = 0; this.stepAcc = 0; this.t = 0;
    this.senseLog = []; this.percept = null; this.phaseLog = [];
    this.agitation = 0; this.squeeze = 0;
  }

  attachModel(gltf, cloneFn) {
    const root = cloneFn(gltf.scene);
    const skin = new THREE.MeshStandardMaterial({ color: 0x0d0c0c, roughness: 0.55, metalness: 0.0 });
    skin.onBeforeCompile = (sh) => {
      sh.fragmentShader = sh.fragmentShader.replace('#include <emissivemap_fragment>',
        '#include <emissivemap_fragment>\nfloat rim=pow(1.0-clamp(dot(normalize(vNormal),normalize(vViewPosition)),0.0,1.0),3.0);totalEmissiveRadiance+=vec3(0.05,0.055,0.065)*rim;');
    };
    root.traverse((o) => { if (o.isMesh) { o.material = skin; o.castShadow = true; o.frustumCulled = false; if (o.name === 'Mesh.001' || /joint/i.test(o.parent?.name || '')) o.visible = false; } });
    this.model = root; this.mixer = new THREE.AnimationMixer(root);
    const strip = (c) => { c = c.clone(); c.tracks = c.tracks.filter((t) => !t.name.endsWith('.scale')); return c; };
    const clip = (n) => strip(THREE.AnimationClip.findByName(gltf.animations, n));
    this.act = {};
    for (const n of ['idle', 'walk', 'run']) { const a = this.mixer.clipAction(clip(n)); a.play(); a.setEffectiveWeight(n === 'idle' ? 1 : 0); this.act[n] = a; }
    const hunch = clip('sneak_pose'); THREE.AnimationUtils.makeClipAdditive(hunch);
    this.act.hunch = this.mixer.clipAction(hunch); this.act.hunch.blendMode = THREE.AdditiveAnimationBlendMode; this.act.hunch.play();
    this.bones = {}; root.traverse((o) => { if (o.isBone) this.bones[o.name.replace(/^mixamorig:?/, '')] = o; });
    this.mixer.update(0); root.updateMatrixWorld(true);
    const top = new THREE.Vector3(); this.bones.HeadTop_End.getWorldPosition(top);
    const s = 2.45 / top.y; root.scale.set(s * 0.82, s * 1.0, s * 0.82); // tall and narrow
    // pale eyes
    const eyeMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.4, 2.5, 2.7), toneMapped: false });
    for (const side of [-1, 1]) { const e = new THREE.Mesh(new THREE.SphereGeometry(1.1, 8, 6), eyeMat); e.scale.set(1.4, 0.6, 0.6); e.position.set(side * 3.0, 9.0, 9.8); this.bones.Head.add(e); }
    this.g.scene.add(root);
  }

  setPhase(p, why) {
    if (p === this.phase) return;
    this.phaseLog.push({ t: +this.t.toFixed(2), from: this.phase, to: p, why });
    if (this.phaseLog.length > 80) this.phaseLog.shift();
    this.phase = p; this.phaseT = 0; this.path = null;
  }

  // ---------------- SENSES (the only door to player information) ----------------
  perceive(dt, probe, heardEvents) {
    const g = this.g, solids = g.level.solids;
    const eye = [this.pos.x, EYE, this.pos.z];
    const p = { seen: false, vis: 0, pos: null, heard: [] };
    // sight
    const target = probe.chest(), d = Math.hypot(target[0] - eye[0], target[2] - eye[2]);
    const alert = ['PURSUIT', 'ROUTE_PRESSURE', 'DETECTION'].includes(this.phase);
    const fov = alert ? FOV_ALERT : FOV;
    const ang = Math.abs(angleDiff(this.yaw, Math.atan2(-(target[0] - eye[0]), -(target[2] - eye[2]))));
    if (!probe.hidden() && d < SIGHT_RANGE && ang < fov / 2) {
      const skipOwn = (b) => b.tag === 'low' && b.max[1] < 1.0;
      const losChest = lineOfSight(solids, eye, target, skipOwn), losHead = lineOfSight(solids, eye, probe.head(), skipOwn);
      if (losChest || losHead) {
        let vis = probe.visibility(eye);
        vis *= (losChest && losHead ? 1 : 0.6) * clamp(1.25 - d / SIGHT_RANGE, 0.15, 1);
        if (alert && d < 9) vis = Math.max(vis, 0.6); // something it is chasing stays visible up close
        if (vis > 0.04) { p.seen = true; p.vis = vis; p.pos = [target[0], target[2]]; p.vel = probe.velocity(); }
      }
    }
    // hearing: the same audibility() the player's speakers use
    for (const e of heardEvents) {
      if (e.source === 'stalker') continue;
      const a = audibility(solids, e.pos, eye, e.loudness);
      if (a.level < HEARING_THRESHOLD) continue;
      // direction is accurate, distance less so behind walls
      const err = (1 - a.level) * Math.min(4, a.dist * 0.15) * (a.walls ? 1.5 : 1);
      const ox = (this.r() * 2 - 1) * err, oz = (this.r() * 2 - 1) * err;
      p.heard.push({ kind: e.kind, level: a.level, pos: [e.pos[0] + ox, e.pos[2] + oz], exact: [e.pos[0], e.pos[2]], lockerId: e.lockerId || null });
    }
    // hiding: it only knows you are in a locker if it SAW you go in
    const enteredHide = probe.justHid();
    if (enteredHide && this.mem.lastSeenT > this.t - 0.6) { this.mem.sawHide = enteredHide; this.log('sight', 'saw player enter ' + enteredHide); }
    this.percept = p;
    return p;
  }
  log(sense, what) { this.senseLog.push({ t: +this.t.toFixed(2), sense, what }); if (this.senseLog.length > 200) this.senseLog.shift(); }

  // ---------------- BRAIN ----------------
  update(dt, probe, heardEvents) {
    this.t += dt; this.phaseT += dt;
    const p = this.perceive(dt, probe, heardEvents);
    const m = this.mem;
    // memory updates ONLY from the percept
    if (p.seen) {
      m.lastKnown = p.pos.slice(); m.lastSeenT = this.t; m.lastVel = p.vel ? [p.vel[0], p.vel[1]] : [0, 0];
      this.log('sight', `vis ${p.vis.toFixed(2)}`);
      const gain = p.vis * 1.35 * (1 + this.wariness) * (this.phase === 'SEARCH' || this.phase === 'BREAKING_CONTACT' ? 2.5 : 1);
      this.awareness = clamp(this.awareness + gain * dt, 0, 1);
      const close = Math.hypot(p.pos[0] - this.pos.x, p.pos[1] - this.pos.z) < 3.2 && p.vis > 0.2;
      if (close) this.awareness = 1;
    }
    let loudest = null;
    for (const h of p.heard) {
      this.log('hearing', `${h.kind} ${h.level.toFixed(2)}`);
      if (!loudest || h.level > loudest.level) loudest = h;
      if (h.lockerId && h.level > 0.15) m.heardLocker = { id: h.lockerId, t: this.t };
    }
    if (loudest) {
      this.awareness = clamp(this.awareness + loudest.level * (0.55 + this.wariness * 0.5), 0, 1);
      m.focus = loudest.pos; m.lastHeardT = this.t;
      if (['PURSUIT', 'ROUTE_PRESSURE', 'BREAKING_CONTACT', 'SEARCH'].includes(this.phase) && loudest.level > 0.12) { m.lastKnown = loudest.pos.slice(); }
    }
    if (!p.seen && !loudest) this.awareness = clamp(this.awareness - dt * (this.phase === 'PATROL' ? 0.12 : 0.05), 0, 1);
    const seenRecently = this.t - m.lastSeenT < 0.35;

    switch (this.phase) {
      case 'PATROL': {
        const pt = this.g.level.patrol[this.patrolIdx];
        if (this.moveTo(pt, SPEED.patrol, dt) < 0.8) this.patrolIdx = (this.patrolIdx + 1) % this.g.level.patrol.length;
        if (p.seen && p.vis > 0.05) { m.focus = p.pos.slice(); this.setPhase('SUSPICION', 'glimpse'); }
        else if (loudest && loudest.level > 0.08) this.setPhase('SUSPICION', 'heard ' + loudest.kind);
        break;
      }
      case 'SUSPICION': {
        // it stops and watches. If it can see you it stands still while its certainty fills.
        if (p.seen) { m.focus = p.pos.slice(); this.face(m.focus, dt, 3); this.speedNow = 0; }
        else if (this.phaseT < 1.1 && m.focus) { this.face(m.focus, dt, 3); this.speedNow = 0; }
        else if (m.focus && this.moveTo(m.focus, SPEED.investigate, dt) < 1.0) { m.lastKnown = m.focus.slice(); this.setPhase('SEARCH', 'nothing at the noise'); this.planSearch(); }
        if (this.awareness >= 1 && seenRecently) this.setPhase('DETECTION', 'certain');
        else if (this.awareness <= 0.01 && this.phaseT > 14 && !m.sawHide) this.setPhase('RESOLUTION', 'lost interest');
        if (m.sawHide && !p.seen && this.phaseT > 1.2) { m.lastKnown = m.focus ? m.focus.slice() : m.lastKnown; this.setPhase('SEARCH', 'saw where you hid'); this.planSearch(); }
        break;
      }
      case 'DETECTION': {
        this.speedNow = 0; if (m.lastKnown) this.face(m.lastKnown, dt, 8);
        if (this.phaseT < dt * 1.5) { this.g.noise.emit('stalker_shriek', [this.pos.x, 2.2, this.pos.z], 40, 'stalker'); this.g.onScare?.('detection'); }
        if (this.phaseT > 0.85) this.setPhase(seenRecently ? 'PURSUIT' : 'BREAKING_CONTACT', seenRecently ? 'charge' : 'lost sight during detection');
        break;
      }
      case 'PURSUIT': {
        this.moveTo(m.lastKnown, SPEED.pursuit, dt, 0.3);
        if (this.tryCatch(probe)) break;
        if (this.t - m.lastSeenT > 1.1) this.setPhase('ROUTE_PRESSURE', 'line of sight broken');
        break;
      }
      case 'ROUTE_PRESSURE': {
        // a guess, not knowledge: where you were heading when it last saw you
        if (!this.pressureGoal) {
          const v = m.lastVel, k = 1.6;
          let gx = m.lastKnown[0] + v[0] * k, gz = m.lastKnown[1] + v[1] * k;
          if (this.g.nav.costAt(gx, gz) === Infinity) { gx = m.lastKnown[0]; gz = m.lastKnown[1]; }
          this.pressureGoal = [gx, gz];
        }
        const d = this.moveTo(this.pressureGoal, SPEED.pressure, dt, 0.4);
        if (this.tryCatch(probe)) { this.pressureGoal = null; break; }
        if (seenRecently) { this.pressureGoal = null; this.setPhase('PURSUIT', 'reacquired'); }
        else if (d < 1.0 || this.phaseT > 3.2) { this.pressureGoal = null; this.setPhase('BREAKING_CONTACT', 'predicted route empty'); }
        break;
      }
      case 'BREAKING_CONTACT': {
        const d = this.moveTo(m.lastKnown, SPEED.breaking, dt, 0.5);
        if (this.tryCatch(probe)) break;
        if (seenRecently && this.awareness > 0.6) this.setPhase('PURSUIT', 'reacquired');
        else if (d < 1.0 || this.phaseT > 9) { this.setPhase('SEARCH', 'at last known position'); this.planSearch(); }
        break;
      }
      case 'SEARCH': {
        if (seenRecently && this.awareness >= 1) { this.setPhase('DETECTION', 'found during search'); break; }
        const sp = this.search[0];
        if (!sp) { this.setPhase('RESOLUTION', 'search exhausted'); break; }
        if (sp.wait > 0) {
          if (this.moveTo(sp.pos, SPEED.search, dt, 0.6) < 0.9) {
            sp.wait -= dt; this.speedNow = 0; this.yaw += Math.sin(this.t * 2.1) * dt * 1.2;
            if (sp.locker && !sp.opened) { sp.opened = true; this.openLocker(sp.locker, probe); if (this.phase === 'CATCH') break; }
          }
        } else this.search.shift();
        if (this.phaseT > 22) this.setPhase('RESOLUTION', 'search timed out');
        if (this.tryCatch(probe)) break;
        break;
      }
      case 'RESOLUTION': {
        if (this.phaseT < dt * 1.5) { this.wariness = Math.min(0.6, this.wariness + 0.15); this.awareness = Math.min(this.awareness, 0.2); m.sawHide = null; m.heardLocker = null; this.patrolIdx = this.nearestPatrol(); }
        const pt = this.g.level.patrol[this.patrolIdx];
        if (p.seen && p.vis > 0.15) { m.focus = p.pos.slice(); this.setPhase('SUSPICION', 'glimpse while returning'); break; }
        if (loudest && loudest.level > 0.15) { this.setPhase('SUSPICION', 'heard while returning'); break; }
        if (this.moveTo(pt, SPEED.patrol, dt) < 1.0) this.setPhase('PATROL', 'back on route');
        break;
      }
      case 'CATCH': this.speedNow = 0; break;
    }
    this.agitation += ((['PURSUIT', 'ROUTE_PRESSURE', 'DETECTION', 'CATCH'].includes(this.phase) ? 1 : this.phase === 'PATROL' ? 0 : 0.45) - this.agitation) * Math.min(1, dt * 2);
    this.stepSounds(dt);
  }

  tryCatch(probe) {
    // it can only catch what it can currently see (or a locker it opened)
    const p = this.percept;
    if (!p.seen) return false;
    if (Math.hypot(p.pos[0] - this.pos.x, p.pos[1] - this.pos.z) < 1.15) { this.setPhase('CATCH', 'reached player'); this.g.onCaught?.(); return true; }
    return false;
  }

  planSearch() {
    const m = this.mem, lk = m.lastKnown || [this.pos.x, this.pos.z], nav = this.g.nav;
    this.search = [];
    // lockers: only ones it saw you enter, or heard rattle
    for (const L of this.g.level.lockers) {
      const near = Math.hypot(L.pos[0] - lk[0], L.pos[1] - lk[1]) < 9;
      const knows = m.sawHide === L.id || (m.heardLocker && m.heardLocker.id === L.id && this.t - m.heardLocker.t < 12);
      if (near && knows) {
        const front = [L.pos[0] - Math.sin(L.facing) * 0.95, L.pos[1] - Math.cos(L.facing) * 0.95];
        this.search.push({ pos: front, wait: 1.2, locker: L });
      }
    }
    for (let k = 0; this.search.length < 5 && k < 40; k++) {
      const a = this.r() * Math.PI * 2, d = 2 + this.r() * 6.5, x = lk[0] + Math.cos(a) * d, z = lk[1] + Math.sin(a) * d;
      if (nav.costAt(x, z) === 1 && lineOfSight(this.g.level.solids, [lk[0], 1, lk[1]], [x, 1, z])) this.search.push({ pos: [x, z], wait: 1.4 + this.r() * 1.5 });
    }
  }
  openLocker(L, probe) {
    this.g.noise.emit('locker', [L.pos[0], 1, L.pos[1]], LOUD.locker, 'stalker');
    if (probe.hidden() === L.id) { this.log('touch', 'opened ' + L.id + ' and found player'); this.setPhase('CATCH', 'found in locker'); this.g.onCaught?.(); }
    else this.log('touch', 'opened ' + L.id + ': empty');
  }
  nearestPatrol() {
    let best = 0, bd = Infinity;
    this.g.level.patrol.forEach((p, i) => { const d = Math.hypot(p[0] - this.pos.x, p[1] - this.pos.z); if (d < bd) { bd = d; best = i; } });
    return best;
  }

  // ---------------- MOVEMENT ----------------
  face(pt, dt, rate) { this.yaw += angleDiff(this.yaw, Math.atan2(-(pt[0] - this.pos.x), -(pt[1] - this.pos.z))) * Math.min(1, dt * rate); }

  moveTo(goal, speed, dt, repath = 1.0) {
    if (!goal) { this.speedNow = 0; return 0; }
    const g = this.g, d = Math.hypot(goal[0] - this.pos.x, goal[1] - this.pos.z);
    this.pathT -= dt;
    const goalMoved = !this.goal || Math.hypot(this.goal[0] - goal[0], this.goal[1] - goal[1]) > 0.75;
    if (!this.path || (this.pathT <= 0 && goalMoved) || this.pathT < -3) {
      this.path = g.nav.find(this.pos.x, this.pos.z, goal[0], goal[1]) || [goal];
      this.goal = goal.slice(); this.pathT = repath;
    }
    // open a closed door in the way (makes noise; the player hears it too)
    if (this.doorPause > 0) { this.doorPause -= dt; this.speedNow = 0; return d; }
    for (const door of g.doors) {
      if (door.target > 0.5) continue;
      const s = door.solid, cx = (s.min[0] + s.max[0]) / 2, cz = (s.min[2] + s.max[2]) / 2;
      if (Math.hypot(cx - this.pos.x, cz - this.pos.z) < 1.4) { g.setDoor(door, true, 'stalker', this.phase === 'PURSUIT' ? 'door_slam' : 'door_open'); this.doorPause = this.phase === 'PURSUIT' ? 0.25 : 0.7; return d; }
    }
    let wp = this.path[0];
    while (wp && Math.hypot(wp[0] - this.pos.x, wp[1] - this.pos.z) < 0.45 && this.path.length > 1) { this.path.shift(); wp = this.path[0]; }
    if (!wp) { this.speedNow = 0; return d; }
    const dx = wp[0] - this.pos.x, dz = wp[1] - this.pos.z, dl = Math.hypot(dx, dz);
    const want = Math.atan2(-dx, -dz);
    this.yaw += angleDiff(this.yaw, want) * Math.min(1, dt * 6);
    const facingErr = Math.abs(angleDiff(this.yaw, want));
    this.squeeze = g.nav.costAt(this.pos.x, this.pos.z) > 1 ? 1 : Math.max(0, this.squeeze - dt * 2);
    const sp = speed * (facingErr > 1.2 ? 0.25 : 1) * (this.squeeze ? 0.35 : 1);
    const step = Math.min(dl, sp * dt);
    const before = this.pos.clone();
    if (dl > 1e-3) { this.pos.x += dx / dl * step; this.pos.z += dz / dl * step; }
    resolveCylinder(g.level.solids, this.pos, 0.34, 0.3, 1.0, (b) => b.tag === 'duct');
    this.speedNow = Math.hypot(this.pos.x - before.x, this.pos.z - before.z) / Math.max(dt, 1e-4);
    return d;
  }

  stepSounds(dt) {
    this.stepAcc += this.speedNow * dt;
    const stride = this.speedNow > 3 ? 1.9 : 1.35;
    if (this.stepAcc > stride) { this.stepAcc = 0; this.g.noise.emit('stalker_step', [this.pos.x, 0.1, this.pos.z], this.speedNow > 3 ? 22 : 12, 'stalker'); }
    if (this.phase === 'SEARCH' && this.r() < dt * 0.4) this.g.noise.emit('stalker_click', [this.pos.x, 2.1, this.pos.z], 14, 'stalker');
  }

  animate(dt) {
    if (!this.mixer) return;
    const s = this.speedNow, a = this.act;
    const runW = clamp((s - 2.2) / 2.0, 0, 1), walkW = clamp(s / 1.2, 0, 1) * (1 - runW), idleW = 1 - clamp(s / 0.5, 0, 1);
    const sum = runW + walkW + idleW || 1;
    a.idle.setEffectiveWeight(idleW / sum); a.walk.setEffectiveWeight(walkW / sum); a.run.setEffectiveWeight(runW / sum);
    a.walk.timeScale = clamp(s / 1.9, 0.4, 1.5) * 0.85; a.run.timeScale = clamp(s / 5.5, 0.6, 1.3);
    a.hunch.setEffectiveWeight(clamp((this.phase === 'SEARCH' || this.phase === 'SUSPICION' ? 0.8 : 0.35) + this.squeeze * 0.6, 0, 1));
    this.mixer.update(dt);
    const m = this.model; m.position.copy(this.pos); m.rotation.y = this.yaw + Math.PI;
    // wrongness: the head twitches and tilts while it listens
    const b = this.bones;
    if (b.Head) {
      const tw = (this.phase === 'SUSPICION' || this.phase === 'SEARCH') ? 1 : 0.3;
      b.Head.rotation.z += Math.sin(this.t * 1.3) * 0.25 * tw + (Math.sin(this.t * 23) > 0.97 ? 0.4 : 0) * tw;
      b.Head.rotation.y += Math.sin(this.t * 0.7) * 0.2 * tw;
    }
    // emaciated, too-long limbs (bone scale is inherited, so each value is relative to its parent)
    const S = (n, x, y, z) => { if (b[n]) b[n].scale.set(x, y, z); };
    S('Spine', 0.82, 1.05, 0.8); S('Spine2', 1.05, 1.0, 1.1); S('Neck', 0.8, 1.45, 0.8); S('Head', 1.05, 1.0, 1.0);
    for (const sd of ['Left', 'Right']) { S(sd + 'Arm', 0.72, 1.12, 0.72); S(sd + 'ForeArm', 0.9, 1.3, 0.9); S(sd + 'Hand', 1.25, 1.5, 1.1); S(sd + 'UpLeg', 0.74, 1.08, 0.74); S(sd + 'Leg', 0.92, 1.12, 0.92); }
  }

  serialize() {
    return { phase: this.phase, phaseT: this.phaseT, pos: [this.pos.x, this.pos.z], yaw: this.yaw, awareness: this.awareness, wariness: this.wariness,
      mem: JSON.parse(JSON.stringify({ ...this.mem, sawHide: this.mem.sawHide })), patrolIdx: this.patrolIdx, search: this.search.map((s) => ({ pos: s.pos, wait: s.wait, locker: s.locker ? s.locker.id : null, opened: !!s.opened })), t: this.t };
  }
  restore(o) {
    this.phase = o.phase === 'CATCH' ? 'RESOLUTION' : o.phase; this.phaseT = o.phaseT; this.pos.set(o.pos[0], 0, o.pos[1]); this.yaw = o.yaw;
    this.awareness = o.awareness; this.wariness = o.wariness; this.mem = o.mem; this.patrolIdx = o.patrolIdx; this.t = o.t;
    this.search = (o.search || []).map((s) => ({ ...s, locker: s.locker ? this.g.level.lockers.find((l) => l.id === s.locker) : null }));
    this.path = null; this.pressureGoal = null;
  }
}
