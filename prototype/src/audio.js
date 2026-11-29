// Procedural WebAudio. No recorded samples: every sound is synthesised, so there
// are no licence questions. TEMPORARY: a real sound designer replaces all of it.
// Positional sounds use HRTF panning; gain comes from the noise contract
// (noise.js audibility), and walls also darken the sound with a low-pass.

export class Audio {
  constructor() { this.ctx = null; this.ready = false; this.master = null; this.muted = false; }

  init() {
    if (this.ready) return true;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AC();
    } catch { return false; }
    const c = this.ctx;
    this.master = c.createGain(); this.master.gain.value = 0.9;
    const comp = c.createDynamicsCompressor(); comp.threshold.value = -18; comp.ratio.value = 4;
    this.master.connect(comp); comp.connect(c.destination);
    // shared noise buffer
    const len = c.sampleRate * 2, buf = c.createBuffer(1, len, c.sampleRate), d = buf.getChannelData(0);
    let b = 0; for (let i = 0; i < len; i++) { const w = Math.random() * 2 - 1; b = 0.97 * b + 0.03 * w; d[i] = w * 0.6 + b * 2.5; }
    this.noise = buf;
    // a simple room reverb (generated impulse)
    this.verb = c.createConvolver();
    const il = c.sampleRate * 2.2, ir = c.createBuffer(2, il, c.sampleRate);
    for (let ch = 0; ch < 2; ch++) { const x = ir.getChannelData(ch); for (let i = 0; i < il; i++) x[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / il, 3.2); }
    this.verb.buffer = ir; this.verbGain = c.createGain(); this.verbGain.gain.value = 0.35;
    this.verb.connect(this.verbGain); this.verbGain.connect(this.master);
    this.buildAmbience(); this.buildStalkerVoice(); this.buildHeart();
    this.ready = true;
    return true;
  }
  resume() { if (this.ctx && this.ctx.state === 'suspended') this.ctx.resume(); }
  setVolume(v) { if (this.master) this.master.gain.value = v; }

  setListener(pos, yaw) {
    if (!this.ready) return;
    const L = this.ctx.listener, t = this.ctx.currentTime;
    const fx = -Math.sin(yaw), fz = -Math.cos(yaw);
    if (L.positionX) {
      L.positionX.setTargetAtTime(pos[0], t, 0.02); L.positionY.setTargetAtTime(pos[1], t, 0.02); L.positionZ.setTargetAtTime(pos[2], t, 0.02);
      L.forwardX.setTargetAtTime(fx, t, 0.02); L.forwardY.setTargetAtTime(0, t, 0.02); L.forwardZ.setTargetAtTime(fz, t, 0.02);
      L.upX.value = 0; L.upY.value = 1; L.upZ.value = 0;
    } else { L.setPosition(pos[0], pos[1], pos[2]); L.setOrientation(fx, 0, fz, 0, 1, 0); }
  }

  panner(pos) {
    const p = this.ctx.createPanner();
    p.panningModel = 'HRTF'; p.distanceModel = 'linear'; p.refDistance = 1; p.maxDistance = 1000; p.rolloffFactor = 0;
    if (p.positionX) { p.positionX.value = pos[0]; p.positionY.value = pos[1]; p.positionZ.value = pos[2]; } else p.setPosition(...pos);
    return p;
  }

  // One-shot sound at a position. gain from the noise contract; walls -> darker.
  play(kind, pos, gain, walls = 0) {
    if (!this.ready || gain <= 0.001) return;
    const c = this.ctx, t = c.currentTime + 0.005;
    const out = c.createGain(); out.gain.value = Math.min(1.4, gain * 1.4);
    const lp = c.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 18000 * Math.pow(0.22, walls) + 300;
    const pan = this.panner(pos);
    out.connect(lp); lp.connect(pan); pan.connect(this.master);
    const send = c.createGain(); send.gain.value = 0.5; lp.connect(send); send.connect(this.verb);
    const burst = (f, q, dur, vol, type = 'bandpass', delay = 0) => {
      const s = c.createBufferSource(); s.buffer = this.noise; s.playbackRate.value = 0.8 + Math.random() * 0.4;
      const bp = c.createBiquadFilter(); bp.type = type; bp.frequency.value = f; bp.Q.value = q;
      const g = c.createGain(); g.gain.setValueAtTime(0, t + delay); g.gain.linearRampToValueAtTime(vol, t + delay + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, t + delay + dur);
      s.connect(bp); bp.connect(g); g.connect(out); s.start(t + delay, Math.random()); s.stop(t + delay + dur + 0.05);
    };
    const tone = (f0, f1, dur, vol, type = 'sine', delay = 0) => {
      const o = c.createOscillator(); o.type = type; o.frequency.setValueAtTime(f0, t + delay); o.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t + delay + dur);
      const g = c.createGain(); g.gain.setValueAtTime(0, t + delay); g.gain.linearRampToValueAtTime(vol, t + delay + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + delay + dur);
      o.connect(g); g.connect(out); o.start(t + delay); o.stop(t + delay + dur + 0.05);
    };
    switch (kind) {
      case 'step_crouch': burst(900, 1.2, 0.06, 0.25); break;
      case 'step_walk': burst(700 + Math.random() * 300, 1.4, 0.09, 0.55); tone(90, 50, 0.07, 0.25); break;
      case 'step_run': burst(800 + Math.random() * 400, 1.1, 0.12, 0.9); tone(110, 45, 0.1, 0.5); break;
      case 'step_grit': burst(2400, 0.9, 0.12, 0.5); burst(600, 1, 0.1, 0.5); break;
      case 'land': tone(120, 40, 0.18, 0.9); burst(500, 0.8, 0.2, 0.8); break;
      case 'door_open': tone(420, 610, 0.55, 0.12, 'sawtooth'); tone(300, 420, 0.6, 0.1, 'triangle', 0.05); burst(1800, 4, 0.5, 0.15); break;
      case 'door_close': tone(140, 60, 0.25, 0.7); burst(400, 1, 0.25, 0.8); break;
      case 'door_slam': tone(160, 40, 0.5, 1); burst(300, 0.7, 0.5, 1); break;
      case 'switch': tone(90, 30, 0.6, 1); burst(200, 0.6, 0.5, 1); tone(1300, 1250, 1.8, 0.12, 'triangle', 0.05); tone(60, 60, 2.5, 0.3, 'sawtooth', 0.3); break;
      case 'gate': for (let k = 0; k < 6; k++) burst(250 + k * 40, 2, 0.35, 0.7, 'bandpass', k * 0.28); tone(70, 55, 2.2, 0.5, 'sawtooth'); break;
      case 'bottle_break': for (let k = 0; k < 7; k++) burst(3000 + Math.random() * 5000, 6, 0.15 + Math.random() * 0.2, 0.6, 'bandpass', Math.random() * 0.06); break;
      case 'bottle_bounce': tone(1700, 1650, 0.15, 0.25, 'triangle'); break;
      case 'barrel_bump': tone(180, 140, 0.4, 0.5, 'triangle'); burst(600, 3, 0.2, 0.3); break;
      case 'barrel_hit': tone(160, 120, 0.9, 0.9, 'triangle'); tone(410, 390, 0.7, 0.25, 'sine'); burst(500, 2, 0.4, 0.6); break;
      case 'locker': tone(300, 220, 0.3, 0.3, 'square'); burst(1200, 3, 0.2, 0.4); break;
      case 'vault': burst(500, 1, 0.15, 0.6); tone(90, 50, 0.12, 0.4); break;
      case 'pickup': burst(2500, 5, 0.08, 0.3); break;
      case 'stalker_step': tone(70, 35, 0.22, 0.9); burst(260, 1, 0.18, 0.7); break;
      case 'stalker_shriek':
        for (const f of [310, 333, 466, 620]) tone(f, f * 0.55, 1.6, 0.25, 'sawtooth');
        burst(1400, 1.5, 1.4, 0.6); break;
      case 'stalker_click': for (let k = 0; k < 4; k++) burst(3500, 12, 0.03, 0.5, 'bandpass', k * 0.09); break;
      case 'catch': for (const f of [180, 190, 260]) tone(f, 40, 1.4, 0.5, 'sawtooth'); burst(300, 0.6, 1.2, 1); break;
      default: burst(800, 1, 0.1, 0.4);
    }
  }

  buildAmbience() {
    const c = this.ctx;
    this.amb = c.createGain(); this.amb.gain.value = 0.0; this.amb.connect(this.master);
    for (const f of [41.2, 41.7, 61.8]) {
      const o = c.createOscillator(); o.frequency.value = f; const g = c.createGain(); g.gain.value = 0.05; o.connect(g); g.connect(this.amb); o.start();
    }
    const n = c.createBufferSource(); n.buffer = this.noise; n.loop = true;
    const lp = c.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 220;
    this.windGain = c.createGain(); this.windGain.gain.value = 0;
    this.roomGain = c.createGain(); this.roomGain.gain.value = 0.25;
    n.connect(lp); lp.connect(this.roomGain); this.roomGain.connect(this.amb);
    const n2 = c.createBufferSource(); n2.buffer = this.noise; n2.loop = true;
    const bp = c.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = 500; bp.Q.value = 0.6; this.windBP = bp;
    n2.connect(bp); bp.connect(this.windGain); this.windGain.connect(this.amb);
    n.start(); n2.start();
    // fluorescent hum (made louder near a working fixture)
    const hum = c.createOscillator(); hum.type = 'sawtooth'; hum.frequency.value = 120;
    const hbp = c.createBiquadFilter(); hbp.type = 'bandpass'; hbp.frequency.value = 240; hbp.Q.value = 8;
    this.humGain = c.createGain(); this.humGain.gain.value = 0;
    hum.connect(hbp); hbp.connect(this.humGain); this.humGain.connect(this.amb); hum.start();
  }

  buildStalkerVoice() {
    const c = this.ctx;
    const n = c.createBufferSource(); n.buffer = this.noise; n.loop = true;
    const bp = c.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = 380; bp.Q.value = 2.5;
    this.breathEnv = c.createGain(); this.breathEnv.gain.value = 0;
    const growl = c.createOscillator(); growl.type = 'sawtooth'; growl.frequency.value = 46;
    const gl = c.createBiquadFilter(); gl.type = 'lowpass'; gl.frequency.value = 160;
    this.growlEnv = c.createGain(); this.growlEnv.gain.value = 0;
    this.voiceLP = c.createBiquadFilter(); this.voiceLP.type = 'lowpass'; this.voiceLP.frequency.value = 6000;
    this.voiceGain = c.createGain(); this.voiceGain.gain.value = 0;
    this.voicePan = this.panner([0, 0, 0]);
    n.connect(bp); bp.connect(this.breathEnv); this.breathEnv.connect(this.voiceLP);
    growl.connect(gl); gl.connect(this.growlEnv); this.growlEnv.connect(this.voiceLP);
    this.voiceLP.connect(this.voiceGain); this.voiceGain.connect(this.voicePan); this.voicePan.connect(this.master);
    n.start(); growl.start();
    this.breathPhase = 0;
  }

  buildHeart() {
    this.heartT = 0; this.heartLevel = 0;
  }

  // Per frame continuous sounds.
  update(dt, s) {
    if (!this.ready) return;
    const c = this.ctx, t = c.currentTime;
    this.amb.gain.setTargetAtTime(s.ambience, t, 0.5);
    this.roomGain.gain.setTargetAtTime(s.outdoors ? 0.05 : 0.28, t, 0.8);
    const gust = 0.12 + 0.1 * Math.sin(t * 0.37) + 0.06 * Math.sin(t * 1.3);
    this.windGain.gain.setTargetAtTime(s.outdoors ? gust : 0.015, t, 0.8);
    this.windBP.frequency.setTargetAtTime(380 + 200 * Math.sin(t * 0.21), t, 0.5);
    this.humGain.gain.setTargetAtTime(s.hum * 0.05, t, 0.2);
    // stalker breathing: positional, gain from the noise contract
    const p = s.stalkerPos;
    if (this.voicePan.positionX) { this.voicePan.positionX.setTargetAtTime(p[0], t, 0.05); this.voicePan.positionY.setTargetAtTime(p[1], t, 0.05); this.voicePan.positionZ.setTargetAtTime(p[2], t, 0.05); }
    this.voiceGain.gain.setTargetAtTime(s.stalkerGain, t, 0.1);
    this.voiceLP.frequency.setTargetAtTime(6000 * Math.pow(0.2, s.stalkerWalls) + 200, t, 0.1);
    this.breathPhase += dt * (s.stalkerAgitation > 0.5 ? 1.9 : 0.55);
    const br = Math.max(0, Math.sin(this.breathPhase * Math.PI * 2));
    this.breathEnv.gain.setTargetAtTime(0.5 * br * br, t, 0.05);
    this.growlEnv.gain.setTargetAtTime(0.12 + 0.35 * s.stalkerAgitation, t, 0.2);
    // heartbeat when the player is in danger (non-positional)
    this.heartLevel += (s.danger - this.heartLevel) * Math.min(1, dt * 2);
    if (this.heartLevel > 0.08) {
      this.heartT -= dt;
      if (this.heartT <= 0) {
        this.heartT = 1.05 - 0.55 * this.heartLevel;
        const o = c.createOscillator(), g = c.createGain(); o.frequency.value = 52;
        g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.35 * this.heartLevel, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
        g.gain.setValueAtTime(0, t + 0.24); g.gain.linearRampToValueAtTime(0.25 * this.heartLevel, t + 0.26); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.42);
        o.connect(g); g.connect(this.master); o.start(t); o.stop(t + 0.5);
      }
    }
  }
}
