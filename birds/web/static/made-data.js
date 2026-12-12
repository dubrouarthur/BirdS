// The files Bird delivered earlier in a conversation, sent back with the next message (birds/web/made.py): a document
// it made, a figure a run drew on its remote computer, a converted file. The page already holds them (the download
// cards of the answers, as base64); a later turn can then work on them (« convertis-le en PDF », « ajoute cette
// figure au document ») without the person attaching anything again. Pure rules, no DOM (tests/js/made.test.mjs).
// The server trusts nothing of this beyond « a file of this conversation »: names, types, sizes and count are
// checked again there, and the content is data.

export const MADE_MAX = 8; // files sent back with one message
export const MADE_SUFFIX = /\.(?:docx|pptx|xlsx|xlsm|pdf|png|jpe?g|webp|gif|csv|tsv|json|txt|md|zip)$/i;
const B64 = /^[A-Za-z0-9+/=]+$/;

/**
 * The files of earlier answers to send back: the newest first, one per name (its newest copy), within `budget`
 * base64 characters in all (a file that does not fit is left out, a smaller older one may still go). `stale(turn,
 * file)`: true for a file the canvas has moved on from (its deliverable was edited since): the canvas's current
 * version stands for it.
 */
export function madeFiles(turns, { budget = 0, stale = () => false, max = MADE_MAX, sent = () => [] } = {}) {
  const out = [];
  const seen = new Set();
  let left = Math.max(0, budget);
  const list = Array.isArray(turns) ? turns : [];
  for (let i = list.length - 1; i >= 0 && out.length < max; i -= 1) {
    const turn = list[i];
    if (turn && turn.role === "user" && !turn.hidden) {
      // the pictures the person sent with an earlier message, still held by this page (`sent`, in memory only):
      // « convertis l'image en PNG » one message later works on it, without a new upload (live 09/12/2026: Bird
      // answered it had no access to the file)
      for (const img of sent(turn) || []) {
        if (out.length >= max) break;
        const m = /^data:image\/(?:png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)$/.exec(String(img?.url || ""));
        const name = String(img?.name || "");
        if (!m || !MADE_SUFFIX.test(name) || seen.has(name)) continue;
        seen.add(name);
        if (m[1].length > left) continue;
        left -= m[1].length;
        out.push({ name: name.slice(0, 160), content: m[1], turn: Math.min(i, 9998) });
      }
      continue;
    }
    if (!turn || turn.role !== "assistant" || turn.hidden) continue;
    for (const f of Array.isArray(turn.files) ? turn.files : []) {
      if (out.length >= max) break;
      if (!f || typeof f.name !== "string" || typeof f.data !== "string" || !f.data) continue;
      if (!MADE_SUFFIX.test(f.name) || seen.has(f.name)) continue;
      seen.add(f.name); // an older file of the same name is never sent in place of the newer one
      if (f.data.length > left || !B64.test(f.data) || stale(turn, f)) continue;
      left -= f.data.length;
      out.push({ name: f.name.slice(0, 160), content: f.data, turn: Math.min(i, 9998) });
    }
  }
  return out;
}

/**
 * The message names a file format (« exporte en PDF », « un zip », « en JPG »): the pictures of the deliverable open
 * in the canvas travel with it, so the file built from it on the server holds them. This decides what accompanies
 * the message, never what Bird does with it.
 */
export const namesFormat = (text) => /\b(?:pdf|zip|jpe?g|png)\b/i.test(String(text || ""));

/** {media id: base64} of the pictures a document uses, within `budget` characters (the smallest first). */
export function mediaWithin(entries, budget) {
  const out = {};
  let left = Math.max(0, budget);
  const list = (Array.isArray(entries) ? entries : [])
    .filter((e) => e && /^[a-z]{1,2}\d{1,4}$/.test(e.id || "") && typeof e.data === "string" && B64.test(e.data))
    .sort((a, b) => a.data.length - b.data.length);
  for (const e of list.slice(0, 10)) {
    if (e.data.length > left || e.data.length > 700_000) continue;
    left -= e.data.length;
    out[e.id] = e.data;
  }
  return out;
}
