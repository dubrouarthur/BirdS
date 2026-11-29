// « Mon ordinateur · bêta », the logic without the DOM (tests/js/folders.test.mjs): when the folders panel and its
// chip exist, how the page calls Bird local's /api/local/folders, what the chip says. folders.js draws them.
//
// Only Bird local has folders: the hosted chat on its own shows nothing and never calls this API (the routing of
// local.js sends /api/* to the person's machine in « Bird local » mode; the page served by Bird local calls itself).

export const FOLDERS_API = "/api/local/folders";

/** The panel and the chip exist only when the chat is linked to Bird local, or on the page Bird local serves. */
export const foldersShown = ({ mode, onLocal } = {}) =>
  mode === "local" || !!onLocal;

/** « 2 dossiers » / « 1 dossier » / nothing: the chip above the message box. */
export function chipKey(n) {
  if (!n) return null;
  return n === 1 ? "local.fold.chip.one" : "local.fold.chip";
}

/** The chip counts the folders Bird can read now (one gone from the disk is not counted). */
export const usableCount = (data) =>
  (data?.folders || []).filter((f) => f && f.available !== false).length;

/** The field's example follows the machine Bird local runs on (a Windows path under WSL). */
export function examplePath(data) {
  if (data?.example) return String(data.example);
  return data?.system === "wsl" || data?.system === "windows"
    ? "C:\\Users\\vous\\Documents"
    : "~/Documents";
}

/**
 * One call to the folders API. → {ok: true, data} | {ok: false, status: "refused", code, message} |
 * {ok: false, status: "unsupported"} (a Bird local without folders, the hosted server) | {ok: false, status: "down"}.
 * The message of a refusal comes from Bird local, in the page's language; never thrown.
 */
export async function callFolders(
  fetchFn,
  method = "GET",
  path = null,
  lang = "fr",
) {
  const init = { method, headers: { "X-Bird-Lang": lang } };
  if (method !== "GET") {
    init.headers["Content-Type"] = "application/json"; // a JSON call: Bird local refuses a plain form post
    init.body = JSON.stringify({ path: String(path || "") });
  }
  let r;
  try {
    r = await fetchFn(FOLDERS_API, init);
  } catch {
    return { ok: false, status: "down" };
  }
  let body = null;
  try {
    body = await r.json();
  } catch {
    body = null;
  }
  if (r.ok && body && Array.isArray(body.folders))
    return { ok: true, data: body };
  const d = body?.detail;
  if (
    (r.status === 400 || (r.status === 404 && d?.code === "not_found")) &&
    d?.code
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
