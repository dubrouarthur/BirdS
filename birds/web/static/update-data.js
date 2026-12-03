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

// The versions this tab has reloaded from or for (sessionStorage, a JSON list; an older page wrote one version as
// text). A rollout where instances answer with the old and the new version in turn (A, B, A…) can never make a tab
// reload back and forth: once A → B has been done, neither A nor B reloads it again on its own; a later deployment C
// still does. At most MAX_AUTO reloads per tab, whatever happens.
const MAX_AUTO = 3;
function reloaded(storage) {
  const raw = storage.getItem(GUARD);
  if (!raw) return [];
  try {
    const list = JSON.parse(raw);
    if (Array.isArray(list)) return list.filter((v) => VERSION.test(String(v)));
  } catch {
    /* an older page's single version */
  }
  return VERSION.test(raw) ? [raw] : [];
}

/** This tab may reload on its own for `ver`: never reloaded from or for it, under the cap (storage blocked: never, a
 * loop could not be stopped). */
export function mayReload(storage, ver) {
  try {
    const list = reloaded(storage);
    return !list.includes(ver) && list.length < MAX_AUTO * 2;
  } catch {
    return false;
  }
}

/** Remember the reload from `baked` for `ver` before doing it; false when it cannot be remembered (then no
 * automatic reload). */
export function markReload(storage, ver, baked = "") {
  try {
    const list = reloaded(storage);
    for (const v of [baked, ver]) if (VERSION.test(String(v || "")) && !list.includes(v)) list.push(v);
    const text = JSON.stringify(list);
    storage.setItem(GUARD, text);
    return storage.getItem(GUARD) === text;
  } catch {
    return false;
  }
}

/**
 * Nothing is lost by reloading now: no answer streaming, no message box text that only lives in memory (a saved
 * conversation's draft is kept by the page; a new or temporary chat's is not), no temporary chat (it is never written
 * to this browser, and a reload would not reopen it), no question being edited, no dialog open, the chat on screen.
 */
export function safeToReload(s) {
  if (!s || s.busy || s.editing || s.dialog) return false;
  // another page than the chat (settings, the studio's editor…): the person is busy there
  if (s.view && s.view !== "chat") return false;
  // a temporary chat, even empty: a reload would open an ordinary one, and a message sent then would be saved
  if (s.temp) return false;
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
