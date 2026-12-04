import { useState } from "react";
import { api } from "../api";

export const PROVIDERS = [
  { id: "groq", name: "Groq", hint: "Free. Also turns on voice input.", url: "https://console.groq.com/keys", prefix: "gsk_" },
  { id: "anthropic", name: "Claude", hint: "Anthropic's models. Paid.", url: "https://console.anthropic.com/settings/keys", prefix: "sk-ant-" },
  { id: "openrouter", name: "OpenRouter", hint: "Many models with one key.", url: "https://openrouter.ai/keys", prefix: "sk-or-" },
  { id: "llmgateway", name: "LLM Gateway", hint: "Many models with one key.", url: "https://llmgateway.io", prefix: "llmgtwy_" },
  { id: "bazaarlink", name: "BazaarLink", hint: "OpenAI-compatible.", url: "https://bazaarlink.ai", prefix: "" },
  { id: "meta", name: "Meta", hint: "Meta models.", url: "https://api.meta.ai", prefix: "" },
  { id: "gemini", name: "Gemini", hint: "Free tier from Google, a good second brain beside Groq. On the free tier Google may use what you send to improve its products.", url: "https://aistudio.google.com/apikey", prefix: "AIza" },
];

/** First-run screen: paste one key and Atlas is ready. No files to edit, no restart. */
export function Welcome({ onDone, onSkip }: { onDone: () => void; onSkip: () => void }) {
  const [provider, setProvider] = useState("groq");
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [assistant, setAssistant] = useState("");
  const [fish, setFish] = useState("");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const p = PROVIDERS.find((x) => x.id === provider)!;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.saveSetup({ provider, api_key: key.trim(), fish_api_key: fish.trim() || undefined, user_name: name.trim() || undefined, assistant_name: assistant.trim() || undefined });
      setDone(r.message);
      setTimeout(onDone, 1200);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="welcome-backdrop" role="dialog" aria-modal="true" aria-labelledby="welcome-title" data-testid="welcome">
      <form className="welcome glass" onSubmit={save}>
        <div className="welcome-orb" aria-hidden="true" />
        <h1 id="welcome-title">Welcome to Atlas</h1>
        <p className="muted">One step and you're ready: paste an AI key. Atlas keeps it on this computer only.</p>

        <div className="seg" role="radiogroup" aria-label="AI provider">
          {PROVIDERS.map((x) => (
            <button type="button" key={x.id} role="radio" aria-checked={provider === x.id} className={`seg-btn ${provider === x.id ? "on" : ""}`} onClick={() => setProvider(x.id)}>
              {x.name}
            </button>
          ))}
        </div>
        <ol className="welcome-steps">
          <li>
            Open <a href={p.url} target="_blank" rel="noreferrer">{p.url.replace("https://", "")}</a> and create a key. <span className="muted">{p.hint}</span>
          </li>
          <li>Copy it and paste it here:</li>
        </ol>
        <input
          className="welcome-key"
          type="password"
          autoFocus
          value={key}
          onChange={(e) => setKey(e.target.value)}
          placeholder={p.prefix ? `${p.prefix}…` : "Paste your key"}
          aria-label="API key"
          autoComplete="off"
          spellCheck={false}
        />
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="What should Atlas call you? (optional)" aria-label="Your name" />
        <input value={assistant} maxLength={24} onChange={(e) => setAssistant(e.target.value)} placeholder="Give your assistant a name (optional, default Atlas)" aria-label="Assistant name" />
        <button type="button" className="linklike" onClick={() => setMore(!more)}>
          {more ? "Hide" : "Add"} a voice for spoken replies (optional)
        </button>
        {more && (
          <input type="password" value={fish} onChange={(e) => setFish(e.target.value)} placeholder="Fish Audio key (fish.audio)" aria-label="Fish Audio key" autoComplete="off" />
        )}
        {error && <div className="error" role="alert">{error}</div>}
        {done && <div className="ok-text" role="status">✓ {done} Atlas is ready.</div>}
        <div className="welcome-actions">
          <button type="button" className="ghost" onClick={onSkip}>Look around first</button>
          <button type="submit" className="primary" disabled={busy || key.trim().length < 8}>
            {busy ? "Checking…" : "Start Atlas"}
          </button>
        </div>
        <p className="muted small">Never share a key in a chat or a screenshot. If you already did, make a new one on the provider's website.</p>
      </form>
    </div>
  );
}
