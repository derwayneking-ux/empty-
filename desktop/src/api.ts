// Typed client for the local core service.

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

export const CORE_URL: string =
  (import.meta.env.VITE_CORE_URL as string | undefined) ??
  (typeof window !== "undefined" && window.__TAURI_INTERNALS__ ? "http://127.0.0.1:8765" : "");

export type RunStatus =
  | "queued" | "planning" | "running" | "verifying" | "awaiting_approval"
  | "paused" | "completed" | "incomplete" | "failed" | "cancelled" | "stopped";

export interface Run {
  id: string;
  conversation_id: string | null;
  objective: string;
  mode: string;
  autonomy: string;
  status: RunStatus;
  plan: { steps?: string[]; uncertainty?: string } | null;
  result: string | null;
  error: string | null;
  verification: { complete?: boolean; confidence?: number; issues?: string[]; skipped?: boolean } | null;
  phase: string | null;
  iterations: number | null;
  pending_approval: string | null;
  agent?: string | null;
  parent?: string | null;
  created_at: number;
  updated_at: number;
}

export interface Step {
  id: number;
  kind: string;
  summary: string;
  payload: Record<string, unknown>;
  created_at: number;
}

export interface Approval {
  id: string;
  run_id: string;
  tool: string;
  arguments: Record<string, unknown>;
  risk: string;
  reason: string;
  status: string;
  created_at: number;
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  run_id: string | null;
  created_at: number;
}

export interface Health {
  ok: boolean;
  remote?: boolean; // opened on a paired phone: PC-only pages are hidden
  version: string;
  assistant_name: string;
  user_name: string;
  uptime_s: number;
  test_provider: boolean;
  llm_configured: boolean;
  providers: Record<string, { configured: boolean; kind: string; base_url: string; models: Record<string, string> }>;
  tts_configured: boolean;
  calls_configured?: boolean;
  stt_configured: boolean;
  emergency_stop: boolean;
  workspace: string;
  system: { os: string; cpu_percent: number; memory_percent: number };
  runs: Record<string, number>;
  pending_approvals: number;
}

export interface SetupStatus {
  needs_key: boolean;
  configured: string[];
  voice_out: boolean;
  settings_file: string;
}

export interface Place {
  name: string;
  lat: number;
  lon: number;
  bbox: number[]; // [south, north, west, east]
  kind: string;
}

export interface Telemetry {
  cpu_percent: number;
  cpu_cores: number[];
  cpu_count: number;
  memory_percent: number;
  memory_used_gb: number;
  memory_total_gb: number;
  disk_percent: number | null;
  net_rx_bps: number | null;
  net_tx_bps: number | null;
  battery_percent: number | null;
  battery_plugged: boolean | null;
  processes: number;
  boot_time: number;
  core_uptime_s: number;
}

export interface Contact {
  id: string;
  name: string;
  number: string;
  aliases: string;
  notes: string;
  email?: string;
}

export interface LiveTimer { id: string; label: string; at: number; seconds: number }
export interface FocusSession { label: string; start: number; until: number }
export interface Routine { name: string; steps: string[]; at: string; version?: number; trust?: "trial" | "trusted" | "needs_repair" | "retired" }
export interface SkillProposal { id: string; name: string; steps: string[]; objective: string; needs_approval: number[] }
export interface IncomingCall {
  available: boolean;
  simulated?: boolean;
  ringing: boolean;
  caller: string;
  known?: boolean;
  since: number | null;
  call?: PhoneCall | null; // the call that is on right now (either direction), as Phone Link shows it
  log: { caller: string; at: number; outcome: string }[];
  error: string;
}

/** A real call through Microsoft Phone Link. States come only from what Phone Link's windows show. */
export interface PhoneCall {
  id: string;
  direction: "out" | "in";
  number: string;
  display: string;
  name: string;
  known: boolean;
  state: "awaiting_approval" | "handing_off" | "calling" | "connected" | "ended" | "failed" | "cancelled" | "expired" | "ringing" | "answering" | "declined" | "stopped_ringing";
  reason: string;
  live: boolean;
  connected_seconds: number | null;
  warnings: string[];
  events: { at: number; state: string; note: string }[];
  expires_in: number | null;
  simulated?: boolean;
}

