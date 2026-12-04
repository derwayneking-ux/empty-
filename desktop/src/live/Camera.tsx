import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { CAMERA_SCAN_PRESETS, GESTURES, GestureMapper, PinchClicker, clickAt, loadModels, pointer, snapshot, type Detection, type GestureAction } from "./vision";
import { attachCameraStream, releaseCameraStream } from "./camera-stream.mjs";

const load = (k: string, d: string) => {
  try {
    return localStorage.getItem(k) ?? d;
  } catch {
    return d;
  }
};
const store = (k: string, v: string) => {
  try {
    localStorage.setItem(k, v);
  } catch {
    /* private window */
  }
};

/** The camera card on the Live HUD: object boxes, hand gestures, and "what am I looking at?". Off until switched on. */
export function CameraCard({ name, onAction, onAnswer, lookRef }: {
  name: string;
  onAction: (a: GestureAction) => void;
  onAnswer: (text: string) => void;
  lookRef: React.MutableRefObject<((q?: string) => Promise<void>) | null>;
}) {
  const [on, setOn] = useState(false); // never on by itself when the HUD opens
  const [hands, setHands] = useState(() => load("atlas.cam.hands", "1") === "1");
  const [boxes, setBoxes] = useState(() => load("atlas.cam.boxes", "1") === "1");
  const [state, setState] = useState<"off" | "starting" | "on" | "error">("off");
  const [err, setErr] = useState<string | null>(null);
  const [seen, setSeen] = useState<Detection[]>([]);
  const [gesture, setGesture] = useState<string | null>(null);
  const [fired, setFired] = useState<string | null>(null);
  const [aim, setAim] = useState<{ x: number; y: number; pinch: boolean } | null>(null);
  const [pointerOn, setPointerOn] = useState(false);
  const [looking, setLooking] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const seenRef = useRef<Detection[]>([]);
  const pointerRef = useRef(false);
  pointerRef.current = pointerOn;
  const actRef = useRef(onAction);
  actRef.current = onAction;

  async function look(question = "What am I looking at?") {
    const v = video.current;
    if (!v || state !== "on") return onAnswer(`Turn the camera on first, then ask me again.`);
    setLooking(true);
    try {
      const r = await api.cameraLook(snapshot(v), question, seenRef.current.map((d) => d.label));
      onAnswer(r.answer || "I couldn't make that out.");
    } catch (e) {
      onAnswer((e as Error).message);
    } finally {
      setLooking(false);
    }
  }
  lookRef.current = on ? look : null;

  useEffect(() => {
    if (!on) {
      setState("off");
      return;
    }
    let stream: MediaStream | null = null;
    let stop = false;
    let raf = 0;
    const mapper = new GestureMapper();
    const pinch = new PinchClicker();
    setState("starting");
    setErr(null);
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
        if (!attachCameraStream(stream, video.current, () => stop)) {
          stream = null;
          return;
        }
        const v = video.current!;
        await v.play();
        const models = await loadModels();
        if (stop) return;
        setState("on");
        let frame = 0;
        let lastT = -1;
        const tick = () => {
          if (stop) return;
          raf = requestAnimationFrame(tick);
          const t = performance.now();
          if (v.readyState < 2 || t - lastT < 66) return; // about 15 looks a second is plenty
          lastT = t;
          frame++;
          if (boxesRef.current && frame % 3 === 0) {
            const res = models.objects.detectForVideo(v, t);
            const found: Detection[] = (res.detections || []).map((d: any) => ({ // eslint-disable-line @typescript-eslint/no-explicit-any
              label: d.categories?.[0]?.categoryName ?? "thing",
              score: d.categories?.[0]?.score ?? 0,
              box: { x: d.boundingBox.originX, y: d.boundingBox.originY, w: d.boundingBox.width, h: d.boundingBox.height },
            }));
            seenRef.current = found;
            setSeen(found);
          } else if (!boxesRef.current && seenRef.current.length) {
            seenRef.current = [];
            setSeen([]);
          }
          if (handsRef.current) {
            const g = models.hands.recognizeForVideo(v, t);
            const top = g.gestures?.[0]?.[0];
            const name = top?.categoryName ?? null;
            setGesture(name && name !== "None" ? name : null);
            const act = mapper.feed(name, top?.score ?? 0, t);
            if (act) {
              setFired(GESTURES[name!]?.label ?? act);
              if (act === "pointer") setPointerOn((p) => !p);
              else if (act === "look") void lookRefLocal.current?.();
              else actRef.current(act);
            }
            const p = pointerRef.current ? pointer(g.landmarks?.[0] ?? []) : null;
            setAim(p);
            if (p && pinch.edge(p.pinch)) {
              const what = clickAt(p.x, p.y);
              if (what) setFired(`Pinch: pressed ${what}`);
            }
          }
          draw(canvas.current, v, seenRef.current);
        };
        tick();
      } catch (e) {
        if (stop) {
          releaseCameraStream(stream, video.current);
          stream = null;
          return;
        }
        const m = (e as Error).name === "NotAllowedError"
          ? "Camera permission was refused. Allow the camera for Atlas, then switch it on again."
          : `The camera didn't start: ${(e as Error).message}`;
        releaseCameraStream(stream, video.current);
        stream = null;
        setSeen([]);
        seenRef.current = [];
        setErr(m);
        setState("error");
      }
    })();
    return () => {
      stop = true;
      cancelAnimationFrame(raf);
      releaseCameraStream(stream, video.current);
      setSeen([]);
      setGesture(null);
      setAim(null);
      setPointerOn(false);
    };
  }, [on]);
  const handsRef = useRef(hands);
  handsRef.current = hands;
  const boxesRef = useRef(boxes);
  boxesRef.current = boxes;
  const lookRefLocal = useRef<(() => Promise<void>) | null>(null);
  lookRefLocal.current = () => look();

  useEffect(() => {
    if (!fired) return;
    const t = setTimeout(() => setFired(null), 2200);
    return () => clearTimeout(t);
  }, [fired]);

  const counts = Object.entries(seen.reduce<Record<string, number>>((a, d) => ((a[d.label] = (a[d.label] ?? 0) + 1), a), {}));
  return (
    <div className="hud-card camera-card" data-testid="camera-card">
      <span className="hud-tag">VISION // {state === "on" ? "LIVE" : state.toUpperCase()}</span>
      <div className="row cam-controls">
        <button className={`hud-btn ${on ? "on" : ""}`} onClick={() => setOn((o) => !o)} aria-pressed={on}>
          {on ? "Camera off" : "Camera on"}
        </button>
        <label className="small"><input type="checkbox" checked={boxes} onChange={(e) => { setBoxes(e.target.checked); store("atlas.cam.boxes", e.target.checked ? "1" : "0"); }} /> Boxes</label>
        <label className="small"><input type="checkbox" checked={hands} onChange={(e) => { setHands(e.target.checked); store("atlas.cam.hands", e.target.checked ? "1" : "0"); }} /> Hand control</label>
        {on && <button className="hud-btn" disabled={looking || state !== "on"} onClick={() => look()}>{looking ? "Scanning…" : "Quick scan"}</button>}
      </div>
      {on && state === "on" && (
        <div className="row cam-controls cam-scan-presets" aria-label="Quick camera scans">
          {CAMERA_SCAN_PRESETS.map((preset) => (
            <button key={preset.id} type="button" className="hud-btn" disabled={looking} onClick={() => void look(preset.question)}>
              {preset.label}
            </button>
          ))}
        </div>
      )}
      {err && <p className="warn-text small">{err}</p>}
      <div className={`cam-view ${on ? "" : "hidden"}`}>
        <video ref={video} muted playsInline />
        <canvas ref={canvas} />
        {on && <span className="cam-dot" title="Camera is on">● CAMERA ON</span>}
      </div>
      {on && state === "starting" && <p className="muted small">Starting the camera and loading the on-device models…</p>}
      {on && state === "on" && (
        <p className="muted small">
          {counts.length ? counts.map(([l, n]) => `${n > 1 ? n + " " : ""}${l}`).join(", ") : "Nothing recognised yet."}
          {hands && gesture ? ` · hand: ${gesture.replace("_", " ").toLowerCase()}` : ""}
        </p>
      )}
      {fired && <p className="cam-fired small">{fired}</p>}
      {!on && <p className="muted small">Off. Everything the camera sees stays on this computer. Only when you ask {name} to scan is one picture sent to a brain that can see.</p>}
      {on && <p className="muted small">Live detection stays on this computer. A single frame is sent for analysis only when you press a scan button.</p>}
      {on && hands && (
        <details className="small">
          <summary>Gestures</summary>
          <ul className="muted">
            {Object.values(GESTURES).map((g) => <li key={g.action}>{g.label}</li>)}
            <li>Gestures never approve sending, buying or calling.</li>
          </ul>
        </details>
      )}
      {pointerOn && aim && (
        <div className={`hand-pointer ${aim.pinch ? "pinch" : ""}`} style={{ left: `${aim.x * 100}vw`, top: `${aim.y * 100}vh` }} aria-hidden />
      )}
    </div>
  );
}

function draw(c: HTMLCanvasElement | null, v: HTMLVideoElement, found: Detection[]) {
  if (!c) return;
  if (c.width !== v.videoWidth || c.height !== v.videoHeight) {
    c.width = v.videoWidth;
    c.height = v.videoHeight;
  }
  const g = c.getContext("2d");
  if (!g) return;
  g.clearRect(0, 0, c.width, c.height);
  const accent = getComputedStyle(c).getPropertyValue("--accent").trim() || "#41e3ff";
  g.lineWidth = 2;
  g.font = "600 14px ui-monospace, monospace";
  for (const d of found) {
    const x = c.width - d.box.x - d.box.w; // the video is shown mirrored, so the boxes are too
    g.strokeStyle = accent;
    g.strokeRect(x, d.box.y, d.box.w, d.box.h);
    const tag = `${d.label.toUpperCase()} ${Math.round(d.score * 100)}%`;
    const w = g.measureText(tag).width + 10;
    g.fillStyle = "rgba(2, 10, 22, 0.8)";
    g.fillRect(x, Math.max(0, d.box.y - 20), w, 20);
    g.fillStyle = accent;
    g.fillText(tag, x + 5, Math.max(14, d.box.y - 5));
  }
}
