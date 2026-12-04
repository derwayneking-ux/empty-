// Live camera vision and hand-gesture control, all on this computer (MediaPipe, free, no account).
//
// The camera is off until the person turns it on. Frames are read by two small models bundled with Atlas:
// an object detector (boxes and names for about 80 everyday things) and a hand-gesture recogniser. No frame leaves the
// computer, except one picture when the person asks "what am I looking at?", which goes to a brain that can see.
//
// Gestures never approve anything: approval cards ignore the hand pointer, so sending, buying or calling still needs
// a real click or a spoken "yes".

export type GestureAction = "stop" | "mute" | "listen" | "look" | "volume_up" | "volume_down" | "pointer";

export const GESTURES: Record<string, { action: GestureAction; label: string }> = {
  Open_Palm: { action: "stop", label: "Open hand: stop talking" },
  Closed_Fist: { action: "mute", label: "Fist: microphone on or off" },
  Pointing_Up: { action: "listen", label: "Point up: listen now" },
  Victory: { action: "look", label: "Peace sign: what am I looking at?" },
  Thumb_Up: { action: "volume_up", label: "Thumb up: louder" },
  Thumb_Down: { action: "volume_down", label: "Thumb down: quieter" },
  ILoveYou: { action: "pointer", label: "Rock on: hand pointer on or off (pinch to click)" },
};

export const HOLD_MS = 600; // a gesture must be held this long, so a passing hand doesn't trigger anything
export const COOLDOWN_MS = 1500; // and the same gesture can't fire again straight away

export { CAMERA_SCAN_PRESETS } from "./camera-presets.mjs";

/** Turns a stream of per-frame gesture guesses into deliberate actions. */
export class GestureMapper {
  private current: string | null = null;
  private since = 0;
  private fired = false;
  private last: Record<string, number> = {};

  constructor(private minScore = 0.6) {}

  feed(gesture: string | null, score: number, t: number): GestureAction | null {
    const g = gesture && gesture !== "None" && score >= this.minScore && GESTURES[gesture] ? gesture : null;
    if (g !== this.current) {
      this.current = g;
      this.since = t;
      this.fired = false;
      return null;
    }
    if (!g || this.fired || t - this.since < HOLD_MS) return null;
    if (t - (this.last[g] ?? -Infinity) < COOLDOWN_MS) return null;
    this.fired = true;
    this.last[g] = t;
    return GESTURES[g].action;
  }
}

export interface Point {
  x: number;
  y: number;
}

const dist = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);

/** Where the index fingertip points (0..1 across the window, mirrored like a mirror) and whether it's pinching. */
export function pointer(hand: Point[]): { x: number; y: number; pinch: boolean } | null {
  if (!hand || hand.length < 21) return null;
  const size = dist(hand[0], hand[9]) || 1; // wrist to middle knuckle: how big the hand looks
  const tip = hand[8];
  return { x: 1 - tip.x, y: tip.y, pinch: dist(hand[4], hand[8]) / size < 0.28 };
}

/** A pinch clicks once when the fingers close, not on every frame they stay closed. */
export class PinchClicker {
  private down = false;
  edge(pinch: boolean): boolean {
    const click = pinch && !this.down;
    this.down = pinch;
    return click;
  }
}

/** Click the button under the hand pointer. Approval cards and anything marked data-no-gesture are never clicked. */
export function clickAt(x: number, y: number, doc: Document = document): string | null {
  const el = doc.elementFromPoint(x * doc.documentElement.clientWidth, y * doc.documentElement.clientHeight) as HTMLElement | null;
  const target = el?.closest<HTMLElement>("button, a, [role=button], summary, input[type=checkbox]");
  if (!target || target.closest(".approval, [data-no-gesture]") || (target as HTMLButtonElement).disabled) return null;
  target.click();
  return target.textContent?.trim().slice(0, 40) || target.getAttribute("aria-label") || "button";
}

export const ASKS_CAMERA = /\b(what (am i|are we) (looking at|holding|showing you)|what (do|can) you see|what'?s (this|that) (in my hand|i'?m holding)|what'?s in front of (me|the camera)|look at (this|what i'?m holding))\b/i;

export interface Detection {
  label: string;
  score: number;
  box: { x: number; y: number; w: number; h: number }; // in video pixels
}

// --------------------------------------------------------------------------- the models (loaded on first use)

type Vision = typeof import("@mediapipe/tasks-vision");
let loading: Promise<{ objects: any; hands: any }> | null = null; // eslint-disable-line @typescript-eslint/no-explicit-any

export function loadModels(): Promise<{ objects: any; hands: any }> { // eslint-disable-line @typescript-eslint/no-explicit-any
  if (!loading) {
    loading = (async () => {
      const mp: Vision = await import("@mediapipe/tasks-vision");
      const files = await mp.FilesetResolver.forVisionTasks("/vision");
      // On the processor (XNNPACK): the detector is a small 8-bit model that the graphics path doesn't run
      // reliably (it found nothing on 27 Nov), and the hand model is processor-only anyway.
      const objects = await mp.ObjectDetector.createFromOptions(files, {
        baseOptions: { modelAssetPath: "/vision/efficientdet_lite0.tflite", delegate: "CPU" },
        runningMode: "VIDEO", scoreThreshold: 0.45, maxResults: 8,
      });
      const hands = await mp.GestureRecognizer.createFromOptions(files, {
        baseOptions: { modelAssetPath: "/vision/gesture_recognizer.task", delegate: "CPU" },
        runningMode: "VIDEO", numHands: 1,
      });
      return { objects, hands };
    })().catch((e) => {
      loading = null;
      throw e;
    });
  }
  return loading;
}

/** One camera frame as a JPEG data URL, small enough to send quickly. */
export function snapshot(video: HTMLVideoElement, maxSide = 768): string {
  const k = Math.min(1, maxSide / Math.max(video.videoWidth || 1, video.videoHeight || 1));
  const c = document.createElement("canvas");
  c.width = Math.round((video.videoWidth || 640) * k);
  c.height = Math.round((video.videoHeight || 480) * k);
  c.getContext("2d")?.drawImage(video, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.82);
}
