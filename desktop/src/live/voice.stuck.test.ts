// @vitest-environment jsdom
// A voice that never arrives, or a sound that never ends, must not silence Atlas (and keep the microphone muted).
import { describe, expect, it, vi } from "vitest";

vi.mock("../api", () => ({ api: { tts: () => new Promise(() => {}) } })); // Fish Audio never answers

class Utt {
  text: string;
  onend?: () => void;
  onerror?: () => void;
  onboundary?: () => void;
  voice: unknown;
  rate = 1;
  constructor(t: string) {
    this.text = t;
  }
}

describe("a stuck voice never blocks the next line", () => {
  it("Fish Audio not answering: the line is said in the built-in voice after 12 s", async () => {
    vi.useFakeTimers();
    const started: string[] = [];
    vi.stubGlobal("speechSynthesis", { getVoices: () => [], cancel: () => {}, speak: (u: Utt) => { started.push(u.text); setTimeout(() => u.onend?.(), 500); } });
    vi.stubGlobal("SpeechSynthesisUtterance", Utt);
    const { say } = await import("./voice");
    const p = say("On it.", { fish: true });
    await vi.advanceTimersByTimeAsync(11_000);
    expect(started).toEqual([]);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(started).toEqual(["On it."]);
    await vi.advanceTimersByTimeAsync(1_000);
    await expect(p).resolves.toBe("system");
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("a line whose end is never reported still lets the next line speak", async () => {
    vi.useFakeTimers();
    const started: string[] = [];
    vi.stubGlobal("speechSynthesis", { getVoices: () => [], cancel: () => {}, speak: (u: Utt) => started.push(u.text) }); // no onend, ever
    vi.stubGlobal("SpeechSynthesisUtterance", Utt);
    const { say } = await import("./voice");
    void say("first", { fish: false });
    const second = say("second", { fish: false });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(started).toEqual(["first", "second"]);
    await vi.advanceTimersByTimeAsync(5_000);
    await expect(second).resolves.toBe("system");
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});
