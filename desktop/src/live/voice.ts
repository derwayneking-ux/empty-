// Hands-free voice for the Live HUD.
// Listener: keeps the microphone open while hands-free is on, detects speech by loudness, records each
// utterance and hands it over as audio. Nothing is recorded while the level stays at the noise floor.
// Speaker: says replies with Fish Audio when it is set up, otherwise with the computer's built-in voice.

import { api } from "../api";

export interface ListenerEvents {
  onLevel: (level: number, db: number) => void;
  onUtterance: (audio: Blob) => void;
  onState: (state: "idle" | "listening" | "hearing") => void;
  onError: (message: string) => void;
  /** Called when the person talks loudly over Atlas while it speaks (barge-in). */
  onBargeIn?: () => void;
}

// Why it is built this way (each point fixes a way hands-free used to stop working):
// - The microphone is read on the audio thread (an AudioWorklet), not with requestAnimationFrame. Animation frames
//   stop when the window is minimised, hidden in the tray or behind other windows, so Atlas used to go deaf exactly
//   when you weren't looking at it.
// - The audio context is resumed whenever it is suspended (Windows can start it suspended until a click).
// - Each utterance is recorded from the raw audio with half a second from just before the voice started, so the
//   first word isn't cut off, and sent as a 16 kHz WAV file (small and accepted by every speech-to-text model).
// - Muting while Atlas speaks is counted, so one line finishing can't unmute the microphone while another is still
//   playing (Atlas used to hear itself and answer its own voice).
// - If the microphone disappears (unplugged headset, sleep, another app took it), it reconnects by itself.

const WORKLET = `class AtlasTap extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Float32Array(1024); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) { this.buf[this.n++] = ch[i]; if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice(0)); this.n = 0; } }
    return true;
  }
}
registerProcessor("atlas-tap", AtlasTap);`;

const PRE_ROLL_S = 0.5;
const MAX_UTTERANCE_S = 30;

/** 16-bit mono WAV at 16 kHz from float samples at `rate`. */
export function encodeWav(chunks: Float32Array[], rate: number, target = 16000): Blob {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const ratio = rate / target;
  const outLen = Math.max(0, Math.floor(total / ratio));
  const pcm = new Int16Array(outLen);
  let ci = 0, off = 0, consumed = 0;
  for (let i = 0; i < outLen; i++) {
    // average the source samples that fall into this output sample (a simple low-pass before down-sampling)
    const until = Math.floor((i + 1) * ratio);
    let sum = 0, n = 0;
    while (consumed < until && ci < chunks.length) {
      sum += chunks[ci][off++];
      n++;
      consumed++;
      if (off >= chunks[ci].length) { ci++; off = 0; }
    }
    const v = n ? sum / n : 0;
    pcm[i] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
  }
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const dv = new DataView(buf);
  const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF"); dv.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, target, true);
  dv.setUint32(28, target * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); str(36, "data");
  dv.setUint32(40, pcm.length * 2, true);
  new Int16Array(buf, 44).set(pcm);
  return new Blob([buf], { type: "audio/wav" });
}

/** Voice activity detection on loudness, with a slowly tracked noise floor. Pure, so it can be tested. */
export class Vad {
  floor = 0.004;
  speaking = false;
  private speechAt = 0;
  private lastLoud = 0;
  private quietSince = 0;
  private overSince = 0;
  /** Feed one block. Returns "start", "end" (with whether it was long enough to send), "barge" or null. */
  step(rms: number, now: number, muted: boolean, bargeIn: boolean): { ev: "start" | "barge" } | { ev: "end"; send: boolean } | null {
    if (muted) {
      if (this.speaking) {
        this.speaking = false;
        this.quietSince = 0;
        return { ev: "end", send: false };
      }
      if (bargeIn && rms > Math.max(0.06, this.floor * 8)) {
        if (!this.overSince) this.overSince = now;
        if (now - this.overSince > 280) {
          this.overSince = 0;
          this.speaking = true;
          this.speechAt = this.lastLoud = now;
          return { ev: "barge" };
        }
      } else this.overSince = 0;
      return null;
    }
    if (!this.speaking) this.floor = this.floor * 0.995 + Math.min(rms, 0.05) * 0.005;
    const loud = rms > Math.max(0.012, this.floor * 3.2);
    if (loud) {
      this.quietSince = 0;
      this.lastLoud = now;
      if (!this.speaking) {
        this.speaking = true;
        this.speechAt = now;
        return { ev: "start" };
      }
    } else if (this.speaking) {
      if (!this.quietSince) this.quietSince = now;
      if (now - this.quietSince > 900) {
        this.speaking = false;
        this.quietSince = 0;
        // send only real speech: at least 0.4 s of voice, not a click or a cough followed by silence
        return { ev: "end", send: this.lastLoud - this.speechAt >= 400 };
      }
    }
    if (this.speaking && now - this.speechAt > MAX_UTTERANCE_S * 1000) {
      this.speaking = false;
      return { ev: "end", send: true };
    }
    return null;
  }
}