export interface PhoneStatus {
  available: boolean;
  simulated: boolean;
  route: string;
  why?: string;
  checks?: string[];
  ready?: boolean;
  linked?: string;
  live?: PhoneCall | null;
  error?: string;
  audio: { atlas_can_hear: boolean; atlas_can_speak: boolean; why: string; alternatives: string };
  history?: PhoneCall[];
}

export interface BlackBox {
  counts: { actions: number; failures: number; recovered: number; blocked: number; screenshots: number };
  unrecovered: number;
  timeline: { type: string; at: number; summary: string; ok?: boolean; recovery?: boolean; situation?: { kind: string; reason: string; alternatives: string[] } }[];
}

export interface BrainCall {
  at: number; provider: string; model: string; role: string; purpose: string; ms: number;
  tokens_in: number; tokens_out: number; ok: boolean; status: number | null; error: string; fell_back: boolean;
}
export interface BrainsUsage {
  calls: BrainCall[];
  totals: Record<string, { calls: number; failed: number; tokens_in: number; tokens_out: number; ms: number }>;
  cooling: Record<string, number>;
  cooling_why?: Record<string, string>;
  retired?: string[];
}
export interface FeatureTestResult {
  area: string;
  check: string;
  ok: boolean;
  why: string;
  seconds: number;
  slow: boolean;
  answer: string;
}
export interface FeatureTestState {
  running: boolean;
  error: string | null;
  file: string;
  report: { passed: number; failed: number; slow: number; finished: number | null; results: FeatureTestResult[] } | null;
}

export interface SelfCheck {
  overall: "ok" | "warning" | "problem";
  checks: { check: string; state: "ok" | "warning" | "problem"; detail: string; fix: string }[];
  at: number;
}

export interface PrivacyState {
  on: boolean;
  local_brain: boolean;
  paused: string[];
  note: string;
}

export interface ClipboardState { enabled: boolean; watching: boolean; items: { text: string; at: number }[] }
export interface NowState { timers: LiveTimer[]; focus: FocusSession | null; routines: Routine[]; skill_proposals?: SkillProposal[]; at: number }

export interface VoiceBench {
  measured: boolean;
  voice: string;
  at: number;
  machine: { os: string; cpu: string; cores: number; ram_gb: number };
  load_s: number;
  ram_mb: number;
  cpu_cores_avg: number;
  first_sentence_avg_s: number;
  rtf_avg: number;
  not_measured: string;
}

export interface VoiceEngines {
  engine: "auto" | "fish" | "local" | "system";
  using: string;
  fish: boolean;
  benchmark: VoiceBench | null;
  local: { package: boolean; installed: boolean; voice: string; voices: Record<string, string>; size_mb: number; licence: string;
    progress: { state: string; done: number; total: number; error: string | null } };
  costs: Record<string, string>;
}

export interface EmergencyProfile {
  code: string;
  country: string;
  numbers: { service: string; number: string }[];
  source: string;
  checked: string;
  custom: boolean;
  spoken: string;
  countries: Record<string, string>;
  note: string;
}

export interface CallTests {
  at: number;
  passed: number;
  total: number;
  first_words_ms_avg: number | null;
  note: string;
  results: { id: string; title: string; passed: boolean; checks: { check: string; ok: boolean }[]; error: string | null; listen_for: string; seconds: number }[];
}

export interface PracticeScenario {
  id: string;
  title: string;
  number: string;
  brief: string;
}

export interface CallAssessment {
  caller_name: string | null;
  relationship: string;
  reason: string;
  urgency: "low" | "normal" | "high" | "emergency";
  wants: string;
  callback_time: string | null;
  callback_number: string | null;
  message: string | null;
  suggest: "ask_more" | "take_message" | "callback" | "put_through" | "end_spam";
  end_call: boolean;
}

export interface CallSummary {
  headline: string;
  who: string;
  relationship: string;
  reason: string;
  urgency: string;
  message: string | null;
  callback: { time: string | null; number: string | null } | null;
  outcome: string;
  seconds: number;
}

