// What a spoken or typed line means on the Live HUD. Pure functions, so they are easy to test.
// Anything that is not a HUD command goes to Atlas's task engine like any other request.

import { clean, isGlobalEarthCommand } from "../earth/commands";

export type LiveIntent =
  | { kind: "earth"; text: string }
  | { kind: "create"; prompt: string }
  | { kind: "edit"; change: string }
  | { kind: "present" }
  | { kind: "next" }
  | { kind: "back" }
  | { kind: "clear" }
  | { kind: "call"; number: string; purpose: string }
  | { kind: "callContact"; name: string; purpose: string }
  | { kind: "callAssist" }
  | { kind: "callWho" }
  | { kind: "emergency"; number: string }
  | { kind: "creations" }
  | { kind: "arcade" }
  | { kind: "history" }
  | { kind: "look"; question: string }
  | { kind: "sleep" }
  | { kind: "cancel" }
  | { kind: "task"; text: string; research: boolean };

const WAKE = /^\s*(?:(?:hey|ok|okay|alright|all right|yo)\s*,?\s*)?(atlas|jarvis)\b[\s,.!:]*/i;

/** Does the line start with the wake word? Returns the rest of the line, or null. */
export function afterWake(text: string, name = "Atlas"): string | null {
  const t = text.trim();
  const own = new RegExp(`^\\s*(?:(?:hey|ok|okay|alright|all right|yo)\\s*,?\\s*)?${escape(name)}\\b[\\s,.!:]*`, "i");
  const m = t.match(own) ?? t.match(WAKE);
  return m ? t.slice(m[0].length).trim() : null;
}

