import { useEffect, useState } from "react";
import { api, type McpDoctor, type McpPreset, type McpServer } from "../api";

/** MCP servers Atlas may use: one-click presets (OpenClaw), paste-import, doctor/probe, on/off, filter, remove.
 *  Every call Atlas makes to one of these tools asks you first. */
export function McpServers() {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [file, setFile] = useState("");
  const [presets, setPresets] = useState<McpPreset[]>([]);
  const [preset, setPreset] = useState<McpPreset | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [paste, setPaste] = useState("");
  const [reports, setReports] = useState<Record<string, McpDoctor | string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  function take(r: { servers: McpServer[]; file: string }) {
    setServers(r.servers);
    setFile(r.file);
  }

  useEffect(() => {
    api.mcpServers().then(take).catch((e) => setMsg((e as Error).message));
    api.mcpPresets().then(setPresets).catch(() => {});
  }, []);

  async function act(key: string, f: () => Promise<void>) {
    setBusy(key);
    setMsg(null);
    try {
      await f();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function pickPreset(p: McpPreset) {
    setPreset(p);
    setValues(Object.fromEntries(p.fields.map((f) => [f.key, f.default ?? ""])));
  }

  const doctor = (name: string, probe: boolean) =>
    act(`doc-${name}`, async () => {
      if (probe && !confirm(`Probe ${name}? For a local server this starts its program on this PC.`)) return;
      try {
        const r = await api.mcpDoctor(name, probe);
        setReports((x) => ({ ...x, [name]: r }));
      } catch (e) {
        setReports((x) => ({ ...x, [name]: (e as Error).message }));
      }
    });

  return (
    <section className="panel glass" data-testid="mcp">
      <h3>Tool servers (MCP)</h3>
      <p className="muted small">
        Atlas asks before every call to these tools. A local server runs as a program on this PC without your keys;
        only add ones you trust. Settings live in {file || "mcp_servers.json"}.
      </p>
      {msg && <p className="warn-text">{msg}</p>}

      {servers.length === 0 && <p className="muted">No servers yet.</p>}
      <ul className="plain">
        {servers.map((s) => {
          const on = s.enabled !== false;
          const rep = reports[s.name];
          return (
            <li key={s.name} className="mcp-server" data-testid={`mcp-${s.name}`}>
              <div className="row spread">
                <div>
                  <strong>{s.name}</strong> <span className="muted small">{s.transport}</span>{" "}
                  <span className={on ? "ok-text small" : "warn-text small"}>{on ? "on" : "off"}</span>
                  <div className="muted small mono">{s.url ?? [s.command, ...(s.args ?? [])].join(" ")}</div>
                  {s.toolFilter && (
                    <div className="small">
                      {s.toolFilter.include.length > 0 && <>Only: {s.toolFilter.include.join(", ")} </>}
                      {s.toolFilter.exclude.length > 0 && <>Never: {s.toolFilter.exclude.join(", ")}</>}
                    </div>
                  )}
                  {s.last_error && <div className="warn-text small">{s.last_error}</div>}
                </div>
                <div className="row">
                  <button className="btn" disabled={!!busy} onClick={() => doctor(s.name, false)}>Doctor</button>
                  <button className="btn" disabled={!!busy || !on} onClick={() => doctor(s.name, true)}>Probe</button>
                  <button className="btn" disabled={!!busy}
                    onClick={() => act(`en-${s.name}`, async () => take(await api.mcpEnabled(s.name, !on)))}>
                    {on ? "Turn off" : "Turn on"}
                  </button>
                  <button className="btn danger" disabled={!!busy}
                    onClick={() => confirm(`Remove ${s.name}?`) && act(`rm-${s.name}`, async () => take(await api.mcpRemove(s.name)))}>
                    Remove
                  </button>
                </div>
              </div>
              {typeof rep === "string" && <p className="warn-text small">{rep}</p>}
              {rep && typeof rep !== "string" && (
                <ul className="plain small" data-testid={`doctor-${s.name}`}>
                  {rep.checks.map((c, i) => (
                    <li key={i}>
                      <span className={c.ok === true ? "ok-text" : c.ok === false ? "warn-text" : "muted"}>
                        {c.ok === true ? "✓" : c.ok === false ? "✗" : "!"}
                      </span>{" "}
                      {c.check}: {c.detail}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>

      <h4>Add one</h4>
      <div className="chips">
        {presets.map((p) => (
          <button key={p.id} className="chip" onClick={() => pickPreset(p)}>{p.name}</button>
        ))}
      </div>
      {preset && (
        <form className="mcp-preset"
          onSubmit={(e) => {
            e.preventDefault();
            act("preset", async () => {
              take(await api.mcpAddPreset(preset.id, values));
              setPreset(null);
              setMsg(`${preset.name} added. Press Probe to try it.`);
            });
          }}>
          <p className="muted small">{preset.about}</p>
          {preset.fields.map((f) => (
            <label key={f.key} className="field">
              {f.label}
              <input className="input" type={f.secret ? "password" : "text"} autoComplete="off" value={values[f.key] ?? ""}
                onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} />
            </label>
          ))}
          <div className="row">
            <button className="btn primary" type="submit" disabled={!!busy}>Add {preset.name}</button>
            <button className="btn" type="button" onClick={() => setPreset(null)}>Cancel</button>
          </div>
        </form>
      )}
      <label className="field">
        <span>Or paste a config (Claude Desktop, OpenClaw, VS Code) or <span className="mono">mcp add</span> lines</span>
        <textarea className="input" rows={5} value={paste} onChange={(e) => setPaste(e.target.value)} aria-label="Paste MCP config" />
      </label>
      <button className="btn" disabled={!paste.trim() || !!busy}
        onClick={() => act("import", async () => {
          const r = await api.mcpImport(paste);
          take(r);
          setPaste("");
          setMsg(`Added: ${r.added.join(", ")}`);
        })}>
        Import
      </button>
    </section>
  );
}
