import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import { api, type PhoneStatus, type BriefingInfo, type BrainsUsage, type ClipboardState, type PrivacyState, type SelfCheck, type FeatureTestState, type EmergencyProfile, type VoiceEngines, type PhoneInfo, type EmailDraft, type EmailStatus, type Memory, type Profile, type UpdateInfo } from "../api";
import { PROVIDERS } from "../components/Welcome";

/** Everything a person changes about Atlas, in the app: names, the AI brain and keys, email, calendar,
 * calls, memory, running on this PC, updates, and handing the computer to someone else. */
export function Settings({ onChanged }: { onChanged?: () => void }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.profile().then(setProfile).catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  const changed = (p: Profile) => {
    setProfile(p);
    onChanged?.();
  };

  if (!profile) {
    return (
      <div className="page">
        <h2>Settings</h2>
        <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>
      </div>
    );
  }

  return (
    <div className="page settings">
      <h2>Settings</h2>
      <Identity profile={profile} onSaved={changed} />
      <TalkStyle profile={profile} onSaved={changed} />
      <Brain profile={profile} onSaved={changed} />
      <EmailCalendar />
      <Calls configured={profile.calls_configured} onSaved={load} />
      <VoiceSettings name={profile.assistant_name} />
      <Emergency name={profile.assistant_name} />
      <BrainsSettings />
      <SelfCheckPanel name={profile.assistant_name} />
      <FeatureTestPanel name={profile.assistant_name} />
      <PrivacyModeSettings name={profile.assistant_name} />
      <ClipboardSettings name={profile.assistant_name} />
      <MorningBriefing name={profile.assistant_name} />
      <MemoryPanel name={profile.assistant_name} />
      <PhoneLink name={profile.assistant_name} />
      <Device profile={profile} onSaved={load} />
      <Handover onDone={changed} />
      <p className="muted small">
        Settings are saved on this computer in <code>{profile.settings_file}</code>. Files Atlas makes go to <code>{profile.workspace}</code>.
      </p>
    </div>
  );
}

function useAction() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function run<T>(fn: () => Promise<T>, okText?: string | ((r: T) => string)): Promise<T | undefined> {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fn();
      if (okText) setMsg({ ok: true, text: typeof okText === "function" ? okText(r) : okText });
      return r;
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  const note = msg && (
    <p className={msg.ok ? "ok-text" : "error"} role={msg.ok ? "status" : "alert"}>
      {msg.ok ? "✓ " : ""}
      {msg.text}
    </p>
  );
  return { busy, run, note };
}

