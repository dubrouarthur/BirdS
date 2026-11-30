// « Mon ordinateur · bêta », the logic without the DOM (tests/js/folders.test.mjs): when the folders panel and its
// chip exist, how the page calls Bird local's /api/local/folders, what the chip and each line of the list say.
// folders.js draws them.
//
// Only Bird local has folders: the hosted chat on its own shows nothing and never calls this API (the routing of
// local.js sends /api/* to the person's machine in « Bird local » mode; the page served by Bird local calls itself).
// A folder is never added by a call alone: « Choisir un dossier… » opens the system's own chooser on the person's
// computer (POST /api/local/folders/pick), a shortcut or a typed path opens a native « Autoriser Bird à lire ce
// dossier ? » there (POST /api/local/folders). The page names folders by id, never by their real path.

export const FOLDERS_API = "/api/local/folders";
export const PICK_API = "/api/local/folders/pick";
export const UNDO_MS = 5000; // « Annuler » after « Retirer »: the folder leaves the list only then

/** The panel and the chip exist only when the chat is linked to Bird local, or on the page Bird local serves. */
export const foldersShown = ({ mode, onLocal } = {}) =>
  mode === "local" || !!onLocal;

/** « 2 dossiers » / « 1 dossier » / nothing: the chip above the message box. */
export function chipKey(n) {
  if (!n) return null;
  return n === 1 ? "local.fold.chip.one" : "local.fold.chip";
}

/**
 * Bird local says its file search exists (``search: true`` in its folders list). Until then the folders are only
 * prepared for the secure mode: the chip and the panel say « Bientôt », never that Bird reads them.
 */
export const searchReady = (data) => data?.search === true;

/** The folders shown: those not being removed (« Annuler » still possible). */
export const visibleFolders = (data, pending = null) =>
  (data?.folders || []).filter((f) => f && !(pending && pending.has(f.id)));

/** The chip counts the folders Bird can read now (one gone from the disk, or being removed, is not counted). */
export const usableCount = (data, pending = null) =>
  visibleFolders(data, pending).filter((f) => f.available !== false).length;

/** The typed path's placeholder follows the machine Bird local runs on (a Windows path under WSL). */
export function examplePath(data) {
  if (data?.example) return String(data.example);
  return data?.system === "wsl" || data?.system === "windows"
    ? "C:\\Users\\…\\Documents"
    : "~/Documents";
}

/** What the panel offers: the system's chooser, a confirmation window (or the terminal), or neither. */
export function offers(data) {
  const picker = data?.picker === true;
  const confirm =
    data?.confirm === "dialog" || data?.confirm === "terminal"
      ? data.confirm
      : null;
  return { picker, confirm, manual: !!confirm, none: !picker && !confirm };
}

/** « 128 fichiers », « plus de 2 000 fichiers », « vide »: {key, n} for t(), or null when not counted. */
export function filesText(files, lang = "fr") {
  if (!files || typeof files.n !== "number") return null;
  const n = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR").format(
    files.n,
  );
  if (files.more) return { key: "local.fold.files.more", n };
  if (files.n === 0) return { key: "local.fold.files.none", n };
  if (files.n === 1) return { key: "local.fold.files.one", n };
  return { key: "local.fold.files", n };
}

/**
 * One call to the folders API. ``payload``: {shortcut} or {path} for POST, {id} for DELETE; ``pick`` opens the
 * system's chooser. → {ok: true, data, added} | {ok: false, status: "cancelled" | "denied", data} (the person
 * closed the window or said no: nothing changed) | {ok: false, status: "refused", code, message} |
 * {ok: false, status: "unsupported"} (a Bird local without folders, the hosted server) | {ok: false, status: "down"}.
 * The message of a refusal comes from Bird local, in the page's language; never thrown.
 */
export async function callFolders(
  fetchFn,
  method = "GET",
  payload = null,
  lang = "fr",
  { pick = false, keepalive = false } = {},
) {
  const init = { method, headers: { "X-Bird-Lang": lang } };
  if (method !== "GET") {
    init.headers["Content-Type"] = "application/json"; // a JSON call: Bird local refuses a plain form post
    init.body = JSON.stringify(
      payload && typeof payload === "object" ? payload : {},
    );
  }
  if (keepalive) init.keepalive = true;
  let r;
  try {
    r = await fetchFn(pick ? PICK_API : FOLDERS_API, init);
  } catch {
    return { ok: false, status: "down" };
  }
  let body = null;
  try {
    body = await r.json();
  } catch {
    body = null;
  }
  if (r.ok && body && Array.isArray(body.folders)) {
    if (body.ok === false)
      return {
        ok: false,
        status: body.outcome === "denied" ? "denied" : "cancelled",
        data: body,
      };
    return { ok: true, data: body, added: body.added || null };
  }
  const d = body?.detail;
  if (
    d &&
    typeof d === "object" &&
    d.code &&
    [400, 404, 409, 503].includes(r.status)
  )
    return {
      ok: false,
      status: "refused",
      code: String(d.code),
      message: String(d.message || ""),
    };
  if (r.status === 404 || r.status === 405)
    return { ok: false, status: "unsupported" };
  return { ok: false, status: "down" };
}
