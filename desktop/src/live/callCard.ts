// The call card the AI asked for with its phone_call tool. The AI never dials: it only puts the card on screen, and
// the person checks the number and presses Call (the same card as saying "call Mom" in the HUD).

import type { Step } from "../api";

export interface CallCard {
  number: string;
  contact: string;
  purpose: string;
}

/** The latest call card a task's steps asked for, if any. */
export function findCallCard(steps: Step[] | undefined): CallCard | null {
  for (let i = (steps?.length ?? 0) - 1; i >= 0; i--) {
    const card = (steps![i].payload as { call_card?: Partial<CallCard> } | undefined)?.call_card;
    if (steps![i].kind === "tool" && card && (card.number || card.contact))
      return { number: card.number ?? "", contact: card.contact ?? "", purpose: card.purpose ?? "" };
  }
  return null;
}

const KEY = "atlas.pendingCall";

/** Hand a card from another page to the Live HUD, which opens it when it starts. */
export function handOver(card: CallCard): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ ...card, at: Date.now() }));
  } catch {
    /* storage blocked: the HUD just won't open it */
  }
}

export function takeHandedOver(): CallCard | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    sessionStorage.removeItem(KEY);
    if (!raw) return null;
    const c = JSON.parse(raw) as CallCard & { at: number };
    return Date.now() - c.at < 120_000 ? { number: c.number, contact: c.contact, purpose: c.purpose } : null;
  } catch {
    return null;
  }
}
