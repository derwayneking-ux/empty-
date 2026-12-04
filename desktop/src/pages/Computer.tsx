import { useEffect, useState } from "react";
import { api, screenshotUrl, type AppInfo, type BrowserStatus, type ComputerStatus } from "../api";

const fmt = (t: number) => new Date(t * 1000).toLocaleTimeString();
const CAPS: [keyof NonNullable<ComputerStatus["capabilities"]>, string][] = [
  ["display", "Display"],
  ["accessibility", "Accessibility tree"],
  ["input", "Mouse and keyboard"],
  ["windows", "Window management"],
  ["screenshots", "Screenshots"],
  ["clipboard", "Clipboard"],
];

function verifiedLabel(v: boolean | null) {
  if (v === true) return <span className="badge st-completed">verified</span>;
  if (v === false) return <span className="badge st-failed">not verified</span>;
  return <span className="badge st-paused">unconfirmed</span>;
}

export function Computer({ tick }: { tick: number }) {
  const [status, setStatus] = useState<ComputerStatus | null>(null);
  const [browser, setBrowser] = useState<BrowserStatus | null>(null);
  const [apps, setApps] = useState<AppInfo[]>([]);
  const [shot, setShot] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.computerStatus().then(setStatus).catch((e) => setErr((e as Error).message));
    api.browserStatus().then(setBrowser).catch(() => setBrowser(null));
  }, [tick]);

  useEffect(() => {
    api.computerApps().then(setApps).catch(() => setApps([]));
  }, []);

  async function capture() {
    setErr(null);
    setBusy(true);
    try {
      const s = await api.takeScreenshot();
      setShot(s.id);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const caps = status?.capabilities;
  return (
    <div className="page computer">
      <section className="panel glass">
        <h2>Computer control</h2>
        {!status && <p className="muted">Loading…</p>}
        {status && !status.enabled && <p className="warn-text">Computer control is turned off (ASSISTANT_COMPUTER_CONTROL=off).</p>}
        {caps && (
          <>
            <p className="muted small">
              Adapter: {caps.backend} · Focused window:{" "}
              <span data-testid="focused-window">{status?.focused ? `${status.focused.title} (${status.focused.app})` : "none"}</span>
            </p>
            <div className="cap-grid" data-testid="computer-caps">
              {CAPS.map(([k, label]) => (
                <div key={k} className="module">
                  <span>{label}</span>
                  <span className={caps[k] ? "ok-text" : "warn-text"}>
                    <span className={`dot ${caps[k] ? "ok" : "warn"}`} /> {caps[k] ? "Available" : "Unavailable"}
                  </span>
                </div>
              ))}
            </div>
            {caps.problems.length > 0 && (
              <ul className="problems">
                {caps.problems.map((p) => (
                  <li key={p} className="warn-text small">
                    {p}
                  </li>
                ))}
              </ul>
            )}
            <p className="muted small">
              Screen capture happens only when a task or you ask for it. Screenshots stay on this computer
              {status?.screen_to_vision ? " and may be sent to the vision model without asking." : "; sending one to the vision model asks first."}
            </p>
          </>
        )}
        <div className="row">
          <button className="btn" onClick={capture} disabled={busy || !caps?.screenshots}>
            {busy ? "Capturing…" : "Take screenshot"}
          </button>
        </div>
        {err && <p className="warn-text">{err}</p>}
        {shot && <img className="screenshot" src={screenshotUrl(shot)} alt="Latest screenshot" data-testid="screenshot" />}
      </section>

      <section className="panel glass">
        <h3>Recent computer actions</h3>
        {(!status || status.recent.length === 0) && <p className="empty">No actions yet.</p>}
        <ul className="timeline" data-testid="computer-actions">
          {status?.recent.map((a, i) => (
            <li key={i} className={`tl ${a.ok ? "" : "tl-error"}`}>
              <span className="tl-time">{fmt(a.ts)}</span>
              <span className="tl-kind">{a.kind}</span>
              <span className="tl-sum">
                {a.summary} {verifiedLabel(a.verified)}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel glass">
        <h3>Browser</h3>
        {!browser?.enabled && <p className="muted">Browser automation is turned off.</p>}
        {browser?.enabled && (
          <>
            <p className="muted small">
              {browser.running ? "Running" : "Not started (starts on first use)"} · {browser.headless ? "hidden window" : "visible window"} ·{" "}
              {browser.allow_local ? "may open local addresses" : "local and private addresses blocked"}
            </p>
            {browser.tabs && browser.tabs.length > 0 ? (
              <ul className="plain">
                {browser.tabs.map((t) => (
                  <li key={t.id}>
                    <code>{t.id}</code> [{t.session}] {t.url}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty">No open tabs.</p>
            )}
            {browser.recently_blocked && browser.recently_blocked.length > 0 && (
              <>
                <h4>Blocked requests</h4>
                <ul className="plain small">
                  {browser.recently_blocked.map((b, i) => (
                    <li key={i} className="warn-text">
                      {b}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </section>

      <section className="panel glass">
        <h3>Application registry</h3>
        <p className="muted small">Installed apps the assistant can open, and how it drives each one.</p>
        <table className="table" data-testid="app-registry">
          <thead>
            <tr>
              <th>App</th>
              <th>Type</th>
              <th>Automation</th>
              <th>Opens without asking</th>
            </tr>
          </thead>
          <tbody>
            {apps.map((a) => (
              <tr key={a.id} title={[...a.apis, ...a.limitations].join(" ")}>
                <td>
                  {a.name}
                  <div className="muted small">{a.executable}</div>
                </td>
                <td>{a.category}</td>
                <td>{a.automation.join(", ")}</td>
                <td>{a.trusted ? "Yes" : a.category === "terminal" ? "Never" : "No"}</td>
              </tr>
            ))}
            {apps.length === 0 && (
              <tr>
                <td colSpan={4} className="empty">
                  No installed apps found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </div>
  );
}
