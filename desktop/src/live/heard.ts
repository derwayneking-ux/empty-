// Which transcribed lines to ignore. From the laptop log of 26 Nov: Atlas answered its own voice
// ("On it, dear Wayne" was Atlas's own reply, heard back), and speech-to-text invented lines from background noise
// ("¡Suscríbete al canal", "Og þú laxur...", "Então,", "Thanks for watching").

const NOISE = [
  /^(thank you|thanks)( (for watching|so much|very much|guys))?[.!]*$/i,
  /^(you|bye|okay|ok|um+|uh+|hmm+|mm+|so|yeah|oh)[.!?]*$/i,
  /subscribe|suscr[ií]bete|like and subscribe|thanks for watching|see you (in the )?next (video|time)|amara\.org|subtitles by/i,
];

/** Letters that only appear in other languages: a sign the speech service guessed at noise. */
const FOREIGN = /[þðæøåßñãõçàèìòùâêîôûäëïöüœ¿¡]/i;

export function isNoise(text: string): boolean {
  const t = text.trim();
  if (!t || t.length < 2) return true;
  if (NOISE.some((r) => r.test(t))) return true;
  const letters = t.replace(/[^\p{L}]/gu, "");
  if (FOREIGN.test(t) && letters.length < 40) return true;
  return false;
}

const words = (s: string) => s.toLowerCase().replace(/[^a-z0-9' ]+/g, " ").split(/\s+/).filter(Boolean);

/** Is this what Atlas itself just said, picked up by the microphone? */
export function isEcho(heard: string, said: string[]): boolean {
  const h = words(heard);
  // Short commands are never treated as echo: Atlas often tells you what to say ("say 'present it'", "say stop").
  if (h.length < 4) return false;
  for (const line of said) {
    const s = new Set(words(line));
    if (!s.size) continue;
    const hit = h.filter((w) => s.has(w)).length;
    if (hit / h.length >= 0.75 && hit >= 3) return true;
  }
  return false;
}

const NUM: Record<string, string> = { zero: "0", one: "1", two: "2", three: "3", four: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9", ten: "10" };
const norm = (w: string) => {
  const t = w.toLowerCase().replace(/[^a-z0-9']+/g, "").replace(/^'+|'+$/g, "");
  return NUM[t] ?? t;
};

/** How many words at the start of `heard` repeat (part of) `line` in order, allowing an odd misheard, added or dropped
 * word. Returns [words of heard used, words that matched]. */
function echoRun(heard: string[], line: string[], from: number): [number, number] {
  let i = 0, k = from, matched = 0, end = 0, misses = 0;
  while (i < heard.length && k < line.length) {
    if (heard[i] === line[k]) { i++; k++; matched++; end = i; misses = 0; continue; }
    if (misses >= 1) break;
    misses++;
    if (line[k + 1] === heard[i]) k++; // the speech service dropped a word Atlas said
    else if (heard[i + 1] === line[k]) i++; // or heard an extra one
    else { i++; k++; } // or misheard one
  }
  return [end, matched];
}

/**
 * When the person talks over Atlas, one recording holds the end of Atlas's own line and then what the person said
 * ("...say present it when you're ready. What's the weather?"). This finds that echo at the start and returns what
 * comes after it: "" when the recording was only Atlas's voice, null when it doesn't start with Atlas's words.
 * (Idea from a review of the open-source isair/jarvis listener; written fresh for Atlas.)
 */
export function afterEcho(heard: string, said: string[]): string | null {
  const raw = heard.trim().split(/\s+/).filter(Boolean);
  const h = raw.map(norm);
  let best = 0;
  for (const line of said) {
    const l = line.split(/\s+/).map(norm).filter(Boolean);
    for (let j = 0; j < l.length; j++) {
      if (l[j] !== h[0]) continue;
      const [used, matched] = echoRun(h, l, j);
      if (matched >= 3 && matched / used >= 0.6 && used > best) best = used;
    }
  }
  if (!best) return null;
  return raw.slice(best).join(" ").replace(/^[\s,.;:!?-]+/, "").trim();
}