export interface AssistedCall {
  id: string;
  state: "ringing" | "talking" | "closing" | "owner" | "ended";
  outcome: string;
  line: { kind: string; real: boolean; label: string };
  caller: { number: string; contact_match: string | null; identity_status: "unverified" };
  availability: string;
  greeting: string;
  scenario: { id: string; title: string; brief: string } | null;
  turns: { who: "caller" | "atlas" | "owner" | "system"; text: string; at: number; interrupted: boolean }[];
  assessment: CallAssessment;
  timings: { first_words_ms: number; reply_ms: number; hearing_ms?: number }[];
  summary: CallSummary | null;
}

export interface Call {
  id: string;
  status: string;
  ended_reason: string | null;
  why?: string | null;
  number: string | null;
  transcript: string | null;
  summary: string | null;
  cost: number | null;
}

export interface Creation {
  id: string;
  title: string;
  prompt: string;
  changes: string[];
  model: string;
  provider: string;
  seconds: number;
  created_at: number;
  updated_at: number;
}

export interface SourceCard { n: number; url: string; site: string; title: string; read: boolean }
type Cited = { cites?: number[]; unsourced?: boolean };
export type Block = Cited & (
  | { kind: "stat"; title?: string; value: string; caption?: string }
  | { kind: "chart"; title?: string; items: { label: string; value: number }[]; unit?: string; caption?: string }
  | { kind: "note"; title?: string; text: string }
  | { kind: "list"; title?: string; items: string[] }
  | { kind: "quote"; text: string; source?: string });

export interface Report {
  run_id: string;
  title: string;
  summary: string;
  blocks: Block[];
  sources: string[];
  source_cards?: SourceCard[];
  model: string;
  created_at: number;
}

export interface AuditEntry {
  id: number;
  ts: number;
  actor: string;
  action: string;
  detail: Record<string, unknown>;
  hash: string;
}

export interface Feature {
  area: string;
  feature: string;
  status: string;
  stage: string;
  note?: string;
}

export interface FeatureSummary {
  total: number;
  by_status: Record<string, number>;
  automated_test_covered: number;
  live_verified: number;
  needs_work: number;
  unknown_statuses: string[];
  definitions: Record<string, string>;
}

export interface ModeInfo {
  mode: string;
  available: boolean;
  note: string;
}

export interface ComputerCaps {
  platform: string;
  backend: string;
  display: boolean;
  accessibility: boolean;
  input: boolean;
  screenshots: boolean;
  windows: boolean;
  clipboard: boolean;
  problems: string[];
}

export interface ComputerAction {
  ts: number;
  kind: string;
  summary: string;
  ok: boolean;
  verified: boolean | null;
}

export interface ComputerStatus {
  enabled: boolean;
  capabilities: ComputerCaps | null;
  focused?: { id: string; title: string; app: string } | null;
  recent: ComputerAction[];
  screen_to_vision: boolean;
  app_allowlist?: string[];
}

export interface AppInfo {
  id: string;
  name: string;
  category: string;
  executable: string | null;
  automation: string[];
  apis: string[];
  limitations: string[];
  workflows: Record<string, string>;
  trusted: boolean;
}

export interface BrowserStatus {
  enabled: boolean;
  running?: boolean;
  headless?: boolean;
  sessions?: string[];
  tabs?: { id: string; session: string; url: string }[];
  allow_local?: boolean;
  recently_blocked?: string[];
}

export interface Brain {
  name: string;
  label: string;
  configured: boolean;
  models: Record<string, string>;
}

export interface Profile {
  assistant_name: string;
  user_name: string;
  call_me: string;
  home_city?: string;
  brain: string;
  active_brain: string | null;
  active_model: string | null;
  brains: Brain[];
  voice: { speech_in: boolean; speech_out: boolean };
  calls_configured: boolean;
  workspace: string;
  settings_file: string;
  autostart: { supported: boolean; enabled: boolean; reason?: string };
  talk_style?: string;
  talk_styles?: { id: string; label: string; about: string }[];
  unreal_project?: string;
}