function Identity({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [assistant, setAssistant] = useState(profile.assistant_name);
  const [user, setUser] = useState(profile.user_name);
  const [callMe, setCallMe] = useState(profile.call_me);
  const [city, setCity] = useState(profile.home_city ?? "");
  const { busy, run, note } = useAction();
  useEffect(() => {
    setAssistant(profile.assistant_name);
    setUser(profile.user_name);
    setCallMe(profile.call_me);
    setCity(profile.home_city ?? "");
  }, [profile]);

  return (
    <section className="panel glass" data-testid="settings-identity">
      <h3>Names</h3>
      <div className="form-grid">
        <label>
          Assistant's name
          <input value={assistant} maxLength={24} onChange={(e) => setAssistant(e.target.value)} aria-label="Assistant name" />
        </label>
        <label>
          Your name
          <input value={user} maxLength={60} onChange={(e) => setUser(e.target.value)} aria-label="Your name" />
        </label>
        <label>
          What it calls you
          <input value={callMe} maxLength={40} placeholder={user || "e.g. boss, sir, your name"} onChange={(e) => setCallMe(e.target.value)} aria-label="What it calls you" />
        </label>
        <label>
          Home town (for the weather)
          <input value={city} maxLength={80} placeholder="e.g. Port of Spain" onChange={(e) => setCity(e.target.value)} aria-label="Home town" />
        </label>
      </div>
      <p className="muted small">The wake word follows the assistant's name: say "Hey {assistant || "Atlas"}" on the Live HUD.</p>
      <div className="row">
        <button
          className="btn"
          disabled={busy}
          onClick={() => {
            setAssistant("JARVIS");
            setCallMe("sir");
            run(() => api.saveProfile({ assistant_name: "JARVIS", call_me: "sir" }), "JARVIS it is, sir.").then((p) => p && onSaved(p));
          }}
        >
          JARVIS preset
        </button>
        <span className="muted small">Names it JARVIS and has it call you "sir". Change either any time.</span>
      </div>
      <button
        className="btn primary"
        disabled={busy || !assistant.trim()}
        onClick={() =>
          run(() => api.saveProfile({ assistant_name: assistant.trim(), user_name: user.trim(), call_me: callMe.trim(), home_city: city.trim() }), "Saved.").then((p) => p && onSaved(p))
        }
      >
        Save names
      </button>
      {note}
    </section>
  );
}

function TalkStyle({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const { busy, run, note } = useAction();
  const styles = profile.talk_styles ?? [];
  if (!styles.length) return null;
  const current = profile.talk_style ?? "normal";
  return (
    <section className="panel glass" data-testid="settings-talk-style">
      <h3>How it talks</h3>
      <div className="seg" role="radiogroup" aria-label="Talk style">
        {styles.map((s) => (
          <button key={s.id} role="radio" aria-checked={current === s.id} className={`seg-btn ${current === s.id ? "on" : ""}`} disabled={busy}
            onClick={() => run(() => api.saveProfile({ talk_style: s.id }), `${s.label}.`).then((r) => r && onSaved(r))}>
            {s.label}
          </button>
        ))}
      </div>
      <p className="muted small">{styles.find((s) => s.id === current)?.about} Warnings and anything that cannot be undone are always in full sentences.</p>
      {note}
    </section>
  );
}

function Brain({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [provider, setProvider] = useState(PROVIDERS[0].id);
  const [key, setKey] = useState("");
  const [fish, setFish] = useState("");
  const { busy, run, note } = useAction();
  const configured = profile.brains.filter((b) => b.configured);
  const p = PROVIDERS.find((x) => x.id === provider)!;

  return (
    <section className="panel glass" data-testid="settings-brain">
      <h3>AI brain</h3>
      <p>
        Thinking with: <strong>{profile.active_brain ? `${profile.brains.find((b) => b.name === profile.active_brain)?.label ?? profile.active_brain}` : "nothing yet"}</strong>
        {profile.active_model && <span className="muted"> ({profile.active_model})</span>}
      </p>
      <div className="seg" role="radiogroup" aria-label="AI brain">
        <button role="radio" aria-checked={profile.brain === "auto"} className={`seg-btn ${profile.brain === "auto" ? "on" : ""}`} disabled={busy}
          onClick={() => run(() => api.saveProfile({ brain: "auto" }), "Atlas picks the best brain you have a key for.").then((r) => r && onSaved(r))}>
          Auto
        </button>
        {configured.map((b) => (
          <button key={b.name} role="radio" aria-checked={profile.brain === b.name} className={`seg-btn ${profile.brain === b.name ? "on" : ""}`} disabled={busy}
            onClick={() => run(() => api.saveProfile({ brain: b.name }), `${b.label} is now the brain.`).then((r) => r && onSaved(r))}>
            {b.label}
          </button>
        ))}
      </div>
      <table className="table">
        <tbody>
          {profile.brains.map((b) => (
            <tr key={b.name}>
              <td>{b.label}</td>
              <td className={b.configured ? "ok-text" : "muted"}>{b.configured ? "key saved" : "no key"}</td>
              <td className="muted small">{b.configured ? b.models.reasoning : ""}</td>
              <td>
                {b.configured && (
                  <button className="btn small" disabled={busy} onClick={() => run(() => api.removeKey(b.name), `Removed the ${b.label} key.`).then((r) => r && onSaved(r))}>
                    Remove key
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <h4>Add or replace a key</h4>
      <div className="seg" role="radiogroup" aria-label="Provider for the key">
        {PROVIDERS.map((x) => (
          <button key={x.id} role="radio" aria-checked={provider === x.id} className={`seg-btn ${provider === x.id ? "on" : ""}`} onClick={() => setProvider(x.id)}>
            {x.name}
          </button>
        ))}
      </div>
      <p className="muted small">
        Get one at <a href={p.url} target="_blank" rel="noreferrer">{p.url.replace("https://", "")}</a>. {p.hint}
      </p>
      <div className="form-grid">
        <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={p.prefix ? `${p.prefix}…` : "Paste the key"} aria-label="New API key" autoComplete="off" spellCheck={false} />
        <input type="password" value={fish} onChange={(e) => setFish(e.target.value)} placeholder="Fish Audio key for spoken replies (optional)" aria-label="Fish Audio key" autoComplete="off" />
      </div>
      <button className="btn primary" disabled={busy || key.trim().length < 8}
        onClick={async () => {
          const r = await run(() => api.saveSetup({ provider, api_key: key.trim(), fish_api_key: fish.trim() || undefined }), (x) => x.message);
          if (r) {
            setKey("");
            setFish("");
            const fresh = await api.profile();
            onSaved(fresh);
          }
        }}>
        {busy ? "Checking…" : "Save key"}
      </button>
      <p className="muted small">
        Voice: hearing you {profile.voice.speech_in ? "is on (Groq)" : "needs a Groq key"}; speaking back {profile.voice.speech_out ? "uses Fish Audio" : "uses the computer's built-in voice"}.
      </p>
      {note}
    </section>
  );
}

function EmailCalendar() {
  const [st, setSt] = useState<EmailStatus | null>(null);
  const [addr, setAddr] = useState("");
  const [pw, setPw] = useState("");
  const [imap, setImap] = useState("");
  const [smtp, setSmtp] = useState("");
  const [port, setPort] = useState(465);
  const [ics, setIcs] = useState("");
  const [adv, setAdv] = useState(false);
  const mail = useAction();
  const cal = useAction();

  useEffect(() => {
    api.emailStatus().then((s) => {
      setSt(s);
      setAddr(s.address ?? "");
    }).catch(() => {});
  }, []);

  return (
    <section className="panel glass" data-testid="settings-email">
      <h3>Email and calendar</h3>
      <p className={st?.configured ? "ok-text" : "muted"}>
        {st?.configured ? `✓ Email is set up for ${st.address} (${st.imap_host}).` : st?.reason ?? "Checking…"}
      </p>
      <div className="form-grid">
        <input value={addr} onChange={(e) => setAddr(e.target.value)} placeholder="you@gmail.com" aria-label="Email address" autoComplete="off" />
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder={st?.has_password ? "App password saved (type to replace)" : "App password"} aria-label="Email app password" autoComplete="off" />
      </div>
      <p className="muted small">
        Use an app password, not your normal password. Gmail: turn on 2-Step Verification, then make one at{" "}
        <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a>. Yahoo and iCloud have the same
        option in their security settings. Some Outlook.com accounts no longer allow app passwords. Atlas reads mail by itself, but every email it sends waits for
        your approval.
      </p>
      <button className="linklike" onClick={() => setAdv(!adv)}>{adv ? "Hide" : "Show"} mail server settings</button>
      {adv && (
        <div className="form-grid">
          <input value={imap} onChange={(e) => setImap(e.target.value)} placeholder={st?.imap_host || "IMAP host"} aria-label="IMAP host" />
          <input value={smtp} onChange={(e) => setSmtp(e.target.value)} placeholder={st?.smtp_host || "SMTP host"} aria-label="SMTP host" />
          <input type="number" value={port} onChange={(e) => setPort(Number(e.target.value) || 465)} aria-label="SMTP port" />
        </div>
      )}
      <button className="btn primary" disabled={mail.busy || !addr.includes("@")}
        onClick={() =>
          mail.run(() => api.setupEmail({ address: addr.trim(), app_password: pw || undefined, imap_host: imap.trim(), smtp_host: smtp.trim(), smtp_port: smtp.trim() ? port : 465 }),
            (s) => (s.configured ? "Email saved. Try: \"read my latest emails\"." : s.reason ?? "Saved.")).then((s) => {
            if (s) {
              setSt(s);
              setPw("");
            }
          })
        }>
        Save email
      </button>
      {mail.note}

      <h4>Calendar</h4>
      <p className="muted small">
        Atlas has its own calendar, and can also read yours. Paste your calendar's private iCal link (Google Calendar: Settings, your calendar, "Secret address in
        iCal format"; Outlook: Settings, Calendar, Shared calendars, Publish, ICS link). Atlas only reads it.
      </p>
      <div className="row">
        <input className="grow" value={ics} onChange={(e) => setIcs(e.target.value)} placeholder={st?.calendar_feed ? "A calendar link is saved (paste to replace)" : "https://… .ics"} aria-label="Calendar link" />
        <button className="btn" disabled={cal.busy}
          onClick={() => cal.run(() => api.setupCalendar(ics.trim()), (r) => r.feed_warning ? `Saved, but: ${r.feed_warning}` : ics.trim() ? "Calendar linked." : "Calendar link removed.")}>
          {ics.trim() ? "Link calendar" : "Remove link"}
        </button>
      </div>
      {cal.note}
    </section>
  );
}

function Calls({ configured, onSaved }: { configured: boolean; onSaved: () => void }) {
  const [k, setK] = useState({ private_key: "", phone_number_id: "", country_code: "" });
  const [nums, setNums] = useState<{ id: string; number: string; name: string; free?: boolean }[] | null>(null);
  const { busy, run, note } = useAction();
  const find = useAction();
  return (
    <section className="panel glass" data-testid="settings-calls">
      <h3>Phone calls</h3>
      <PhoneLinkPanel />
      <details data-testid="settings-vapi">
        <summary className="muted">Cloud calling through Vapi (paid route, parked{configured ? ", set up" : ""})</summary>
      <p className={configured ? "ok-text" : "muted"}>
        {configured
          ? "✓ Vapi is set up. It is used only for the morning briefing call to your own number. Everyday calls go through Phone Link."
          : "Only for the morning briefing call to your own number. Vapi's free numbers can't ring Trinidad, and a number that can costs money, so this stays off unless you choose to pay."}
      </p>
      <div className="form-grid">
        <input type="password" placeholder="Vapi private key (dashboard → API Keys → Private)" value={k.private_key} onChange={(e) => setK({ ...k, private_key: e.target.value })} aria-label="Vapi private key" autoComplete="off" />
        <input placeholder="Your country code, e.g. 1" value={k.country_code} onChange={(e) => setK({ ...k, country_code: e.target.value })} aria-label="Country code" />
      </div>
      <div className="row">
        <button className="btn" disabled={find.busy || (!configured && k.private_key.trim().length < 8)}
          onClick={() => find.run(() => api.vapiNumbers(k.private_key.trim() || undefined), (r) => (r.length ? `Found ${r.length} number${r.length === 1 ? "" : "s"}. Pick one below.` : "Your Vapi account has no phone number yet. Add one at dashboard.vapi.ai → Phone Numbers.")).then((r) => {
            if (r) {
              setNums(r);
              if (r.length === 1) setK((x) => ({ ...x, phone_number_id: r[0].id }));
            }
          })}>
          Find my Vapi numbers
        </button>
        {nums && nums.length > 0 && (
          <select value={k.phone_number_id} onChange={(e) => setK({ ...k, phone_number_id: e.target.value })} aria-label="Vapi phone number">
            <option value="">Pick a number…</option>
            {nums.map((n) => <option key={n.id} value={n.id}>{n.number || n.name || n.id}{n.name && n.number ? ` (${n.name})` : ""}{n.free ? " – free Vapi number, US only" : ""}</option>)}
          </select>
        )}
      </div>
      {nums?.find((n) => n.id === k.phone_number_id)?.free && (
        <p className="warn small" data-testid="free-number-warning">
          This is a free Vapi number. Free numbers can't ring phones outside the US, so calls to Trinidad will fail. Buy a number at
          twilio.com (about $1 a month plus minutes), then in Vapi go to Phone Numbers, Import, Twilio, and pick it here.
        </p>
      )}
      {find.note}
      {!nums && (
        <input placeholder="Or type your Vapi number, e.g. +1 868 555 1234" value={k.phone_number_id} onChange={(e) => setK({ ...k, phone_number_id: e.target.value })} aria-label="Vapi phone number id" autoComplete="off" />
      )}
      <button className="btn" disabled={busy || k.private_key.trim().length < 8 || k.phone_number_id.trim().length < 6}
        onClick={() => run(() => api.setupCalls({ private_key: k.private_key.trim(), phone_number_id: k.phone_number_id.trim(), country_code: k.country_code.trim() || undefined }), "Calling saved and checked with Vapi.").then((r) => {
          if (r) {
            setK({ private_key: "", phone_number_id: "", country_code: "" });
            setNums(null);
            onSaved();
          }
        })}>
        Save calling
      </button>
      {note}
      </details>
    </section>
  );
}

/** Phone Link: what Atlas can see of it on this PC, and what it can't do. */
function PhoneLinkPanel() {
  const [st, setSt] = useState<PhoneStatus | null>(null);
  const diag = useAction();
  useEffect(() => {
    api.phoneStatus().then(setSt).catch(() => {});
  }, []);
  if (!st) return null;
  return (
    <div data-testid="settings-phone-link">
      <p className={st.available && st.ready ? "ok-text" : "muted"}>
        {!st.available
          ? st.why
          : `Calls go through Microsoft Phone Link${st.simulated ? " (SIMULATED Phone Link: nothing real is dialled)" : ""}. Say "call Mom": Atlas shows the name and number, and dials only when you press Call.`}
      </p>
      {!!st.checks?.length && (
        <ul className="muted small">
          {st.checks.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
      <p className="muted small">{st.audio.why}</p>
      <p className="muted small">{st.audio.alternatives}</p>
      {st.available && (
        <div className="row">
          <button className="btn" disabled={diag.busy} onClick={() => diag.run(() => api.phoneDiagnose(), (r) => `Saved what Atlas reads in Phone Link to ${r.saved_to}. It reads as: ${r.reads_as.kind}.`)}>
            Check what Atlas sees in Phone Link
          </button>
        </div>
      )}
      {diag.note}
    </div>
  );
}

function VoiceSettings({ name }: { name: string }) {
  const [v, setV] = useState<VoiceEngines | null>(null);
  const act = useAction();
  const bench = useAction();
  const load = useCallback(() => api.voiceEngines().then(setV).catch(() => {}), []);
  useEffect(() => {
    load();
  }, [load]);
  const downloading = v?.local.progress.state === "downloading";
  useEffect(() => {
    if (!downloading) return;
    const t = window.setInterval(load, 1000);
    return () => window.clearInterval(t);
  }, [downloading, load]);
  if (!v) return null;
  const pct = Math.round((100 * v.local.progress.done) / Math.max(1, v.local.progress.total));
  async function test() {
    const blob = await api.tts(`Hello, I'm ${name}. This is how I sound on calls.`);
    const a = new Audio(URL.createObjectURL(blob));
    await a.play();
  }
  const b = v.benchmark;
  return (
    <section className="panel glass" data-testid="settings-voice">
      <h3>Voice</h3>
      <p className="muted small">Speaking now with: <b data-testid="voice-using">{v.using === "kokoro" ? "the free local voice" : v.using === "fish_audio" ? "Fish Audio" : "the computer's voice"}</b>.</p>
      <div className="row" role="group" aria-label="Voice engine">
        {(["auto", "local", "fish", "system"] as const).map((e) => (
          <button key={e} className={`btn ${v.engine === e ? "primary" : ""}`} aria-pressed={v.engine === e} disabled={act.busy || (e === "fish" && !v.fish)}
            onClick={() => act.run(() => api.setVoiceEngine(e), "Saved.").then((r) => r && setV(r))}>
            {e === "auto" ? "Automatic" : e === "local" ? "Free local voice" : e === "fish" ? "Fish Audio (paid)" : "Computer's voice"}
          </button>
        ))}
      </div>
      <p className="muted small">{v.engine === "fish" ? v.costs.fish : v.engine === "system" ? v.costs.system : v.costs.local} Automatic uses Fish if you've added a key, otherwise the free local voice.</p>
      {!v.local.installed ? (
        <div className="row">
          <button className="btn" data-testid="install-voice" disabled={downloading || !v.local.package}
            onClick={() => act.run(() => api.installLocalVoice()).then(load)}>
            {downloading ? `Downloading… ${pct}%` : `Download the free voice (${v.local.size_mb} MB, Kokoro, ${v.local.licence})`}
          </button>
          {v.local.progress.error && <span className="error small">{v.local.progress.error}</span>}
        </div>
      ) : (
        <div className="row">
          <select value={v.local.voice} aria-label="Local voice" onChange={(e) => act.run(() => api.setVoiceEngine(v.engine, e.target.value), "Voice changed.").then((r) => r && setV(r))}>
            {Object.entries(v.local.voices).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
          <button className="btn" onClick={() => test().catch(() => {})}>Test voice</button>
          <button className="btn" data-testid="bench-voice" disabled={bench.busy} onClick={() => bench.run(() => api.benchmarkVoice(), "Measured on this computer.").then(load)}>
            {bench.busy ? "Measuring…" : "Measure speed on this computer"}
          </button>
        </div>
      )}
      {b && (
        <table className="bench small">
          <tbody>
            <tr><td>First sentence ready</td><td>{b.first_sentence_avg_s.toFixed(2)} s on average</td></tr>
            <tr><td>Speed</td><td>{(1 / Math.max(0.001, b.rtf_avg)).toFixed(1)}× faster than real time</td></tr>
            <tr><td>Extra memory</td><td>{b.ram_mb} MB</td></tr>
            <tr><td>Processor use while speaking</td><td>{b.cpu_cores_avg} of {b.machine.cores} cores</td></tr>
            <tr><td>Measured</td><td>{new Date(b.at * 1000).toLocaleString()}, voice {b.voice}, {b.machine.cpu}</td></tr>
          </tbody>
        </table>
      )}
      {b && <p className="muted small">{b.not_measured}</p>}
      {act.note}
      {bench.note}
    </section>
  );
}

function Emergency({ name }: { name: string }) {
  const [p, setP] = useState<EmergencyProfile | null>(null);
  const [country, setCountry] = useState("");
  const [numbers, setNumbers] = useState("");
  const save = useAction();
  useEffect(() => {
    api.emergency().then((e) => {
      setP(e);
      setCountry(e.code);
      setNumbers(e.custom ? e.numbers.map((n) => `${n.service}=${n.number}`).join("; ") : "");
    }).catch(() => {});
  }, []);
  if (!p) return null;
  return (
    <section className="panel glass" data-testid="settings-emergency">
      <h3>Emergency numbers</h3>
      <p className="muted small">
        When a caller reports an emergency, {name} tells them which number to call. {p.note}
      </p>
      <ul className="emergency-list">
        {p.numbers.map((n) => <li key={n.service}><b>{n.number}</b> {n.service}</li>)}
        {!p.numbers.length && <li className="error">No numbers for this country yet. {name} will say "the local emergency number". Add them below.</li>}
      </ul>
      {p.source && <p className="muted small">Source: {p.source}{p.checked ? `, checked ${p.checked}` : ""}.</p>}
      <div className="form-grid">
        <select value={country} onChange={(e) => setCountry(e.target.value)} aria-label="Country">
          {Object.entries(p.countries).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          {!p.countries[country] && <option value={country}>{country}</option>}
        </select>
        <input placeholder="Your own list, e.g. Police=999; Ambulance=811 (empty: the country's list)" value={numbers} onChange={(e) => setNumbers(e.target.value)} aria-label="Emergency numbers" />
      </div>
      <div className="row">
        <button className="btn" disabled={save.busy} data-testid="save-emergency"
          onClick={() => save.run(() => api.setEmergency({ country, numbers }), (r) => `Saved. ${name} will say: call ${r.spoken}.`).then((r) => r && setP(r))}>Save</button>
      </div>
      {save.note}
    </section>
  );
}

function BrainsSettings() {
  const [u, setU] = useState<BrainsUsage | null>(null);
  useEffect(() => {
    const load = () => api.brains().then(setU).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);
  if (!u) return null;
  const names = Object.keys(u.totals);
  return (
    <section className="panel glass" data-testid="settings-brains">
      <h3>Brains at work</h3>
      <p className="muted small">
        Which AI brain answered since Atlas started, how fast, and how many tokens it used. When one is busy, Atlas moves
        on to the next one you have a key for, and tries the busy one again later.
      </p>
      {names.length === 0 ? (
        <p className="muted small">No requests yet.</p>
      ) : (
        <table className="table" data-testid="brains-totals">
          <thead><tr><th>Brain</th><th>Calls</th><th>Failed</th><th>Avg time</th><th>Tokens in / out</th><th></th></tr></thead>
          <tbody>
            {names.map((n) => {
              const t = u.totals[n];
              return (
                <tr key={n}>
                  <td>{n}</td><td>{t.calls}</td><td>{t.failed}</td>
                  <td>{t.calls ? (t.ms / t.calls / 1000).toFixed(1) + " s" : "-"}</td>
                  <td>{t.tokens_in.toLocaleString()} / {t.tokens_out.toLocaleString()}</td>
                  <td className="muted small">{u.cooling[n] ? `resting, back in ${u.cooling[n]} s` : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {Object.keys(u.cooling).length > 0 && (
        <ul className="muted small" data-testid="brains-resting">
          {Object.entries(u.cooling).map(([k, sec]) => (
            <li key={k}>{k.replace(":", ", ")}: {WHY[u.cooling_why?.[k] ?? ""] ?? "resting"}, back in {sec < 90 ? `${sec} s` : sec < 5400 ? `${Math.round(sec / 60)} min` : `${(sec / 3600).toFixed(1)} h`}</li>
          ))}
        </ul>
      )}
      {(u.retired?.length ?? 0) > 0 && <p className="muted small">Not offered by the provider any more, so skipped: {u.retired!.join(", ")}</p>}
      {u.calls[0] && !u.calls[0].ok && <p className="muted small">Last problem: {u.calls[0].error}</p>}
      <LocalBrain />
    </section>
  );
}

const WHY: Record<string, string> = {
  rate_minute: "this minute's free allowance is used up",
  quota_day: "today's free allowance is used up",
  auth: "the key was refused",
  outage: "the provider is having trouble",
  network: "couldn't be reached",
};

/** A model running in Ollama on this computer: free and private, used when the online brains are busy. */
function LocalBrain() {
  const [model, setModel] = useState("");
  const save = useAction();
  return (
    <div data-testid="local-brain">
      <h4>Local brain (optional)</h4>
      <p className="muted small">
        If you install <a href="https://ollama.com" target="_blank" rel="noreferrer">Ollama</a> and pull a small model
        (for example <code>ollama pull qwen3:4b</code>), Atlas can use it when every online brain is busy. It is free and
        nothing leaves this computer, but it is slower and needs memory to spare. Leave it empty to turn it off.
      </p>
      <div className="row">
        <input placeholder="Model name, e.g. qwen3:4b" value={model} onChange={(e) => setModel(e.target.value)} aria-label="Ollama model" />
        <button className="btn" disabled={save.busy} onClick={() => save.run(() => api.setOllama(model.trim()), (r) => r.message)}>Save</button>
      </div>
      {save.note}
    </div>
  );
}

function SelfCheckPanel({ name }: { name: string }) {
  const [r, setR] = useState<SelfCheck | null>(null);
  const act = useAction();
  const run = (network: boolean) =>
    act.run(() => api.selfCheck(network), (x) => (x.overall === "ok" ? "Everything checked is working." : "Done: see below.")).then((x) => x && setR(x));
  const mark = { ok: "OK", warning: "Warning", problem: "Problem" } as const;
  return (
    <section className="panel glass" data-testid="settings-selfcheck">
      <h3>Self-check</h3>
      <p className="muted small">
        {name} checks its brains, the local brain, disk space, its database, its browser and its activity log, and says how to
        fix anything that isn't working. Nothing is changed.
      </p>
      <div className="row">
        <button className="btn" disabled={act.busy} data-testid="selfcheck-run" onClick={() => run(false)}>Check now</button>
        <button className="btn ghost" disabled={act.busy} onClick={() => run(true)}>Check, including the internet</button>
      </div>
      {act.note}
      {r && (
        <ul className="small" data-testid="selfcheck-results">
          {r.checks.map((c) => (
            <li key={c.check}>
              <strong>{mark[c.state]}</strong>: {c.check}: {c.detail}
              {c.fix && <span className="muted"> Fix: {c.fix}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function FeatureTestPanel({ name }: { name: string }) {
  const [t, setT] = useState<FeatureTestState | null>(null);
  const act = useAction();
  useEffect(() => {
    let live = true;
    const tick = () => api.featureTest().then((x) => live && setT(x)).catch(() => {});
    tick();
    const id = window.setInterval(tick, 3000);
    return () => {
      live = false;
      window.clearInterval(id);
    };
  }, []);
  const rep = t?.report;
  return (
    <section className="panel glass" data-testid="settings-featuretest">
      <h3>Test every feature for real</h3>
      <p className="muted small">
        {name} asks itself about 20 real questions (stocks, the Web Spider, weather, news, flights, memory, files, a PDF,
        safety, two at once, stopping, the voice and Phone Link) with your own keys and the internet, and writes down every
        answer and how long it took. Nothing is sent, bought, booked or called, and your own memory and files are not
        touched. It takes about 10 minutes. The report is saved as {t?.file ?? "feature-test.md"}.
      </p>
      <button className="btn" disabled={act.busy || !!t?.running} data-testid="featuretest-run"
        onClick={() => act.run(() => api.startFeatureTest(), () => "Started. Results appear below as each check finishes.")}>
        {t?.running ? "Testing..." : "Test every feature now"}
      </button>
      {act.note}
      {t?.error && <p className="small">The test itself failed: {t.error}</p>}
      {rep && (
        <>
          <p className="small">
            {rep.finished ? "Finished" : "So far"}: {rep.passed} passed, {rep.failed} failed, {rep.slow} slow.
          </p>
          <ul className="small" data-testid="featuretest-results">
            {rep.results.map((r) => (
              <li key={r.check}>
                <strong>{r.ok ? (r.slow ? "Pass (slow)" : "Pass") : "Fail"}</strong>: {r.check} ({r.seconds} s): {r.why}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function PrivacyModeSettings({ name }: { name: string }) {
  const [p, setP] = useState<PrivacyState | null>(null);
  const act = useAction();
  useEffect(() => {
    api.privacyMode().then(setP).catch(() => {});
  }, []);
  if (!p) return null;
  return (
    <section className="panel glass" data-testid="settings-privacy">
      <h3>Privacy Mode</h3>
      <p className="muted small">
        One switch for private moments. While it is on, {name} saves no new memories or clipboard history, pauses your
        watches, and sends nothing to online brains or speech-to-text. Only a brain on this computer (Ollama) answers.
        {p.on && !p.local_brain && " No brain on this computer is set up, so " + name + " can't answer until you turn this off or set up Ollama under AI brains."}
      </p>
      <label className="check">
        <input type="checkbox" checked={p.on} data-testid="privacy-toggle"
          onChange={(e) => act.run(() => api.setPrivacyMode(e.target.checked), (r) => (r.on ? "Privacy Mode is on." : "Privacy Mode is off.")).then((r) => r && setP(r))} />
        Privacy Mode
      </label>
      {act.note}
    </section>
  );
}

function ClipboardSettings({ name }: { name: string }) {
  const [c, setC] = useState<ClipboardState | null>(null);
  const act = useAction();
  useEffect(() => {
    api.clipboard().then(setC).catch(() => {});
  }, []);
  if (!c) return null;
  return (
    <section className="panel glass" data-testid="settings-clipboard">
      <h3>Clipboard history</h3>
      <p className="muted small">
        {name} keeps the last 50 pieces of text you copy, only on this computer, so you can say "what did I copy about the invoice?"
        or "copy item 3 again". Anything that looks like a password, key or card number is never kept.
        {!c.watching && " Computer control is off, so nothing is being collected right now."}
      </p>
      <div className="row">
        <label className="check">
          <input type="checkbox" checked={c.enabled} data-testid="clipboard-toggle"
            onChange={(e) => act.run(() => api.setClipboard(e.target.checked), (r) => (r.enabled ? "On." : "Off, and the history was cleared.")).then((r) => r && setC(r))} />
          Keep clipboard history
        </label>
        <span className="muted small">{c.items.length} saved</span>
        <button className="btn ghost" disabled={act.busy || !c.items.length} data-testid="clipboard-clear"
          onClick={() => act.run(() => api.clearClipboard(), (r) => `Cleared ${r.cleared}.`).then((r) => r && setC({ ...c, items: [] }))}>Clear</button>
      </div>
      {act.note}
    </section>
  );
}

function MorningBriefing({ name }: { name: string }) {
  const [info, setInfo] = useState<BriefingInfo | null>(null);
  const [time, setTime] = useState("");
  const [call, setCall] = useState(false);
  const [phone, setPhone] = useState("");
  const [drafts, setDrafts] = useState<EmailDraft[]>([]);
  const save = useAction();
  const now = useAction();
  const load = useCallback(() => {
    api.briefing().then((b) => {
      setInfo(b);
      setTime(b.time);
      setCall(b.call);
      setPhone(b.my_phone);
    }).catch(() => {});
    api.drafts().then(setDrafts).catch(() => {});
  }, []);
  useEffect(load, [load]);

  return (
    <section className="panel glass" data-testid="settings-briefing">
      <h3>Morning briefing</h3>
      <p className="muted small">
        At the time you pick, {name} checks your new email, today&apos;s calendar and your to-dos, and tells you what matters. It can phone you to read it (through
        your Vapi calling, to your own number only). Replies it writes stay as drafts here until you press Send. You can also say &quot;call me at 7&quot;.
      </p>
      <div className="form-grid">
        <input type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-label="Briefing time" />
        <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Your own phone, e.g. +1 868 555 1234" aria-label="My phone number" autoComplete="tel" />
      </div>
      <label className="check">
        <input type="checkbox" checked={call} onChange={(e) => setCall(e.target.checked)} aria-label="Phone me with it" /> Phone me with it
      </label>
      {info && call && !info.calls_configured && <p className="muted small">Calling is not set up yet. Add Vapi under Phone calls above, or the briefing will only show here.</p>}
      {info && !info.email_ready && <p className="muted small">Set up email above so the briefing can include it.</p>}
      <div className="row">
        <button className="btn primary" disabled={save.busy}
          onClick={() => save.run(() => api.saveBriefing({ time, call, my_phone: phone.trim() }), (b) => b.time ? `Saved. Next briefing at ${b.time}.` : "Saved. No daily briefing.").then((b) => b && setInfo(b))}>
          Save briefing
        </button>
        <button className="btn" disabled={now.busy}
          onClick={() => now.run(() => api.briefNow(false), (r) => r.report.spoken).then(load)}>
          {now.busy ? "Working…" : "Brief me now"}
        </button>
        {info?.call_ready && (
          <button className="btn" disabled={now.busy} onClick={() => now.run(() => api.briefNow(true), () => "Calling your phone now.").then(load)}>
            Brief me now by phone
          </button>
        )}
      </div>
      {now.note}
      {save.note}
      {info?.latest && (
        <div className="briefing-latest" data-testid="briefing-latest">
          <div className="muted small">Last briefing, {new Date(info.latest.at * 1000).toLocaleString()}</div>
          <p>{info.latest.spoken}</p>
          {info.latest.mood && <p className="muted small">{info.latest.mood}</p>}
          {info.latest.left_for_you.length > 0 && (
            <ul>{info.latest.left_for_you.map((x, i) => <li key={i}>{x}</li>)}</ul>
          )}
        </div>
      )}
      {drafts.length > 0 && <h4>Draft replies waiting for you</h4>}
      {drafts.map((d) => <DraftCard key={d.id} d={d} onDone={load} />)}
    </section>
  );
}

function DraftCard({ d, onDone }: { d: EmailDraft; onDone: () => void }) {
  const [subject, setSubject] = useState(d.subject);
  const [body, setBody] = useState(d.body);
  const { busy, run, note } = useAction();
  return (
    <div className="draft glass" data-testid="email-draft">
      <div className="muted small">To {d.to_addr}{d.why ? ` · ${d.why}` : ""}</div>
      <input value={subject} onChange={(e) => setSubject(e.target.value)} aria-label="Draft subject" />
      <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={5} aria-label="Draft body" />
      <div className="row">
        <button className="btn primary" disabled={busy || !body.trim()} onClick={() => run(() => api.sendDraft(d.id, subject, body), "Sent.").then((r) => r && onDone())}>
          Send
        </button>
        <button className="btn" disabled={busy} onClick={() => run(() => api.discardDraft(d.id), "Discarded.").then((r) => r && onDone())}>Discard</button>
      </div>
      {note}
    </div>
  );
}

function PhoneLink({ name }: { name: string }) {
  const [info, setInfo] = useState<PhoneInfo | null>(null);
  const [pair, setPair] = useState<{ url: string; qr: string; expires: number } | null>(null);
  const { busy, run, note } = useAction();
  const load = useCallback(() => {
    api.phone().then(setInfo).catch(() => {});
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    if (!pair) return;
    const t = window.setTimeout(() => { setPair(null); load(); }, Math.max(0, pair.expires * 1000 - Date.now()));
    return () => window.clearTimeout(t);
  }, [pair, load]);

  const makeCode = () =>
    run(async () => {
      const r = await api.pairPhone();
      return { ...r, qr: await QRCode.toDataURL(r.url, { margin: 1, width: 240 }) };
    }).then((r) => r && setPair(r));

  return (
    <section className="panel glass" data-testid="settings-phone">
      <h3>Phone link</h3>
      <p className="muted small">
        Use {name} from your phone or tablet on the same Wi-Fi: chat, approve or stop tasks, see today and your to-dos, and read your briefing. Settings, keys and
        control of this PC stay here. Only phones you pair can connect. Over the Wi-Fi link the phone&apos;s browser won&apos;t give {name} its microphone, so type,
        or tap the microphone on your phone&apos;s keyboard to dictate. Away from home, install Tailscale on both devices and use the PC&apos;s Tailscale address.
      </p>
      <label className="check">
        <input type="checkbox" checked={!!info?.enabled} disabled={busy || !info}
          onChange={(e) => run(() => api.setPhone(e.target.checked), (r) => (r.running ? "Phone link is on. If Windows asks, allow Atlas on private networks." : "Phone link is off.")).then((r) => { if (r) { setInfo(r); setPair(null); } })}
          aria-label="Turn on the phone link" /> Let my phone connect
      </label>
      {info?.error && <p className="error">{info.error}</p>}
      {info?.running && (
        <>
          <p className="muted small">This PC: <code>{info.address ?? "not on a network"}</code></p>
          <button className="btn primary" disabled={busy || !info.address} onClick={makeCode}>Pair a phone</button>
        </>
      )}
      {pair && (
        <div className="pair" data-testid="pair-code">
          <img src={pair.qr} alt="QR code to pair a phone" width={240} height={240} />
          <div className="muted small">Scan with your phone&apos;s camera within 10 minutes. The code works once.<br /><code className="pair-url">{pair.url}</code></div>
        </div>
      )}
      {!!info?.devices.length && (
        <ul className="memory-list">
          {info.devices.map((d) => (
            <li key={d.id}>
              <span className="grow">{d.name} <span className="muted small">paired {new Date(d.created_at * 1000).toLocaleDateString()}{d.last_seen ? `, last used ${new Date(d.last_seen * 1000).toLocaleString()}` : ""}</span></span>
              <button className="btn small" disabled={busy} onClick={() => run(() => api.forgetPhone(d.id), "Unpaired.").then((r) => r && setInfo(r))}>Unpair</button>
            </li>
          ))}
        </ul>
      )}
      {note}
    </section>
  );
}

function MemoryPanel({ name }: { name: string }) {
  const [items, setItems] = useState<Memory[]>([]);
  const [q, setQ] = useState("");
  const [text, setText] = useState("");
  const { busy, run, note } = useAction();
  const load = useCallback(() => {
    api.memories(q.trim()).then(setItems).catch(() => {});
  }, [q]);
  useEffect(load, [load]);

  return (
    <section className="panel glass" data-testid="settings-memory">
      <h3>What {name} remembers</h3>
      <p className="muted small">Facts, preferences, people and notes {name} has saved. It uses them to help you, and you can remove any of them.</p>
      <div className="row">
        <input className="grow" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search memories and notes" aria-label="Search memories" />
      </div>
      <ul className="memory-list">
        {items.map((m) => (
          <li key={m.id}>
            <span className="tag">{m.kind}</span>
            <span className="grow">{m.title ? <strong>{m.title}: </strong> : null}{m.text}</span>
            <button className="btn small" disabled={busy} onClick={() => run(() => api.forget(m.id), "Forgotten.").then(load)} aria-label={`Forget ${m.text.slice(0, 30)}`}>
              Forget
            </button>
          </li>
        ))}
        {!items.length && <li className="muted">{q ? "Nothing matches." : "Nothing saved yet. Tell it about yourself, or say \"remember that…\"."}</li>}
      </ul>
      <div className="row">
        <input className="grow" value={text} onChange={(e) => setText(e.target.value)} placeholder="Add something to remember, e.g. I take my coffee black" aria-label="New memory" />
        <button className="btn" disabled={busy || !text.trim()} onClick={() => run(() => api.addMemory(text.trim(), "fact"), "Saved.").then(() => { setText(""); load(); })}>
          Remember
        </button>
      </div>
      {note}
    </section>
  );
}

function Device({ profile, onSaved }: { profile: Profile; onSaved: () => void }) {
  const [up, setUp] = useState<UpdateInfo | null>(null);
  const [url, setUrl] = useState("");
  const auto = useAction();
  const upd = useAction();
  useEffect(() => {
    api.checkUpdate().then(setUp).catch(() => {});
  }, []);

  return (
    <section className="panel glass" data-testid="settings-device">
      <h3>Running on this PC</h3>
      <label className="row">
        <input type="checkbox" checked={profile.autostart.enabled} disabled={!profile.autostart.supported || auto.busy}
          onChange={(e) => auto.run(() => api.setAutostart(e.target.checked), e.target.checked ? "Atlas will start quietly when you sign in." : "Atlas won't start at sign-in.").then(onSaved)} />
        Start Atlas quietly when I sign in to Windows
      </label>
      {!profile.autostart.supported && <p className="muted small">{profile.autostart.reason}</p>}
      <p className="muted small">Closing the window keeps Atlas running in the notification area (the Atlas icon by the clock), so reminders still reach you. Use "Turn off" there to stop it.</p>
      {auto.note}

      <h4>Updates</h4>
      <p>
        Version <strong>{up?.current ?? "…"}</strong>
        {up?.available ? <span className="ok-text"> · version {up.latest} is ready</span> : up?.reason ? <span className="muted"> · {up.reason}</span> : up?.configured ? <span className="muted"> · up to date</span> : null}
      </p>
      <div className="row">
        <button className="btn" disabled={upd.busy} onClick={() => upd.run(() => api.checkUpdate(), (r) => (r.available ? `Version ${r.latest} is available.` : r.reason ?? "You have the latest version.")).then((r) => r && setUp(r))}>
          Check for updates
        </button>
        {up?.available && up.can_install && (
          <button className="btn primary" disabled={upd.busy} onClick={() => upd.run(() => api.installUpdate(), (r) => r.message)}>
            Install update
          </button>
        )}
      </div>
      <div className="row">
        <input className="grow" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={up?.update_url ?? "Update link (https://…/latest.json)"} aria-label="Update link" />
        <button className="btn small" disabled={upd.busy} onClick={() => upd.run(() => api.setUpdateUrl(url.trim()), "Update link saved.").then((r) => r && setUp(r))}>
          Save link
        </button>
      </div>
      {upd.note}
    </section>
  );
}

function Handover({ onDone }: { onDone: (p: Profile) => void }) {
  const [personal, setPersonal] = useState(true);
  const [history, setHistory] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const { busy, run, note } = useAction();
  return (
    <section className="panel glass" data-testid="settings-reset">
      <h3>Hand Atlas to someone else</h3>
      <p className="muted small">Clears the names and every key, so the next person starts with the welcome screen and their own AI brain. Files in the workspace stay.</p>
      <label className="row"><input type="checkbox" checked={personal} onChange={(e) => setPersonal(e.target.checked)} /> Also clear to-dos, calendar, memories, notes and email sign-in</label>
      <label className="row"><input type="checkbox" checked={history} onChange={(e) => setHistory(e.target.checked)} /> Also clear conversations and task history</label>
      {!confirm ? (
        <button className="btn danger" onClick={() => setConfirm(true)}>Reset for a new person…</button>
      ) : (
        <div className="row">
          <span className="warn-text">This can't be undone.</span>
          <button className="btn danger" disabled={busy} data-testid="confirm-reset"
            onClick={() => run(() => api.resetProfile(personal, history), "Reset done. The next person will see the welcome screen.").then((p) => { setConfirm(false); if (p) onDone(p); })}>
            Yes, reset
          </button>
          <button className="btn" onClick={() => setConfirm(false)}>Cancel</button>
        </div>
      )}
      {note}
    </section>
  );
}