export class HandsFree {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private node: AudioNode | null = null;
  private vad = new Vad();
  private pre: Float32Array[] = [];
  private preLen = 0;
  private rec: Float32Array[] | null = null;
  private holds = 0;
  private explicitMute = false;
  private unmuteTimer = 0;
  private wanted = false;
  private retries = 0;
  private retryTimer = 0;
  private lastLevel = 0;
  private wake = () => this.ctx?.state === "suspended" && this.ctx.resume().catch(() => {});
  /** Let the person interrupt by speaking up while Atlas talks. Needs clearly louder speech than the speaker echo. */
  bargeIn = true;

  constructor(private ev: ListenerEvents) {}

  get active() {
    return this.stream !== null;
  }

  /** Mute (true) or unmute (false) directly. Prefer hold()/release() while speaking. */
  get muted() {
    return this.explicitMute || this.holds > 0;
  }
  set muted(v: boolean) {
    this.explicitMute = v;
  }

  /** Atlas starts speaking: the microphone ignores everything (except a clear barge-in) until every hold is released. */
  hold() {
    this.holds++;
    window.clearTimeout(this.unmuteTimer);
    this.unmuteTimer = 0;
    this.explicitMute = false;
  }

  /** Atlas finished a line. Listening resumes `delay` ms after the last hold ends, so the room goes quiet first. */
  release(delay = 450) {
    if (this.holds === 0) return;
    if (this.holds > 1) {
      this.holds--;
      return;
    }
    window.clearTimeout(this.unmuteTimer);
    this.unmuteTimer = window.setTimeout(() => {
      this.holds = 0;
      this.unmuteTimer = 0;
    }, delay);
  }