export interface SkillPack {
  name: string; description: string; pack: string; pack_title: string; by: string; license: string; source: string;
  trust: string; user_only: boolean; files: string[]; warnings: string[]; body?: string;
}
export interface SkillPacks {
  skills: SkillPack[];
  packs: Record<string, { title: string; by: string; license: string; url: string }>;
  user_dir: string | null;
  problems: string[];
}
export interface McpServer {
  name: string; transport: "http" | "stdio"; url?: string; headers?: string[]; command?: string; args?: string[];
  env?: string[]; cwd?: string; enabled?: boolean; toolFilter?: { include: string[]; exclude: string[] }; last_error?: string | null;
}
export interface McpServers { servers: McpServer[]; file: string }
export interface McpCheck { check: string; ok: boolean | null; detail: string }
export interface McpDoctor { name: string; ok: boolean; checks: McpCheck[] }
export interface McpPreset { id: string; name: string; about: string; fields: { key: string; label: string; default?: string; secret?: boolean }[] }
export interface GameTool { name: string; url: string; description: string; category: string; subcategory: string; tags: string[]; source: string }
export interface TechNode { title: string; size: number; children?: TechNode[] }
export interface Guide { id: string; title: string; kind: string; summary: string; source: string; license: string;
  sections: { title: string; items: string[] }[]; links: { name: string; url: string }[] }
export interface CraftPlan {
  goal: Record<string, number>; edition: string; fuel: string; steps: { goal: Record<string, number>; type: string; text: string }[];
  raw: Record<string, number>; leftover: Record<string, number>; keeps: string[]; from_inventory: Record<string, number>; text: string;
  memory: { goal: string; success: boolean; note: string; at: number }[];
}
export interface UnrealStatus {
  unrealmcp: { ok: boolean; port: number; detail: string };
  enginewire: { ok: boolean; url: string; token: boolean; note?: string; detail: string };
  project: string; connected: boolean;
}
export interface PromptGroup { category: string; prompts: { text: string; placeholders: string[] }[] }

export interface Todo {
  id: string;
  text: string;
  due_at: number | null;
  done: number;
  created_at: number;
}

export interface CalEvent {
  id: string;
  title: string;
  starts_at: number;
  ends_at: number | null;
  location: string;
  source: "atlas" | "feed";
  recurring?: boolean;
}

export interface Agenda {
  day: string;
  events: CalEvent[];
  todos: Todo[];
  feed_warning: string | null;
}

export interface PhoneInfo {
  enabled: boolean;
  running: boolean;
  address: string | null;
  port: number;
  error: string | null;
  devices: { id: string; name: string; created_at: number; last_seen: number | null }[];
}

export interface BriefingReport {
  at: number;
  spoken: string;
  mood: string;
  left_for_you: string[];
  drafts: string[];
  emails: number;
  mail_note: string | null;
}

export interface BriefingInfo {
  time: string;
  call: boolean;
  my_phone: string;
  call_ready: boolean;
  call_reason: string | null;
  calls_configured: boolean;
  email_ready: boolean;
  latest: BriefingReport | null;
  booked_at: number | null;
}

export interface EmailDraft {
  id: string;
  to_addr: string;
  subject: string;
  body: string;
  why: string;
  created_at: number;
}

export interface Reminder {
  kind: "todo" | "event" | "briefing" | "timer";
  id: string;
  text: string;
  at: number;
  location?: string;
}

export interface Memory {
  id: string;
  kind: "fact" | "preference" | "person" | "note";
  title: string;
  text: string;
  created_at: number;
}

export interface EmailStatus {
  configured: boolean;
  reason: string | null;
  address: string | null;
  imap_host: string;
  smtp_host: string;
  smtp_port: number;
  has_password: boolean;
  calendar_feed: boolean;
}

export interface UpdateInfo {
  current: string;
  configured: boolean;
  available: boolean;
  latest?: string;
  notes?: string;
  reason?: string;
  can_install: boolean;
  update_url: string | null;
}

export const screenshotUrl = (id: string) => `${CORE_URL}/api/computer/screenshots/${id}`;

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { "x-atlas-client": "1" };
  if (init?.body && typeof init.body === "string") headers["content-type"] = "application/json";
  const r = await fetch(CORE_URL + path, { ...init, headers: { ...headers, ...(init?.headers as Record<string, string>) } });
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {
      /* not json */
    }
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}

