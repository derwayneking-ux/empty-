// Small pure helpers for the call assistant, kept apart so they can be tested.

/** Speech recognition invents these from room noise, music or breathing; they are not the caller speaking. */
export function isNoise(text: string): boolean {
  const t = text.trim().toLowerCase();
  if (!t) return true;
  if (/^[\s.,!?…-]*$/.test(t)) return true;
  if (/^[[(].*[\])]$/.test(t)) return true; // [music], (background noise), [BLANK_AUDIO]
  if (/^(thank you\.?|thanks for watching!?|you|bye\.?|uh+|um+|hm+|mm+|ah+|oh)[.!?]*$/.test(t)) return true;
  return false;
}

/** Should a streamed sentence be spoken? Not for another call, and not for a reply already handled in full. */
export function shouldSpeak(e: { type: string; run_id?: string; text?: string; turn?: number }, callId: string | undefined, doneTurn: number): boolean {
  return e.type === "speech" && !!e.text && !!callId && e.run_id === callId && !(e.turn != null && e.turn <= doneTurn);
}
