// The modules the empty chat does not need, loaded on first need (docs/UX.md, lot 3, SYS-03): the canvas and its
// editors, the rich widgets (finance, open data, calendar, data kit), the charts and the document editor, with their
// style sheets. The page asks for them as soon as it is idle, and earlier when a conversation, an answer or a click
// needs one; whoever renders without them gets `null` from `mods.x` and is called again once they are here.

export const mods = {}; // { canvas, widgets, chart, editor } once loaded

let loading = null;
const waiting = new Set();
const first = []; // set-up calls (lazy.init), run before anyone else uses the modules
let failed = () => {}; // told once per failed load (lazy.onFail): offline, or a deployment that replaced the files

/** `fn(error)` when a load fails; the next `load()` tries again. */
export function onFail(fn) {
  failed = fn;
}

const pendingSheets = new Map();

/** Share pending styles. A stalled style must not block sending a turn. Late styles still apply. */
export function sheet(name, timeout = 2500) {
  if (!globalThis.document?.head || !document.querySelector) return Promise.resolve();
  const href = new URL(`./${name}`, import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (pendingSheets.has(href)) return pendingSheets.get(href);
  if (document.querySelector(`link[href="${href}"]`)) return Promise.resolve();
  const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href });
  const ready = new Promise(resolve => {
    const timer = timeout && setTimeout(resolve, timeout);
    link.onload = () => { if (timer) clearTimeout(timer); resolve(); };
    link.onerror = () => { link.remove(); link.onload(); };
  }).finally(() => pendingSheets.delete(href));
  pendingSheets.set(href, ready);
  document.head.append(link);
  return ready;
}

/** Load everything once; resolves with `mods`. `quiet`: a failure is not told (the idle preload). */
export function load(quiet = false) {
  loading ||= Promise.all([
    import("./canvas.js"),
    import("./widgets.js"),
    import("./chart.js"),
    import("./editor.js"),
    sheet("canvas.css"),
    sheet("finance.css"),
    sheet("plot.css"),
    sheet("draw.css"),
    sheet("diagram.css"),
    sheet("qr.css"),
    sheet("route.css"),
    sheet("identifier.css"),
    sheet("water.css"),
    sheet("ledger.css"),
    sheet("energy.css"),
    sheet("air.css"),
    sheet("risks.css"),
    sheet("dpe.css"),
    sheet("medicine.css"),
    sheet("fuel.css"),
    sheet("schools.css"),
    sheet("demarche.css"),
    sheet("recipe.css"),
    sheet("knowledge.css"), // « Bases de connaissances »: the card under an answer, the chips, the viewer
    sheet("terminal.css"),
    sheet("brief.css"),
    sheet("projectspace.css"), // a full project space's card (projectspace.js)
  ]).then(([canvas, widgets, chart, editor]) => {
    Object.assign(mods, { canvas, widgets, chart, editor });
    for (const call of first) call(mods);
    const calls = [...waiting];
    waiting.clear();
    for (const call of calls) call(mods);
    return mods;
  }, (err) => {
    loading = null; // a failed import is not kept: the next need asks again
    if (!quiet) failed(err);
    throw err;
  });
  return loading;
}

export const ready = () => !!mods.canvas;

/** `fn(mods)` once loaded, before any `whenReady` call: the canvas's own set-up. */
export function init(fn) {
  if (ready()) fn(mods);
  else first.push(fn);
}

/** Call `fn(mods)` now when loaded, or once (deduplicated by identity) when they arrive. */
export function whenReady(fn) {
  if (ready()) return fn(mods);
  waiting.add(fn);
  load().catch(() => {}); // told through onFail; the waiting calls run at the next successful load
  return undefined;
}

/** Call `fn(mods)` now when loaded, or once (deduplicated by identity) when they arrive, without asking for them. */
export function whenLoaded(fn) {
  if (ready()) return fn(mods);
  waiting.add(fn);
  return undefined;
}

/** A connection the person pays for, or a slow one (Save-Data, 2G): nothing is downloaded ahead of need; `load()`
 * still runs on first use, so nothing is missing (audit 4: 112 requests, 1 MB on an idle empty chat). */
export function thrifty(nav = globalThis.navigator) {
  const c = nav?.connection;
  return !!c && (c.saveData === true || /(^|-)2g$/.test(String(c.effectiveType || "")));
}

/** Ask for them when the page is idle: the first answer or the canvas never waits. */
export function soon() {
  if (typeof window === "undefined" || thrifty()) return;
  const go = () => load(true).catch(() => {});
  if ("requestIdleCallback" in window)
    window.requestIdleCallback(go, { timeout: 2500 });
  else setTimeout(go, 1200);
}
