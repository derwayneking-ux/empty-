import { useEffect, useState } from "react";
import { api, type AuditEntry, type Health } from "../api";

export function Security({ health, tick, refresh }: { health: Health | null; tick: number; refresh: () => void }) {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [verify, setVerify] = useState<{ ok: boolean; checked: number; broken_at?: number } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api.audit().then(setEntries).catch(() => {});
  }, [tick]);

  const active = health?.emergency_stop;

  return (
    <div className="page">
      <h2>Security centre</h2>
      <section className={`panel glass estop ${active ? "on" : ""}`}>
        <div>
          <h3>Emergency stop</h3>
          <p className="muted">
            {active
              ? "Engaged. All work is stopped and no new tasks can start until you release it."
              : "Stops every running task immediately and blocks new ones."}
          </p>
          {msg && <p>{msg}</p>}
        </div>
        {active ? (
          <button className="btn primary" onClick={() => api.releaseStop().then(() => { setMsg("Released."); refresh(); })}>
            Release
          </button>
        ) : (
          <button
            className="btn danger big"
            onClick={() => api.emergencyStop().then((r) => { setMsg(`Stopped ${r.runs_stopped} task(s).`); refresh(); })}
          >
            Stop everything
          </button>
        )}
      </section>

      <section className="panel glass">
        <div className="row spread">
          <h3>Audit log</h3>
          <button className="btn" onClick={() => api.auditVerify().then(setVerify)}>
            Verify integrity
          </button>
        </div>
        {verify && (
          <p className={verify.ok ? "ok-text" : "warn-text"} data-testid="audit-verify">
            {verify.ok ? `Chain intact: ${verify.checked} entries checked.` : `Tampering detected at entry ${verify.broken_at}.`}
          </p>
        )}
        <table className="table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Actor</th>
              <th>Action</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id}>
                <td>{new Date(e.ts * 1000).toLocaleString()}</td>
                <td>{e.actor}</td>
                <td>{e.action}</td>
                <td className="mono small">{JSON.stringify(e.detail)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
