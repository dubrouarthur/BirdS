// The version history of one canvas deliverable (pure: no DOM, tested in tests/js/canvas-history.test.mjs).
//
// Every change is a version, but a run of small manual gestures is one step: three theme clicks, twenty ↑/↓, a
// title typed in three goes within COALESCE_MS replace the newest manual version of the same kind instead of
// piling up. Bird's own versions (bird: true) are never replaced and never evicted, so shuffling slides by hand
// can never push Bird's work out of the history; v1 is always kept. A version already sent with a message (``fresh``
// cleared by canvas.js payload) is never merged into: Bird saw « v5 », so « reviens à la v5 » must find that very v5.

export const MAX_VERSIONS = 24;
export const COALESCE_MS = 30_000;

/**
 * Adds ``doc`` as the newest version of ``a`` ({versions, cur, draft}). ``kind``: what a manual edit did (« theme »,
 * « move », « text:b3 »…), null for an edit that must stay its own step (a delete, Bird's turn). Returns the version
 * and whether it merged into the previous one. A manual version keeps ``prev``, the version it started from, for
 * « Annuler ».
 */
export function addVersion(a, doc, label, { changes = null, kind = null, manual = false, now = Date.now() } = {}) {
  const last = a.versions.at(-1);
  const merge =
    kind &&
    last &&
    !last.bird &&
    last.kind === kind &&
    a.versions.length > 1 &&
    a.cur === a.versions.length - 1 &&
    a.fresh === true && // not sent yet: a version Bird was given (canvas.js payload) never changes under it
    now - (last.at || 0) < COALESCE_MS;
  let v;
  if (merge) {
    v = last;
    v.doc = doc;
    v.label = String(label || "").slice(0, 80);
    v.at = now;
    if (Array.isArray(changes)) v.changes = changes.slice(0, 12);
  } else {
    v = {
      n: (last?.n || 0) + 1,
      doc,
      label: String(label || "").slice(0, 80),
      at: now,
      ...(Array.isArray(changes) ? { changes: changes.slice(0, 12) } : {}),
      ...(kind ? { kind } : {}),
      ...(manual && last ? { prev: last.n } : {}),
    };
    a.versions.push(v);
    evict(a.versions);
  }
  a.cur = a.versions.length - 1;
  a.draft = null;
  a.fresh = true; // the next message carries it even if the panel is closed (« plus court » right after)
  return { v, merged: !!merge };
}

/** Over ``max`` versions: the oldest manual one goes first (never v1, never the newest, never one of Bird's). */
export function evict(list, max = MAX_VERSIONS) {
  while (list.length > max) {
    let i = list.findIndex((v, k) => k > 0 && k < list.length - 1 && !v.bird);
    if (i < 0) i = 1;
    list.splice(i, 1);
  }
}

/** « Annuler » is still possible: version ``v`` is the newest and was not touched since (``at`` unchanged). */
export const canUndo = (a, v, at) => !!v && a.versions.at(-1) === v && v.at === at && Number.isInteger(v.prev);