function escape(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** A correction for the task that is running ("no, use Edge instead", "actually make it two pages"). */
export function isSteer(raw: string): boolean {
  const t = clean(raw).toLowerCase();
  return /^(no|nope|wait|actually|hold on|not that|instead|rather|use|try|switch to|do it in|open it in|make it|change it)\b|\binstead\b/.test(t);
}

const BUILD_VERB = /^(?:can you |could you |please )?(?:make|build|create|code|write|program|design|generate)\s+(?:me\s+|us\s+)?(?:a|an|the|some|my)?\s*/i;
const BUILD_THING = /\b(game|app|application|website|web ?page|page|tool|calculator|timer|clock|dashboard|visuali[sz]ation|animation|simulator|simulation|quiz|puzzle|todo|to-do|tracker|player|editor|toy|demo|program|landing page|portfolio|chart|generator)\b/i;

// A phone number said out loud: 868-340-7090, +1 868 340 7090, (868) 340 7090. Seven digits or more.
const SPOKEN_NUMBER = /(\+?\d[\d\s().-]{5,}\d)/;

/** Polite wrappers people put round a call ("can you make a phone call to Mom for me"), reduced to "call Mom". */
export function normaliseCall(text: string): string {
  let t = text.trim().replace(/[.!?]+$/, "").replace(/^(?:(?:um+|uh+|er+|so|okay|ok|well|yeah|alright)[,.]?\s+)+/i, "");
  t = t.replace(/^(?:(?:can|could|would|will) you|please|i (?:want|need|would like|'d like) (?:you )?to|let'?s|go ahead and|help me)\s+/i, "");
  t = t.replace(/^please\s+/i, "");
  t = t.replace(/\s+for me\b/i, "").replace(/\s+(?:please|now|right now)$/i, "");
  t = t.replace(/^(?:make|place|start|do) (?:a |an )?(?:phone |quick )?call (?:to|for)\s+/i, "call ");
  t = t.replace(/^give\s+(.+?)\s+a (?:call|ring)\b/i, "call $1");
  return t;
}

export function parseLive(raw: string, opts: { creationOpen?: boolean; reportOpen?: boolean; awaitingCall?: boolean } = {}): LiveIntent | null {
  const raw0 = clean(raw);
  // Atlas just asked who to call: a number or a name on its own is the answer ("it's 868-340-7090", "my mom").
  if (opts.awaitingCall) {
    const n = raw0.match(SPOKEN_NUMBER);
    if (n) return { kind: "call", number: n[1].replace(/[^\d+]/g, ""), purpose: "" };
    const name = raw0.replace(/[.!?]+$/, "").replace(/^(?:call |it'?s |it is |that'?s |that is |the number is |i want |to )+/i, "").trim();
    if (/^(?:my |the )?[a-z][a-z'-]*(?:\s+[a-z][a-z'-]*){0,2}$/i.test(name) && !/^(never ?mind|cancel|no|nobody|stop)$/i.test(name))
      return { kind: "callContact", name, purpose: "" };
  }
  const text = normaliseCall(raw0);
  const t = text.toLowerCase();
  if (!t) return null;

  if (/^(cancel|stop|stop that|stop it|stop talking|never ?mind|abort|shut up|be quiet|quiet|hush|enough|that'?s enough)$/.test(t)) return { kind: "cancel" };
  // Emergency numbers are short and Phone Link may not place them: say so at once instead of a call card.
  const sos = t.match(/^(?:call|dial|ring|phone)\s+(911|999|990|811|112)$/);
  if (sos) return { kind: "emergency", number: sos[1] };
  if (/^(go to sleep|sleep|stop listening|that'?s all|goodbye|good night)$/.test(t)) return { kind: "sleep" };
  if (/^(clear( the)? (view|screen|hud)|clear view|close( it| that| this)?|hide( it| that| this)?|dismiss)$/.test(t)) return { kind: "clear" };
  if (/^(next|next one|next block|go on|continue|keep going)$/.test(t)) return { kind: "next" };
  if (/^(back|previous|go back|last one|previous one)$/.test(t)) return { kind: "back" };
  if (/\b(present|walk me through|show me the (report|results?|findings)|put (it|the report) (up|on (the )?screen)|on screen|brief me)\b/.test(t))
    return { kind: "present" };
  if (/^(show|open)( me)?( my)? creations$|^what have you (made|built)/.test(t)) return { kind: "creations" };
  if (/^(?:open|show)(?: me)?(?: the)? (?:arcade|games?)$|^(?:play|let'?s play|i want to play) (?:a )?game$/.test(t)) return { kind: "arcade" };
  if (/^(show|open)( me)?( the)? history$/.test(t)) return { kind: "history" };

  if (/\b(look at|check|read|see) (my|the|this) screen\b|what('?s| is) on (my|the) screen|what am i looking at|what do you see on (my|the) screen/.test(t))
    return { kind: "look", question: text };

  if (/^(?:open )?(?:the )?call assistant$|\b(?:practi[cs]e|simulate|test|rehearse)\b.*\b(?:call|calls|answering)\b|^answer (?:a |my |the )?(?:test |practice )?calls?$/.test(t))
    return { kind: "callAssist" };

  if (/^(?:make|place|start) (?:a |an )?(?:phone )?call$|^call (?:someone|somebody|a number)$|^i(?:'ll| will) give you (?:a|the) number$|^dial (?:a|the)? ?number$/i.test(text))
    return { kind: "callWho" };
  // "the number is 868 340 7090, call it" / "call this number 868...": a call word and a number anywhere
  if (/\b(call|dial|ring|phone)(?:ing|s)?\b/i.test(text) && !/^(?:call|phone|ring|dial)\s+[+\d]/i.test(text)) {
    const n = text.match(SPOKEN_NUMBER);
    if (n && n[1].replace(/\D/g, "").length >= 7) return { kind: "call", number: n[1].replace(/[^\d+]/g, ""), purpose: "" };
  }
  const call = text.match(/^(?:call|phone|ring|dial)\s+([+\d][\d\s().-]{5,}?)(?:\s*(?:,|and|to)\s+(.+))?$/i);
  if (call) return { kind: "call", number: call[1].replace(/[^\d+]/g, ""), purpose: (call[2] ?? "").trim() };
  // "call Mom", "ring my brother and tell him I'm running late": a name from the phone book
  const byName = text.match(/^(?:call|phone|ring|dial)\s+((?:my\s+|the\s+)?[a-z][a-z'-]*(?:\s+[a-z][a-z'-]*){0,2}?)(?:\s*(?:,|and|to)\s+(.+))?[.!]?$/i);
  // Not a call: "phone link isn't working", "ring ring", "phone is dead", "call it a day".
  const notCall = /^(it|that|this|me|back|off|for|a|an|up|out|in|someone|somebody|now|again|link|ring|ringing|number|book|call|is|was|keeps|won'?t|isn'?t)\b/i;
  if (byName && !notCall.test(byName[1].replace(/^(my|the)\s+/i, "")) && !/\b(is|isn'?t|was|not|working|broken|dead)\b/i.test(byName[1]))
    return { kind: "callContact", name: byName[1].trim(), purpose: (byName[2] ?? "").trim() };

  if (isGlobalEarthCommand(text)) return { kind: "earth", text };

  if (BUILD_VERB.test(text) && BUILD_THING.test(text)) return { kind: "create", prompt: text };
  if (opts.creationOpen && /^(make it|add|change|remove|turn|use|give it|let it|put|fix|speed|slow)\b/i.test(text)) return { kind: "edit", change: text };

  const research = /\b(research|report on|look into|investigate|find out|deep dive|analy[sz]e)\b/.test(t);
  return { kind: "task", text, research };
}

/** A short spoken line: the first sentence or two of a longer answer. */
export function spokenSummary(text: string, max = 260): string {
  const plain = text
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/[#*_`>|]/g, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (plain.length <= max) return plain;
  const parts = plain.match(/[^.!?]+[.!?]+/g) ?? [plain];
  let out = "";
  for (const p of parts) {
    if ((out + p).length > max) break;
    out += p;
  }
  return (out || plain.slice(0, max)).trim();
}

const ACKS = ["On it, {who}.", "Right away, {who}.", "Consider it done, {who}.", "Working on it, {who}.", "Leave it with me, {who}."];
const BUILD_ACKS = ["Building it now, {who}.", "Give me a moment, {who}. Building.", "On it. Firing up the workshop, {who}."];

export function ack(who: string, build = false, seed = Date.now()): string {
  const list = build ? BUILD_ACKS : ACKS;
  return list[Math.abs(seed) % list.length].replace("{who}", who || "boss");
}

export function formatRate(bps: number | null): string {
  if (bps == null) return "--";
  if (bps < 1024) return `${bps.toFixed(0)} B/s`;
  if (bps < 1024 * 1024) return `${(bps / 1024).toFixed(1)} KB/s`;
  return `${(bps / 1024 / 1024).toFixed(1)} MB/s`;
}
