// « Équipe d'agents » preference, per browser (Réglages): « auto » (default), « on » or « off », kept like every other
// setting (SET-04: « on » used to last one session, and was silently lost in a new tab). A stored « on » from the old
// composer selector (which forced the team on every request without anyone choosing it in Settings) is migrated
// once to « auto »; a choice made since is kept.
export const AGENT_MODES = ["auto", "on", "off"];
const KEY = "bird.agent";
const SESSION_KEY = "bird.agent.session"; // the old « on for this session »: read once, then moved to KEY
const MIGRATED = "bird.agent.v"; // "2": the old « on » was migrated

function safe(fn, fallback = null) {
  try {
    return fn();
  } catch {
    return fallback; // private mode, blocked storage: the default applies
  }
}

/** The agent team setting for this page, from ``local`` (localStorage) and ``session`` (sessionStorage). */
export function loadAgentMode(local, session) {
  if (safe(() => local?.getItem(MIGRATED)) !== "2") {
    if (safe(() => local?.getItem(KEY)) === "on")
      safe(() => local.setItem(KEY, "auto"));
    safe(() => local?.setItem(MIGRATED, "2"));
  }
  if (safe(() => session?.getItem(SESSION_KEY)) === "on") {
    safe(() => local?.setItem(KEY, "on")); // chosen in Settings in this session: now kept for the browser
    safe(() => session.removeItem(SESSION_KEY));
  }
  const kept = safe(() => local?.getItem(KEY));
  return AGENT_MODES.includes(kept) ? kept : "auto";
}

/** Keep the choice made in Settings for this browser. */
export function saveAgentMode(mode, local, session) {
  const v = AGENT_MODES.includes(mode) ? mode : "auto";
  safe(() => session?.removeItem(SESSION_KEY));
  safe(() => local?.setItem(KEY, v));
  return v;
}
