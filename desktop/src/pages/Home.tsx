import { useEffect, useRef, useState } from "react";
import { findCallCard, handOver } from "../live/callCard";
import { ACTIVE_STATUSES, api, greeting, type Approval, type ChatMessage, type ComputerStatus, type Health, type ModeInfo, type Run, type Step } from "../api";
import { Orb, Sparkline, type OrbState } from "../components/Orb";
import { VoiceBar, loadVoiceMode, saveVoiceMode } from "../components/Voice";
import { say, stopSpeaking } from "../live/voice";
import { SpeechQueue, unsaid } from "../live/speechQueue";
import { ApprovalCard } from "./Approvals";
import { isGlobalEarthCommand } from "../earth/commands";

const STATUS_TEXT: Record<string, string> = {
  queued: "Queued…",
  planning: "Planning…",
  running: "Working…",
  verifying: "Checking the result…",
  awaiting_approval: "Waiting for your approval",
  paused: "Paused",
  incomplete: "Finished, but the verifier says it's incomplete",
  failed: "Failed",
  cancelled: "Cancelled",
  stopped: "Stopped",
};

export function Home({
  health,
  cpu,
  tick,
  conversationId,
  setConversationId,
  goTo,
  openEarth,
  draft,
  clearDraft,
}: {
  health: Health | null;
  cpu: number[];
  tick: number;
  conversationId: string | null;
  setConversationId: (id: string | null) => void;
  goTo: (page: string) => void;
  openEarth?: (command: string) => void;
  draft?: string | null;
  clearDraft?: () => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [approval, setApproval] = useState<Approval | null>(null);
  const [text, setText] = useState("");
  useEffect(() => {
    if (draft) {
      setText(draft);
      clearDraft?.();
    }
  }, [draft, clearDraft]);
  const [mode, setMode] = useState("auto");
  const [autonomy, setAutonomy] = useState("copilot");
  const [modes, setModes] = useState<ModeInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [voiceMode, setVoiceModeState] = useState(loadVoiceMode);
  const [speaking, setSpeaking] = useState(false);
  const setVoiceMode = (v: boolean) => {
    setVoiceModeState(v);
    saveVoiceMode(v);
    if (!v) stopSpeaking();
  };
  const [computer, setComputer] = useState<ComputerStatus | null>(null);
  const spokenFor = useRef<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.modes().then(setModes).catch(() => {});
  }, []);

  // Refresh transcript and current run whenever the core reports activity.
  useEffect(() => {
    api.computerStatus().then(setComputer).catch(() => setComputer(null));
    if (conversationId) api.messages(conversationId).then(setMessages).catch(() => {});
    else setMessages([]);
    if (run) {
      api.run(run.id).then((r) => setRun(r)).catch(() => {});
    }
  }, [tick, conversationId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (run?.status === "awaiting_approval" && run.pending_approval) {
      api.approvals().then((list) => setApproval(list.find((a) => a.id === run.pending_approval) ?? null)).catch(() => {});
    } else setApproval(null);
  }, [run?.status, run?.pending_approval]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages.length, run?.status]);

  // While a run is going, check it every 0.6 s so the answer shows (and is spoken) the moment it is ready.
  const running = !!run && ACTIVE_STATUSES.includes(run.status);
  useEffect(() => {
    if (!running || !run) return;
    const id = window.setInterval(() => {
      api.run(run.id).then((r) => {
        setRun(r);
        if (!ACTIVE_STATUSES.includes(r.status) && r.conversation_id) api.messages(r.conversation_id).then(setMessages).catch(() => {});
      }).catch(() => {});
    }, 600);
    return () => window.clearInterval(id);
  }, [running, run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // In voice mode answers are spoken as they are written: the first sentence plays while the rest is still coming.
  const ttsRef = useRef(!!health?.tts_configured);
  ttsRef.current = !!health?.tts_configured;
  const queue = useRef<SpeechQueue | null>(null);
  if (!queue.current) queue.current = new SpeechQueue({ fish: () => ttsRef.current, onSpeaking: setSpeaking });
  const runId = useRef<string | null>(null);
  runId.current = run?.id ?? null;
  useEffect(() => {
    if (!voiceMode) return;
    return api.events((e) => {
      if (e.type !== "speech" || !e.run_id || e.run_id !== runId.current || spokenFor.current === e.run_id) return;
      const so_far = queue.current?.spoken.get(e.run_id) ?? "";
      if (so_far.length > 700) return; // long answers: say the start, the rest stays on screen
      queue.current?.push(e.run_id, cleanForSpeech(e.text ?? ""));
    });
  }, [voiceMode]);

  // When the run ends, say whatever the stream did not cover (or the whole answer if nothing was streamed).
  useEffect(() => {
    if (voiceMode && run && ["completed", "incomplete", "failed"].includes(run.status) && spokenFor.current !== run.id) {
      spokenFor.current = run.id;
      const line = run.status === "failed" ? `That didn't work. ${run.error ?? ""}` : run.result ?? "Done.";
      const streamed = queue.current?.spoken.get(run.id);
      if (run.status !== "failed" && streamed && streamed.length > 700) return queue.current?.push(run.id, "The rest is on screen.");
      const rest = run.status === "failed" ? null : unsaid(cleanForSpeech(line), streamed);
      if (rest === "") return;
      if (rest) return queue.current?.push(run.id, rest);
      setSpeaking(true);
      say(forSpeech(line), { fish: !!health?.tts_configured })
        .catch((e) => setError(`Voice: ${(e as Error).message}`))
        .finally(() => setSpeaking(false));
    }
  }, [run?.status, run?.id, voiceMode]); // eslint-disable-line react-hooks/exhaustive-deps

  async function send(objective = text, m = mode) {
    if (!objective.trim()) return;
    setError(null);
    if (openEarth && isGlobalEarthCommand(objective)) {
      setText("");
      return openEarth(objective);
    }
    try {
      const r = await api.submit(objective, m, autonomy, conversationId);
      setText("");
      setConversationId(r.conversation_id);
      setRun(await api.run(r.run_id));
      setMessages(await api.messages(r.conversation_id));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const busy = run && ACTIVE_STATUSES.includes(run.status);
  const orbState: OrbState = !health
    ? "offline"
    : health.emergency_stop
      ? "stopped"
      : listening
        ? "listening"
        : run?.status === "awaiting_approval"
          ? "waiting"
          : busy
            ? "thinking"
            : "idle";
  const name = health?.user_name || "";
  const chatting = messages.length > 0;

  const modules = health
    ? [
        { name: "Language model", ok: health.llm_configured, detail: health.test_provider ? "Test provider" : health.llm_configured ? "Connected" : "Not configured" },
        { name: "Task engine", ok: true, detail: `${health.runs.running ?? 0} running` },
        { name: "Voice output", ok: health.tts_configured, detail: health.tts_configured ? "Fish Audio" : "Not configured" },
        { name: "Voice input", ok: health.stt_configured, detail: health.stt_configured ? "Groq Whisper" : "Not configured" },
        {
          name: "Computer control",
          ok: !!computer?.capabilities?.input,
          detail: !computer?.enabled
            ? "Off"
            : computer.capabilities?.input
              ? computer.capabilities.accessibility
                ? "Accessibility + input"
                : "Input only"
              : "Unavailable here",
        },
        { name: "Security layer", ok: !health.emergency_stop, detail: health.emergency_stop ? "Emergency stop" : "Enforcing" },
      ]
    : [];

  return (
    <div className="home">
      <div className="home-center">
        <VoiceBar
          sttReady={!!health?.stt_configured}
          ttsReady={!!health?.tts_configured}
          voiceMode={voiceMode}
          setVoiceMode={setVoiceMode}
          speaking={speaking}
          onBargeIn={() => {
            queue.current?.stop();
            stopSpeaking();
            setSpeaking(false);
          }}
          onListening={setListening}
          onTranscript={(t) => send(t)}
        />

        <div className={`stage ${chatting ? "chatting" : ""}`}>
          <Orb state={orbState} compact={chatting} />
          {!chatting && (
            <div className="hello">
              <h1>
                {greeting()}
                {name ? (
                  <>
                    , <span className="accent">{name}.</span>
                  </>
                ) : (
                  "."
                )}
              </h1>
              <p>What would you like to do today?</p>
              <div className="hello-line" />
            </div>
          )}
          {chatting && (
            <div className="transcript" data-testid="transcript">
              {messages.map((m) => (
                <div key={m.id} className={`msg msg-${m.role}`}>
                  <div className="bubble">{m.content}</div>
                  {m.role === "assistant" && health?.tts_configured && (
                    <button className="link small" onClick={() => { setSpeaking(true); say(forSpeech(m.content), { fish: true }).catch((e) => setError((e as Error).message)).finally(() => setSpeaking(false)); }}>
                      Speak
                    </button>
                  )}
                </div>
              ))}
              {run && run.status !== "completed" && (
                <div className={`run-status status-${run.status}`} data-testid="run-status">
                  <span className="pulse" /> {STATUS_TEXT[run.status] ?? run.status}
                  <span className="muted"> · {run.mode} mode</span>
                  {busy && (
                    <button className="link small" onClick={() => api.runAction(run.id, "cancel").then(setRun)}>
                      Cancel
                    </button>
                  )}
                  {run.status === "paused" && (
                    <button className="link small" onClick={() => api.runAction(run.id, "resume").then(setRun)}>
                      Resume
                    </button>
                  )}
                  <button className="link small" onClick={() => goTo("tasks")}>
                    Timeline
                  </button>
                </div>
              )}
              {run && findCallCard((run as { steps?: Step[] }).steps) && (
                <div className="card call-ready" data-testid="call-ready">
                  <span>Call card ready: {findCallCard((run as { steps?: Step[] }).steps)!.contact || findCallCard((run as { steps?: Step[] }).steps)!.number}. Nothing is dialled until you press Call.</span>
                  <button className="primary small" onClick={() => { handOver(findCallCard((run as { steps?: Step[] }).steps)!); goTo("live"); }}>Open call card</button>
                </div>
              )}
              {approval && <ApprovalCard approval={approval} onDone={() => api.run(approval.run_id).then(setRun)} />}
              <div ref={endRef} />
            </div>
          )}
        </div>

        {error && (
          <div className="error-bar" role="alert">
            {error}
          </div>
        )}

        <form
          className="composer glass"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <span className="spark">✦</span>
          <textarea
            ref={inputRef}
            value={text}
            placeholder="Ask me anything…"
            rows={1}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            aria-label="Message"
          />
          <select value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Mode" title="Intelligence mode">
            <option value="auto">Auto</option>
            {modes
              .filter((m) => m.available && m.mode !== "emergency")
              .map((m) => (
                <option key={m.mode} value={m.mode}>
                  {m.mode[0].toUpperCase() + m.mode.slice(1)}
                </option>
              ))}
          </select>
          <select value={autonomy} onChange={(e) => setAutonomy(e.target.value)} aria-label="Autonomy" title="How much it may do without asking">
            <option value="assist">Assist</option>
            <option value="copilot">Copilot</option>
            <option value="autonomous">Autonomous</option>
          </select>
          <button type="submit" className="send" aria-label="Send" disabled={!text.trim()}>
            ➤
          </button>
        </form>
        {chatting && (
          <button
            className="link small new-chat"
            onClick={() => {
              setConversationId(null);
              setRun(null);
            }}
          >
            New conversation
          </button>
        )}
      </div>

      <aside className="home-right">
        <section className="panel glass">
          <h3>⚡ Quick actions</h3>
          <button className="qa qa-live" onClick={() => goTo("live")} data-testid="enter-live">
            <span>◎</span> Enter Live HUD
          </button>
          <button className="qa" onClick={() => (openEarth ? openEarth("show me the earth") : goTo("earth"))}>
            <span>◍</span> Show me the Earth
          </button>
          <button className="qa" onClick={() => send("List the files in my workspace and tell me what's there.", "fast")}>
            <span>▦</span> Review my workspace
          </button>
          <button className="qa" onClick={() => send("Run a system check: report CPU, memory and disk, and flag anything unusual.", "fast")}>
            <span>◎</span> System check
          </button>
          <button
            className="qa"
            onClick={() => {
              setMode("deep");
              inputRef.current?.focus();
            }}
          >
            <span>▶</span> Plan a task (Deep mode)
          </button>
          <button className="qa danger" onClick={() => api.emergencyStop().catch((e) => setError(e.message))}>
            <span>■</span> Emergency stop
          </button>
        </section>

        <section className="panel glass" data-testid="modules">
          <h3>
            Core modules <span className={`dot ${health ? "ok" : "bad"}`} />
          </h3>
          {modules.map((m) => (
            <div className="module" key={m.name}>
              <span>{m.name}</span>
              <span className={m.ok ? "ok-text" : "warn-text"}>
                <span className={`dot ${m.ok ? "ok" : "warn"}`} /> {m.detail}
              </span>
            </div>
          ))}
          {!health && <p className="muted">Core is offline.</p>}
        </section>

        <section className="panel glass">
          <h3>CPU activity</h3>
          <Sparkline values={cpu} />
          <p className="muted small">{health ? `${health.system.cpu_percent.toFixed(0)}% CPU · ${health.system.memory_percent.toFixed(0)}% memory` : "—"}</p>
        </section>
      </aside>
    </div>
  );
}

/** Replies can hold code, links and lists; say the readable part, at most a few sentences. */
function cleanForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " (code is on screen) ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "a link")
    .replace(/[#*_`>|]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function forSpeech(text: string): string {
  const plain = cleanForSpeech(text);
  if (plain.length <= 600) return plain;
  const cut = plain.slice(0, 600);
  const end = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("? "), cut.lastIndexOf("! "));
  return (end > 200 ? cut.slice(0, end + 1) : cut) + " The rest is on screen.";
}
