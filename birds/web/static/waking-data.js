// The waiting sheet's pure logic (waking.js draws it; tests/js/waking.test.mjs): an honest progress curve and the
// small state machine of the sheet (closed, open, ready). No DOM here.

/** A typical start of the hosted model's machine, in seconds: the owner's estimate (09/12/2026: ten minutes, the
 *  time a machine takes to be allotted, to load the model and to answer), not a per-start measurement. The bar
 *  reaches ~85 % at this mark, then keeps creeping, never to 100 %; the sheet says « about ten minutes » and how
 *  long is left as an estimate, and offers a reminder so nobody has to watch it. */
export const WAKE_TYPICAL_S = 600;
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

export const WAKE_FIRST_POLL_MS = 1000; // the sheet's first look at the health, then every WAKE_POLL_MS

/**
 * What a health answer means for the open sheet: « ready » (say « Prêt », the message goes), « close » (the model is
 * down: the page's paused or opening card takes over, the sheet goes), « wait » (still starting, or not known yet).
 */
export function wakeHealth(health) {
  const ms = health?.model_state;
  if (ms === "ready") return "ready";
  if (ms === "down") return "close";
  return "wait";
}

/** When the current start began (ms), from the server's `waking_since` (Unix s): never in the future, never older
 *  than an hour (a stale value or another clock), else 0 (the page counts from its own first sighting). */
export function wakeSince(health, now = Date.now()) {
  const at = Number(health?.waking_since) * 1000;
  if (!Number.isFinite(at) || at <= 0) return 0;
  if (at > now) return now;
  return now - at > 3600_000 ? 0 : at;
}

/**
 * The game's record, kept the moment a run beats it: a sheet closed mid-run (« Prêt », « Fermer », Échap) never
 * loses it. `read()` / `write(n)` reach the storage. start() at each new run; score(n) on every point; over(n) says
 * whether the run set a new record (beating an earlier one, not the very first score).
 */
export function bestKeeper(read, write) {
  let best = Math.max(0, Number(read()) || 0);
  let before = best;
  const score = (n) => {
    if (n > best) {
      best = n;
      write(n);
    }
    return best;
  };
  return {
    start() {
      before = best = Math.max(best, Number(read()) || 0);
    },
    score,
    over(n) {
      score(n);
      return n > before && before > 0;
    },
    get best() {
      return best;
    },
  };
}

/**
 * The little game is a choice: « Masquer le jeu » hides it for good in this browser (Bird's prefs, `wakeGame: "off"`),
 * « Jouer en attendant » brings it back. Shown by default (it is the sheet's small delight and it loads only with the
 * sheet), but quiet: it never moves until asked, and the wake-up progress stays above it.
 */
export const gameShown = (prefs) => prefs?.wakeGame !== "off";
/** The prefs after « Masquer le jeu » (on = false) or « Jouer en attendant » (on = true); the rest kept as is. */
export function withGame(prefs, on) {
  const next = { ...(prefs || {}) };
  if (on) delete next.wakeGame;
  else next.wakeGame = "off";
  return next;
}

/**
 * The wait's key: one start of the machine (the server's `waking_since`, else this page's own sighting), never a
 * turn. A sheet the person closed stays closed for the whole start, whatever is sent meanwhile; « Prêt » ends it.
 */
export function wakeEpisode(health) {
  const since = Math.floor(Number(health?.waking_since) || 0);
  return since > 0 ? `start:${since}` : "start:page";
}

/** Elapsed time as the bar shows it: « 42 s », then « 3 min 05 s ». */
export function wakeClock(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}

/** Whole minutes left of a typical start (at least 1), or 0 once the start is longer than usual: an estimate. */
export function wakeLeftMin(elapsedS, typicalS = WAKE_TYPICAL_S) {
  const left = typicalS - Math.max(0, Number(elapsedS) || 0);
  return left <= 0 ? 0 : Math.max(1, Math.ceil(left / 60));
}

/**
 * The reminder (« Me rappeler quand Bird est prêt »): what the button can do in this browser.
 * "off": no notifications here (the tab title still says when Bird is ready); "ask": offer it; "on": armed;
 * "denied": the browser refuses notifications for this site.
 */
export function remindState(permission, armed) {
  if (permission == null) return "off";
  if (permission === "denied") return "denied";
  return armed && permission === "granted" ? "on" : "ask";
}
