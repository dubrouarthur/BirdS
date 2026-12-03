// A page older than the deployment: the pure parts, without the DOM. The page's own version is the
// one its URLs carry (/static/v/<version>/…, birds/web/assets.py); the server's comes with /api/health (« version »)
// and every chat response (X-Bird-Version). When they differ, the page reloads itself at a safe moment, once per
// version (a sessionStorage guard: never a loop), or says it in one line above the message box.

export const UPDATE_STRINGS = {
  fr: {
    line: "Nouvelle version de Bird disponible",
    reload: "Recharger",
    dismiss: "Plus tard",
    need: "Cet élément demande la nouvelle version de Bird",
  },
  en: {
    line: "A new version of Bird is available",
    reload: "Reload",
    dismiss: "Later",
    need: "This item needs the new version of Bird",
  },
};

const VERSION = /^[0-9a-f]{12}$/;
const GUARD = "bird.reloadedFor"; // the version this tab already reloaded for (sessionStorage)

/** The version a module's URL carries (import.meta.url), or null: a page not served under /static/v/ never checks. */
export function bakedVersion(url) {
  const m = /\/static\/v\/([0-9a-f]{12})\//.exec(String(url || ""));
  return m ? m[1] : null;
}

/** The server runs another version than the page: both known and well formed, and different. */
export function isStale(baked, seen) {
  return VERSION.test(String(baked || "")) && VERSION.test(String(seen || "")) && baked !== seen;
}

/** This tab has not reloaded for `ver` yet (storage blocked: never reload on our own, a loop could not be stopped). */
export function mayReload(storage, ver) {
  try {
    return storage.getItem(GUARD) !== ver;
  } catch {
    return false;
  }
}

/** Remember the reload for `ver` before doing it; false when it cannot be remembered (then no automatic reload). */
export function markReload(storage, ver) {
  try {
    storage.setItem(GUARD, ver);
    return storage.getItem(GUARD) === ver;
  } catch {
    return false;
  }
}

/**
 * Nothing is lost by reloading now: no answer streaming, no message box text that only lives in memory (a saved
 * conversation's draft is kept by the page; a new or temporary chat's is not), no temporary chat with turns (it is
 * never written to this browser), no question being edited, no dialog open.
 */
export function safeToReload(s) {
  if (!s || s.busy || s.editing || s.dialog) return false;
  if (s.temp && s.turns > 0) return false;
  if (String(s.text || "").trim() && !s.draftKept) return false;
  if (s.files > 0) return false; // attachments picked and not sent
  return true;
}

/** The widget types of a list that this page cannot draw (`known`: the renderers it has). */
export function unknownTypes(list, known) {
  const out = [];
  for (const w of Array.isArray(list) ? list : [])
    if (w && typeof w.type === "string" && !known.has(w.type) && !out.includes(w.type)) out.push(w.type);
  return out;
}
