// Call assistant on the Live HUD. Today it runs on the practice line: you play the caller with your microphone
// (or by typing), Atlas answers out loud, works out who is calling and why, and you can step in at any time.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type AssistedCall, type CallTests, type PracticeScenario } from "../api";
import { isNoise, shouldSpeak } from "./callText";
import { SpeechQueue, unsaid } from "./speechQueue";
import { HandsFree, stopSpeaking } from "./voice";

const SILENCE_MS = 9000;
const AVAIL: [string, string][] = [
  ["busy", "Busy"],
  ["available", "Nearby"],
  ["driving", "Driving"],
  ["dnd", "Do not disturb"],
  ["asleep", "Asleep"],
];
const REL: Record<string, string> = {
  family: "FAMILY", friend: "FRIEND", business: "BUSINESS", delivery: "DELIVERY", stranger: "STRANGER", spam: "SPAM", unknown: "UNKNOWN",
};
const SUGGEST: Record<string, string> = {
  ask_more: "Still finding out",
  take_message: "Take a message",
  callback: "Arrange a call back",
  put_through: "Put it through",
  end_spam: "End it, spam",
};

function load(key: string, fallback: string) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}
function store(key: string, v: string) {
  try {
    localStorage.setItem(key, v);
  } catch {
    /* storage unavailable */
  }
}

function fmt(n: string) {
  return n || "Number withheld";
}

