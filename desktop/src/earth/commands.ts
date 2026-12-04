// Plain-language commands for the Earth view. Works the same for typed and spoken text,
// needs no AI key, and answers instantly. Anything that is not an Earth command goes to Atlas's
// task engine as usual.

export type EarthCommand =
  | { kind: "open" }
  | { kind: "style"; style: "satellite" | "hologram" }
  | { kind: "spin"; on: boolean }
  | { kind: "layer"; layer: "quakes" | "iss"; on: boolean }
  | { kind: "globe" }
  | { kind: "zoom"; dir: "in" | "out" }
  | { kind: "place"; query: string };

const WAKE = /^\s*(?:(?:hey|ok|okay|alright|all right|yo)\s*,?\s*)?(?:atlas|jarvis)\b[\s,.!:]*/i;
const EARTH = "(?:the\\s+)?(?:earth|globe|world|planet)";

/** Remove "Hey Atlas," and friends, trailing punctuation and "please". */
export function clean(text: string): string {
  let t = text.trim().replace(WAKE, "");
  t = t.replace(/^(?:can you|could you|would you|please)\s+/i, "");
  t = t.replace(/[\s,]*\bplease\b[.!?]*\s*$/i, "");
  return t.replace(/[.!?]+\s*$/, "").trim();
}

export function parseEarthCommand(raw: string): EarthCommand | null {
  const t = clean(raw).toLowerCase();
  if (!t) return null;

  if (/\b(stop|pause|no more)\s+(the\s+)?(spinning|spin|rotating|rotation)\b|\bhold still\b|\bfreeze\b/.test(t)) return { kind: "spin", on: false };
  if (/^(?:and\s+)?(?:you can\s+)?(?:start\s+)?(spin|rotate)(?:\s+(?:it|the\s+(?:earth|globe)))?$|\b(spin|rotate)\s+(the\s+)?(earth|globe|world)\b/.test(t)) return { kind: "spin", on: true };

  if (/\bsatellite\b|\breal (earth|view|colou?rs?)\b|\bphoto view\b/.test(t)) return { kind: "style", style: "satellite" };
  if (/\bholo(gram|graphic)?\b|\bblue (view|mode)\b|\bdata view\b/.test(t)) return { kind: "style", style: "hologram" };

  const off = /\b(hide|remove|turn off|stop showing|no)\b/.test(t);
  if (/\bearth\s?quakes?\b|\bquakes?\b|\bseismic\b/.test(t)) return { kind: "layer", layer: "quakes", on: !off };
  if (/\b(iss|space station)\b/.test(t)) return { kind: "layer", layer: "iss", on: !off };

  if (/\b(zoom(ed)? out|back to (the )?(globe|earth|world)|whole (world|earth|globe)|full globe)\b/.test(t)) return { kind: "globe" };
  if (/^(zoom in|closer|get closer|go closer|zoom closer|enhance)$/.test(t)) return { kind: "zoom", dir: "in" };
  if (/^(zoom out a bit|further|farther|pull back)$/.test(t)) return { kind: "zoom", dir: "out" };

  if (new RegExp(`^(?:(?:show|open|bring up|display|pull up|let me see)\\s+(?:me\\s+)?)?${EARTH}(?:\\s+view)?$`).test(t)) return { kind: "open" };

  const place = t.match(
    /^(?:and\s+(?:also\s+)?)?(?:show\s+me|take\s+me\s+to|go\s+to|fly\s+(?:me\s+)?to|zoom\s+(?:in\s+)?(?:on|to|into)|find|where\s+is|where's|look\s+at|navigate\s+to|map\s+of|show)\s+(.+)$/,
  );
  if (place) {
    let q = place[1].replace(/\s+(?:on|in)\s+(?:the\s+)?(?:map|globe|earth)$/, "").replace(/^the\s+(?=\w+\s+\w)/, "").trim();
    q = q.replace(/^(?:the\s+)?(?:area|city|country)\s+(?:of|around)\s+/, "");
    if (q && !/^(the\s+)?(earth|globe|world|planet|me)$/.test(q)) return { kind: "place", query: q };
  }
  return null;
}

/** Should this text open the Earth view when said anywhere in the app (not only on the Earth page)? */
export function isGlobalEarthCommand(raw: string): EarthCommand | null {
  const cmd = parseEarthCommand(raw);
  if (!cmd) return null;
  if (cmd.kind === "place") return /\b(on|in)\s+(the\s+)?(map|globe|earth)\b/i.test(clean(raw)) ? cmd : null;
  if (cmd.kind === "zoom" || cmd.kind === "globe") return null;
  return cmd;
}
