import { useEffect, useRef } from "react";
import { ACCENTS, type ReactorState } from "./Reactor";

/**
 * A living sphere of particles. It breathes when idle, ripples with your voice while listening, swirls while
 * thinking, pulses with Atlas's own voice while speaking and turns red and still on errors. Drawn on a 2D canvas
 * (points on a rotating 3D sphere, projected), so it needs no WebGL and stays light on older PCs.
 */
export function ParticleOrb({
  state,
  level,
  label,
  accent = "cyan",
  size = 420,
}: {
  state: ReactorState;
  level: { current: number };
  label: string;
  accent?: string;
  size?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef(state);
  stateRef.current = state;
  const labelRef = useRef(label);
  labelRef.current = label;
  const accentRef = useRef(accent);
  accentRef.current = accent;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Fibonacci sphere: evenly spread points, each with its own wobble phase.
    const N = 900;
    const pts = Array.from({ length: N }, (_, i) => {
      const y = 1 - (i / (N - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const th = i * Math.PI * (3 - Math.sqrt(5));
      return { x: Math.cos(th) * r, y, z: Math.sin(th) * r, ph: Math.random() * Math.PI * 2, sp: 0.6 + Math.random() * 0.8 };
    });
    let raf = 0;
    let rotY = 0;
    let rotX = 0.35;
    let smooth = 0;
    let last = performance.now();

    const draw = (now: number) => {
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth || size;
      const h = canvas.clientHeight || size;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const st = stateRef.current;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const t = now / 1000;
      smooth += (Math.min(1, level.current) - smooth) * 0.25;

      const err = st === "offline" || st === "stopped";
      const col = err ? { main: "#ff5d6c", glow: "rgba(255,93,108,0.9)" } : ACCENTS[accentRef.current] ?? ACCENTS.cyan;
      const speed = reduce ? 0 : st === "thinking" || st === "building" ? 1.6 : st === "speaking" ? 0.6 : err ? 0.05 : 0.25;
      rotY += dt * speed;
      rotX = 0.35 + Math.sin(t * 0.3) * 0.15;

      const cx = w / 2;
      const cy = h / 2;
      const R = Math.min(w, h) * 0.32;
      const voice = st === "listening" || st === "hearing" || st === "speaking" ? smooth : 0;
      const breathe = reduce ? 0 : Math.sin(t * 1.4) * 0.025;

      // soft core glow
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * (1.35 + voice * 0.5));
      g.addColorStop(0, col.glow.replace("0.9", String(0.22 + voice * 0.35)));
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, R * (1.35 + voice * 0.5), 0, Math.PI * 2);
      ctx.fill();

      const cY = Math.cos(rotY);
      const sY = Math.sin(rotY);
      const cX = Math.cos(rotX);
      const sX = Math.sin(rotX);
      ctx.fillStyle = col.main;
      for (const p of pts) {
        // ripple: voice pushes points outward in waves; thinking adds a swirl band
        let k = 1 + breathe + voice * 0.35 * Math.sin(p.ph + t * 9 * p.sp);
        if (st === "thinking" || st === "building") k += 0.08 * Math.sin(p.y * 8 - t * 6);
        let x = p.x * k;
        const y0 = p.y * k;
        let z = p.z * k;
        const x1 = x * cY - z * sY;
        z = x * sY + z * cY;
        x = x1;
        const y = y0 * cX - z * sX;
        z = y0 * sX + z * cX;
        const depth = (z + 1.6) / 2.6; // 0 (back) .. 1 (front)
        const persp = 1 / (1.9 - z * 0.45);
        const sx = cx + x * R * persp * 1.6;
        const sy = cy + y * R * persp * 1.6;
        ctx.globalAlpha = 0.15 + depth * 0.85;
        const s = 0.6 + depth * 1.6 + voice * 1.2;
        ctx.fillRect(sx - s / 2, sy - s / 2, s, s);
      }
      ctx.globalAlpha = 1;

      ctx.font = `600 ${Math.round(R * 0.2)}px Inter, system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.shadowColor = col.glow;
      ctx.shadowBlur = 18;
      ctx.fillStyle = "#fff";
      ctx.fillText(labelRef.current.toUpperCase(), cx, cy);
      ctx.shadowBlur = 0;

      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [level, size]);

  return <canvas ref={ref} className="reactor" style={{ width: size, height: size }} data-testid="reactor" data-state={state} aria-label={`${label} is ${state}`} role="img" />;
}