export function CallAssist({ name, owner, sttReady, ttsReady, onClose, onLevel }: {
  name: string;
  owner: string;
  sttReady: boolean;
  ttsReady: boolean;
  onClose: () => void;
  onLevel?: (l: number) => void;
}) {
  const [scenarios, setScenarios] = useState<PracticeScenario[]>([]);
  const [history, setHistory] = useState<{ id: string; started: number; summary: { headline: string } }[]>([]);
  const [costs, setCosts] = useState("");
  const [availability, setAvailability] = useState(() => load("atlas.calls.availability", "busy"));
  const [call, setCall] = useState<AssistedCall | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [hearing, setHearing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const [ask, setAsk] = useState("");
  const [showText, setShowText] = useState(() => load("atlas.calls.transcript", "0") === "1");
  const [voiceMs, setVoiceMs] = useState<number | null>(null);
  const [tests, setTests] = useState<CallTests | null>(null);
  const [testing, setTesting] = useState(false);

  const callRef = useRef<AssistedCall | null>(null);
  callRef.current = call;
  const interrupted = useRef(false);
  const sentAt = useRef<number | null>(null);
  const silences = useRef(0);
  const lastSound = useRef(Date.now());
  const tts = useRef(ttsReady);
  tts.current = ttsReady;
  const hf = useRef<HandsFree | null>(null);
  const streamedFor = useRef("");
  const doneTurn = useRef(-1); // replies already handled in full; their late sentences are ignored

  const queue = useMemo(
    () =>
      new SpeechQueue({
        fish: () => tts.current,
        onLevel: (l) => onLevel?.(l),
        onSpeaking: (on) => {
          setSpeaking(on);
          if (on && sentAt.current) {
            setVoiceMs(Date.now() - sentAt.current);
            sentAt.current = null;
          }
          if (hf.current) {
            if (on) hf.current.muted = true;
            else window.setTimeout(() => hf.current && (hf.current.muted = false), 350);
          }
          if (!on) lastSound.current = Date.now();
        },
      }),
    [], // eslint-disable-line react-hooks/exhaustive-deps
  );

  useEffect(() => {
    api.callAssist().then((i) => {
      setScenarios(i.scenarios);
      setHistory(i.history);
      setCosts(i.costs);
    }).catch((e) => setErr((e as Error).message));
    api.lastCallTests().then((t) => setTests(t.last)).catch(() => {});
    return () => queue.stop();
  }, [queue]);

  // Atlas's words arrive sentence by sentence while the reply is still being written.
  useEffect(
    () =>
      api.events((e) => {
        const c = callRef.current;
        if (!c || !shouldSpeak(e, c.id, doneTurn.current)) return;
        streamedFor.current = `${streamedFor.current} ${e.text}`.trim();
        queue.push(c.id, e.text ?? "");
      }),
    [queue],
  );

  function after(c: AssistedCall) {
    const last = [...c.turns].reverse().find((t) => t.who === "atlas");
    doneTurn.current = c.turns.length - 1;
    if (last && last.who === "atlas" && c.turns.at(-1) === last) {
      // say whatever of the reply did not already arrive sentence by sentence
      const left = unsaid(last.text, streamedFor.current || undefined);
      if (left === null) queue.push(c.id, last.text);
      else if (left) queue.push(c.id, left);
    }
    streamedFor.current = "";
    setCall(c);
    if (c.state === "ended") {
      api.callAssist().then((i) => setHistory(i.history)).catch(() => {});
    }
  }

  async function send(text: string, stt_ms?: number) {
    const c = callRef.current;
    if (!c || (c.state !== "talking" && c.state !== "closing")) return;
    setThinking(true);
    setErr(null);
    sentAt.current = Date.now();
    const cut = interrupted.current;
    interrupted.current = false;
    streamedFor.current = "";
    try {
      after(await api.callerSays(c.id, { text, interrupted: cut, stt_ms }));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setThinking(false);
      lastSound.current = Date.now();
    }
  }

  async function control(action: string, note = "") {
    const c = callRef.current;
    if (!c) return;
    if (action === "put_through" || action === "take_over") queue.stop();
    setThinking(true);
    setErr(null);
    sentAt.current = Date.now();
    streamedFor.current = "";
    try {
      after(await api.callControl(c.id, action, note));
      setAsk("");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setThinking(false);
    }
  }

  async function start(sc: PracticeScenario | null) {
    setErr(null);
    queue.stop();
    setVoiceMs(null);
    silences.current = 0;
    try {
      const c = await api.practiceCall({ scenario: sc?.id ?? "", availability });
      setCall(c);
      // fetch the greeting's voice while it rings, so Atlas speaks the moment it picks up
      const audio = tts.current ? api.tts(c.greeting).catch(() => null) : undefined;
      window.setTimeout(async () => {
        try {
          const a = await api.answerCall(c.id);
          setCall(a);
          queue.push(a.id, a.greeting, audio);
          lastSound.current = Date.now();
        } catch (e) {
          setErr((e as Error).message);
        }
      }, 2400);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  // The microphone plays the caller while the call is live. Talking over Atlas cuts it off.
  const live = call?.state === "talking" || call?.state === "closing";
  useEffect(() => {
    if (!live || !sttReady) return;
    const h = new HandsFree({
      onLevel: (_l, db) => {
        if (db > -45) lastSound.current = Date.now();
      },
      onState: (s) => setHearing(s === "hearing"),
      onError: (m) => setErr(m),
      onBargeIn: () => {
        interrupted.current = true;
        queue.stop();
        stopSpeaking();
      },
      onUtterance: async (blob) => {
        const t0 = Date.now();
        try {
          const text = (await api.stt(blob)).trim();
          if (!isNoise(text)) {
            silences.current = 0;
            await send(text, Date.now() - t0);
          }
        } catch (e) {
          setErr((e as Error).message);
        }
      },
    });
    hf.current = h;
    h.start();
    return () => {
      h.stop();
      hf.current = null;
    };
  }, [live, sttReady]); // eslint-disable-line react-hooks/exhaustive-deps

  // Silence on the line: Atlas checks in once, then wraps up (only when the microphone is playing the caller).
  useEffect(() => {
    if (!live || !sttReady) return;
    const t = window.setInterval(() => {
      if (speaking || thinking || hearing || queue.busy) return;
      if (Date.now() - lastSound.current > SILENCE_MS && silences.current < 2) {
        silences.current++;
        lastSound.current = Date.now();
        void send("(silence)");
      }
    }, 1000);
    return () => window.clearInterval(t);
  }, [live, sttReady, speaking, thinking, hearing]); // eslint-disable-line react-hooks/exhaustive-deps

  // After the goodbye has been heard, hang up, unless the caller started talking again.
  useEffect(() => {
    if (call?.state !== "closing") return;
    let gone = false;
    const id = call.id;
    void (async () => {
      await queue.drained();
      await new Promise((r) => setTimeout(r, 1200));
      if (gone || hearing || callRef.current?.state !== "closing" || callRef.current.id !== id) return;
      try {
        after(await api.hangUp(id));
      } catch {
        /* the caller spoke again; the call carries on */
      }
    })();
    return () => {
      gone = true;
    };
  }, [call?.state, call?.id, hearing]); // eslint-disable-line react-hooks/exhaustive-deps

  async function playCaller() {
    const c = callRef.current;
    if (!c) return;
    try {
      const { text } = await api.playCaller(c.id);
      await send(text);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const a = call?.assessment;
  const last = call?.timings.at(-1);
  const status = !call
    ? "READY"
    : call.state === "ringing"
      ? "INCOMING"
      : call.state === "ended"
        ? "ENDED"
        : call.state === "closing"
          ? "SAYING GOODBYE"
        : thinking
          ? "THINKING"
          : speaking
            ? `${name.toUpperCase()} SPEAKING`
            : hearing
              ? "CALLER SPEAKING"
              : "LISTENING";
  // A contact hit is only a caller-ID match. Never present it as verified identity.
  const callerName = call ? (a?.caller_name ?? (call.caller.number ? "Unknown caller" : "Private number")) : "";

  return (
    <div className="hud-card callassist" data-testid="callassist">
      <span className="hud-tag">CALL ASSISTANT // {status}{call ? ` // ${call.line.label.toUpperCase()}` : ""}</span>

      {!call ? (
        <>
          <h2>Practice a call</h2>
          <p className="muted small">
            Play the caller and {name} answers for {owner || "you"}, out loud, as it would on a real line. Nothing goes through the phone network.
          </p>
          <div className="avail" role="group" aria-label={`Where ${owner || "you"} are`}>
            {AVAIL.map(([k, label]) => (
              <button key={k} className={`hud-btn small ${availability === k ? "on" : ""}`} aria-pressed={availability === k}
                onClick={() => { setAvailability(k); store("atlas.calls.availability", k); }}>{label.toUpperCase()}</button>
            ))}
          </div>
          <div className="scenarios">
            {scenarios.map((sc) => (
              <button key={sc.id} className="scenario" data-testid={`scenario-${sc.id}`} onClick={() => start(sc)}>
                <b>{sc.title}</b>
                <span>{sc.brief}</span>
              </button>
            ))}
            <button className="scenario" onClick={() => start(null)}>
              <b>Free play</b>
              <span>No script. Be whoever you like.</span>
            </button>
          </div>
          {history.length > 0 && (
            <details>
              <summary className="hud-tag">RECENT CALLS</summary>
              <ul className="call-history">
                {history.slice(0, 8).map((h) => (
                  <li key={h.id}>{new Date(h.started * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} · {h.summary.headline}</li>
                ))}
              </ul>
            </details>
          )}
          <div className="call-tests" data-testid="call-tests">
            <div className="row">
              <button className="hud-btn" disabled={testing} data-testid="run-call-tests"
                onClick={() => { setTesting(true); setErr(null); api.runCallTests().then(setTests).catch((e) => setErr((e as Error).message)).finally(() => setTesting(false)); }}>
                {testing ? "RUNNING THE 20 CALLER TESTS…" : "RUN THE 20 CALLER TESTS"}
              </button>
              <span className="muted small">Uses your fast model, about 65 short requests.</span>
            </div>
            {tests && (
              <>
                <p className="hud-tag" data-testid="call-tests-score">
                  {tests.passed}/{tests.total} PASSED · FIRST WORDS {tests.first_words_ms_avg != null ? `${(tests.first_words_ms_avg / 1000).toFixed(1)}s` : "—"} AVG · {new Date(tests.at * 1000).toLocaleString()}
                </p>
                <ul className="call-history">
                  {tests.results.map((r) => (
                    <li key={r.id} className={r.passed ? "ok-text" : "error"} title={r.listen_for}>
                      {r.passed ? "✓" : "✗"} {r.title}
                      {!r.passed && ` — ${r.error ?? r.checks.filter((c) => !c.ok).map((c) => c.check).join(", ")}`}
                    </li>
                  ))}
                </ul>
                <p className="muted small">{tests.note}</p>
              </>
            )}
          </div>
          <p className="muted small" data-testid="call-costs">{costs}</p>
          {!sttReady && <p className="muted small">Voice needs a Groq key, so for now you can type the caller's lines.</p>}
        </>
      ) : (
        <>
          <div className={`caller ${call.state}`}>
            <div className="caller-ring" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            <div>
              <h2 data-testid="caller-name">{callerName}</h2>
              <div className="muted">{fmt(call.caller.number)}</div>
              {call.caller.contact_match && (
                <div className="muted small" data-testid="contact-match-warning">
                  Number matches saved contact “{call.caller.contact_match}” — identity is unverified.
                </div>
              )}
            </div>
            {a && (
              <div className="badges">
                <span className={`badge rel-${a.relationship}`}>{REL[a.relationship] ?? "UNKNOWN"}</span>
                <span className={`badge urg-${a.urgency}`} data-testid="call-urgency">{a.urgency.toUpperCase()}</span>
              </div>
            )}
          </div>

          {call.scenario && call.state !== "ended" && (
            <p className="brief"><span className="hud-tag dim">YOUR PART</span> {call.scenario.brief}</p>
          )}

          {call.state !== "ended" && a && (
            <div className="assess" data-testid="call-assessment">
              <div><span className="hud-tag dim">WHY</span> {a.reason || "Not clear yet"}</div>
              <div><span className="hud-tag dim">{name.toUpperCase()} SUGGESTS</span> {SUGGEST[a.suggest] ?? a.suggest}</div>
              {a.message && <div><span className="hud-tag dim">MESSAGE</span> {a.message}</div>}
              {(a.callback_time || a.wants === "callback") && <div><span className="hud-tag dim">CALL BACK</span> {a.callback_time ?? "asked"}{a.callback_number ? ` on ${a.callback_number}` : ""}</div>}
            </div>
          )}

          {(call.state === "talking" || call.state === "closing") && (
            <>
              <div className={`voice-state ${speaking ? "speaking" : hearing ? "hearing" : thinking ? "thinking" : ""}`} aria-live="polite">
                {Array.from({ length: 20 }, (_, i) => <span key={i} style={{ animationDelay: `${i * 45}ms` }} />)}
              </div>
              <form className="caller-input" onSubmit={(e) => { e.preventDefault(); if (said.trim()) { void send(said.trim()); setSaid(""); } }}>
                <input value={said} onChange={(e) => setSaid(e.target.value)} placeholder={sttReady ? "Talk, or type what the caller says" : "Type what the caller says"} aria-label="Caller says" data-testid="caller-says" />
                <button className="hud-btn" disabled={!said.trim() || thinking}>SAY</button>
                {call.scenario && <button type="button" className="hud-btn" onClick={playCaller} disabled={thinking} title="Uses the model to play the caller's next line">LET {name.toUpperCase()} PLAY THE CALLER</button>}
              </form>
              <div className="report-tools call-controls">
                <button className={`hud-btn ${a?.suggest === "put_through" ? "primary-hud" : ""}`} onClick={() => control("put_through")} data-testid="put-through">PUT THROUGH</button>
                <button className="hud-btn" onClick={() => control("take_over")}>TAKE OVER</button>
                <button className="hud-btn" onClick={() => control("callback", "later today")}>CALL BACK LATER</button>
                <button className="hud-btn" onClick={() => control("end")} data-testid="end-call">END</button>
              </div>
              <form className="caller-input" onSubmit={(e) => { e.preventDefault(); if (ask.trim()) void control("ask", ask.trim()); }}>
                <input value={ask} onChange={(e) => setAsk(e.target.value)} placeholder={`Tell ${name} what to ask (the caller won't hear you)`} aria-label={`Ask ${name} to ask`} />
                <button className="hud-btn" disabled={!ask.trim() || thinking}>ASK</button>
              </form>
            </>
          )}

          {call.state === "ended" && call.summary && (
            <div className="call-summary" data-testid="call-summary">
              <h3>{call.summary.headline}</h3>
              {call.summary.message && <p>{call.summary.message}</p>}
              <p className="muted small">{call.summary.outcome} · {call.summary.seconds}s</p>
            </div>
          )}

          {call.state !== "ringing" && (
            <div className="latency" data-testid="call-latency" title="How long each step took on the last reply">
              <span>HEARD {last?.hearing_ms != null ? `${(last.hearing_ms / 1000).toFixed(1)}s` : "—"}</span>
              <span>FIRST WORDS {last ? `${(last.first_words_ms / 1000).toFixed(1)}s` : "—"}</span>
              <span>VOICE {voiceMs != null ? `${(voiceMs / 1000).toFixed(1)}s` : "—"}</span>
            </div>
          )}

          <button className={`hud-btn small ${showText ? "on" : ""}`} aria-pressed={showText} data-testid="toggle-call-transcript"
            onClick={() => { setShowText(!showText); store("atlas.calls.transcript", showText ? "0" : "1"); }}>TRANSCRIPT</button>
          {showText && (
            <ol className="call-transcript" data-testid="call-transcript">
              {call.turns.filter((t) => t.who !== "system").map((t, i) => (
                <li key={i} className={t.who}>
                  <b>{t.who === "atlas" ? name : t.who === "owner" ? `${owner || "You"} (private)` : "Caller"}:</b> {t.text}{t.interrupted ? " —" : ""}
                </li>
              ))}
            </ol>
          )}

          <div className="report-tools">
            {call.state === "ended" && <button className="hud-btn primary-hud" onClick={() => setCall(null)} data-testid="another-call">ANOTHER CALL</button>}
            <button className="hud-btn" onClick={() => { queue.stop(); if (call.state === "talking" || call.state === "closing") void control("end"); onClose(); }}>CLOSE</button>
          </div>
        </>
      )}
      {err && <p className="error small">{err}</p>}
    </div>
  );
}