  async start(): Promise<void> {
    this.wanted = true;
    if (this.stream) return;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) {
      this.stream = null;
      this.retryLater(`Microphone unavailable: ${(e as Error).message}`);
      return;
    }
    if (!this.wanted) return this.teardown();
    this.stream.getAudioTracks().forEach((t) => (t.onended = () => this.wanted && this.restart("The microphone was disconnected; reconnecting.")));
    try {
      this.ctx = new AudioContext();
      this.ctx.onstatechange = () => this.ctx?.state === "suspended" && this.wanted && this.ctx.resume().catch(() => {});
      await this.ctx.resume().catch(() => {});
      const src = this.ctx.createMediaStreamSource(this.stream);
      this.node = await this.tap(this.ctx, (block) => this.onBlock(block));
      src.connect(this.node);
      // keep the graph pulled without making any sound
      const sink = this.ctx.createGain();
      sink.gain.value = 0;
      this.node.connect(sink).connect(this.ctx.destination);
    } catch (e) {
      this.teardown();
      this.retryLater(`Couldn't start listening: ${(e as Error).message}`);
      return;
    }
    window.addEventListener("pointerdown", this.wake);
    window.addEventListener("keydown", this.wake);
    document.addEventListener("visibilitychange", this.wake);
    this.retries = 0;
    this.ev.onState("listening");
  }

  private async tap(ctx: AudioContext, on: (b: Float32Array) => void): Promise<AudioNode> {
    if (ctx.audioWorklet && typeof AudioWorkletNode !== "undefined") {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
        const n = new AudioWorkletNode(ctx, "atlas-tap", { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1 });
        n.port.onmessage = (m) => on(m.data as Float32Array);
        return n;
      } catch {
        /* fall through to the older processor */
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    const sp = ctx.createScriptProcessor(1024, 1, 1);
    sp.onaudioprocess = (e) => on(new Float32Array(e.inputBuffer.getChannelData(0)));
    return sp;
  }

  private onBlock(block: Float32Array) {
    const rate = this.ctx?.sampleRate ?? 48000;
    let sum = 0;
    for (let i = 0; i < block.length; i++) sum += block[i] * block[i];
    const rms = Math.sqrt(sum / block.length);
    const now = performance.now();
    if (now - this.lastLevel > 33) {
      this.lastLevel = now;
      this.ev.onLevel(Math.min(1, rms * 8), rms > 0 ? 20 * Math.log10(rms) : -100);
    }
    if (this.rec) this.rec.push(block);
    else {
      this.pre.push(block);
      this.preLen += block.length;
      while (this.pre.length && this.preLen - this.pre[0].length > rate * PRE_ROLL_S) this.preLen -= this.pre.shift()!.length;
    }
    const r = this.vad.step(rms, now, this.muted, this.bargeIn && !!this.ev.onBargeIn);
    if (!r) return;
    if (r.ev === "start" || r.ev === "barge") {
      if (r.ev === "barge") {
        this.holds = 0;
        this.explicitMute = false;
        window.clearTimeout(this.unmuteTimer);
        this.ev.onBargeIn?.();
      }
      this.rec = [...this.pre];
      this.pre = [];
      this.preLen = 0;
      this.ev.onState("hearing");
    } else {
      const chunks = this.rec ?? [];
      this.rec = null;
      this.ev.onState("listening");
      if (r.ev === "end" && r.send && chunks.length) this.ev.onUtterance(encodeWav(chunks, rate));
    }
  }

  private retryLater(message: string) {
    this.retries++;
    this.ev.onError(this.retries > 1 ? `${message} Trying again in a few seconds.` : message);
    this.ev.onState("idle");
    if (!this.wanted || this.retries > 20) return;
    window.clearTimeout(this.retryTimer);
    this.retryTimer = window.setTimeout(() => this.wanted && this.start(), Math.min(30000, 2000 * this.retries));
  }

  private restart(message: string) {
    this.teardown();
    this.retryLater(message);
  }

  private teardown() {
    window.removeEventListener("pointerdown", this.wake);
    window.removeEventListener("keydown", this.wake);
    document.removeEventListener("visibilitychange", this.wake);
    this.rec = null;
    this.pre = [];
    this.preLen = 0;
    this.vad = new Vad();
    if (this.node && "port" in this.node) (this.node as AudioWorkletNode).port.onmessage = null;
    this.node?.disconnect();
    this.node = null;
    this.stream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    this.stream = null;
    this.ctx?.close().catch(() => {});
    this.ctx = null;
  }

  stop() {
    this.wanted = false;
    window.clearTimeout(this.retryTimer);
    window.clearTimeout(this.unmuteTimer);
    this.holds = 0;
    this.teardown();
    this.ev.onLevel(0, -100);
    this.ev.onState("idle");
  }
}

// ONE voice at a time. The quick "On it" and the streamed answer used to start together: the browser's speech engine
// cut the first line off mid-word (speechSynthesis.cancel()) and, with Fish Audio, two clips played over each other.
// That was the "acknowledges, then glitches" the person heard (26 Nov). Lines now wait their turn; stopSpeaking()
// (barge-in, "stop") drops everything queued.
let turn: Promise<unknown> = Promise.resolve();
let generation = 0;

/** Gives up on `p` after `ms`: a voice fetch or a sound that never finishes must not hold up everything after it. */
export function withTimeout<T>(p: Promise<T>, ms: number, fallback: T): Promise<T> {
  return new Promise<T>((resolve) => {
    const t = setTimeout(() => resolve(fallback), ms);
    p.then(
      (v) => {
        clearTimeout(t);
        resolve(v);
      },
      () => {
        clearTimeout(t);
        resolve(fallback);
      },
    );
  });
}

const LINE_CAP_MS = 120_000; // no single line may hold the voice longer than this

