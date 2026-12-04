// Hearing Atlas's name anywhere in a line, and remembering what was just said in the room.
//
// Idea taken from the open-source "Jarvis" assistant (isair/jarvis, reviewed 28 Nov 2026): you can say
// "what do you think, Atlas?" at the end of a sentence, and Atlas uses the last couple of minutes of talk it
// overheard to understand what "it" or "that" means. This file is our own code; nothing was copied from it.
//
// Privacy: the overheard lines live only in this window's memory, for two minutes at most. They leave the
// computer only inside a request you made by saying Atlas's name, and they are dropped once used.

export type Wake = { request: string; at: "start" | "inside" };

const LEAD = /^\s*(?:(?:hey|ok|okay|alright|all right|yo)\s*,?\s*)?$/i;
// Real words close to "atlas" that people say often: never treat them as the name.
const NOT_NAME = new Set(["alas", "atlases", "atlast", "tlas", "class", "glass", "lass"]);

function escape(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** How alike two words are, 0 to 1 (twice the longest common run of letters, recursively, over both lengths). */
export function likeness(a: string, b: string): number {
  if (!a.length && !b.length) return 1;
  const common = (x: string, y: string): number => {
    if (!x || !y) return 0;
    let best = 0, bi = 0, bj = 0;
    for (let i = 0; i < x.length; i++)
      for (let j = 0; j < y.length; j++) {
        let k = 0;
        while (i + k < x.length && j + k < y.length && x[i + k] === y[j + k]) k++;
        if (k > best) [best, bi, bj] = [k, i, j];
      }
    if (!best) return 0;
    return best + common(x.slice(0, bi), y.slice(0, bj)) + common(x.slice(bi + best), y.slice(bj + best));
  };
  return (2 * common(a, b)) / (a.length + b.length);
}

/**
 * Was Atlas addressed in this line? Finds the name as a whole word anywhere, or a close mishearing of a one-word
 * name ("Atlus", "Attlas"). Returns what was asked, with the name and a leading "hey" taken out, or null.
 */
export function findWake(text: string, name = "Atlas"): Wake | null {
  const t = text.trim();
  if (!t) return null;
  const names = [...new Set([name, "Atlas", "Jarvis"].map((n) => n.trim()).filter(Boolean))];
  const exact = new RegExp(`(?<![\\p{L}\\p{N}_])(?:${names.map(escape).join("|")})(?![\\p{L}\\p{N}_])`, "iu");
  let m: { index: number; length: number } | null = null;
  const e = t.match(exact);
  if (e && e.index !== undefined) m = { index: e.index, length: e[0].length };
  const primary = name.trim().toLowerCase();
  if (!m && primary.length >= 4 && !/\s/.test(primary)) {
    const word = /[\p{L}\p{N}']+/gu;
    for (const w of t.matchAll(word)) {
      const token = w[0].toLowerCase();
      if (token.length < 3 || token.length > primary.length + 1 || NOT_NAME.has(token)) continue;
      if (likeness(primary, token) >= 0.78) {
        m = { index: w.index ?? 0, length: w[0].length };
        break;
      }
    }
  }
  if (!m) return null;
  const before = t.slice(0, m.index);
  const after = t.slice(m.index + m.length);
  if (LEAD.test(before)) return { request: after.replace(/^[\s,.!:;]+/, "").trim(), at: "start" };
  // "What do you think, Atlas?" / "Can you, Atlas, check the weather": keep the sentence, drop the name.
  const request = `${before} ${after}`
    .replace(/[,;:]\s*[,;:]/g, ",") // "Can you, , check" -> "Can you, check"
    .replace(/[\s,;:]+([?.!])/g, "$1") // "think, ?" -> "think?"
    .replace(/\s{2,}/g, " ")
    .replace(/^[\s,;:]+|[\s,;:]+$/g, "")
    .replace(/\s+,/g, ",");
  return { request, at: "inside" };
}

export type Heard = { text: string; at: number };

/** The last two minutes of talk that was not for Atlas. Kept in memory only. */
export class RoomTalk {
  private lines: Heard[] = [];
  constructor(private keepMs = 120_000, private maxLines = 12, private maxChars = 700) {}

  add(text: string, at = Date.now()) {
    const t = text.trim();
    if (!t) return;
    this.lines.push({ text: t, at });
    this.prune(at);
  }

  private prune(now: number) {
    this.lines = this.lines.filter((l) => now - l.at <= this.keepMs).slice(-this.maxLines);
  }

  /** Recent lines, newest last, within the size cap. Taking them clears the store, so nothing is sent twice. */
  take(now = Date.now()): string[] {
    this.prune(now);
    const out: string[] = [];
    let used = 0;
    for (let i = this.lines.length - 1; i >= 0; i--) {
      const l = this.lines[i].text;
      if (used + l.length > this.maxChars) break;
      out.unshift(l);
      used += l.length;
    }
    this.lines = [];
    return out;
  }

  clear() {
    this.lines = [];
  }

  get size() {
    return this.lines.length;
  }
}

/** The request sent to the brain, with what was just said in the room in front of it. */
export function withRoomTalk(request: string, talk: string[]): string {
  if (!talk.length) return request;
  return `Said in the room just before (not to you; use only if it helps): ${talk.map((l) => `"${l}"`).join(" ")}\nRequest: ${request}`;
}
