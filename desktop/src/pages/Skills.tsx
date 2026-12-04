import { useEffect, useMemo, useState } from "react";
import { api, type SkillPack, type SkillPacks } from "../api";

/** Instruction packs Atlas can load (Superpowers, Caveman, Atlas game dev, your own). Read-only: shows what each says. */
export function Skills() {
  const [data, setData] = useState<SkillPacks | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<SkillPack | null>(null);

  useEffect(() => {
    api.skillPacks().then(setData).catch((e) => setError((e as Error).message));
  }, []);

  const groups = useMemo(() => {
    const out: Record<string, SkillPack[]> = {};
    const needle = q.trim().toLowerCase();
    for (const s of data?.skills ?? []) {
      if (needle && !`${s.name} ${s.description}`.toLowerCase().includes(needle)) continue;
      (out[s.pack] ??= []).push(s);
    }
    return out;
  }, [data, q]);

  async function show(name: string) {
    try {
      setOpen(await api.skillPack(name));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="page">
      <h2>Skills</h2>
      <p className="muted">
        Instructions Atlas reads when a job matches them. They only change how Atlas works; every action still goes
        through your approvals.
      </p>
      {error && <p className="warn-text">{error}</p>}
      <input className="input" placeholder="Search skills" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search skills" />
      {data?.problems.length ? (
        <section className="panel glass">
          <h3>Skipped</h3>
          <ul className="small">{data.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </section>
      ) : null}
      {Object.entries(groups).map(([pack, skills]) => {
        const info = data?.packs[pack];
        return (
          <section className="panel glass" key={pack} data-testid={`pack-${pack}`}>
            <div className="row spread">
              <h3>{info?.title ?? pack}</h3>
              <span className="muted small">
                {info?.by ? `by ${info.by}` : ""} {info?.license ? `· ${info.license}` : ""}
              </span>
            </div>
            <ul className="skill-list">
              {skills.map((s) => (
                <li key={s.name}>
                  <button className="linklike" onClick={() => show(s.name)}>{s.name}</button>
                  <span className="muted small"> {s.description}</span>
                  {s.warnings.length > 0 && <span className="warn-text small"> ⚠ {s.warnings.join("; ")}</span>}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {data?.user_dir && <p className="muted small">Add your own: a folder with a SKILL.md inside {data.user_dir}</p>}
      {open && (
        <div className="modal-back" onClick={() => setOpen(null)}>
          <div className="modal glass" role="dialog" aria-label={open.name} onClick={(e) => e.stopPropagation()}>
            <div className="row spread">
              <h3>{open.name}</h3>
              <button className="btn" onClick={() => setOpen(null)}>Close</button>
            </div>
            {open.source && <p className="muted small">From {open.source} ({open.license})</p>}
            <pre className="skill-body">{open.body}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
