import { useEffect, useState } from "react";
import { api, type Feature, type FeatureSummary, type Health } from "../api";

export function System({ health }: { health: Health | null }) {
  const [features, setFeatures] = useState<Feature[]>([]);
  const [featureSummary, setFeatureSummary] = useState<FeatureSummary | null>(null);
  useEffect(() => {
    api.features().then(setFeatures).catch(() => {});
    api.featureSummary().then(setFeatureSummary).catch(() => {});
  }, []);

  return (
    <div className="page">
      <h2>System</h2>
      {!health && <p className="warn-text">The core service is not reachable. Start it with <code>python -m atlas_core</code>.</p>}
      {health && (
        <section className="panel glass grid3">
          <Stat label="Core version" value={health.version} />
          <Stat label="Uptime" value={`${Math.round(health.uptime_s / 60)} min`} />
          <Stat label="OS" value={health.system.os} />
          <Stat label="CPU" value={`${health.system.cpu_percent.toFixed(0)}%`} />
          <Stat label="Memory" value={`${health.system.memory_percent.toFixed(0)}%`} />
          <Stat label="Pending approvals" value={String(health.pending_approvals)} />
        </section>
      )}
      {health && (
        <section className="panel glass">
          <h3>Model providers</h3>
          <table className="table">
            <thead>
              <tr>
                <th>Provider</th>
                <th>Status</th>
                <th>Protocol</th>
                <th>Models by role</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(health.providers).map(([name, p]) => (
                <tr key={name}>
                  <td>{name}</td>
                  <td className={p.configured ? "ok-text" : "muted"}>{p.configured ? "Key set" : "No key"}</td>
                  <td>{p.kind}</td>
                  <td className="mono small">
                    {Object.entries(p.models)
                      .map(([r, m]) => `${r}: ${m}`)
                      .join(" · ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <section className="panel glass">
        <h3>Feature status</h3>
        <p className="muted small">A test pass is not the same as a live integration check. Mocked, simulated and scripted-provider tests remain "tested", never "verified".</p>
        {featureSummary && (
          <div className="grid3" data-testid="feature-summary">
            <Stat label="Registered features" value={String(featureSummary.total)} />
            <Stat label="Automated-test covered" value={String(featureSummary.automated_test_covered)} />
            <Stat label="Verified live" value={String(featureSummary.live_verified)} />
            <Stat label="Still needs work" value={String(featureSummary.needs_work)} />
          </div>
        )}
        <table className="table" data-testid="features">
          <thead>
            <tr>
              <th>Stage</th>
              <th>Area</th>
              <th>Feature</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {features.map((f, i) => (
              <tr key={i}>
                <td>{f.stage}</td>
                <td>{f.area}</td>
                <td>
                  {f.feature}
                  {f.note && <div className="muted small">{f.note}</div>}
                </td>
                <td>
                  <span className={`badge fs-${f.status}`}>{f.status.replace("_", " ")}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="muted small">{label}</div>
      <div className="stat-v">{value}</div>
    </div>
  );
}
