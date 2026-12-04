import { useEffect, useState } from "react";
import { ACTIVE_STATUSES, api, screenshotUrl, type BlackBox, type Run, type SourceCard, type Step } from "../api";
import { SourceCards } from "../live/Blocks";

const fmt = (t: number) => new Date(t * 1000).toLocaleTimeString();

export function Tasks({ tick }: { tick: number }) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<(Run & { steps: Step[]; sources?: SourceCard[] }) | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [box, setBox] = useState<BlackBox | null>(null);

  useEffect(() => {
    api.runs().then((r) => {
      setRuns(r);
      if (!sel && r[0]) setSel(r[0].id);
    }).catch(() => {});
  }, [tick]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (sel) api.run(sel).then(setDetail).catch(() => {});
    if (sel) api.blackbox(sel).then(setBox).catch(() => setBox(null));
  }, [sel, tick]);

  async function act(action: "pause" | "resume" | "cancel") {
    if (!detail) return;
    setErr(null);
    try {
      await api.runAction(detail.id, action);
      setDetail(await api.run(detail.id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <div className="page tasks">
      <div className="run-list glass">
        <h2>Tasks</h2>
        {runs.length === 0 && <p className="empty">No tasks yet.</p>}
        {runs.map((r) => (
          <button key={r.id} className={`run-item ${sel === r.id ? "sel" : ""}`} onClick={() => setSel(r.id)}>
            <span className={`badge st-${r.status}`}>{r.status.replace("_", " ")}</span>
            <span className="obj">{r.objective}</span>
            <span className="muted small">
              {r.agent ? `${r.agent} agent · ` : ""}{r.parent ? "part of a bigger job · " : ""}{r.mode} · {fmt(r.created_at)}
            </span>
          </button>
        ))}
      </div>
      <div className="run-detail glass" data-testid="run-detail">
        {!detail && <p className="empty">Select a task.</p>}
        {detail && (
          <>
            <div className="row spread">
              <h3>{detail.objective}</h3>
              <div className="row">
                {ACTIVE_STATUSES.includes(detail.status) && <button className="btn" onClick={() => act("pause")}>Pause</button>}
                {["paused", "stopped"].includes(detail.status) && <button className="btn primary" onClick={() => act("resume")}>Resume</button>}
                {![...["completed", "incomplete", "failed", "cancelled"]].includes(detail.status) && (
                  <button className="btn danger" onClick={() => act("cancel")}>Cancel</button>
                )}
              </div>
            </div>
            <p className="muted">
              <span className={`badge st-${detail.status}`}>{detail.status.replace("_", " ")}</span> {detail.agent ? `${detail.agent} agent · ` : ""}{detail.mode} mode · {detail.autonomy} ·{" "}
              {detail.iterations ?? 0} model turns
            </p>
            {err && <p className="warn-text">{err}</p>}
            {detail.plan?.steps && (
              <>
                <h4>Plan</h4>
                <ol className="plan">
                  {detail.plan.steps.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ol>
                {detail.plan.uncertainty && <p className="muted small">Uncertainty: {detail.plan.uncertainty}</p>}
              </>
            )}
            {box && box.counts.actions > 0 && (
              <p className="muted small" data-testid="blackbox-summary">
                Black Box: {box.counts.actions} actions, {box.counts.failures} failed, {box.counts.recovered} recovered
                {box.counts.blocked ? `, ${box.counts.blocked} blocked` : ""}, {box.counts.screenshots} screenshots
                {box.unrecovered ? ` · ${box.unrecovered} not recovered` : ""}
              </p>
            )}
            <h4>Timeline</h4>
            <ul className="timeline">
              {detail.steps.map((s) => (
                <li key={s.id} className={`tl tl-${s.kind}`}>
                  <span className="tl-time">{fmt(s.created_at)}</span>
                  <span className="tl-kind">{s.kind.replace("_", " ")}</span>
                  <span className="tl-sum">
                    {s.summary}
                    {s.kind === "tool" && s.payload.verified === true && <span className="badge st-completed">verified</span>}
                    {s.kind === "tool" && s.payload.verified === false && <span className="badge st-failed">not verified</span>}
                  </span>
                  {typeof s.payload.screenshot_id === "string" && (
                    <img className="tl-shot" src={screenshotUrl(s.payload.screenshot_id as string)} alt="Screenshot taken during this step" />
                  )}
                  {s.kind === "situation" && Array.isArray(s.payload.alternatives) && (
                    <span className="tl-sum muted small">
                      Why: {String(s.payload.reason)}. Next: {(s.payload.alternatives as string[]).join("; ") || "ask you"}
                    </span>
                  )}
                  {s.kind === "tool" && typeof s.payload.output === "string" && (
                    <details>
                      <summary>Observation</summary>
                      <pre>{s.payload.output as string}</pre>
                    </details>
                  )}
                </li>
              ))}
            </ul>
            {detail.verification && !detail.verification.skipped && (
              <>
                <h4>Verification</h4>
                <p>
                  {detail.verification.complete ? "Verified complete" : "Not verified complete"} (confidence{" "}
                  {detail.verification.confidence ?? "?"})
                </p>
                {detail.verification.issues?.length ? (
                  <ul>
                    {detail.verification.issues.map((i, k) => (
                      <li key={k}>{i}</li>
                    ))}
                  </ul>
                ) : null}
              </>
            )}
            {detail.result && (
              <>
                <h4>Result</h4>
                <div className="result">{detail.result}</div>
              </>
            )}
            {(detail.sources?.length ?? 0) > 0 && (
              <>
                <h4>Sources</h4>
                <SourceCards cards={detail.sources!} />
              </>
            )}
            {detail.error && <p className="warn-text">{detail.error}</p>}
          </>
        )}
      </div>
    </div>
  );
}
