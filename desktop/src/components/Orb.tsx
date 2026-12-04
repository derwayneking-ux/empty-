// Central visualization. Its motion reflects the core's real state, nothing else.

export type OrbState = "idle" | "thinking" | "waiting" | "listening" | "offline" | "stopped";

export function Orb({ state, compact = false }: { state: OrbState; compact?: boolean }) {
  return (
    <div className={`orb orb-${state} ${compact ? "orb-compact" : ""}`} data-testid="orb" data-state={state} aria-label={`Core state: ${state}`}>
      <div className="orb-ring ring-a" />
      <div className="orb-ring ring-b" />
      <div className="orb-ring ring-c" />
      <div className="orb-sphere">
        <svg viewBox="0 0 100 100" className="orb-star" aria-hidden="true">
          <defs>
            <radialGradient id="starGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#e8f6ff" />
              <stop offset="45%" stopColor="#5fb8ff" />
              <stop offset="100%" stopColor="#1f6fff" />
            </radialGradient>
          </defs>
          <path d="M50 8 C53 38 62 47 92 50 C62 53 53 62 50 92 C47 62 38 53 8 50 C38 47 47 38 50 8 Z" fill="url(#starGlow)" />
        </svg>
      </div>
    </div>
  );
}

export function Sparkline({ values, max = 100 }: { values: number[]; max?: number }) {
  const w = 220;
  const h = 70;
  if (values.length < 2) return <svg width="100%" height={h} viewBox={`0 0 ${w} ${h}`} />;
  const step = w / (values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - (Math.min(v, max) / max) * (h - 6) - 3).toFixed(1)}`);
  return (
    <svg width="100%" height={h} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-label="CPU usage history">
      <defs>
        <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="rgba(64,160,255,0.45)" />
          <stop offset="100%" stopColor="rgba(64,160,255,0)" />
        </linearGradient>
      </defs>
      <polygon points={`0,${h} ${pts.join(" ")} ${w},${h}`} fill="url(#sparkFill)" />
      <polyline points={pts.join(" ")} fill="none" stroke="#4aa8ff" strokeWidth="2" />
    </svg>
  );
}
