import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "../live/live.css";
import { ACTIVE_STATUSES, api, type Agenda, type Approval, type Creation, type Health, type IncomingCall, type NowState, type PhoneCall, type PhoneStatus, type Report, type Run, type Step, type Telemetry } from "../api";
import { clock as timeOfDay } from "../components/Reminders";
import { ApprovalCard } from "./Approvals";
import { Sparkline } from "../components/Orb";
import { ACCENTS, Reactor, type ReactorState } from "../live/Reactor";
import { ReportView, narrate } from "../live/Blocks";
import { ParticleOrb } from "../live/ParticleOrb";
import { HandsFree, say, stopSpeaking } from "../live/voice";
import { CallAssist } from "../live/CallAssist";
import { CameraCard } from "../live/Camera";
import { ASKS_CAMERA, type GestureAction } from "../live/camera";
import { afterEcho, isEcho, isNoise } from "../live/heard";
import { progressLine } from "../live/progress";
import { findCallCard, takeHandedOver } from "../live/callCard";
import { SpeechQueue, unsaid } from "../live/speechQueue";
import { ack, formatRate, isSteer, parseLive, spokenSummary } from "../live/intents";
import { findWake, RoomTalk, withRoomTalk } from "../live/room";

type View =
  | { type: "report"; report: Report; focus: number | null }
  | { type: "creation"; item: Creation; v: number }
  | { type: "creations" }
  | { type: "history" }
  | { type: "call"; number: string; purpose: string; contact?: string }
  | { type: "callassist" }
  | null;

interface Line {
  who: "you" | "atlas";
  text: string;
  at: number;
}

function load(key: string, fallback: string) {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}
function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable */
  }
}

const ACTIVITY: Record<string, string> = {
  speaking: "SPEAKING", listening: "LISTENING", hearing: "HEARING YOU", thinking: "THINKING", building: "BUILDING",
  waiting: "WAITING FOR YOU", idle: "STANDING BY", offline: "OFFLINE", stopped: "STOPPED",
};

