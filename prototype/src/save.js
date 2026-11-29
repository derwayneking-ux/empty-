// Versioned saves (CLAUDE.md M1 step 7). Old saves migrate or are refused with a
// clear message — never loaded half-broken.
export const SAVE_VERSION = 2;
const KEY = 'kg_afterdark_proto_save';

export function migrate(raw) {
  if (!raw || typeof raw !== 'object') return { ok: false, reason: 'Not a save file.' };
  const v = raw.version ?? raw.v;
  if (v === SAVE_VERSION) return { ok: true, data: raw };
  if (v === 1) {
    // v1 (earliest test format) stored only position, yaw and door flags.
    return { ok: true, migratedFrom: 1, data: {
      version: 2, savedAt: raw.savedAt || null,
      player: { pos: [raw.px, raw.py || 0, raw.pz], yaw: raw.yaw || 0, pitch: 0, crouch: false, stamina: 7, flashlight: true, holding: null, view: 'third', hiddenIn: null },
      world: { doors: raw.doors || {}, power: false, noteRead: false, bottles: null, barrels: null },
      objective: raw.objective || 'find_power', stalker: null,
    } };
  }
  if (typeof v === 'number' && v > SAVE_VERSION) return { ok: false, reason: `This save is from a newer build (format v${v}). This build reads up to v${SAVE_VERSION}.` };
  return { ok: false, reason: `Unknown save format (${v === undefined ? 'no version' : 'v' + v}). It cannot be loaded.` };
}

const mem = { slot: null };
export function writeSave(obj) {
  const text = JSON.stringify(obj);
  // validate before replacing the old save, so a bad write never destroys a good one
  JSON.parse(text);
  try { localStorage.setItem(KEY + '_tmp', text); localStorage.setItem(KEY, text); localStorage.removeItem(KEY + '_tmp'); }
  catch { /* storage blocked (private window): keep in memory for this session */ }
  mem.slot = text;
  return text.length;
}
export function readSave() {
  let text = null;
  try { text = localStorage.getItem(KEY); } catch { /* blocked */ }
  if (!text) text = mem.slot;
  if (!text) return null;
  try { return JSON.parse(text); } catch { return { version: -1 }; }
}
export function hasSave() { return !!readSave(); }
