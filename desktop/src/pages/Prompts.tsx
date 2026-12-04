import { useEffect, useState } from "react";
import { api, type PromptGroup } from "../api";

const FAV_KEY = "atlas.prompts.favs";

function loadFavs(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(FAV_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** Ready-made things to ask. "Use" puts the text in the Home box so the person can fill in the [brackets]. */
export function Prompts({ onUse }: { onUse: (text: string) => void }) {
  const [groups, setGroups] = useState<PromptGroup[]>([]);
  const [q, setQ] = useState("");
  const [favs, setFavs] = useState<string[]>(loadFavs);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => api.prompts(q).then(setGroups).catch((e) => setError((e as Error).message)), 200);
    return () => clearTimeout(t);
  }, [q]);

  function toggle(text: string) {
    const next = favs.includes(text) ? favs.filter((f) => f !== text) : [...favs, text];
    setFavs(next);
    try {
      localStorage.setItem(FAV_KEY, JSON.stringify(next));
    } catch {
      /* storage unavailable */
    }
  }

  const row = (text: string) => (
    <li key={text} className="row spread prompt-row">
      <span>{text}</span>
      <span className="row">
        <button className="linklike" aria-label={favs.includes(text) ? "Remove favourite" : "Add favourite"} onClick={() => toggle(text)}>
          {favs.includes(text) ? "★" : "☆"}
        </button>
        <button className="btn" onClick={() => onUse(text)}>Use</button>
      </span>
    </li>
  );

  return (
    <div className="page">
      <h2>Prompt library</h2>
      <p className="muted">Pick one, fill in the [brackets] on Home, and send.</p>
      {error && <p className="warn-text">{error}</p>}
      <input className="input" placeholder="Search prompts" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search prompts" />
      {favs.length > 0 && (
        <section className="panel glass">
          <h3>Favourites</h3>
          <ul className="plain">{favs.map(row)}</ul>
        </section>
      )}
      {groups.map((g) => (
        <section className="panel glass" key={g.category}>
          <h3>{g.category}</h3>
          <ul className="plain">{g.prompts.map((p) => row(p.text))}</ul>
        </section>
      ))}
      {groups.length === 0 && !error && <p className="muted">Nothing matches.</p>}
    </div>
  );
}
