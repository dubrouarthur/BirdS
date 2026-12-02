// The waiting sheet's pure logic (waking.js draws it; tests/js/waking.test.mjs): an honest progress curve and the
// small state machine of the sheet (closed, open, ready). No DOM here.

/** A typical start of the hosted model's machine, in seconds: an assumption, not a measurement (Hugging Face
 *  documents « a few minutes » for a scaled-to-zero endpoint, docs/DEPLOY_VERCEL.md; no wake time is recorded in
 *  docs/ yet). The bar reaches ~85 % at this mark, then keeps creeping, never to 100 %; the sheet says « usually one
 *  to a few minutes », never a countdown. Change it here once starts are measured. */
export const WAKE_TYPICAL_S = 120;
export const WAKE_CEIL = 0.97; // never full before the model actually answers
export const WAKE_POLL_MS = 5000; // the health is asked every 5 s while the sheet is open
export const READY_CLOSE_MS = 1400; // « Prêt » stays this long, then the sheet goes

/** Progress in [0, WAKE_CEIL): elapsed time against the typical start, eased (fast at first, then slower). */
export function wakeProgress(elapsedS, typicalS = WAKE_TYPICAL_S) {
  const t = Math.max(0, Number(elapsedS) || 0) / Math.max(1, typicalS);
  return WAKE_CEIL * (1 - Math.exp(-2 * t));
}

/** What the bar says: its percentage and whether the start takes longer than usual (never a false countdown). */
export function wakeBar(elapsedS, typicalS = WAKE_TYPICAL_S, ready = false) {
  if (ready) return { pct: 100, over: false, ready: true };
  const s = Math.max(0, Math.floor(Number(elapsedS) || 0));
  return { pct: Math.floor(wakeProgress(s, typicalS) * 100), over: s > typicalS, ready: false, seconds: s };
}

export const CLOSED = Object.freeze({ phase: "closed", key: null, since: 0, dismissed: null, queued: false });

/**
 * The sheet's states. Events:
 *  { type: "open", key, at, queued } a message waits for a starting model (key: its turn, or "visit");
 *  { type: "ready", at }             the model answers;
 *  { type: "close", user }           closed by the person (the message stays queued) or after « Prêt ».
 * A sheet the person closed does not come back for the same wait (same key); a new message opens it again.
 */
export function wakeReduce(s, ev) {
  s = s || CLOSED;
  switch (ev?.type) {
    case "open": {
      if (s.phase !== "closed") return { ...s, key: ev.key ?? s.key, queued: s.queued || !!ev.queued };
      if (ev.key != null && s.dismissed === ev.key) return s;
      return { phase: "open", key: ev.key ?? null, since: ev.since || ev.at || 0, dismissed: s.dismissed, queued: !!ev.queued };
    }
    case "ready":
      return s.phase === "open" ? { ...s, phase: "ready", readyAt: ev.at || 0 } : s;
    case "close":
      if (s.phase === "closed") return s;
      return { ...CLOSED, dismissed: ev.user && s.phase === "open" ? s.key : s.dismissed };
    default:
      return s;
  }
}
