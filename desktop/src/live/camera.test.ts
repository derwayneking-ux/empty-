// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { ASKS_CAMERA, COOLDOWN_MS, GestureMapper, HOLD_MS, PinchClicker, clickAt, pointer } from "./camera";
import { CAMERA_SCAN_PRESETS } from "./camera-presets.mjs";

describe("hand gestures", () => {
  it("fire only when held, once, and not again straight away", () => {
    const m = new GestureMapper();
    expect(m.feed("Open_Palm", 0.9, 0)).toBeNull();
    expect(m.feed("Open_Palm", 0.9, HOLD_MS - 1)).toBeNull();
    expect(m.feed("Open_Palm", 0.9, HOLD_MS + 1)).toBe("stop");
    expect(m.feed("Open_Palm", 0.9, HOLD_MS + 200)).toBeNull(); // still held: no repeat
    m.feed(null, 0, HOLD_MS + 300);
    m.feed("Open_Palm", 0.9, HOLD_MS + 400);
    expect(m.feed("Open_Palm", 0.9, HOLD_MS + 400 + HOLD_MS + 1)).toBeNull(); // cooldown
    m.feed(null, 0, 5000);
    m.feed("Open_Palm", 0.9, 5000 + COOLDOWN_MS);
    expect(m.feed("Open_Palm", 0.9, 5000 + COOLDOWN_MS + HOLD_MS + 1)).toBe("stop");
  });

  it("ignore unsure guesses and passing hands", () => {
    const m = new GestureMapper();
    m.feed("Victory", 0.3, 0);
    expect(m.feed("Victory", 0.3, 2000)).toBeNull();
    m.feed("Victory", 0.9, 3000);
    m.feed("Thumb_Up", 0.9, 3300); // changed before it was held
    expect(m.feed("Victory", 0.9, 3700)).toBeNull();
    expect(m.feed("Closed_Fist", 0.95, 4000)).toBeNull();
    expect(m.feed("Closed_Fist", 0.95, 4000 + HOLD_MS + 1)).toBe("mute");
  });

  it("points like a mirror and sees a pinch", () => {
    const hand = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.5 }));
    hand[0] = { x: 0.5, y: 0.9 };
    hand[9] = { x: 0.5, y: 0.6 };
    hand[8] = { x: 0.2, y: 0.3 };
    hand[4] = { x: 0.6, y: 0.6 };
    expect(pointer(hand)).toEqual({ x: 0.8, y: 0.3, pinch: false });
    hand[4] = { x: 0.22, y: 0.31 };
    expect(pointer(hand)?.pinch).toBe(true);
    expect(pointer([])).toBeNull();
    const p = new PinchClicker();
    expect([p.edge(false), p.edge(true), p.edge(true), p.edge(false), p.edge(true)]).toEqual([false, true, false, false, true]);
  });

  it("clicks buttons but never an approval card", () => {
    document.body.innerHTML = `<button id="ok">Next</button><div class="approval"><button id="send">Approve</button></div>`;
    const ok = document.getElementById("ok")!;
    const send = document.getElementById("send")!;
    const okClick = vi.fn();
    const sendClick = vi.fn();
    ok.addEventListener("click", okClick);
    send.addEventListener("click", sendClick);
    document.elementFromPoint = vi.fn().mockReturnValueOnce(ok).mockReturnValueOnce(send);
    expect(clickAt(0.1, 0.1)).toBe("Next");
    expect(clickAt(0.5, 0.5)).toBeNull();
    expect(okClick).toHaveBeenCalledOnce();
    expect(sendClick).not.toHaveBeenCalled();
  });

  it("knows when a question is about the camera", () => {
    for (const q of ["what am I looking at", "What do you see?", "what's this I'm holding", "look at this"]) expect(ASKS_CAMERA.test(q)).toBe(true);
    for (const q of ["what's on my screen", "look at my screen", "what's the weather"]) expect(ASKS_CAMERA.test(q)).toBe(false);
  });
});


describe("camera quick scans", () => {
  it("offers distinct one-frame tasks without continuous upload", () => {
    expect(CAMERA_SCAN_PRESETS.map((p) => p.id)).toEqual(["identify", "read-text", "explain"]);
    expect(CAMERA_SCAN_PRESETS[0].question).toMatch(/If you are unsure, say so/);
    expect(CAMERA_SCAN_PRESETS[1].question).toMatch(/instead of guessing/);
    expect(CAMERA_SCAN_PRESETS[2].question).toMatch(/Do not infer private details/);
  });
});