const post = <T>(path: string, body?: unknown) =>
  req<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  health: () => req<Health>("/api/health"),
  modes: () => req<ModeInfo[]>("/api/modes"),
  features: () => req<Feature[]>("/api/features"),
  featureSummary: () => req<FeatureSummary>("/api/features/summary"),
  runs: () => req<Run[]>("/api/runs"),
  run: (id: string) => req<Run & { steps: Step[] }>(`/api/runs/${id}`),
  submit: (objective: string, mode: string, autonomy: string, conversation_id?: string | null) =>
    post<{ run_id: string; conversation_id: string; mode: string }>("/api/runs", { objective, mode, autonomy, conversation_id }),
  runAction: (id: string, action: "pause" | "resume" | "cancel") => post<Run>(`/api/runs/${id}/${action}`),
  incomingCall: () => req<IncomingCall>("/api/calls/incoming"),
  incomingCallAct: (action: "answer" | "decline") => post<IncomingCall & { caller: string }>(`/api/calls/incoming/${action}`),
  steer: (id: string, text: string) => post<Run & { outcome: string }>(`/api/runs/${id}/steer`, { text }),
  approvals: () => req<Approval[]>("/api/approvals"),
  decide: (id: string, approved: boolean, extra?: { arguments?: Record<string, unknown>; cancel?: boolean }) =>
    post<Approval>(`/api/approvals/${id}`, { approved, ...extra }),
  messages: (cid: string) => req<ChatMessage[]>(`/api/conversations/${cid}/messages`),
  audit: () => req<AuditEntry[]>("/api/audit"),
  auditVerify: () => req<{ ok: boolean; checked: number; broken_at?: number }>("/api/audit/verify"),
  computerStatus: () => req<ComputerStatus>("/api/computer/status"),
  computerApps: () => req<AppInfo[]>("/api/computer/apps"),
  takeScreenshot: () => post<{ id: string; region: number[]; width: number; height: number }>("/api/computer/screenshot"),
  browserStatus: () => req<BrowserStatus>("/api/browser/status"),
  emergencyStop: () => post<{ active: boolean; runs_stopped: number }>("/api/emergency-stop"),
  releaseStop: () => post<{ active: boolean }>("/api/emergency-stop/release"),
  setup: () => req<SetupStatus>("/api/setup"),
  saveSetup: (body: { provider: string; api_key: string; fish_api_key?: string; user_name?: string; assistant_name?: string }) =>
    post<{ ok: boolean; verified: boolean | null; message: string }>("/api/setup", body),
  quit: () => post<{ ok: boolean }>("/api/quit"),
  callsStatus: () => req<{ configured: boolean; has_key: boolean; has_number: boolean; country_code: string }>("/api/calls/status"),
  setupCalls: (body: { private_key: string; phone_number_id: string; public_key?: string; country_code?: string }) => post<{ ok: boolean }>("/api/calls/setup", body),
  placeCall: (number: string, purpose: string) => post<Call>("/api/calls", { number, purpose }),
  call: (id: string) => req<Call>(`/api/calls/${encodeURIComponent(id)}`),
  callAssist: () => req<{ scenarios: PracticeScenario[]; history: { id: string; number: string; name: string; started: number; outcome: string; summary: CallSummary }[]; costs: string }>("/api/callassist"),
  practiceCall: (body: { scenario?: string; number?: string; availability?: string }) => post<AssistedCall>("/api/callassist/practice", body),
  answerCall: (id: string) => post<AssistedCall>(`/api/callassist/${encodeURIComponent(id)}/answer`, {}),
  callerSays: (id: string, body: { text: string; interrupted?: boolean; stt_ms?: number }) => post<AssistedCall>(`/api/callassist/${encodeURIComponent(id)}/turn`, body),
  callControl: (id: string, action: string, note = "") => post<AssistedCall>(`/api/callassist/${encodeURIComponent(id)}/action`, { action, note }),
  runCallTests: () => post<CallTests>("/api/callassist/evals", {}),
  lastCallTests: () => req<{ last: CallTests | null; cases: { id: string; title: string; listen_for: string }[] }>("/api/callassist/evals"),
  hangUp: (id: string) => post<AssistedCall>(`/api/callassist/${encodeURIComponent(id)}/hangup`, {}),
  voiceEngines: () => req<VoiceEngines>("/api/voice/engines"),
  setVoiceEngine: (engine: string, voice?: string) => post<VoiceEngines>("/api/voice/engines", { engine, voice: voice ?? "" }),
  installLocalVoice: () => post<VoiceEngines["local"]>("/api/voice/local/install", {}),
  now: () => req<NowState>("/api/now"),
  brains: () => req<BrainsUsage>("/api/brains"),
  blackbox: (id: string) => req<BlackBox>(`/api/runs/${id}/blackbox`),
  featureTest: () => req<FeatureTestState>("/api/feature-test"),
  startFeatureTest: () => post<{ running: boolean }>("/api/feature-test", {}),
  selfCheck: (network = false) => req<SelfCheck>(`/api/self-check${network ? "?network=true" : ""}`),
  privacyMode: () => req<PrivacyState>("/api/privacy-mode"),
  setPrivacyMode: (on: boolean) => post<PrivacyState>("/api/privacy-mode", { on }),
  clipboard: () => req<ClipboardState>("/api/clipboard"),
  setClipboard: (enabled: boolean) => post<ClipboardState>("/api/clipboard", { enabled }),
  clearClipboard: () => req<{ cleared: number }>("/api/clipboard", { method: "DELETE" }),
  cancelTimer: (id: string) => req<{ cancelled: LiveTimer[] }>(`/api/timers/${encodeURIComponent(id)}`, { method: "DELETE" }),
  setFocus: (minutes: number, label = "") => post<{ focus: FocusSession | null }>("/api/focus", { minutes, label }),
  runRoutine: (name: string) => post<{ run_id: string; routine: Routine }>("/api/routines/run", { name }),
  decideSkill: (id: string, accept: boolean) => post<{ ok: boolean; routine: Routine | null }>(`/api/skills/proposals/${encodeURIComponent(id)}`, { accept }),
  benchmarkVoice: () => post<VoiceBench>("/api/voice/benchmark", { engine: "local" }),
  emergency: () => req<EmergencyProfile>("/api/emergency"),
  setEmergency: (body: { country: string; numbers: string }) => post<EmergencyProfile>("/api/emergency", body),
  playCaller: (id: string) => post<{ text: string }>(`/api/callassist/${encodeURIComponent(id)}/caller-line`, {}),
  phoneStatus: () => req<PhoneStatus>("/api/phone/status"),
  phonePrepare: (body: { number?: string; contact?: string }) => post<PhoneCall>("/api/phone/calls", body),
  phoneConfirm: (id: string) => post<PhoneCall>(`/api/phone/calls/${encodeURIComponent(id)}/confirm`, {}),
  phoneCancel: (id: string) => post<PhoneCall>(`/api/phone/calls/${encodeURIComponent(id)}/cancel`, {}),
  phoneHangup: (id: string) => post<PhoneCall>(`/api/phone/calls/${encodeURIComponent(id)}/hangup`, {}),
  phoneDiagnose: () => req<{ saved_to: string; reads_as: { kind: string } }>("/api/phone/diagnose"),
  phoneCall: (id: string) => req<PhoneCall>(`/api/phone/calls/${encodeURIComponent(id)}`),
  contacts: () => req<Contact[]>("/api/contacts"),
  saveContact: (body: { name: string; number: string; aliases?: string; email?: string }) => post<Contact>("/api/contacts", body),
  deleteContact: (id: string) => req<{ ok: boolean }>(`/api/contacts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  resolveContact: (name: string) => req<Contact>(`/api/contacts/resolve?name=${encodeURIComponent(name)}`),
  telemetry: () => req<Telemetry>("/api/telemetry"),
  creations: () => req<Creation[]>("/api/creations"),
  create: (prompt: string, base_id?: string | null) => post<Creation>("/api/creations", { prompt, base_id: base_id ?? null }),
  deleteCreation: (id: string) => req<{ ok: boolean }>(`/api/creations/${encodeURIComponent(id)}`, { method: "DELETE" }),
  creationUrl: (id: string, v = 0) => `${CORE_URL}/api/creations/${encodeURIComponent(id)}/view?v=${v}`,
  report: (runId: string) => req<Report>(`/api/reports/${runId}`),
  buildReport: (runId: string) => post<Report>(`/api/reports/${runId}`),
  profile: () => req<Profile>("/api/profile"),
  saveProfile: (body: Partial<Pick<Profile, "assistant_name" | "user_name" | "call_me" | "home_city" | "brain" | "talk_style" | "unreal_project">>) => post<Profile>("/api/profile", body),
  removeKey: (provider: string) => req<Profile>(`/api/keys/${encodeURIComponent(provider)}`, { method: "DELETE" }),
  resetProfile: (wipe_personal = true, wipe_history = false) => post<Profile>("/api/profile/reset", { wipe_personal, wipe_history }),
  setAutostart: (enabled: boolean) => post<Profile["autostart"]>("/api/autostart", { enabled }),
  agenda: () => req<Agenda>("/api/agenda"),
  skillPacks: () => req<SkillPacks>("/api/skillpacks"),
  skillPack: (name: string) => req<SkillPack>(`/api/skillpacks/${encodeURIComponent(name)}`),
  mcpServers: () => req<McpServers>("/api/mcp/servers"),
  mcpRemove: (name: string) => req<McpServers>(`/api/mcp/servers/${encodeURIComponent(name)}`, { method: "DELETE" }),
  mcpCheck: (name: string) => post<{ name: string; hidden: number; tools: { name: string; description: string }[] }>(`/api/mcp/servers/${encodeURIComponent(name)}/check`),
  mcpDoctor: (name: string, probe = false) => post<McpDoctor>(`/api/mcp/servers/${encodeURIComponent(name)}/doctor?probe=${probe}`),
  mcpEnabled: (name: string, enabled: boolean) => post<McpServers>(`/api/mcp/servers/${encodeURIComponent(name)}/enabled`, { enabled }),
  mcpImport: (text: string) => post<McpServers & { added: string[] }>("/api/mcp/import", { text }),
  mcpPresets: () => req<McpPreset[]>("/api/mcp/presets"),
  mcpAddPreset: (preset: string, values: Record<string, string>, name = "") => post<McpServers>(`/api/mcp/presets/${encodeURIComponent(preset)}`, { name, values }),
  gameTools: (q = "", category = "", limit = 30) =>
    req<{ tools: GameTool[]; count: number; tags: Record<string, string>; sources: { name: string; url: string; license: string }[] }>(
      `/api/gamedev/tools?q=${encodeURIComponent(q)}&category=${encodeURIComponent(category)}&limit=${limit}`),
  gameCategories: () => req<{ name: string; count: number }[]>("/api/gamedev/categories"),
  techMap: (topic = "", depth = 2) =>
    req<{ path: string[]; node: TechNode; source: string; license: string; topics: number }>(`/api/gamedev/techmap?topic=${encodeURIComponent(topic)}&depth=${depth}`),
  guides: () => req<Guide[]>("/api/gamedev/learn"),
  craftPlan: (goal: string, inventory = "", fuel = "") => post<CraftPlan>("/api/gamedev/craftplan", { goal, inventory, fuel }),
  craftResult: (goal: string, success: boolean, note = "") => post<{ goal: string; success: boolean }>("/api/gamedev/craftplan/result", { goal, success, note }),
  unrealStatus: () => req<UnrealStatus>("/api/gamedev/unreal/status"),
  prompts: (q = "") => req<PromptGroup[]>(`/api/prompts?q=${encodeURIComponent(q)}`),
  dueReminders: () => req<{ due: Reminder[] }>("/api/reminders/due"),
  addTodo: (text: string, due?: string | null) => post<Todo>("/api/todos", { text, due: due || null }),
  setTodoDone: (id: string, done: boolean) => req<Todo>(`/api/todos/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ done }) }),
  deleteTodo: (id: string) => req<{ ok: boolean }>(`/api/todos/${encodeURIComponent(id)}`, { method: "DELETE" }),
  addEvent: (title: string, start: string, end?: string | null, location = "") => post<CalEvent>("/api/calendar", { title, start, end: end || null, location }),
  deleteEvent: (id: string) => req<{ ok: boolean }>(`/api/calendar/${encodeURIComponent(id)}`, { method: "DELETE" }),
  setupCalendar: (ics_url: string) => post<{ ok: boolean; feed_warning: string | null }>("/api/calendar/setup", { ics_url }),
  memories: (q = "") => req<Memory[]>(`/api/memories${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  addMemory: (text: string, kind: Memory["kind"] = "fact", title = "") => post<Memory>("/api/memories", { text, kind, title }),
  forget: (id: string) => req<{ ok: boolean }>(`/api/memories/${encodeURIComponent(id)}`, { method: "DELETE" }),
  emailStatus: () => req<EmailStatus>("/api/email/status"),
  setupEmail: (body: { address: string; app_password?: string; imap_host?: string; smtp_host?: string; smtp_port?: number }) =>
    post<EmailStatus>("/api/email/setup", body),
  vapiNumbers: (private_key?: string) => post<{ id: string; number: string; name: string; provider: string; free?: boolean }[]>("/api/calls/numbers", { private_key }),
  phone: () => req<PhoneInfo>("/api/phone"),
  setPhone: (enabled: boolean) => post<PhoneInfo>("/api/phone", { enabled }),
  pairPhone: () => post<{ url: string; expires: number }>("/api/phone/pair"),
  forgetPhone: (id: string) => req<PhoneInfo>(`/api/phone/devices/${encodeURIComponent(id)}`, { method: "DELETE" }),
  briefing: () => req<BriefingInfo>("/api/briefing"),
  saveBriefing: (body: { time: string; call: boolean; my_phone: string }) => post<BriefingInfo>("/api/briefing/settings", body),
  briefNow: (call: boolean) => post<{ report: BriefingReport; call: { id: string } | null }>("/api/briefing/run", { call }),
  drafts: () => req<EmailDraft[]>("/api/email/drafts"),
  sendDraft: (id: string, subject: string, body: string) => post<{ ok: boolean }>(`/api/email/drafts/${encodeURIComponent(id)}/send`, { subject, body }),
  discardDraft: (id: string) => req<{ ok: boolean }>(`/api/email/drafts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  look: (question: string) => post<{ ok: boolean; answer: string; screenshot_id?: string }>("/api/look", { question }),
  cameraLook: (image: string, question: string, seen: string[]) =>
    post<{ ok: boolean; answer: string }>("/api/camera/look", { image, question, seen }),
  listening: () => req<{ paused: boolean }>("/api/listening"),
  setListening: (paused: boolean) => post<{ paused: boolean }>("/api/listening", { paused }),
  checkUpdate: () => req<UpdateInfo>("/api/update"),
  setUpdateUrl: (url: string) => post<UpdateInfo>("/api/update/url", { url }),
  installUpdate: () => post<{ ok: boolean; version: string; message: string }>("/api/update/install"),
  setOllama: (model: string) => post<{ ok: boolean; message: string }>("/api/setup/ollama", { model }),
  geo: (q: string) => req<Place[]>(`/api/geo/search?q=${encodeURIComponent(q)}`),
  async tts(text: string, speed = 1): Promise<Blob> {
    const r = await fetch(CORE_URL + "/api/voice/tts", {
      method: "POST",
      headers: { "x-atlas-client": "1", "content-type": "application/json" },
      body: JSON.stringify({ text, speed }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `TTS failed (${r.status})`);
    return r.blob();
  },
  async stt(audio: Blob): Promise<string> {
    const fd = new FormData();
    fd.append("file", audio, audio.type.includes("wav") ? "speech.wav" : audio.type.includes("ogg") ? "speech.ogg" : "speech.webm");
    const r = await fetch(CORE_URL + "/api/voice/stt", { method: "POST", headers: { "x-atlas-client": "1" }, body: fd });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `STT failed (${r.status})`);
    return (await r.json()).text as string;
  },
  events(onEvent: (e: { type: string; run_id?: string; status?: string; text?: string; turn?: number }) => void): () => void {
    const es = new EventSource(CORE_URL + "/api/events");
    es.onmessage = (m) => {
      try {
        onEvent(JSON.parse(m.data));
      } catch {
        /* ignore */
      }
    };
    return () => es.close();
  },
};

export function greeting(d = new Date()): string {
  const h = d.getHours();
  if (h < 5) return "Good night";
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

export const ACTIVE_STATUSES: RunStatus[] = ["queued", "planning", "running", "verifying"];
