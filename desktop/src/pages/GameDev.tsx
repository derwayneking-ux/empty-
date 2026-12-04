import { useEffect, useState } from "react";
import { api, type CraftPlan, type GameTool, type Guide, type TechNode, type UnrealStatus } from "../api";
import { McpServers } from "./McpServers";

function Tree({ node, onOpen }: { node: TechNode; onOpen: (t: string) => void }) {
  return (
    <li>
      <button className="linklike" onClick={() => onOpen(node.title)}>{node.title}</button>
      <span className="muted small"> {node.size}</span>
      {node.children && node.children.length > 0 && (
        <ul>{node.children.map((c) => <Tree key={c.title} node={c} onOpen={onOpen} />)}</ul>
      )}
    </li>
  );
}

export function GameDev() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<{ name: string; count: number }[]>([]);
  const [tools, setTools] = useState<GameTool[]>([]);
  const [map, setMap] = useState<{ path: string[]; node: TechNode; source: string; license: string } | null>(null);
  const [guides, setGuides] = useState<Guide[]>([]);
  const [goal, setGoal] = useState("");
  const [inventory, setInventory] = useState("");
  const [plan, setPlan] = useState<CraftPlan | null>(null);
  const [unreal, setUnreal] = useState<UnrealStatus | null>(null);
  const [project, setProject] = useState("");
  const [error, setError] = useState<string | null>(null);
  const fail = (e: unknown) => setError((e as Error).message);

  useEffect(() => {
    api.gameCategories().then(setCategories).catch(fail);
    api.techMap("", 2).then(setMap).catch(fail);
    api.guides().then(setGuides).catch(fail);
    api.unrealStatus().then(setUnreal).catch(() => {});
    api.profile().then((p) => setProject(p.unreal_project ?? "")).catch(() => {});
  }, []);

  useEffect(() => {
    const t = setTimeout(() => api.gameTools(q, category).then((r) => setTools(r.tools)).catch(fail), 250);
    return () => clearTimeout(t);
  }, [q, category]);

  return (
    <div className="page">
      <h2>Game dev</h2>
      {error && <p className="warn-text">{error}</p>}

      <section className="panel glass">
        <h3>Find a tool</h3>
        <div className="row">
          <input className="input" placeholder="pixel art, level editor, audio…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search tools" />
          <select className="input" value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
            <option value="">All categories</option>
            {categories.map((c) => <option key={c.name} value={c.name}>{c.name} ({c.count})</option>)}
          </select>
        </div>
        <ul className="plain tool-list">
          {tools.map((t) => (
            <li key={t.url}>
              <a href={t.url} target="_blank" rel="noreferrer noopener">{t.name}</a>{" "}
              <span className="muted small">{t.category} · {t.tags.join(" ")}</span>
              <div className="small">{t.description}</div>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel glass">
        <h3>Craft planner</h3>
        <form className="row" onSubmit={(e) => { e.preventDefault(); api.craftPlan(goal, inventory).then(setPlan).catch(fail); }}>
          <input className="input" placeholder="16 torches" value={goal} onChange={(e) => setGoal(e.target.value)} aria-label="What to make" />
          <input className="input" placeholder="I have: 2 logs, 1 coal" value={inventory} onChange={(e) => setInventory(e.target.value)} aria-label="Inventory" />
          <button className="btn primary" disabled={!goal.trim()}>Plan</button>
        </form>
        {plan && (
          <div data-testid="craft-plan">
            <ol>{plan.steps.map((s, i) => <li key={i}>{s.text}</li>)}</ol>
            <p className="muted small">{plan.edition}. Gather: {Object.entries(plan.raw).map(([k, v]) => `${v} ${k}`).join(", ")}</p>
            <div className="row">
              <button className="btn" onClick={() => api.craftResult(goal, true).then(() => setError(null)).catch(fail)}>It worked</button>
              <button className="btn" onClick={() => api.craftResult(goal, false).catch(fail)}>It didn't</button>
            </div>
          </div>
        )}
      </section>

      <section className="panel glass">
        <h3>Unreal Engine</h3>
        {unreal ? (
          <ul className="plain small">
            <li><span className={unreal.unrealmcp.ok ? "ok-text" : "muted"}>UnrealMCP (port {unreal.unrealmcp.port})</span>: {unreal.unrealmcp.detail}</li>
            <li><span className={unreal.enginewire.ok ? "ok-text" : "muted"}>EngineWire</span>: {unreal.enginewire.detail}</li>
            {unreal.enginewire.note && !unreal.enginewire.detail.includes(unreal.enginewire.note) && <li className="muted">{unreal.enginewire.note}</li>}
          </ul>
        ) : <p className="muted">Checking…</p>}
        <form className="row" onSubmit={(e) => {
          e.preventDefault();
          api.saveProfile({ unreal_project: project }).then(() => api.unrealStatus()).then(setUnreal).catch(fail);
        }}>
          <input className="input" placeholder="Unreal project folder" value={project} onChange={(e) => setProject(e.target.value)} aria-label="Unreal project folder" />
          <button className="btn">Save</button>
        </form>
      </section>

      <McpServers />

      {map && (
        <section className="panel glass">
          <h3>Tech map</h3>
          <p className="muted small">{map.path.join(" › ")} · from {map.source} ({map.license})</p>
          <ul className="tree"><Tree node={map.node} onOpen={(t) => api.techMap(t, 2).then(setMap).catch(fail)} /></ul>
          {map.path.length > 1 && <button className="btn" onClick={() => api.techMap("", 2).then(setMap).catch(fail)}>Back to top</button>}
        </section>
      )}

      <section className="panel glass">
        <h3>Guides</h3>
        {guides.map((g) => (
          <details key={g.id}>
            <summary>{g.title} <span className="muted small">{g.kind}</span></summary>
            <p className="small">{g.summary}</p>
            {g.sections.map((s) => (
              <div key={s.title}>
                <h4>{s.title}</h4>
                <ul className="small">{s.items.map((it, i) => <li key={i}>{it}</li>)}</ul>
              </div>
            ))}
            <p className="small">{g.links.map((l) => <a key={l.url} href={l.url} target="_blank" rel="noreferrer noopener">{l.name} </a>)}
              <span className="muted">{g.source} · {g.license}</span></p>
          </details>
        ))}
      </section>
    </div>
  );
}
