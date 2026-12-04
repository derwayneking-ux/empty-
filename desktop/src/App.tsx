import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api, type Health } from "./api";
import { Home } from "./pages/Home";
import { Tasks } from "./pages/Tasks";
import { Approvals } from "./pages/Approvals";
import { Computer } from "./pages/Computer";
import { Security } from "./pages/Security";
import { Settings } from "./pages/Settings";
import { System } from "./pages/System";
import { Welcome } from "./components/Welcome";
import { Reminders } from "./components/Reminders";
import { Live } from "./pages/Live";
import { Arcade } from "./arcade/Arcade";
import { Skills } from "./pages/Skills";
import { GameDev } from "./pages/GameDev";
import { Prompts } from "./pages/Prompts";

const Earth = lazy(() => import("./pages/Earth").then((m) => ({ default: m.Earth })));

const NAV = [
  { id: "live", label: "Live HUD", icon: "◎" },
  { id: "home", label: "Home", icon: "⌂" },
  { id: "arcade", label: "Arcade", icon: "✧" },
  { id: "earth", label: "Earth", icon: "◍" },
  { id: "prompts", label: "Prompts", icon: "❝" },
  { id: "tasks", label: "Tasks", icon: "☰" },
  { id: "approvals", label: "Approvals", icon: "✓" },
  { id: "computer", label: "Computer", icon: "▣" },
  { id: "gamedev", label: "Game dev", icon: "⬢" },
  { id: "skills", label: "Skills", icon: "✎" },
  { id: "security", label: "Security", icon: "⛨" },
  { id: "system", label: "System", icon: "◉" },
  { id: "settings", label: "Settings", icon: "⚙" },
];

/** Pages a paired phone cannot use: they change the PC itself, keys or settings. */
const PC_ONLY = new Set(["computer", "gamedev", "skills", "security", "system", "settings"]);

