import { useEffect, useState } from "react";
import { api, type Approval } from "../api";

export function ApprovalCard({ approval, onDone }: { approval: Approval; onDone?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const editable = Object.entries(approval.arguments ?? {}).filter(([, v]) => typeof v === "string") as [string, string][];
  const [draft, setDraft] = useState<Record<string, string>>(() => Object.fromEntries(editable));
  const [plan, setPlan] = useState<string[]>([]);
  useEffect(() => {
    api.run(approval.run_id).then((r) => setPlan(r.plan?.steps ?? [])).catch(() => setPlan([]));
  }, [approval.run_id]);
  async function decide(ok: boolean, extra?: { arguments?: Record<string, unknown>; cancel?: boolean }) {
    setBusy(true);
    setErr(null);
    try {
      await api.decide(approval.id, ok, extra);
      onDone?.();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className={`approval glass risk-${approval.risk}`} data-testid="approval-card">
      <div className="approval-head">
        <strong>Approval needed</strong>
        <span className={`badge risk-${approval.risk}`}>{approval.risk}</span>
      </div>
      <p>
        The assistant wants to run <code>{approval.tool}</code>.
      </p>
      {plan.length > 1 && !editing && (
        <details data-testid="approval-plan">
          <summary>The whole plan ({plan.length} steps)</summary>
          <ol className="plan">
            {plan.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ol>
        </details>
      )}
      {!editing && <pre className="args">{JSON.stringify(approval.arguments, null, 2)}</pre>}
      {editing && (
        <div className="form-grid" data-testid="approval-edit">
          {editable.map(([k]) => (
            <label key={k}>
              {k}
              {(draft[k] ?? "").length > 60 || k === "body" || k === "content" ? (
                <textarea rows={5} value={draft[k] ?? ""} aria-label={k} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
              ) : (
                <input value={draft[k] ?? ""} aria-label={k} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
              )}
            </label>
          ))}
        </div>
      )}
      {err && <p className="warn-text">{err}</p>}
      <div className="row">
        {editing ? (
          <>
            <button className="btn primary" disabled={busy} onClick={() => decide(true, { arguments: draft })}>
              Approve with changes
            </button>
            <button className="btn" disabled={busy} onClick={() => setEditing(false)}>
              Back
            </button>
          </>
        ) : (
          <>
            <button className="btn primary" disabled={busy} onClick={() => decide(true)}>
              Approve
            </button>
            {editable.length > 0 && (
              <button className="btn" disabled={busy} onClick={() => setEditing(true)}>
                Modify
              </button>
            )}
            <button className="btn" disabled={busy} onClick={() => decide(false)}>
              Deny
            </button>
            <button className="btn danger" disabled={busy} onClick={() => decide(false, { cancel: true })} title="Stop the whole task, not just this step">
              Cancel task
            </button>
          </>
        )}
      </div>
    </div>
  );
}

export function Approvals({ tick }: { tick: number }) {
  const [list, setList] = useState<Approval[]>([]);
  const load = () => api.approvals().then(setList).catch(() => {});
  useEffect(() => {
    load();
  }, [tick]);
  return (
    <div className="page">
      <h2>Approvals</h2>
      <p className="muted">Actions that change your computer, delete things, run commands or reach outside wait here for you.</p>
      {list.length === 0 && <p className="empty">Nothing is waiting for approval.</p>}
      <div className="stack">
        {list.map((a) => (
          <ApprovalCard key={a.id} approval={a} onDone={load} />
        ))}
      </div>
    </div>
  );
}
