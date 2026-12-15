// /api/health and X-Bird-Version announce a deployment. Reload once when safe (update-data.js),
// otherwise offer a manual reload above the composer. Only the page's own server counts.
import { $, h, state } from "./core.js";
import * as U from "./update-data.js";

export const BAKED = U.bakedVersion(import.meta.url);
const RESEND = "bird.resend"; // a message to send once the reloaded page is ready (sessionStorage)

const words = (key) => (U.UPDATE_STRINGS[state.prefs.lang === "en" ? "en" : "fr"] || U.UPDATE_STRINGS.fr)[key];
const session = () => {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
};

let hooks = { snapshot: () => null, beforeReload: () => {}, redraw: () => {}, grew: () => {} };
let dismissed = "";

/** app.js: `snapshot()` what a reload would lose (update-data.js safeToReload), `beforeReload()` keeps the draft. */
export function setUpdateHooks(next) {
  hooks = { ...hooks, ...next };
}

/** A version seen from this page's own server: a newer one marks the page stale and offers the line; `now`: a safe
 * moment already (the tab just seen again), reload at once if nothing is lost. Seen with an answer, never: the person
 * is reading it (the next send, or the tab seen again, reloads). */
export function seen(ver, now = false) {
  if (!U.isStale(BAKED, ver)) return false;
  const first = state.stale !== ver;
  state.stale = ver;
  if (now && !document.hidden && moment()) return true;
  offer();
  // Measure the visible controls before the redraw temporarily removes lazy workbook cards.
  if (first) hooks.redraw();
  return true;
}

function reload() {
  try {
    hooks.beforeReload();
  } finally {
    window.location.reload();
  }
}

// An automatic reload would close the canvas and send a reference instead of the edit target.
const canReload = (snap) => $("canvas")?.hidden !== false && U.safeToReload(snap);

/** A safe moment (the tab seen again, the page idle): reload once. */
export function moment() {
  const ver = state.stale;
  const store = session();
  if (!ver || !store || !canReload(hooks.snapshot())) return false;
  if (!U.mayReload(store, ver) || !U.markReload(store, ver, BAKED)) return false;
  reload();
  return true;
}

/** A message about to go from a stale page: reload first, then send it (true: the page reloads, keep nothing). */
export function beforeSend(text, convId) {
  const ver = state.stale;
  const store = session();
  if (!ver || !store) return false;
  const snap = { ...(hooks.snapshot() || {}), text: "" }; // the message itself goes through the reload
  if (!canReload(snap) || !U.mayReload(store, ver)) return false;
  try {
    store.setItem(RESEND, JSON.stringify({ text: String(text).slice(0, 24000), conv: convId || "", at: Date.now() }));
  } catch {
    return false;
  }
  if (!U.markReload(store, ver, BAKED)) {
    store.removeItem(RESEND);
    return false;
  }
  reload();
  return true;
}

/** « Recharger » (the line, a card waiting for the new version): asked by the person, always done. */
export function reloadNow() {
  // asked while an answer streams: it ends first (its turn is saved), then the page reloads
  if (hooks.snapshot()?.busy) {
    window.clearTimeout(reloadNow.wait);
    reloadNow.wait = window.setTimeout(reloadNow, 500);
    return;
  }
  const store = session();
  if (store && state.stale) U.markReload(store, state.stale, BAKED);
  reload();
}

/** The line above the message box: shown while the page is stale, never twice, gone once dismissed. */
export function offer() {
  if (!state.stale || dismissed === state.stale) return;
  const form = $("composer");
  if (!form || $("update-line")) return;
  const line = h(
    "p",
    { id: "update-line", class: "update-line", role: "status" },
    h("span", { class: "update-msg" }, words("line"), " ", act()),
    h(
      "button",
      {
        class: "btn btn-quiet btn-icon update-close",
        type: "button",
        "aria-label": words("dismiss"),
        title: words("dismiss"),
        onclick: () => {
          dismissed = state.stale;
          line.remove();
          $("composer-input")?.focus();
        },
      },
      closeGlyph(),
    ),
  );
  const sc = $("scroll");
  const bottom = sc?.getBoundingClientRect().bottom;
  const top = sc?.scrollTop;
  form.before(line);
  hooks.grew();
  // When reading an earlier answer, keep its visible actions clear of the taller dock.
  const edge = sc?.getBoundingClientRect().bottom;
  if (edge < bottom && sc.scrollTop === top) {
    for (const el of sc.querySelectorAll("button,summary,a[href],input,select,[role=button]")) {
      const r = el.getBoundingClientRect();
      if (r.height && r.bottom > edge && r.bottom <= bottom + 1) {
        sc.scrollTop += bottom - edge;
        break;
      }
    }
  }
}

/** « · Recharger », kept together on one line (a phone wraps before it, never between the dot and the word). */
function act() {
  return h(
    "span",
    { class: "update-act" },
    h("span", { class: "update-sep", "aria-hidden": "true", text: "·" }),
    " ",
    h("button", { class: "link update-reload", type: "button", text: words("reload"), onclick: reloadNow }),
  );
}

function closeGlyph() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M6 6l8 8M14 6l-8 8");
  svg.append(path);
  return svg;
}

/** Under a turn whose card or step needs the new version: one calm line, « Recharger » next to it. */
export function needNote() {
  return h("p", { class: "update-need", role: "note" }, words("need"), " ", act());
}

/** The message a reload carried (beforeSend), once: `send` when the same conversation is open again in time; else
 * only its text, for the message box (never lost: the person sends it again); null when there is none. */
export function takeResend(convId) {
  const store = session();
  if (!store) return null;
  let item = null;
  try {
    item = JSON.parse(store.getItem(RESEND) || "null");
    store.removeItem(RESEND);
  } catch {
    return null;
  }
  if (!item || typeof item.text !== "string" || !item.text.trim()) return null;
  const send = Date.now() - Number(item.at || 0) <= 120000 && (item.conv || "") === (convId || "");
  return { text: item.text, send };
}
