import type { Block, Report, SourceCard } from "../api";

export function BlockCard({ block, index, focused, onClick }: { block: Block; index: number; focused?: boolean; onClick?: () => void }) {
  const title = "title" in block ? block.title : undefined;
  return (
    <button
      type="button"
      className={`hud-card block block-${block.kind} ${focused ? "focused" : ""}`}
      style={{ animationDelay: `${index * 90}ms` }}
      onClick={onClick}
      data-testid="report-block"
    >
      <span className="hud-tag">
        {String(index + 1).padStart(2, "0")} // {block.kind.toUpperCase()}
      </span>
      {title && <h3>{title}</h3>}
      {block.kind === "stat" && (
        <>
          <div className="stat-value">{block.value}</div>
          {block.caption && <p>{block.caption}</p>}
        </>
      )}
      {block.kind === "chart" && <Bars items={block.items} unit={block.unit} />}
      {block.kind === "chart" && block.caption && <p>{block.caption}</p>}
      {block.kind === "note" && <p>{block.text}</p>}
      {block.kind === "list" && (
        <ul>
          {block.items.map((x, i) => (
            <li key={i}>{x}</li>
          ))}
        </ul>
      )}
      {block.kind === "quote" && (
        <blockquote>
          “{block.text}”{block.source && <cite>{block.source}</cite>}
        </blockquote>
      )}
      {(block.cites?.length || block.unsourced) && (
        <span className="cites muted small" data-testid="block-cites">
          {block.cites?.length ? `Sources ${block.cites.map((c) => `[${c}]`).join(" ")}` : "No source for these numbers"}
        </span>
      )}
    </button>
  );
}

function Bars({ items, unit }: { items: { label: string; value: number }[]; unit?: string }) {
  const max = Math.max(...items.map((i) => Math.abs(i.value)), 1);
  return (
    <div className="bars" role="img" aria-label={items.map((i) => `${i.label} ${i.value}${unit ?? ""}`).join(", ")}>
      {items.map((it, i) => (
        <div className="bar" key={i}>
          <div className="bar-fill" style={{ height: `${Math.max(4, (Math.abs(it.value) / max) * 100)}%` }}>
            <span>
              {formatNum(it.value)}
              {unit ?? ""}
            </span>
          </div>
          <label title={it.label}>{it.label}</label>
        </div>
      ))}
    </div>
  );
}

function formatNum(v: number) {
  return Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : String(Math.round(v * 10) / 10);
}

export function ReportView({ report, focus, setFocus, onClose }: { report: Report; focus: number | null; setFocus: (i: number | null) => void; onClose: () => void }) {
  return (
    <section className={`report ${focus !== null ? "has-focus" : ""}`} data-testid="report">
      <header className="report-head">
        <span className="hud-tag">REPORT // {report.blocks.length} BLOCKS · {report.sources.length} SOURCES</span>
        <h2>{report.title}</h2>
        {report.summary && <p className="muted">{report.summary}</p>}
        <div className="report-tools">
          <button className="hud-btn" onClick={() => setFocus(focus === null ? 0 : null)}>{focus === null ? "WALK THROUGH" : "SHOW ALL"}</button>
          {focus !== null && (
            <>
              <button className="hud-btn" onClick={() => setFocus(Math.max(0, focus - 1))} disabled={focus === 0}>BACK</button>
              <button className="hud-btn" onClick={() => setFocus(Math.min(report.blocks.length - 1, focus + 1))} disabled={focus >= report.blocks.length - 1}>NEXT</button>
            </>
          )}
          <button className="hud-btn" onClick={onClose}>CLOSE</button>
        </div>
      </header>
      <div className="mosaic">
        {report.blocks.map((b, i) => (
          <BlockCard key={i} block={b} index={i} focused={focus === i} onClick={() => setFocus(focus === i ? null : i)} />
        ))}
      </div>
      {(report.source_cards?.length ?? 0) > 0 && <SourceCards cards={report.source_cards!} />}
      {!report.source_cards && report.sources.length > 0 && (
        <details className="sources">
          <summary>{report.sources.length} sources</summary>
          <ol>
            {report.sources.map((s) => (
              <li key={s}>
                <a href={s} target="_blank" rel="noreferrer">{s.replace(/^https?:\/\//, "").slice(0, 90)}</a>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}

export function SourceCards({ cards }: { cards: SourceCard[] }) {
  return (
    <div className="source-cards" data-testid="source-cards">
      {cards.map((c) => (
        <a key={c.url} className="hud-card source-card" href={c.url} target="_blank" rel="noreferrer">
          <span className="hud-tag">[{c.n}] {c.site}</span>
          <span>{c.title || c.url.replace(/^https?:\/\//, "").slice(0, 80)}</span>
          <span className="muted small">{c.read ? "Read by Atlas" : "Seen in search results only"}</span>
        </a>
      ))}
    </div>
  );
}

/** Words Atlas says when it walks through one block. */
export function narrate(b: Block): string {
  switch (b.kind) {
    case "stat":
      return `${b.title ? b.title + ": " : ""}${b.value}. ${b.caption ?? ""}`;
    case "chart": {
      const top = [...b.items].sort((x, y) => y.value - x.value)[0];
      return `${b.title ?? "This chart"}. ${top.label} leads at ${top.value}${b.unit ?? ""}. ${b.caption ?? ""}`;
    }
    case "note":
      return `${b.title ? b.title + ". " : ""}${b.text}`;
    case "list":
      return `${b.title ? b.title + ": " : ""}${b.items.slice(0, 4).join("; ")}.`;
    case "quote":
      return `${b.source ? b.source + " says: " : ""}${b.text}`;
  }
}
