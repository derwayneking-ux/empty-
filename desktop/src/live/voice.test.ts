// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { HandsFree, Vad, encodeWav } from "./voice";

const ev = { onLevel: () => {}, onUtterance: () => {}, onState: () => {}, onError: () => {} };

function feed(v: Vad, rms: number, ms: number, start: number, muted = false, barge = true) {
  const out: string[] = [];
  for (let t = start; t < start + ms; t += 20) {
    const r = v.step(rms, t, muted, barge);
    if (r) out.push(r.ev === "end" ? `end:${r.send}` : r.ev);
  }
  return out;
}

describe("Vad", () => {
  it("hears a sentence and sends it after a short pause", () => {
    const v = new Vad();
    expect(feed(v, 0.002, 2000, 0)).toEqual([]);
    expect(feed(v, 0.05, 1500, 2000)).toEqual(["start"]);
    expect(feed(v, 0.002, 1200, 3500)).toEqual(["end:true"]);
  });
  it("hears quiet speakers (about -36 dB) in a quiet room", () => {
    const v = new Vad();
    feed(v, 0.001, 3000, 0);
    expect(feed(v, 0.016, 1000, 3000)).toEqual(["start"]);
  });
  it("drops a click or a cough shorter than 0.6 s", () => {
    const v = new Vad();
    feed(v, 0.002, 1000, 0);
    expect([...feed(v, 0.08, 200, 1000), ...feed(v, 0.002, 1200, 1200)]).toEqual(["start", "end:false"]);
  });
  it("ignores Atlas's own voice while muted but lets a loud interruption through", () => {
    const v = new Vad();
    feed(v, 0.002, 1000, 0);
    expect(feed(v, 0.04, 1000, 1000, true)).toEqual([]); // speaker echo
    expect(feed(v, 0.12, 320, 2000, true)).toEqual(["barge"]); // the listener unmutes itself at this point
    // the interruption is recorded as the next request once Atlas is quiet
    expect([...feed(v, 0.12, 600, 2320), ...feed(v, 0.002, 1000, 3000)]).toEqual(["end:true"]);
    // while still muted and barge-in is off, nothing gets through
    expect(feed(v, 0.12, 600, 5000, true, false)).toEqual([]);
  });
  it("never records more than 30 s", () => {
    const v = new Vad();
    expect(feed(v, 0.05, 31000, 0)).toEqual(["start", "end:true", "start"]);
  });
});

describe("encodeWav", () => {
  it("writes 16 kHz mono 16-bit audio", async () => {
    const one = new Float32Array(48000).fill(0.5);
    const wav = encodeWav([one.subarray(0, 20000), one.subarray(20000)], 48000);
    const bytes = await new Promise<ArrayBuffer>((ok) => {
      const fr = new FileReader();
      fr.onload = () => ok(fr.result as ArrayBuffer);
      fr.readAsArrayBuffer(wav);
    });
    const dv = new DataView(bytes);
    expect(wav.type).toBe("audio/wav");
    expect(dv.getUint32(24, true)).toBe(16000);
    expect(dv.getUint32(40, true)).toBe(16000 * 2);
    expect(dv.getInt16(44 + 100, true)).toBe(Math.round(0.5 * 32767));
  });
});

describe("HandsFree muting", () => {
  it("stays muted until the last of several overlapping lines has finished", () => {
    vi.useFakeTimers();
    const hf = new HandsFree(ev);
    hf.hold(); // "On it"
    hf.hold(); // the streamed answer starts
    hf.release(); // "On it" ends while the answer is still playing
    vi.advanceTimersByTime(1000);
    expect(hf.muted).toBe(true);
    hf.release();
    expect(hf.muted).toBe(true); // the room gets a moment to go quiet
    vi.advanceTimersByTime(500);
    expect(hf.muted).toBe(false);
    hf.hold();
    hf.release();
    hf.hold(); // a new line starts before the pause is over: stays muted
    vi.advanceTimersByTime(1000);
    expect(hf.muted).toBe(true);
    vi.useRealTimers();
  });
});

describe("one voice at a time", () => {
  it("the quick 'On it' finishes before the answer starts, and nothing cancels it mid-word", async () => {
    const events: string[] = [];
    let current: { onend?: () => void } | null = null;
    const synth = {
      getVoices: () => [],
      cancel: vi.fn(() => events.push("cancel")),
      speak: vi.fn((u: { text: string; onend?: () => void }) => {
        events.push(`start ${u.text}`);
        current = u;
      }),
    };
    vi.stubGlobal("speechSynthesis", synth);
    vi.stubGlobal("SpeechSynthesisUtterance", class { text: string; onend?: () => void; onerror?: () => void; onboundary?: () => void; voice: unknown; rate = 1; constructor(t: string) { this.text = t; } });
    const { say } = await import("./voice");
    const ack = say("On it, boss.", { fish: false });
    const answer = say("The S&P 500 is up.", { fish: false });
    await new Promise((r) => setTimeout(r, 10));
    expect(events.filter((e) => e.startsWith("start"))).toEqual(["start On it, boss."]); // the answer waits its turn
    (current as { onend?: () => void } | null)?.onend?.();
    await ack;
    await new Promise((r) => setTimeout(r, 10));
    expect(events.filter((e) => e.startsWith("start"))).toEqual(["start On it, boss.", "start The S&P 500 is up."]);
    (current as { onend?: () => void } | null)?.onend?.();
    await answer;
    vi.unstubAllGlobals();
  });

  it("stop drops lines still waiting", async () => {
    const started: string[] = [];
    let current: { onend?: () => void } | null = null;
    vi.stubGlobal("speechSynthesis", { getVoices: () => [], cancel: () => current?.onend?.(), speak: (u: { text: string; onend?: () => void }) => { started.push(u.text); current = u; } });
    vi.stubGlobal("SpeechSynthesisUtterance", class { text: string; onend?: () => void; onerror?: () => void; onboundary?: () => void; voice: unknown; rate = 1; constructor(t: string) { this.text = t; } });
    const { say, stopSpeaking } = await import("./voice");
    const a = say("first", { fish: false });
    const b = say("second", { fish: false });
    await new Promise((r) => setTimeout(r, 10));
    stopSpeaking();
    await Promise.all([a, b]);
    expect(started).toEqual(["first"]);
    vi.unstubAllGlobals();
  });
});