function exclusive<T>(job: () => Promise<T>, skipped: T): Promise<T> {
  const mine = generation;
  // Every line is capped, so one stuck sound can never silence Atlas (and keep the microphone muted) for good.
  const next = turn.then(() => (mine === generation ? withTimeout(job(), LINE_CAP_MS, skipped) : skipped));
  turn = next.catch(() => undefined);
  return next;
}

/** Say a line. Resolves when speaking ends. `onLevel` drives the orb while the voice plays. */
export function say(text: string, opts: { fish: boolean; onLevel?: (l: number) => void; voiceName?: string }): Promise<"fish" | "system" | "none"> {
  return exclusive(() => sayNow(text, opts), "none");
}

async function sayNow(text: string, opts: { fish: boolean; onLevel?: (l: number) => void; voiceName?: string }): Promise<"fish" | "system" | "none"> {
  const line = text.trim();
  if (!line) return "none";
  if (opts.fish) {
    try {
      const blob = await withTimeout<Blob | null>(api.tts(line.slice(0, 1500)), TTS_WAIT_MS, null);
      if (blob) {
        await playNow(blob, opts.onLevel);
        return "fish";
      }
    } catch {
      /* fall back to the built-in voice */
    }
  }
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return "none";
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(line);
    const voices = window.speechSynthesis.getVoices();
    const pick =
      voices.find((v) => opts.voiceName && v.name === opts.voiceName) ??
      voices.find((v) => /en-GB/i.test(v.lang) && /male|ryan|george|guy|daniel/i.test(v.name)) ??
      voices.find((v) => /^en/i.test(v.lang) && /natural|online/i.test(v.name)) ??
      voices.find((v) => /^en/i.test(v.lang));
    if (pick) u.voice = pick;
    u.rate = 1.03;
    let pulse = 0;
    const timer = window.setInterval(() => opts.onLevel?.(0.25 + 0.35 * Math.abs(Math.sin((pulse += 0.7)))), 80);
    u.onboundary = () => opts.onLevel?.(0.8);
    let finished = false;
    const done = () => {
      if (finished) return;
      finished = true;
      window.clearInterval(timer);
      opts.onLevel?.(0);
      resolve("system");
    };
    u.onend = done;
    u.onerror = done;
    window.setTimeout(done, Math.max(4000, line.length * 95)); // some systems never report the end
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  });
}

export function stopSpeaking() {
  generation++; // lines still waiting their turn are dropped
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
  current?.pause();
}

let current: HTMLAudioElement | null = null;
/** How long to wait for Fish Audio before saying the line in the built-in voice instead. */
export const TTS_WAIT_MS = 12_000;

export function playWithLevel(blob: Blob, onLevel?: (l: number) => void): Promise<void> {
  return exclusive(() => playNow(blob, onLevel), undefined);
}

async function playNow(blob: Blob, onLevel?: (l: number) => void): Promise<void> {
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  current = audio;
  let ctx: AudioContext | null = null;
  let raf = 0;
  try {
    ctx = new AudioContext();
    const an = ctx.createAnalyser();
    an.fftSize = 512;
    const src = ctx.createMediaElementSource(audio);
    src.connect(an);
    an.connect(ctx.destination);
    const buf = new Uint8Array(an.frequencyBinCount);
    const loop = () => {
      an.getByteFrequencyData(buf);
      let s = 0;
      for (let i = 0; i < 64; i++) s += buf[i];
      onLevel?.(Math.min(1, s / 64 / 160));
      raf = requestAnimationFrame(loop);
    };
    loop();
  } catch {
    /* level meter is optional */
  }
  try {
    await new Promise<void>((resolve, reject) => {
      audio.onended = () => resolve();
      audio.onpause = () => resolve();
      // Some sounds never report their end (a stalled stream, a sleeping audio device): stop waiting shortly after
      // the sound should have finished.
      audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0)
          setTimeout(() => {
            audio.pause();
            resolve();
          }, audio.duration * 1000 + 2500);
      };
      audio.onerror = () => reject(new Error("Audio playback failed"));
      audio.play().catch(reject);
    });
  } finally {
    cancelAnimationFrame(raf);
    onLevel?.(0);
    ctx?.close().catch(() => {});
    URL.revokeObjectURL(url);
    if (current === audio) current = null;
  }
}