export default function App() {
  const [page, setPageState] = useState(() => {
    try {
      return localStorage.getItem("atlas.page") === "live" ? "live" : "home";
    } catch {
      return "home";
    }
  });
  const setPage = useCallback((p: string) => {
    setPageState(p);
    try {
      // Remember whether the person prefers to start on the HUD.
      if (p === "live" || p === "home") localStorage.setItem("atlas.page", p);
    } catch {
      /* storage unavailable */
    }
  }, []);
  const [health, setHealth] = useState<Health | null>(null);
  const [cpu, setCpu] = useState<number[]>([]);
  const [tick, setTick] = useState(0);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [earthCommand, setEarthCommand] = useState<string | null>(null);
  const [welcome, setWelcome] = useState(false);
  const [stopped, setStopped] = useState(false);
  // Text a page (the Prompt library) hands to the Home box.
  const [draft, setDraft] = useState<string | null>(null);

  useEffect(() => {
    let skipped = false;
    try {
      skipped = localStorage.getItem("atlas.welcome.skipped") === "1";
    } catch {
      /* storage unavailable */
    }
    if (!skipped) api.setup().then((s) => setWelcome(s.needs_key)).catch(() => {});
  }, []);

  const openEarth = useCallback((cmd: string) => {
    setEarthCommand(cmd);
    setPageState("earth");
  }, []);

  async function quit() {
    try {
      await api.quit();
      setStopped(true);
    } catch (e) {
      alertless(e);
    }
  }

  const refresh = useCallback(() => {
    api
      .health()
      .then((h) => {
        setHealth(h);
        setCpu((c) => [...c.slice(-39), h.system.cpu_percent]);
        document.title = h.assistant_name;
      })
      .catch(() => setHealth(null));
    setTick((t) => t + 1);
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 3000);
    let close: (() => void) | null = null;
    try {
      close = api.events(() => refresh());
    } catch {
      /* SSE unavailable; polling still works */
    }
    return () => {
      clearInterval(id);
      close?.();
    };
  }, [refresh]);

  if (stopped) {
    return (
      <div className="stopped-screen">
        <h1>Atlas is turned off</h1>
        <p className="muted">You can close this window. Start Atlas again from its desktop icon.</p>
      </div>
    );
  }

  if (page === "live") {
    return (
      <>
        <Live health={health} tick={tick} onExit={() => setPage("home")} openEarth={openEarth} openArcade={() => setPage("arcade")} />
        <Reminders health={health} />
        {welcome && (
          <Welcome
            onDone={() => {
              setWelcome(false);
              refresh();
            }}
            onSkip={() => setWelcome(false)}
          />
        )}
      </>
    );
  }

  const name = health?.assistant_name ?? "Atlas";
  const online = !!health;
  const pending = health?.pending_approvals ?? 0;
  const remote = !!health?.remote;
  const nav = remote ? NAV.filter((n) => !PC_ONLY.has(n.id)) : NAV;

  return (
    <div className="app">
      <div className="bg-glow" aria-hidden="true" />
      <nav className="sidebar glass">
        <div className="brand">
          <div className="brand-orb">
            <img className="brand-icon" src="/icon.png" alt="" />
            <span className={`brand-dot ${online ? "ok" : "bad"}`} />
          </div>
          <div className="brand-name" data-testid="assistant-name">
            {name}
          </div>
          <div className="muted small">Personal AI system</div>
        </div>
        <ul>
          {nav.map((n) => (
            <li key={n.id}>
              <button className={`nav ${page === n.id ? "active" : ""}`} onClick={() => setPage(n.id)}>
                <span className="nav-icon">{n.icon}</span>
                {n.label}
                {n.id === "approvals" && pending > 0 && <span className="count">{pending}</span>}
              </button>
            </li>
          ))}
        </ul>
        <div className="sys-status">
          <div className="muted small">System status</div>
          <div className={online ? (health?.emergency_stop ? "warn-text" : "ok-text") : "warn-text"} data-testid="system-status">
            <span className={`dot ${online && !health?.emergency_stop ? "ok" : "bad"}`} />{" "}
            {!online ? "Core offline" : health?.emergency_stop ? "Emergency stop" : "Online"}
          </div>
          <div className="muted small">
            {!online
              ? "Start the core service."
              : !health?.llm_configured
                ? "No language model key set."
                : `${health.runs.running ?? 0} running · ${pending} awaiting you`}
          </div>
          {online && !remote && !health?.llm_configured && (
            <button className="linklike small" onClick={() => setWelcome(true)}>Add your AI key</button>
          )}
          {remote && <div className="muted small">On your phone. Settings stay on the PC.</div>}
          {online && !remote && (
            <button className="quit small" onClick={quit} title="Stop Atlas on this computer" data-testid="quit">
              ⏻ Turn off Atlas
            </button>
          )}
        </div>
      </nav>

      <main className="main">
        {health?.test_provider && (
          <div className="test-banner" data-testid="test-banner">
            TEST PROVIDER: replies come from a scripted test double, not a real model.
          </div>
        )}
        {page === "arcade" && <Arcade />}
        {page === "home" && (
          <Home
            health={health}
            cpu={cpu}
            tick={tick}
            conversationId={conversationId}
            setConversationId={setConversationId}
            goTo={setPage}
            openEarth={openEarth}
            draft={draft}
            clearDraft={() => setDraft(null)}
          />
        )}
        {page === "prompts" && <Prompts onUse={(t) => { setDraft(t); setPage("home"); }} />}
        {page === "gamedev" && !remote && <GameDev />}
        {page === "skills" && !remote && <Skills />}
        {page === "earth" && (
          <Suspense fallback={<div className="muted">Loading the Earth…</div>}>
            <Earth health={health} command={earthCommand} clearCommand={() => setEarthCommand(null)} />
          </Suspense>
        )}
        {page === "tasks" && <Tasks tick={tick} />}
        {page === "approvals" && <Approvals tick={tick} />}
        {page === "computer" && !remote && <Computer tick={tick} />}
        {page === "security" && !remote && <Security health={health} tick={tick} refresh={refresh} />}
        {page === "system" && !remote && <System health={health} />}
        {page === "settings" && !remote && <Settings onChanged={refresh} />}
        {remote && PC_ONLY.has(page) && <p className="muted">This page is only on the PC.</p>}
      </main>
      <Reminders health={health} />
      {welcome && (
        <Welcome
          onDone={() => {
            setWelcome(false);
            refresh();
          }}
          onSkip={() => {
            try {
              localStorage.setItem("atlas.welcome.skipped", "1");
            } catch {
              /* storage unavailable */
            }
            setWelcome(false);
          }}
        />
      )}
    </div>
  );
}

function alertless(e: unknown) {
  console.warn("Atlas:", (e as Error).message);
}
