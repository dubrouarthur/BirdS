// The notepad's rules on the page (pure, tested with node: tests/js/notes.test.mjs). The same limits and the same
// path-safe names as birds/harness/tools/notes.py, which checks everything again: the page is never trusted.
// The notes live with the conversation (`conv.notes` = {name: text}) or, when the conversation belongs to a
// project, with the project (this browser: « bird.pnotes.<project id> »); a temporary chat has none.
export const MAX_NOTES = 8;
export const MAX_NOTE_CHARS = 8000;
export const MAX_TOTAL_CHARS = 24000;
const NAME = /^[a-z0-9][a-z0-9_-]{0,39}$/;

/** A path-safe name from anything: « Décisions du 11/12 » → « decisions-du-11-12 »; "" when nothing is left. */
export function safeName(raw) {
  const s = String(raw ?? "")
    .normalize("NFKD")
    .replace(/[^\x00-\x7f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\.(md|txt)$/, "")
    .replace(/[^a-z0-9_]+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "")
    .slice(0, 40)
    .replace(/[-_]+$/g, "");
  return NAME.test(s) ? s : "";
}

const cleanText = (raw) =>
  (typeof raw === "string" ? raw : "")
    .replace(/\r\n?/g, "\n")
    // eslint-disable-next-line no-control-regex
    .replace(/[\x00-\x08\x0b-\x1f\x7f]/g, "")
    .replace(/^\n+|\n+$/g, "")
    .slice(0, MAX_NOTE_CHARS)
    .trimEnd();

/** `{name: text}` from anything stored or received: safe names, capped texts, at most MAX_NOTES. */
export function cleanNotes(raw) {
  const out = {};
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
  let total = 0;
  for (const [k, v] of Object.entries(raw)) {
    const name = safeName(k);
    const text = cleanText(v);
    if (!name || !text || name in out) continue;
    if (Object.keys(out).length >= MAX_NOTES || total + text.length > MAX_TOTAL_CHARS) break;
    out[name] = text;
    total += text.length;
  }
  return out;
}

export const scopeOf = (conv) => (conv?.project ? "project" : "conversation");
export const projectKey = (id) => `bird.pnotes.${id}`;

/** The notes of a conversation (its project's when it has one). `store`: core.js store ({get, set}). */
export function readNotes(conv, store) {
  if (!conv) return {};
  if (conv.project) {
    try {
      return cleanNotes(JSON.parse(store.get(projectKey(conv.project)) || "{}"));
    } catch {
      return {};
    }
  }
  return cleanNotes(conv.notes);
}

/** Keep them (cleaned). Returns the notes kept. A project's go to its own key; a conversation's ride on `conv`
 * (the caller saves the conversation, which also seals and syncs them with it). */
export function writeNotes(conv, store, notes) {
  const clean = cleanNotes(notes);
  if (!conv) return clean;
  if (conv.project) store.set(projectKey(conv.project), Object.keys(clean).length ? JSON.stringify(clean) : null);
  else if (Object.keys(clean).length) conv.notes = clean;
  else delete conv.notes;
  return clean;
}

/** What /api/chat gets: `{notes: {scope, items}}`; nothing in a temporary chat (no notepad there). */
export function notesPayload(conv, store, temporary = false) {
  if (!conv || temporary) return {};
  return { notes: { scope: scopeOf(conv), items: readNotes(conv, store) } };
}

/** A `notes` event of the stream ({type, scope, notes}): the whole notepad after a change. False when malformed. */
export function applyNotesEvent(conv, store, event) {
  if (!conv || !event || typeof event.notes !== "object" || event.notes === null) return false;
  writeNotes(conv, store, event.notes);
  return true;
}

/** Why a note cannot be kept as typed in the panel: "" | "name" | "taken" | "empty" | "long" | "many" | "full". */
export function noteProblem(notes, name, text, was = "") {
  const n = safeName(name);
  if (!n) return "name";
  if (n !== was && n in notes) return "taken";
  if (!String(text || "").trim()) return "empty";
  if (String(text).length > MAX_NOTE_CHARS) return "long";
  if (!was && Object.keys(notes).length >= MAX_NOTES) return "many";
  const others = Object.entries(notes).reduce((sum, [k, v]) => sum + (k === was ? 0 : v.length), 0);
  if (others + String(text).length > MAX_TOTAL_CHARS) return "full";
  return "";
}
