import { useEffect, useRef, useState } from "react";
import { api, type Health, type Reminder } from "../api";
import { say } from "../live/voice";

/** Reminders reach the person wherever they are in the app: a card on screen and a spoken line.
 * The core hands each due reminder out once, so two open windows never repeat one. */
export function Reminders({ health }: { health: Health | null }) {
  const [items, setItems] = useState<(Reminder & { key: number })[]>([]);
  const healthRef = useRef(health);
  healthRef.current = health;

  useEffect(() => {
    let alive = true;
    const poll = () =>
      api
        .dueReminders()
        .then(({ due }) => {
          if (!alive || !due.length) return;
          setItems((l) => [...l, ...due.map((d) => ({ ...d, key: Math.random() }))].slice(-5));
          const h = healthRef.current;
          const who = h?.user_name ? `, ${h.user_name.split(" ")[0]}` : "";
          for (const d of due) {
            if (d.kind === "timer") chime();
            const line =
              d.kind === "timer" ? `Time's up${who}. ${d.text}.` : d.kind === "event" ? `Heads up${who}: ${d.text} starts at ${clock(d.at)}.` : d.kind === "briefing" ? `${d.text}${who}.` : `Reminder${who}: ${d.text}.`;
            say(line, { fish: !!h?.tts_configured }).catch(() => {});
          }
        })
        .catch(() => {});
    poll();
    const id = window.setInterval(poll, 5000); // often enough that a timer rings on time
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  if (!items.length) return null;
  return (
    <div className="reminders" role="status" aria-live="polite" data-testid="reminders">
      {items.map((r) => (
        <div key={r.key} className="reminder glass">
          <span className="tag">{r.kind === "timer" ? "timer" : r.kind === "event" ? "coming up" : r.kind === "briefing" ? "briefing" : "reminder"}</span>
          <div className="grow">
            <strong>{r.text}</strong>
            <div className="muted small">
              {clock(r.at)}
              {r.location ? ` · ${r.location}` : ""}
            </div>
          </div>
          {r.kind === "briefing" && (
            <button className="btn small" onClick={() => api.briefing().then((b) => b.latest && say(b.latest.spoken, { fish: !!healthRef.current?.tts_configured })).catch(() => {})}>
              Read it
            </button>
          )}
          {r.kind === "todo" && (
            <button className="btn small" onClick={() => api.setTodoDone(r.id, true).finally(() => setItems((l) => l.filter((x) => x.key !== r.key)))}>Done</button>
          )}
          <button className="btn small" aria-label="Dismiss" onClick={() => setItems((l) => l.filter((x) => x.key !== r.key))}>✕</button>
        </div>
      ))}
    </div>
  );
}

export function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/** Three soft beeps, so a timer is heard even when speech is slow to start. */
function chime() {
  try {
    const ctx = new AudioContext();
    [0, 0.35, 0.7].forEach((t) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = 880;
      g.gain.setValueAtTime(0.0001, ctx.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t + 0.25);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + t);
      o.stop(ctx.currentTime + t + 0.3);
    });
    window.setTimeout(() => ctx.close().catch(() => {}), 1500);
  } catch {
    /* no audio device */
  }
}
