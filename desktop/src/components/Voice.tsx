import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { HandsFree } from "../live/voice";

const MODE_KEY = "atlas.voice.mode";

export function loadVoiceMode(): boolean {
  try {
    return (localStorage.getItem(MODE_KEY) ?? "voice") === "voice";
  } catch {
    return true;
  }
}

export function saveVoiceMode(on: boolean) {
  try {
    localStorage.setItem(MODE_KEY, on ? "voice" : "text");
  } catch {
    /* storage unavailable */
  }
}

/**
 * Voice mode (the default): the microphone stays open, Atlas hears each thing you say when you stop talking,
 * and answers out loud. Talking over Atlas cuts it off. Text mode closes the microphone and you type instead.
 */
export function VoiceBar({
  sttReady,
  ttsReady,
  voiceMode,
  setVoiceMode,
  speaking,
  onTranscript,
  onListening,
  onBargeIn,
}: {
  sttReady: boolean;
  ttsReady: boolean;
  voiceMode: boolean;
  setVoiceMode: (v: boolean) => void;
  speaking: boolean;
  onTranscript: (text: string) => void;
  onListening: (v: boolean) => void;
  onBargeIn: () => void;
}) {
  const [state, setState] = useState<"idle" | "listening" | "hearing">("idle");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [levels, setLevels] = useState<number[]>(Array(16).fill(0));
  const hf = useRef<HandsFree | null>(null);
  const cb = useRef({ onTranscript, onListening, onBargeIn });
  cb.current = { onTranscript, onListening, onBargeIn };

  const on = voiceMode && sttReady;

  useEffect(() => {
    if (!on) return;
    setError(null);
    const h = new HandsFree({
      onLevel: (l) => setLevels((prev) => [...prev.slice(1), l]),
      onState: (s) => {
        setState(s);
        cb.current.onListening(s !== "idle");
      },
      onError: (m) => setError(m),
      onBargeIn: () => cb.current.onBargeIn(),
      onUtterance: async (blob) => {
        setBusy(true);
        try {
          const text = (await api.stt(blob)).trim();
          // Whisper invents these from silence or room noise.
          if (text && !/^(thank you\.?|thanks for watching!?|you|bye\.?)$/i.test(text)) cb.current.onTranscript(text);
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      },
    });
    hf.current = h;
    h.start();
    return () => {
      h.stop();
      hf.current = null;
      setLevels(Array(16).fill(0));
      cb.current.onListening(false);
    };
  }, [on]);

  // While Atlas talks, it must not hear itself; loud speech still interrupts it.
  useEffect(() => {
    if (!hf.current) return;
    if (speaking) hf.current.muted = true;
    else {
      const t = window.setTimeout(() => hf.current && (hf.current.muted = false), 400);
      return () => window.clearTimeout(t);
    }
  }, [speaking]);

  const label = !sttReady
    ? "Voice needs a Groq key (Settings)"
    : !voiceMode
      ? "Text mode"
      : busy
        ? "Understanding…"
        : speaking
          ? "Speaking (talk to interrupt)"
          : state === "hearing"
            ? "Hearing you…"
            : "Listening, just talk";

  return (
    <div className="voicebar glass">
      <div className="mode-switch" role="group" aria-label="How to talk to Atlas">
        <button className={`hud-btn ${on ? "on" : ""}`} disabled={!sttReady} aria-pressed={on} data-testid="voice-mode"
          onClick={() => setVoiceMode(true)}>Voice</button>
        <button className={`hud-btn ${!on ? "on" : ""}`} aria-pressed={!on} data-testid="text-mode"
          onClick={() => setVoiceMode(false)}>Text</button>
      </div>
      <span className={`ptt ${on && state === "hearing" ? "live" : ""}`} aria-live="polite">
        <span className="mic-dot" />
        {label}
      </span>
      <div className="levels" aria-hidden="true">
        {levels.map((l, i) => (
          <span key={i} style={{ height: `${4 + l * 22}px` }} />
        ))}
      </div>
      <div className="divider" />
      <span className="voice-hint">
        {error ?? (on ? (ttsReady ? "Replies are spoken with Atlas's voice" : "Replies are spoken with the computer's voice") : "Microphone is off")}
      </span>
    </div>
  );
}

export async function speak(text: string, speed = 1): Promise<void> {
  const blob = await api.tts(text.slice(0, 4000), speed);
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  audio.onended = () => URL.revokeObjectURL(url);
  await audio.play();
}
