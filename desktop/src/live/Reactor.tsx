import { useEffect, useRef } from "react";

export type ReactorState = "idle" | "listening" | "hearing" | "thinking" | "speaking" | "waiting" | "building" | "offline" | "stopped";

export const ACCENTS: Record<string, { main: string; glow: string; soft: string }> = {
  cyan: { main: "#5fe1ff", glow: "rgba(64, 200, 255, 0.9)", soft: "rgba(64, 200, 255, 0.18)" },
  crimson: { main: "#ff3f7a", glow: "rgba(255, 40, 110, 0.9)", soft: "rgba(255, 40, 110, 0.18)" },
  gold: { main: "#ffc85a", glow: "rgba(255, 190, 70, 0.9)", soft: "rgba(255, 190, 70, 0.18)" },
};

/**
 * The HUD's animated core. Motion follows Atlas's real state and the live voice level (`level.current`, 0..1):
 * it spins up while thinking, swells with your voice while listening and with its own voice while speaking.
 */
export function Reactor({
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
    const born = performance.now();
    let raf = 0;
    let smooth = 0;
    let spin = 0;
    let last = born;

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
      const target = st === "offline" || st === "stopped" ? 0 : level.current;
      smooth += (target - smooth) * 0.25;
      const speed = st === "thinking" || st === "building" ? 2.6 : st === "offline" ? 0.15 : 0.6;
      spin += dt * speed * (reduce ? 0.2 : 1);
      const a = ACCENTS[accentRef.current] ?? ACCENTS.cyan;
      const main = st === "offline" || st === "stopped" ? "#55606e" : st === "waiting" ? "#ffb84d" : a.main;
      const glow = st === "offline" || st === "stopped" ? "rgba(90,100,120,0.4)" : st === "waiting" ? "rgba(255,170,60,0.8)" : a.glow;
      const cx = w / 2;
      const cy = h / 2;
      const R = Math.min(w, h) * 0.42;
      const intro = reduce ? 1 : Math.min(1, (now - born) / 1800);
      const ease = 1 - Math.pow(1 - intro, 3);
      const breathe = 1 + smooth * 0.12 + Math.sin(now / 900) * 0.01;

      // Tilted ring helper: rings start as spinning ellipses and settle flat (the "assembly" on wake).
      const ring = (r: number, axis: number, fn: () => void) => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(axis * (1 - ease));
        ctx.scale(1, 0.18 + 0.82 * ease);
        ctx.translate(-cx, -cy);
        fn();
        ctx.restore();
        void r;
      };

      ctx.lineCap = "round";
      // Outer dashed orbit
      ring(R, 1.2, () => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(spin * 0.25);
        ctx.setLineDash([2, 7]);
        ctx.strokeStyle = main;
        ctx.globalAlpha = 0.45;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(0, 0, R * 0.98, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
      });

      // Tick ring
      ring(R, -0.9, () => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(-spin * 0.15);
        ctx.strokeStyle = main;
        for (let i = 0; i < 72; i++) {
          const ang = (i / 72) * Math.PI * 2;
          const major = i % 6 === 0;
          const r1 = R * 0.84;
          const r2 = r1 + (major ? R * 0.06 : R * 0.03) * (1 + smooth * 0.8);
          ctx.globalAlpha = major ? 0.9 : 0.4;
          ctx.lineWidth = major ? 1.6 : 1;
          ctx.beginPath();
          ctx.moveTo(Math.cos(ang) * r1, Math.sin(ang) * r1);
          ctx.lineTo(Math.cos(ang) * r2, Math.sin(ang) * r2);
          ctx.stroke();
        }
        ctx.restore();
      });

      // Segmented ring
      ring(R, 0.7, () => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(spin * 0.5);
        const segs = 12;
        for (let i = 0; i < segs; i++) {
          const s0 = (i / segs) * Math.PI * 2 + 0.06;
          const s1 = ((i + 1) / segs) * Math.PI * 2 - 0.06;
          const lit = (Math.sin(now / 300 + i) + 1) / 2;
          ctx.globalAlpha = 0.35 + 0.5 * Math.max(smooth, st === "thinking" || st === "building" ? lit : 0.2);
          ctx.strokeStyle = main;
          ctx.lineWidth = R * 0.035;
          ctx.beginPath();
          ctx.arc(0, 0, R * 0.72, s0, s1);
          ctx.stroke();
        }
        ctx.restore();
      });

      // Inner glowing ring
      ctx.save();
      ctx.shadowColor = glow;
      ctx.shadowBlur = 24 + smooth * 40;
      ctx.strokeStyle = main;
      ctx.globalAlpha = 0.95;
      ctx.lineWidth = R * (0.05 + smooth * 0.03);
      ctx.beginPath();
      ctx.arc(cx, cy, R * 0.5 * breathe * (0.6 + 0.4 * ease), 0, Math.PI * 2);
      ctx.stroke();
      ctx.lineWidth = 1.5;
      ctx.globalAlpha = 0.6;
      ctx.beginPath();
      ctx.arc(cx, cy, R * 0.42 * breathe, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Core fill
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 0.5);
      g.addColorStop(0, a.soft.replace("0.18", String(0.25 + smooth * 0.35)));
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, R * 0.5, 0, Math.PI * 2);
      ctx.fill();

      // Orbiting sparks while working
      if (st === "thinking" || st === "building" || st === "speaking") {
        for (let i = 0; i < 3; i++) {
          const ang = spin * (1.5 + i * 0.4) + (i * Math.PI * 2) / 3;
          const rr = R * (0.6 + i * 0.05);
          ctx.save();
          ctx.shadowColor = glow;
          ctx.shadowBlur = 12;
          ctx.fillStyle = main;
          ctx.beginPath();
          ctx.arc(cx + Math.cos(ang) * rr, cy + Math.sin(ang) * rr, 2.4, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
      }

      // Corner brackets
      ctx.save();
      ctx.strokeStyle = main;
      ctx.globalAlpha = 0.55 * ease;
      ctx.lineWidth = 1.4;
      const b = R * 1.12;
      const l = R * 0.08;
      for (const [sx, sy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
        ctx.beginPath();
        ctx.moveTo(cx + sx * b, cy + sy * (b - l));
        ctx.lineTo(cx + sx * b, cy + sy * b);
        ctx.lineTo(cx + sx * (b - l), cy + sy * b);
        ctx.stroke();
      }
      ctx.restore();

      // Name
      const text = labelRef.current.toUpperCase();
      ctx.save();
      ctx.globalAlpha = ease;
      ctx.font = `800 ${Math.max(12, R * (text.length > 6 ? 0.16 : 0.2))}px "Orbitron", "Segoe UI", system-ui, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.shadowColor = glow;
      ctx.shadowBlur = 18 + smooth * 20;
      ctx.fillStyle = "#f4fbff";
      ctx.fillText(text, cx, cy);
      ctx.restore();

      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [level, size]);

  return <canvas ref={ref} className="reactor" data-testid="reactor" data-state={state} style={{ width: size, height: size }} aria-label={`${label}: ${state}`} />;
}
