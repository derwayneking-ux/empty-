// Speaks a reply sentence by sentence while it is still being written.
// With Fish Audio, the next sentence's audio is fetched while the current one plays, so there are no gaps.

import { api } from "../api";
import { playWithLevel, say, stopSpeaking, TTS_WAIT_MS, withTimeout } from "./voice";

interface Item {
  text: string;
  audio: Promise<Blob | null> | null;
}

export class SpeechQueue {
  private items: Item[] = [];
  private playing = false;
  private epoch = 0;
  /** All the text queued for each run, so the final answer is not said twice. */
  readonly spoken = new Map<string, string>();

  constructor(private opts: { fish: () => boolean; onLevel?: (l: number) => void; onSpeaking?: (on: boolean) => void }) {}

  push(runId: string, text: string, audio?: Promise<Blob | null>) {
    if (!text) {
      // the model went on to use a tool; what it said so far was only a preamble
      return;
    }
    this.spoken.set(runId, `${this.spoken.get(runId) ?? ""} ${text}`.trim());
    const fish = this.opts.fish();
    this.items.push({ text, audio: audio ?? (fish ? api.tts(text.slice(0, 1500)).catch(() => null) : null) });
    if (!this.playing) void this.run();
  }

  get busy() {
    return this.playing || this.items.length > 0;
  }

  stop() {
    this.epoch++;
    this.items = [];
    stopSpeaking();
    this.playing = false;
    this.opts.onSpeaking?.(false);
  }

  /** Resolves once everything queued has been said (or stopped). */
  async drained(): Promise<void> {
    while (this.busy) await new Promise((r) => setTimeout(r, 100));
  }

  private async run() {
    const epoch = this.epoch;
    this.playing = true;
    this.opts.onSpeaking?.(true);
    try {
      while (this.items.length && epoch === this.epoch) {
        const it = this.items.shift()!;
        // a voice that never arrives is said in the built-in voice instead of holding up the queue (and the mic)
        const blob = it.audio ? await withTimeout(it.audio, TTS_WAIT_MS + 8000, null) : null;
        if (epoch !== this.epoch) return;
        try {
          if (blob) await playWithLevel(blob, this.opts.onLevel);
          else await say(it.text, { fish: false, onLevel: this.opts.onLevel });
        } catch {
          await say(it.text, { fish: false, onLevel: this.opts.onLevel }).catch(() => {});
        }
      }
    } finally {
      if (epoch === this.epoch) {
        this.playing = false;
        this.opts.onSpeaking?.(false);
      }
    }
  }
}

/** How much of the final answer still needs saying after the streamed sentences. "" when it was all said. */
export function unsaid(final: string, streamed: string | undefined): string | null {
  if (!streamed) return null; // nothing streamed: say the answer the usual way
  const norm = (s: string) => s.replace(/\s+/g, " ").trim();
  const f = norm(final);
  const s = norm(streamed);
  if (f.startsWith(s)) return f.slice(s.length).trim();
  return f === s ? "" : null; // the answer changed after checking: say it again in full
}