/** Full-screen heads-up display: the reactor, live telemetry, running tasks, reports and creations, driven by voice. */
export function Live({ health, tick, onExit, openEarth, openArcade }: { health: Health | null; tick: number; onExit: () => void; openEarth: (cmd: string) => void; openArcade: () => void }) {
  const name = health?.assistant_name ?? "Atlas";
  const who = health?.user_name || "boss";
  const level = useRef({ current: 0 }).current;
  const [db, setDb] = useState(-100);
  const [accent, setAccentState] = useState(() => load("atlas.hud.accent", "cyan"));
  // Off by default: in voice mode Atlas answers whatever is said to it, no "Atlas, ..." needed.
  const [wakeWord, setWakeWord] = useState(() => load("atlas.hud.wake2", "0") === "1");
  const room = useRef(new RoomTalk()); // talk not meant for Atlas, last two minutes, memory only
  const [core, setCore] = useState(() => load("atlas.hud.core", "orb"));
  // Voice & speech display: subtitles and your transcribed words are off by default; the waveform is on.
  const [subs, setSubs] = useState(() => load("atlas.hud.subs", "0") === "1");
  const [heardOn, setHeardOn] = useState(() => load("atlas.hud.heard", "0") === "1");
  const [wave, setWave] = useState(() => load("atlas.hud.wave", "1") === "1");
  const toggle = (key: string, v: boolean, set: (v: boolean) => void) => {
    set(v);
    store(key, v ? "1" : "0");
  };
  const [interrupt, setInterrupt] = useState(() => load("atlas.hud.bargein", "1") === "1");
  // Voice mode is the default: the microphone opens as soon as the HUD does. The switch below turns it into text mode.
  const [handsFree, setHandsFreeState] = useState(() => load("atlas.voice.mode", "voice") === "voice");
  const setHandsFree = useCallback((v: boolean | ((h: boolean) => boolean)) => {
    setHandsFreeState((h) => {
      const next = typeof v === "function" ? v(h) : v;
      store("atlas.voice.mode", next ? "voice" : "text");
      return next;
    });
  }, []);
  useEffect(() => {
    if (!handsFree || !wakeWord) room.current.clear();
  }, [handsFree, wakeWord]);
  const [micState, setMicState] = useState<"idle" | "listening" | "hearing">("idle");
  const [speaking, setSpeaking] = useState(false);
  const speakingRef = useRef(false);
  speakingRef.current = speaking;
  const [transcribing, setTranscribing] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const linesRef = useRef<Line[]>([]);
  linesRef.current = lines;
  const [textOpen, setTextOpen] = useState(false);
  const [text, setText] = useState("");
  const [tele, setTele] = useState<Telemetry | null>(null);
  const [cpuHist, setCpuHist] = useState<number[]>([]);
  const [runs, setRuns] = useState<(Run & { steps?: Step[] })[]>([]);
  const [tracked, setTracked] = useState<{ id: string; research: boolean } | null>(null);
  const [lastRun, setLastRun] = useState<string | null>(null);
  const [approval, setApproval] = useState<Approval | null>(null);
  const [view, setView] = useState<View>(null);
  const callAssistOpen = view?.type === "callassist"; // the call assistant has the microphone while it's open
  const [creations, setCreations] = useState<Creation[]>([]);
  const [building, setBuilding] = useState<{ prompt: string; started: number; edit: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const [paused, setPaused] = useState(false);
  const conversation = useRef<string | null>(null);
  const listener = useRef<HandsFree | null>(null);
  const handled = useRef<Set<string>>(new Set());
  const viewRef = useRef<View>(null);
  viewRef.current = view;
  const cameraLook = useRef<((q?: string) => Promise<void>) | null>(null);
  const askedWhoToCall = useRef(0); // when Atlas last asked "who should I call?"; the next name or number answers it

  const setAccent = (a: string) => {
    setAccentState(a);
    store("atlas.hud.accent", a);
  };

  // ------------------------------------------------------------------ speaking
  // A real phone call is on (Phone Link): Atlas writes instead of speaking and the microphone is off,
  // so Atlas never talks into the call and never sends the conversation to speech recognition.
  const phoneLiveRef = useRef(false);
  const speakLine = useCallback(
    async (line: string) => {
      setLines((l) => [...l.slice(-40), { who: "atlas", text: line, at: Date.now() }]);
      if (phoneLiveRef.current) return;
      const mic = listener.current;
      mic?.hold();
      setSpeaking(true);
      try {
        await say(line, { fish: !!health?.tts_configured, onLevel: (l) => (level.current = l) });
      } finally {
        setSpeaking(false);
        level.current = 0;
        // listening resumes shortly after the last line ends, so Atlas does not hear itself
        mic?.release();
      }
    },
    [health?.tts_configured, level],
  );

  // Answers are spoken while they are still being written; the microphone is muted meanwhile (talking still interrupts).
  const ttsRef = useRef(!!health?.tts_configured);
  ttsRef.current = !!health?.tts_configured;
  const queue = useRef<SpeechQueue | null>(null);
  const queueHeld = useRef<HandsFree | null>(null);
  if (!queue.current)
    queue.current = new SpeechQueue({
      fish: () => ttsRef.current,
      onLevel: (l) => (level.current = l),
      onSpeaking: (on) => {
        setSpeaking(on);
        const mic = listener.current;
        if (on) {
          if (mic && !queueHeld.current) {
            mic.hold();
            queueHeld.current = mic;
          }
        } else {
          queueHeld.current?.release();
          queueHeld.current = null;
        }
      },
    });
  const trackedRef = useRef<string | null>(null);
  const pausedTold = useRef(new Set<string>());
  const progressTold = useRef(new Map<string, number>()); // how many "still on it" lines each task has had
  useEffect(() => {
    return api.events((e) => {
      if (e.type !== "speech" || !e.run_id || e.run_id !== trackedRef.current) return;
      const text = spokenSummary(e.text ?? "", 400);
      if (!text) return;
      if ((queue.current?.spoken.get(e.run_id) ?? "").length > 320) return; // the HUD keeps answers short; the rest is on screen
      setLines((l) => [...l.slice(-40), { who: "atlas", text, at: Date.now() }]);
      queue.current?.push(e.run_id, text);
    });
  }, []);

  // ------------------------------------------------------------------ data
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);

  useEffect(() => {
    let alive = true;
    const poll = () =>
      api
        .telemetry()
        .then((t) => {
          if (!alive) return;
          setTele(t);
          setCpuHist((h) => [...h.slice(-59), t.cpu_percent]);
        })
        .catch(() => alive && setTele(null));
    poll();
    const id = window.setInterval(poll, 1500);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  useEffect(() => {
    api.creations().then(setCreations).catch(() => {});
  }, []);
  // A call card the AI prepared from the chat page ("Open call card").
  useEffect(() => {
    const card = takeHandedOver();
    if (card) setView({ type: "call", number: card.contact ? "" : card.number, purpose: card.purpose, contact: card.contact || undefined });
  }, []);

  // "Pause listening" in the tray menu turns the microphone off here.
  useEffect(() => {
    let alive = true;
    const poll = () => api.listening().then((l) => alive && setPaused(l.paused)).catch(() => {});
    poll();
    const id = window.setInterval(poll, 4000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);
  useEffect(() => {
    // A tray pause is for now only: it doesn't switch to text mode, and listening comes back when it ends.
    setHandsFreeState(paused ? false : load("atlas.voice.mode", "voice") === "voice");
  }, [paused]);

  // Running tasks (with their steps for the progress cards), and the task we are waiting on.
  useEffect(() => {
    api
      .runs()
      .then(async (all) => {
        const active = all.filter((r) => ACTIVE_STATUSES.includes(r.status) || r.status === "awaiting_approval").slice(0, 4);
        const detailed = await Promise.all(active.map((r) => api.run(r.id).catch(() => r)));
        setRuns(detailed);
        const waiting = detailed.find((r) => r.status === "awaiting_approval" && r.pending_approval);
        if (waiting) api.approvals().then((list) => setApproval(list.find((a) => a.id === waiting.pending_approval) ?? null)).catch(() => {});
        else setApproval(null);
      })
      .catch(() => {});
  }, [tick]);

  // A real call ringing in Phone Link. Atlas says who it is; it answers or declines only when you ask.
  const [incoming, setIncoming] = useState<IncomingCall | null>(null);
  const announced = useRef<string>("");
  const incomingRef = useRef(false);
  incomingRef.current = !!incoming?.ringing;
  const [outLive, setOutLive] = useState(false); // the call card's own call, followed every second
  const phoneLive = outLive || (!!incoming?.call?.live && incoming.call.state !== "ringing");
  phoneLiveRef.current = phoneLive;
  useEffect(() => {
    api
      .incomingCall()
      .then((c) => {
        setIncoming(c.available ? c : null);
        const key = c.ringing ? `${c.caller}@${c.since}` : "";
        if (key && key !== announced.current) speakLine(`${c.caller} is calling, ${who}. Answer or decline?`);
        announced.current = key;
      })
      .catch(() => setIncoming(null));
  }, [tick]); // eslint-disable-line react-hooks/exhaustive-deps

  async function callAct(action: "answer" | "decline") {
    try {
      const r = await api.incomingCallAct(action);
      phoneLiveRef.current = action === "answer";
      setIncoming(r);
      speakLine(action === "answer" ? `Answered. You're on with ${r.caller}. I'm staying quiet and not listening until the call ends.` : `Declined ${r.caller}.`);
    } catch (e) {
      setError((e as Error).message);
      speakLine(spokenSummary((e as Error).message, 160));
    }
  }

  // While Atlas works on something we asked for, check every 0.6 s instead of every 3 s, so the answer is spoken as soon as it lands.
  const [fast, setFast] = useState(0);
  useEffect(() => {
    if (!tracked) return;
    const id = window.setInterval(() => setFast((n) => n + 1), 600);
    return () => window.clearInterval(id);
  }, [tracked]);

  useEffect(() => {
    if (!tracked) return;
    api
      .run(tracked.id)
      .then(async (r) => {
        if (ACTIVE_STATUSES.includes(r.status) && !handled.current.has(r.id)) {
          // A long task says what it is doing now and then, so silence doesn't sound like Atlas ignored you.
          const told = progressTold.current.get(r.id) ?? 0;
          const line = speakingRef.current || queue.current?.spoken.get(r.id) ? null : progressLine(r.steps ?? [], Date.now() / 1000 - r.created_at, told, who);
          if (line) {
            progressTold.current.set(r.id, told + 1);
            await speakLine(line);
          }
          return;
        }
        if (r.status === "awaiting_approval" || handled.current.has(r.id)) return;
        if (r.status === "paused" && /brain|limit|allowance|busy/i.test(r.error || "")) {
          // Waiting for a free AI brain is not the end of the task: it carries on by itself. Keep following it so its
          // answer is still spoken (this used to say "That one didn't work out" and then drop the answer).
          if (!pausedTold.current.has(r.id)) {
            pausedTold.current.add(r.id);
            await speakLine(`The free AI brains are at their limit, ${who}. Your request is saved and I'll answer as soon as one is free.`);
          }
          return;
        }
        handled.current.add(r.id);
        setTracked(null);
        setLastRun(r.id);
        const card = findCallCard(r.steps);
        if (card) setView({ type: "call", number: card.contact ? "" : card.number, purpose: card.purpose, contact: card.contact || undefined });
        if (r.status === "completed" || r.status === "incomplete") {
          if (tracked.research && r.result) {
            try {
              const rep = await api.buildReport(r.id);
              await speakLine(`Done, ${who}. ${rep.blocks.length} blocks, ${rep.sources.length} sources. Say "present it" when you're ready.`);
              return;
            } catch {
              /* fall through to a spoken summary */
            }
          }
          const streamed = queue.current?.spoken.get(r.id);
          if (streamed) {
            const rest = unsaid(spokenSummary(r.result || "", 100000), streamed);
            if (rest === "" || streamed.length > 320) return;
            if (rest && rest.length < 200) return queue.current?.push(r.id, rest);
          }
          await queue.current?.drained();
          await speakLine(spokenSummary(r.result || "Done."));
        } else {
          await speakLine(`That one didn't work out, ${who}. ${spokenSummary(r.error || r.status, 160)}`);
        }
      })
      .catch(() => {});
  }, [tick, fast, tracked, speakLine, who]);

  // ------------------------------------------------------------------ actions
  const present = useCallback(async () => {
    const target = lastRun ?? (await api.runs().then((all) => all.find((r) => r.status === "completed")?.id).catch(() => undefined));
    if (!target) return speakLine(`There's nothing to present yet, ${who}. Ask me to research something first.`);
    try {
      const rep = await api.report(target).catch(() => api.buildReport(target));
      setView({ type: "report", report: rep, focus: null });
      await speakLine(`Report's up. ${rep.blocks.length} blocks on the HUD, ${rep.sources.length} sources behind it.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [lastRun, speakLine, who]);

  const build = useCallback(
    async (prompt: string, baseId: string | null) => {
      setBuilding({ prompt, started: Date.now(), edit: !!baseId });
      try {
        const item = await api.create(prompt, baseId);
        setCreations((list) => [item, ...list.filter((c) => c.id !== item.id)]);
        setView({ type: "creation", item, v: Date.now() });
        await speakLine(baseId ? `Updated. ${item.title} is on screen.` : `${item.title} is ready, ${who}. It's on screen.`);
      } catch (e) {
        setError((e as Error).message);
        await speakLine(`I couldn't build that. ${spokenSummary((e as Error).message, 140)}`);
      } finally {
        setBuilding(null);
      }
    },
    [speakLine, who],
  );

  const step = (dir: 1 | -1) => {
    const v = viewRef.current;
    if (v?.type !== "report") return;
    const n = v.report.blocks.length;
    const next = v.focus === null ? 0 : Math.max(0, Math.min(n - 1, v.focus + dir));
    setView({ ...v, focus: next });
    speakLine(narrate(v.report.blocks[next]));
  };

  const handle = useCallback(
    async (raw: string, fromVoice: boolean) => {
      setError(null);
      let line = raw.trim();
      if (!line) return;
      let heardBefore: string[] = [];
      if (fromVoice && wakeWord) {
        const wake = findWake(line, name);
        if (wake === null) {
          room.current.add(line); // not for Atlas: kept in memory for two minutes, in case Atlas is asked about it
          return;
        }
        line = wake.request;
        if (!line) return speakLine(`Yes, ${who}?`);
        heardBefore = room.current.take();
      }
      setLines((l) => [...l.slice(-40), { who: "you", text: line, at: Date.now() }]);
      const v = viewRef.current;
      if (incomingRef.current && /^(answer|pick up|accept|take)( it| the call| that)?[.!]*$/i.test(line)) return callAct("answer");
      if (incomingRef.current && /^(decline|reject|ignore|don'?t answer)( it| the call| that)?[.!]*$/i.test(line)) return callAct("decline");
      if (cameraLook.current && ASKS_CAMERA.test(line)) return cameraLook.current(line); // the camera is on: look through it
      const awaitingCall = Date.now() - askedWhoToCall.current < 60_000;
      const intent = parseLive(line, { creationOpen: v?.type === "creation", reportOpen: v?.type === "report", awaitingCall });
      if (intent && intent.kind !== "callWho") askedWhoToCall.current = 0;
      if (!intent) return;
      switch (intent.kind) {
        case "cancel":
          stopSpeaking();
          if (tracked) await api.runAction(tracked.id, "cancel").catch(() => {});
          return speakLine("Stopped.");
        case "sleep":
          setHandsFree(false);
          return speakLine(`Going quiet, ${who}.`);
        case "clear":
          setView(null);
          return;
        case "next":
          return step(1);
        case "back":
          return step(-1);
        case "present":
          return present();
        case "creations":
          setView({ type: "creations" });
          return speakLine(creations.length ? `You have ${creations.length} creations.` : "Nothing built yet. Ask me to make a game or an app.");
        case "arcade":
          openArcade();
          return speakLine("Opening Arcade. Your games work offline.");
        case "history":
          return setView({ type: "history" });
        case "callAssist":
          setView({ type: "callassist" });
          return speakLine(`Call practice is up. Pick a caller to play and I'll answer.`);
        case "emergency":
          return speakLine(`For an emergency, dial ${intent.number} straight from your phone, ${who}. It's faster and always works; Phone Link may not place emergency calls.`);
        case "callWho":
          askedWhoToCall.current = Date.now();
          return speakLine(`Who should I call, ${who}? Say a name from your contacts or the number.`);
        case "callContact": {
          let c;
          try {
            c = await api.resolveContact(intent.name);
          } catch {
            setView({ type: "call", number: "", purpose: intent.purpose, contact: intent.name });
            return speakLine(`I don't have a number for ${intent.name} yet. Type it in, or say "save ${intent.name} as" and the number.`);
          }
          setView({ type: "call", number: "", purpose: intent.purpose, contact: c.name });
          return speakLine(`${c.name}'s number is on screen. Check it, then press call.`);
        }
        case "call":
          setView({ type: "call", number: intent.number, purpose: intent.purpose });
          return speakLine(`Check the number on screen, ${who}, then press call.`);
        case "earth":
          return openEarth(intent.text);
        case "look":
          speakLine(`Having a look, ${who}.`);
          try {
            const r = await api.look(intent.question);
            return speakLine(r.answer);
          } catch (e) {
            setError((e as Error).message);
            return speakLine(spokenSummary((e as Error).message, 160));
          }
        case "create":
          speakLine(ack(who, true));
          return build(intent.prompt, null);
        case "edit":
          if (v?.type === "creation") {
            speakLine(`Changing it, ${who}.`);
            return build(intent.change, v.item.id);
          }
          break;
        case "task":
          break;
      }
      const task = intent.kind === "task" ? intent : { text: line, research: false };
      if (tracked && isSteer(line)) {
        try {
          await api.steer(tracked.id, line);
          return speakLine(`Changing course, ${who}.`);
        } catch {
          // the task already finished: treat it as a new request
        }
      }
      try {
        speakLine(ack(who, false, Date.now()));
        const r = await api.submit(withRoomTalk(task.text, heardBefore), task.research ? "research" : "auto", "copilot", conversation.current);
        conversation.current = r.conversation_id;
        trackedRef.current = task.research ? null : r.run_id; // research answers become a report, not a spoken stream
        setTracked({ id: r.run_id, research: task.research });
      } catch (e) {
        setError((e as Error).message);
        speakLine(spokenSummary((e as Error).message, 160));
      }
    },
    [wakeWord, name, who, speakLine, present, creations.length, openEarth, openArcade, build, tracked], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const handleRef = useRef(handle);
  handleRef.current = handle;

  // ------------------------------------------------------------------ hands-free microphone
  useEffect(() => {
    if (!handsFree || paused || !health?.stt_configured || callAssistOpen || phoneLive) {
      listener.current?.stop();
      listener.current = null;
      return;
    }
    const hf = new HandsFree({
      onLevel: (l, d) => {
        if (!speakingRef.current) level.current = l;
        setDb(d);
      },
      onState: setMicState,
      onBargeIn: () => {
        queue.current?.stop();
        stopSpeaking();
        setSpeaking(false);
      },
      onError: (m) => setError(m), // the listener keeps retrying by itself; hands-free stays on
      onUtterance: async (blob) => {
        setTranscribing(true);
        try {
          const heard = (await api.stt(blob)).trim();
          const said = linesRef.current.filter((l) => l.who === "atlas" && Date.now() - l.at < 30_000).map((l) => l.text);
          // Talking over Atlas: drop its own words at the start of the recording and keep what the person said.
          const rest = afterEcho(heard, said);
          const text = rest ?? heard;
          if (text && !isNoise(text) && (rest !== null || !isEcho(heard, said))) await handleRef.current(text, true);
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setTranscribing(false);
        }
      },
    });
    hf.bargeIn = interrupt;
    listener.current = hf;
    // One microphone for all Atlas windows. Opening Atlas again opens a second window, and on 26 Nov both listened:
    // every sentence was sent twice, doubling the AI use and hitting the free limit. Only the window holding the lock listens.
    const stopWaiting = new AbortController();
    let release: (() => void) | null = null;
    const locks = (navigator as Navigator & { locks?: LockManager }).locks;
    if (locks) {
      locks
        .request("atlas-microphone", { signal: stopWaiting.signal }, () => new Promise<void>((done) => {
          release = done;
          hf.start();
        }))
        .catch(() => {});
    } else hf.start();
    return () => {
      stopWaiting.abort();
      hf.stop();
      release?.();
    };
  }, [handsFree, paused, health?.stt_configured, callAssistOpen, phoneLive]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (listener.current) listener.current.bargeIn = interrupt;
  }, [interrupt]);

  // Keyboard: Esc clears the view or leaves the HUD; arrows walk a report; "/" opens the text line.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Ctrl+Space: talk. Turns hands-free on (or off), and cuts Atlas off if it is speaking.
      if (e.key === " " && e.ctrlKey) {
        e.preventDefault();
        stopSpeaking();
        if (sttReady) paused ? api.setListening(false).then(() => { setPaused(false); setHandsFree(true); }) : setHandsFree((h) => !h);
        return;
      }
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "Escape") viewRef.current ? setView(null) : onExit();
      if (e.key === "ArrowRight") step(1);
      if (e.key === "ArrowLeft") step(-1);
      if (e.key === "/") {
        e.preventDefault();
        setTextOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // re-bind each render so `step` sees the current view

  // ------------------------------------------------------------------ render
  const busy = runs.some((r) => ACTIVE_STATUSES.includes(r.status));
  const state: ReactorState = !health
    ? "offline"
    : health.emergency_stop
      ? "stopped"
      : speaking
        ? "speaking"
        : building
          ? "building"
          : approval
            ? "waiting"
            : busy || transcribing
              ? "thinking"
              : micState === "hearing"
                ? "hearing"
                : handsFree
                  ? "listening"
                  : "idle";
  const docked = view !== null || building !== null;
  const lastYou = [...lines].reverse().find((l) => l.who === "you");
  const lastAtlas = [...lines].reverse().find((l) => l.who === "atlas");
  const sttReady = !!health?.stt_configured;
  const d = new Date(now);
  const status = useMemo(
    () =>
      !health ? "CORE OFFLINE" : health.emergency_stop ? "EMERGENCY STOP" : !health.llm_configured ? "NO AI KEY" : health.test_provider ? "TEST PROVIDER" : "ONLINE",
    [health],
  );

  return (
    <div className={`live accent-${accent}`} data-testid="live" style={{ ["--accent" as string]: (ACCENTS[accent] ?? ACCENTS.cyan).main }}>
      <div className="live-bg" aria-hidden="true" />
      <div className="live-grid" aria-hidden="true" />

      <header className="live-top">
        <div className="live-id">
          <span className="hud-tag">{name.toUpperCase()} // {status}</span>
          <div className="live-clock">{d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
          <div className="hud-tag dim">{d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }).toUpperCase()}</div>
        </div>
        <nav className="live-buttons" aria-label="HUD">
          <button className="hud-btn" onClick={() => setView(view?.type === "history" ? null : { type: "history" })}>HISTORY</button>
          <div className="mode-switch" role="group" aria-label="How to talk to Atlas">
            <button className={`hud-btn ${handsFree ? "on" : ""}`} disabled={!sttReady} aria-pressed={handsFree} data-testid="mode-voice"
              onClick={() => { setHandsFree(true); setTextOpen(false); }}>VOICE</button>
            <button className={`hud-btn ${!handsFree ? "on" : ""}`} aria-pressed={!handsFree} data-testid="mode-text"
              onClick={() => { setHandsFree(false); setTextOpen(true); }}>TEXT</button>
          </div>
          <button className="hud-btn" onClick={() => setView(view?.type === "creations" ? null : { type: "creations" })}>CREATIONS</button>
          <button className="hud-btn" onClick={() => present()}>PRESENT</button>
          <button className="hud-btn" onClick={() => setView(null)}>CLEAR VIEW</button>
          <button className="hud-btn" onClick={() => openEarth("show me the earth")}>EARTH</button>
          <button className="hud-btn" onClick={openArcade}>ARCADE</button>
          <span className="hud-sep" />
          <button className="hud-btn" onClick={() => { const c = core === "orb" ? "reactor" : "orb"; setCore(c); store("atlas.hud.core", c); }} title="Switch between the particle orb and the reactor">
            {core === "orb" ? "ORB" : "REACTOR"}
          </button>
          {Object.keys(ACCENTS).map((a) => (
            <button key={a} className={`hud-swatch ${accent === a ? "on" : ""}`} style={{ background: ACCENTS[a].main }} onClick={() => setAccent(a)} aria-label={`${a} theme`} />
          ))}
          <button className="hud-btn" onClick={onExit} data-testid="exit-live">EXIT HUD</button>
        </nav>
      </header>

      <aside className="live-left">
        <div className="hud-card">
          <span className="hud-tag">SYSTEM // TELEMETRY</span>
          <div className="gauges">
            <Gauge label="CPU" value={tele?.cpu_percent ?? 0} />
            <Gauge label="MEM" value={tele?.memory_percent ?? 0} />
            <Gauge label="DISK" value={tele?.disk_percent ?? 0} />
          </div>
          <Sparkline values={cpuHist} />
          <div className="cores" aria-label="CPU cores">
            {(tele?.cpu_cores ?? []).slice(0, 32).map((c, i) => (
              <span key={i} style={{ height: `${Math.max(6, c)}%` }} />
            ))}
          </div>
          <dl className="tele">
            <dt>MEMORY</dt>
            <dd>{tele ? `${tele.memory_used_gb} / ${tele.memory_total_gb} GB` : "--"}</dd>
            <dt>NET ↓</dt>
            <dd>{formatRate(tele?.net_rx_bps ?? null)}</dd>
            <dt>NET ↑</dt>
            <dd>{formatRate(tele?.net_tx_bps ?? null)}</dd>
            <dt>PROCESSES</dt>
            <dd>{tele?.processes ?? "--"}</dd>
            {tele?.battery_percent != null && (
              <>
                <dt>BATTERY</dt>
                <dd>
                  {tele.battery_percent}% {tele.battery_plugged ? "⚡" : ""}
                </dd>
              </>
            )}
            <dt>UPTIME</dt>
            <dd>{tele ? duration(Date.now() / 1000 - tele.boot_time) : "--"}</dd>
          </dl>
        </div>
        <TodayCard tick={tick} name={name} />
      </aside>

      <aside className="live-right">
        <NowCard name={name} now={now} tick={tick} onError={setError} onRoutine={(id) => setTracked({ id, research: false })} />
        <CameraCard name={name} lookRef={cameraLook} onAnswer={(t) => void speakLine(t)} onAction={(a: GestureAction) => {
          if (a === "stop") {
            queue.current?.stop();
            stopSpeaking();
            setSpeaking(false);
          } else if (a === "mute") setHandsFree((h) => !h);
          else if (a === "listen") setHandsFree(true);
          else if (a === "volume_up" || a === "volume_down") void handleRef.current(a === "volume_up" ? "volume up" : "volume down", false);
        }} />
        {building && <BuildCard building={building} now={now} />}
        {runs.length === 0 && !building && (
          <div className="hud-card dim-card">
            <span className="hud-tag">TASKS // IDLE</span>
            <p className="muted small">Nothing running. Say "{name}, research…" or "{name}, make me a game".</p>
          </div>
        )}
        {runs.map((r) => (
          <TaskCard key={r.id} run={r} now={now} />
        ))}
        {incoming?.ringing && (
          <div className="hud-card approval-hud" data-testid="incoming-call">
            <span className="hud-tag warn">INCOMING // CALL</span>
            <p>{incoming.caller} is calling on your phone{incoming.known ? "" : " (not in your contacts)"}.</p>
            <p className="muted small">Answering here puts the call on this PC's speaker and microphone. {name} can't hear or speak on it.</p>
            <div className="row">
              <button className="hud-btn" onClick={() => callAct("answer")}>Answer</button>
              <button className="hud-btn danger" onClick={() => callAct("decline")}>Decline</button>
            </div>
          </div>
        )}
        {phoneLive && incoming?.call && view?.type !== "call" && (
          <div className="hud-card" data-testid="phone-live">
            <span className="hud-tag">ON A CALL // {incoming.call.state === "connected" ? "CONNECTED" : incoming.call.state.toUpperCase()}{incoming.simulated ? " // SIMULATED" : ""}</span>
            <p>{incoming.call.name || incoming.call.display}{incoming.call.connected_seconds != null ? ` · ${Math.floor(incoming.call.connected_seconds / 60)}:${String(incoming.call.connected_seconds % 60).padStart(2, "0")}` : ""}</p>
            <p className="muted small">Microphone off and voice muted until the call ends.</p>
            <div className="row">
              <button className="hud-btn danger" onClick={() => api.phoneHangup(incoming.call!.id).catch((e) => setError((e as Error).message))}>End call</button>
            </div>
          </div>
        )}
        {approval && (
          <div className="hud-card approval-hud">
            <span className="hud-tag warn">APPROVAL // NEEDED</span>
            <ApprovalCard approval={approval} onDone={() => setApproval(null)} />
          </div>
        )}
      </aside>

      <main className={`live-center ${docked ? "docked" : ""}`}>
        <div className="reactor-wrap" onClick={() => sttReady && setHandsFree(!handsFree)} title={sttReady ? "Click to turn hands-free listening on or off" : ""}>
          {core === "orb" ? (
            <ParticleOrb state={state} level={level} label={name} accent={accent} size={docked ? 150 : 440} />
          ) : (
            <Reactor state={state} level={level} label={name} accent={accent} size={docked ? 150 : 440} />
          )}
        </div>
        {!docked && (
          <div className="live-caption" aria-live="polite" data-testid="live-caption">
            {subs && lastAtlas && <p className="said">{lastAtlas.text}</p>}
            {heardOn && lastYou && <p className="heard">“{lastYou.text}”</p>}
            {(!subs || !lastAtlas) && (!heardOn || !lastYou) && (
              lines.length || handsFree ? (
                <div className={`activity ${state}`} data-testid="voice-activity" aria-label={`${name} is ${state}`}>
                  <span className="bars" aria-hidden="true"><i /><i /><i /><i /><i /></span>
                  <span className="hud-tag">{ACTIVITY[state] ?? state.toUpperCase()}</span>
                </div>
              ) : (
                <p className="said dim">
                  {sttReady ? "Just talk. Atlas is listening." : "Voice needs a Groq key (free). You can type instead: press TEXT."}
                </p>
              )
            )}
          </div>
        )}
      </main>

      {view && (
        <section className="live-view" data-testid="live-view">
          {view.type === "report" && (
            <ReportView report={view.report} focus={view.focus} setFocus={(f) => setView({ ...view, focus: f })} onClose={() => setView(null)} />
          )}
          {view.type === "creation" && (
            <CreationView
              item={view.item}
              v={view.v}
              onClose={() => setView(null)}
              onEdit={(change) => build(change, view.item.id)}
              onDelete={async () => {
                await api.deleteCreation(view.item.id).catch(() => {});
                setCreations((l) => l.filter((c) => c.id !== view.item.id));
                setView({ type: "creations" });
              }}
            />
          )}
          {view.type === "creations" && (
            <div className="hud-panel">
              <header className="report-head">
                <span className="hud-tag">CREATIONS // {creations.length}</span>
                <h2>Things {name} built for you</h2>
                <div className="report-tools">
                  <button className="hud-btn" onClick={() => setView(null)}>CLOSE</button>
                </div>
              </header>
              {creations.length === 0 && <p className="muted">Nothing yet. Try: "{name}, make me a neon snake game".</p>}
              <div className="mosaic">
                {creations.map((c, i) => (
                  <button key={c.id} className="hud-card block" style={{ animationDelay: `${i * 60}ms` }} onClick={() => setView({ type: "creation", item: c, v: c.updated_at })}>
                    <span className="hud-tag">BUILD // {new Date(c.updated_at * 1000).toLocaleDateString()}</span>
                    <h3>{c.title}</h3>
                    <p className="muted small">{c.prompt}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
          {view.type === "history" && <HistoryView lines={lines} onClose={() => setView(null)} onPresent={(id) => { setLastRun(id); api.report(id).catch(() => api.buildReport(id)).then((rep) => setView({ type: "report", report: rep, focus: null })).catch((e) => setError((e as Error).message)); }} />}
          {view.type === "callassist" && (
            <CallAssist name={name} owner={health?.user_name ?? ""} sttReady={sttReady} ttsReady={!!health?.tts_configured}
              onClose={() => setView(null)} onLevel={(l) => (level.current = l)} />
          )}
          {view.type === "call" && (
            <CallView
              key={`${view.contact ?? ""}|${view.number}`}
              number={view.number}
              purpose={view.purpose}
              contact={view.contact}
              name={name}
              onClose={() => setView(null)}
              onSay={(line) => speakLine(line)}
              onPractice={() => setView({ type: "callassist" })}
              onLive={(on) => {
                phoneLiveRef.current = on;
                setOutLive(on);
              }}
            />
          )}
              </section>
      )}

      <footer className="live-bottom">
        <div className="mic">
          <button
            className={`hud-btn mic-btn ${handsFree ? "on" : ""}`}
            disabled={!sttReady}
            onClick={() => (paused ? api.setListening(false).then(() => { setPaused(false); setHandsFree(true); }) : setHandsFree(!handsFree))}
            aria-pressed={handsFree}
            data-testid="hands-free"
            title={sttReady ? "Keep the microphone open and listen for your voice" : "Voice input needs a Groq key"}
          >
            {!sttReady ? "VOICE NEEDS GROQ KEY" : paused ? "⏸ LISTENING PAUSED (CLICK TO RESUME)" : handsFree ? (micState === "hearing" ? "● HEARING YOU" : speaking ? "● SPEAKING (TALK TO INTERRUPT)" : "● LISTENING, JUST TALK") : "○ TEXT MODE (CLICK FOR VOICE)"}
          </button>
          <button className="hud-btn small" data-testid="open-callassist" onClick={() => setView({ type: "callassist" })} title="Practise how Atlas answers calls for you">CALL ASSISTANT</button>
          <div className="voice-switches" role="group" aria-label="Voice and speech display">
            <button className={`hud-btn small ${subs ? "on" : ""}`} aria-pressed={subs} data-testid="toggle-subtitles"
              onClick={() => toggle("atlas.hud.subs", !subs, setSubs)} title="Show what Atlas says as text">SUBTITLES</button>
            <button className={`hud-btn small ${heardOn ? "on" : ""}`} aria-pressed={heardOn} data-testid="toggle-heard"
              onClick={() => toggle("atlas.hud.heard", !heardOn, setHeardOn)} title="Show what Atlas heard you say">MY WORDS</button>
            <button className={`hud-btn small ${wave ? "on" : ""}`} aria-pressed={wave} data-testid="toggle-wave"
              onClick={() => toggle("atlas.hud.wave", !wave, setWave)} title="Show the microphone level">WAVEFORM</button>
          </div>
          <div className="meter" aria-hidden="true" style={{ display: wave ? undefined : "none" }}>
            <span style={{ width: `${handsFree ? Math.max(0, Math.min(100, (db + 70) * 1.6)) : 0}%` }} />
          </div>
          <span className="hud-tag dim">{handsFree ? `${db.toFixed(1)} dB` : "MIC OFF"}</span>
          <label className="hud-check" title={`Only act on lines that say "${name}", at the start or anywhere ("what do you think, ${name}?"). Talk from the last two minutes that was not for ${name} is kept in this window only and sent with your request when you say the name.`}>
            <input
              type="checkbox"
              checked={wakeWord}
              onChange={(e) => {
                setWakeWord(e.target.checked);
                store("atlas.hud.wake2", e.target.checked ? "1" : "0");
              }}
            />
            WAKE WORD "{name.toUpperCase()}"
          </label>
          <label className="hud-check" title="Speak up while it talks to cut in. Works best with headphones.">
            <input
              type="checkbox"
              checked={interrupt}
              onChange={(e) => {
                setInterrupt(e.target.checked);
                store("atlas.hud.bargein", e.target.checked ? "1" : "0");
              }}
            />
            LET ME INTERRUPT
          </label>
          {transcribing && <span className="hud-tag">TRANSCRIBING…</span>}
        </div>
        {error && (
          <div className="hud-error" role="alert">
            {error}
          </div>
        )}
        {(textOpen || !handsFree || !sttReady) && (
          <form
            className="live-text"
            onSubmit={(e) => {
              e.preventDefault();
              const t = text;
              setText("");
              handle(t, false);
            }}
          >
            <input autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={`Tell ${name} what to do…  (try "make me a snake game")`} aria-label="Command" data-testid="live-input" />
            <button className="hud-btn" type="submit">SEND</button>
          </form>
        )}
      </footer>
    </div>
  );
}

function TodayCard({ tick, name }: { tick: number; name: string }) {
  const [agenda, setAgenda] = useState<Agenda | null>(null);
  const [slow, setSlow] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setSlow((x) => x + 1), 60000);
    return () => window.clearInterval(id);
  }, []);
  useEffect(() => {
    api.agenda().then(setAgenda).catch(() => {});
  }, [slow, Math.floor(tick / 10)]); // eslint-disable-line react-hooks/exhaustive-deps
  const done = (id: string) => api.setTodoDone(id, true).then(() => api.agenda().then(setAgenda)).catch(() => {});
  const upcoming = (agenda?.events ?? []).filter((e) => (e.ends_at ?? e.starts_at) * 1000 >= Date.now() - 3600_000).slice(0, 4);
  const todos = (agenda?.todos ?? []).slice(0, 5);
  return (
    <div className="hud-card today" data-testid="today-card">
      <span className="hud-tag">TODAY // {new Date().toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" }).toUpperCase()}</span>
      {!agenda && <p className="muted small">Loading…</p>}
      {agenda && !upcoming.length && !todos.length && <p className="muted small">A clear day. Say "{name}, remind me to…" or "add lunch with Kia on Friday at 1".</p>}
      {upcoming.map((e) => (
        <div key={e.id} className="today-row">
          <span className="today-time">{timeOfDay(e.starts_at)}</span>
          <span className="grow">{e.title}{e.location ? <span className="muted"> · {e.location}</span> : null}</span>
        </div>
      ))}
      {todos.map((t) => (
        <label key={t.id} className="today-row">
          <input type="checkbox" onChange={() => done(t.id)} aria-label={`Done: ${t.text}`} />
          <span className="grow">{t.text}</span>
          {t.due_at && <span className="today-time">{timeOfDay(t.due_at)}</span>}
        </label>
      ))}
      {agenda?.feed_warning && <p className="warn-text small">{agenda.feed_warning}</p>}
    </div>
  );
}

function Gauge({ label, value }: { label: string; value: number }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, value || 0));
  return (
    <div className="gauge">
      <svg viewBox="0 0 64 64" aria-label={`${label} ${v.toFixed(0)}%`}>
        <circle cx="32" cy="32" r={r} className="g-track" />
        <circle cx="32" cy="32" r={r} className="g-fill" strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90 32 32)" />
        <text x="32" y="36" textAnchor="middle">{v.toFixed(0)}</text>
      </svg>
      <span className="hud-tag dim">{label}</span>
    </div>
  );
}

function TaskCard({ run, now }: { run: Run & { steps?: Step[] }; now: number }) {
  const secs = Math.max(0, Math.floor(now / 1000 - run.created_at));
  const steps = run.steps ?? [];
  const tools = steps.filter((s) => s.kind === "tool").length;
  const planned = run.plan?.steps?.length ?? 0;
  const progress = run.status === "verifying" ? 0.92 : planned ? Math.min(0.9, (run.iterations ?? 0) / Math.max(planned + 2, 4)) : 0.1;
  const last = [...steps].reverse().find((s) => s.kind !== "finish");
  return (
    <div className="hud-card task-card" data-testid="hud-task">
      <div className="task-head">
        <span className="hud-tag">
          {run.mode.toUpperCase()} // <b>{run.status === "awaiting_approval" ? "WAITING" : "ACTIVE"}</b>
        </span>
        <span className="hud-tag">{clock(secs)}</span>
      </div>
      <h3>{run.objective.length > 60 ? run.objective.slice(0, 58) + "…" : run.objective}</h3>
      <div className="hud-tag dim">{(last?.summary ?? run.phase ?? "Starting agent").toUpperCase().slice(0, 60)}</div>
      <div className="segbar" aria-hidden="true">
        {Array.from({ length: 24 }, (_, i) => (
          <span key={i} className={i / 24 < progress ? "on" : ""} />
        ))}
      </div>
      <div className="task-foot">
        <span className="hud-tag">{steps.length} STEPS</span>
        <span className="hud-tag">{tools} ACTIONS</span>
      </div>
    </div>
  );
}

function BuildCard({ building, now }: { building: { prompt: string; started: number; edit: boolean }; now: number }) {
  const secs = Math.floor((now - building.started) / 1000);
  return (
    <div className="hud-card task-card" data-testid="build-card">
      <div className="task-head">
        <span className="hud-tag">
          BUILD // <b>{building.edit ? "UPDATING" : "ACTIVE"}</b>
        </span>
        <span className="hud-tag">{clock(secs)}</span>
      </div>
      <h3>{building.prompt.length > 60 ? building.prompt.slice(0, 58) + "…" : building.prompt}</h3>
      <div className="hud-tag dim">WRITING CODE</div>
      <div className="segbar scanning" aria-hidden="true">
        {Array.from({ length: 24 }, (_, i) => (
          <span key={i} style={{ animationDelay: `${i * 70}ms` }} />
        ))}
      </div>
    </div>
  );
}

function CreationView({ item, v, onClose, onEdit, onDelete }: { item: Creation; v: number; onClose: () => void; onEdit: (change: string) => void; onDelete: () => void }) {
  const [change, setChange] = useState("");
  const frame = useRef<HTMLIFrameElement>(null);
  return (
    <div className="hud-panel creation" data-testid="creation">
      <header className="report-head">
        <span className="hud-tag">
          BUILD // {item.provider.toUpperCase()} · {item.seconds}s{item.changes.length ? ` · ${item.changes.length} CHANGES` : ""}
        </span>
        <h2>{item.title}</h2>
        <div className="report-tools">
          <button className="hud-btn" onClick={() => frame.current?.requestFullscreen?.()}>FULL SCREEN</button>
          <a className="hud-btn" href={api.creationUrl(item.id, v)} target="_blank" rel="noreferrer">OPEN</a>
          <button className="hud-btn" onClick={onDelete}>DELETE</button>
          <button className="hud-btn" onClick={onClose}>CLOSE</button>
        </div>
      </header>
      <iframe
        ref={frame}
        title={item.title}
        src={api.creationUrl(item.id, v)}
        sandbox="allow-scripts allow-pointer-lock"
        allow="fullscreen"
        className="creation-frame"
        data-testid="creation-frame"
      />
      <form
        className="live-text"
        onSubmit={(e) => {
          e.preventDefault();
          if (change.trim()) onEdit(change.trim());
          setChange("");
        }}
      >
        <input value={change} onChange={(e) => setChange(e.target.value)} placeholder='Change it: "make it faster", "add a high score"…' aria-label="Change this creation" />
        <button className="hud-btn" type="submit">UPDATE</button>
      </form>
    </div>
  );
}

const PHONE_STATE: Record<string, string> = {
  awaiting_approval: "READY",
  handing_off: "OPENING PHONE LINK",
  calling: "CALLING",
  connected: "CONNECTED",
  ended: "ENDED",
  failed: "FAILED",
  cancelled: "CANCELLED",
  expired: "EXPIRED",
};

/** A real call through Microsoft Phone Link. Step 1 shows exactly who and which number; nothing is dialled
 * until CALL is pressed (the core enforces that too). The state shown is what Phone Link's window shows. */
function CallView({ number, purpose, contact, name, onClose, onSay, onPractice, onLive }: { number: string; purpose: string; contact?: string; name: string; onClose: () => void; onSay: (l: string) => void; onPractice: () => void; onLive: (on: boolean) => void }) {
  const [num, setNum] = useState(number);
  const [card, setCard] = useState<PhoneCall | null>(null);
  const [status, setStatus] = useState<PhoneStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const said = useRef("");

  async function prepare(body: { contact?: string; number?: string }) {
    setErr(null);
    setBusy(true);
    try {
      setCard(await api.phonePrepare(body));
    } catch (e) {
      setCard(null);
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    api.phoneStatus().then(setStatus).catch(() => {});
    if (contact && !number) prepare({ contact });
    else if (number) prepare({ number });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // While the call is being set up or is on, follow Phone Link once a second.
  useEffect(() => {
    if (!card || !["handing_off", "calling", "connected"].includes(card.state)) return;
    const id = window.setInterval(() => {
      api.phoneCall(card.id).then(setCard).catch((e) => setErr((e as Error).message));
    }, 1000);
    return () => window.clearInterval(id);
  }, [card?.id, card?.state]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!card || said.current === card.state) return;
    said.current = card.state;
    onLive(["handing_off", "calling", "connected"].includes(card.state));
    // Only before and after the call: while it is on, Atlas stays quiet so it doesn't talk into the call.
    if (card.state === "failed") onSay(`The call didn't go through. ${card.reason}`);
    if (card.state === "ended") onSay(`Call with ${card.name || "them"} ended.`);
  }, [card, onSay, onLive]);
  useEffect(() => () => onLive(false), []); // eslint-disable-line react-hooks/exhaustive-deps

  async function confirm() {
    if (!card) return;
    setBusy(true);
    setErr(null);
    try {
      setCard(await api.phoneConfirm(card.id));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function hangUp() {
    if (!card) return;
    setErr(null);
    try {
      setCard(await api.phoneHangup(card.id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  async function cancel() {
    if (card?.state === "awaiting_approval") await api.phoneCancel(card.id).catch(() => {});
    onClose();
  }

  const live = !!card && ["handing_off", "calling", "connected"].includes(card.state);
  const done = !!card && ["ended", "failed", "cancelled", "expired"].includes(card.state);
  const lastNote = card ? [...card.events].reverse().find((e) => e.note)?.note : "";
  return (
    <div className="hud-card call-card" data-testid="call-card">
      <span className="hud-tag">
        CALL // {card ? PHONE_STATE[card.state] ?? card.state.toUpperCase() : "PHONE LINK"}
        {card?.simulated || status?.simulated ? " // SIMULATED PHONE LINK" : ""}
      </span>
      {!card && !err && busy && <p className="muted">Looking up the number…</p>}
      {!card && (
        <form
          className="call-form"
          onSubmit={(e) => {
            e.preventDefault();
            prepare({ number: num });
          }}
        >
          {contact && <h2>{contact}</h2>}
          <input className="call-number" value={num} onChange={(e) => setNum(e.target.value)} aria-label="Number to call" placeholder="+1 868 555 1234" />
          <div className="report-tools">
            <button className="hud-btn primary-hud" disabled={busy || num.replace(/\D/g, "").length < 7} data-testid="check-number">CHECK NUMBER</button>
            <button type="button" className="hud-btn" onClick={onClose}>CLOSE</button>
          </div>
        </form>
      )}
      {card && (
        <>
          <h2 data-testid="call-who">{card.name || "Not in your contacts"}</h2>
          <p className="call-number" data-testid="call-number">{card.display}</p>
          {card.warnings.map((w) => (
            <p key={w} className="hud-tag warn">{w}</p>
          ))}
          {card.state === "awaiting_approval" && (
            <>
              <p className="muted small">
                Pressing Call hands this number to Microsoft Phone Link, which rings it from your phone. You talk through this PC (or the phone).
                {name} can't hear or speak on the call.
              </p>
              {!!status?.checks?.length && (
                <ul className="muted small" data-testid="phone-checks">
                  {status.checks.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              )}
              {purpose && (
                <p className="muted small">
                  You asked me to say: “{purpose}”. I can't talk on a Phone Link call, so that part is yours to say.
                  
                </p>
              )}
              <div className="report-tools">
                <button className="hud-btn primary-hud" onClick={confirm} disabled={busy} data-testid="place-call">CALL {card.name ? card.name.toUpperCase() : "THIS NUMBER"}</button>
                <button className="hud-btn" onClick={cancel}>CANCEL</button>
              </div>
            </>
          )}
          {(live || done) && (
            <>
              <p data-testid="call-state">
                {card.state === "handing_off" && "Opening the call in Phone Link…"}
                {card.state === "calling" && "Phone Link is calling. Not answered yet."}
                {card.state === "connected" && `Connected ${card.connected_seconds != null ? clock(card.connected_seconds) : ""}. ${name} is staying quiet and not listening.`}
                {done && (card.reason || PHONE_STATE[card.state])}
              </p>
              {live && lastNote && card.state !== "connected" && <p className="muted small">{lastNote}</p>}
              <div className="report-tools">
                {live && card.state !== "handing_off" && (
                  <button className="hud-btn danger" onClick={hangUp} data-testid="end-call">END CALL</button>
                )}
                {done && (
                  <button className="hud-btn" onClick={() => prepare(card.name ? { contact: card.name } : { number: card.number })} data-testid="call-again">CALL AGAIN</button>
                )}
                {!live && <button className="hud-btn" onClick={onClose}>CLOSE</button>}
              </div>
            </>
          )}
        </>
      )}
      {err && (
        <div className="hud-error" role="alert">
          {err}
          {status && !status.available && (
            <div className="report-tools">
              <button className="hud-btn" onClick={onPractice}>PRACTISE A CALL INSTEAD</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function HistoryView({ lines, onClose, onPresent }: { lines: Line[]; onClose: () => void; onPresent: (runId: string) => void }) {
  const [runs, setRuns] = useState<Run[]>([]);
  useEffect(() => {
    api.runs().then((r) => setRuns(r.slice(0, 12))).catch(() => {});
  }, []);
  return (
    <div className="hud-panel">
      <header className="report-head">
        <span className="hud-tag">HISTORY</span>
        <h2>Recent</h2>
        <div className="report-tools">
          <button className="hud-btn" onClick={onClose}>CLOSE</button>
        </div>
      </header>
      <div className="history">
        <div>
          <h4>This session</h4>
          {lines.length === 0 && <p className="muted small">Nothing said yet.</p>}
          {lines.slice(-14).map((l, i) => (
            <p key={i} className={`hline ${l.who}`}>
              <b>{l.who === "you" ? "YOU" : "ATLAS"}</b> {l.text}
            </p>
          ))}
        </div>
        <div>
          <h4>Tasks</h4>
          {runs.map((r) => (
            <div key={r.id} className="hrun">
              <span className="hud-tag dim">{r.status.toUpperCase()}</span> {r.objective.slice(0, 70)}
              {(r.status === "completed" || r.status === "incomplete") && (
                <button className="hud-btn small" onClick={() => onPresent(r.id)}>PRESENT</button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/** What is live right now: a focus session, running timers and saved routines, each with a button. */
function NowCard({ name, now, tick, onError, onRoutine }: { name: string; now: number; tick: number; onError: (m: string) => void; onRoutine: (runId: string) => void }) {
  const [state, setState] = useState<NowState | null>(null);
  const [busy, setBusy] = useState("");
  const refresh = useCallback(() => api.now().then(setState).catch(() => {}), []);
  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 5000);
    return () => window.clearInterval(id);
  }, [refresh, tick]);
  const act = async (key: string, work: () => Promise<unknown>) => {
    setBusy(key);
    try {
      await work();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy("");
      refresh();
    }
  };
  const left = (until: number) => Math.max(0, Math.round(until - now / 1000));
  const timers = (state?.timers ?? []).filter((t) => left(t.at) > 0);
  const focus = state?.focus && left(state.focus.until) > 0 ? state.focus : null;
  const routines = state?.routines ?? [];
  const proposals = state?.skill_proposals ?? [];
  return (
    <div className={`hud-card now-card ${focus ? "focusing" : ""}`} data-testid="now-card">
      <span className="hud-tag">NOW // {focus ? "FOCUS" : timers.length ? `${timers.length} TIMER${timers.length > 1 ? "S" : ""}` : "READY"}</span>
      {focus ? (
        <div className="now-row" data-testid="focus-live">
          <div className="grow">
            <div className="now-title">{focus.label}</div>
            <div className="now-sub">Calls screened as do not disturb</div>
            <Progress done={1 - left(focus.until) / Math.max(1, focus.until - focus.start)} />
          </div>
          <span className="now-count">{longClock(left(focus.until))}</span>
          <button className="hud-btn small" disabled={busy === "focus"} onClick={() => act("focus", () => api.setFocus(0))}>END</button>
        </div>
      ) : (
        <div className="now-row">
          <span className="grow now-sub">Focus session</span>
          {[25, 50].map((m) => (
            <button key={m} className="hud-btn small" data-testid={`focus-${m}`} disabled={busy === "focus"} onClick={() => act("focus", () => api.setFocus(m, "Focus"))}>{m} MIN</button>
          ))}
        </div>
      )}
      {timers.map((t) => (
        <div key={t.id} className="now-row" data-testid="timer-live">
          <div className="grow">
            <div className="now-title">{t.label}</div>
            <Progress done={1 - left(t.at) / Math.max(1, t.seconds)} />
          </div>
          <span className="now-count">{longClock(left(t.at))}</span>
          <button className="hud-btn small" aria-label={`Cancel ${t.label}`} disabled={busy === t.id} onClick={() => act(t.id, () => api.cancelTimer(t.id))}>✕</button>
        </div>
      ))}
      {routines.length > 0 && (
        <div className="now-chips">
          {routines.map((r) => (
            <button key={r.name} className="hud-btn small" title={r.steps.join(" → ")} disabled={busy === r.name}
              onClick={() => act(r.name, async () => onRoutine((await api.runRoutine(r.name)).run_id))}>
              ▶ {r.name.toUpperCase()}{r.at ? ` · ${r.at}` : ""}{r.trust === "needs_repair" ? " · NEEDS REPAIR" : r.trust === "trusted" ? " · ✓" : ""}
            </button>
          ))}
        </div>
      )}
      {proposals.slice(-2).map((p) => (
        <div key={p.id} className="now-row" data-testid="skill-proposal">
          <div className="grow">
            <div className="now-title">Learned skill: {p.name}</div>
            <div className="now-sub" title={p.steps.join(" → ")}>{p.steps.length} steps from a task that worked. Keep it?</div>
          </div>
          <button className="hud-btn small" disabled={busy === p.id} onClick={() => act(p.id, () => api.decideSkill(p.id, true))}>KEEP</button>
          <button className="hud-btn small" disabled={busy === p.id} onClick={() => act(p.id, () => api.decideSkill(p.id, false))}>NO</button>
        </div>
      ))}
      {!timers.length && !routines.length && (
        <p className="muted small">Say "{name}, set a timer for 10 minutes" or "save a good morning routine: weather, my day, news".</p>
      )}
    </div>
  );
}

function Progress({ done }: { done: number }) {
  return (
    <div className="now-progress" aria-hidden="true">
      <span style={{ width: `${Math.max(0, Math.min(1, done)) * 100}%` }} />
    </div>
  );
}

function longClock(s: number) {
  return s >= 3600 ? `${Math.floor(s / 3600)}:${clock(s % 3600)}` : clock(s);
}

function clock(s: number) {
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function duration(s: number) {
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  return d ? `${d}d ${h}h` : `${h}h ${m}m`;
}
