// The modules the empty chat does not need, loaded on first need (docs/UX.md, lot 3, SYS-03): the canvas and its
// editors, the rich widgets (finance, open data, calendar, data kit), the charts and the document editor, with their
// style sheets. The page asks for them as soon as it is idle, and earlier when a conversation, an answer or a click
// needs one; whoever renders without them gets `null` from `mods.x` and is called again once they are here.

export const mods = {}; // { canvas, widgets, chart, editor } once loaded

let loading = null;
const waiting = new Set();
const first = []; // set-up calls (lazy.init), run before anyone else uses the modules

function sheet(name) {
  const href = new URL(`./${name}`, import.meta.url).href; // versioned like this file (birds/web/assets.py)
  if (
    typeof document === "undefined" ||
    document.querySelector(`link[href="${href}"]`)
  )
    return Promise.resolve();
  return new Promise((done) => {
    const link = Object.assign(document.createElement("link"), {
      rel: "stylesheet",
      href,
    });
    link.onload = link.onerror = () => done();
    document.head.append(link);
  });
}

/** Load everything once; resolves with `mods`. */
export function load() {
  loading ||= Promise.all([
    import("./canvas.js"),
    import("./widgets.js"),
    import("./chart.js"),
    import("./editor.js"),
    sheet("canvas.css"),
    sheet("finance.css"),
  ]).then(([canvas, widgets, chart, editor]) => {
    Object.assign(mods, { canvas, widgets, chart, editor });
    for (const call of first) call(mods);
    const calls = [...waiting];
    waiting.clear();
    for (const call of calls) call(mods);
    return mods;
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
  load();
  return undefined;
}

/** Ask for them when the page is idle: the first answer or the canvas never waits. */
export function soon() {
  if (typeof window === "undefined") return;
  const go = () => load().catch(() => {});
  if ("requestIdleCallback" in window)
    window.requestIdleCallback(go, { timeout: 2500 });
  else setTimeout(go, 1200);
}
