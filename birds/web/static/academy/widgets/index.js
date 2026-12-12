// Bird Academy widget registry (docs/ACADEMY.md § 5). One line per key: a course block { "kind": "widget", "key": … }
// names one of these keys (birds/web/academy_content.py reads them from this file). Each module exports
// mount(el, key, props, ctx) and its pure functions (tests/js/academy-widgets.test.mjs).
export const REGISTRY = {
  "sort-cards": () => import("./choice.js"),
  "flip-true-false": () => import("./choice.js"),
  "who-does-what": () => import("./choice.js"),
  "mode-picker": () => import("./choice.js"),
  "rights": () => import("./choice.js"),
  "right-size": () => import("./choice.js"),
  "risk-sorter": () => import("./choice.js"),
  "match": () => import("./choice.js"),
  "reason-steps": () => import("./order.js"),
  "workflow": () => import("./order.js"),
  "flag-claims": () => import("./spot.js"),
  "spot-hallucination": () => import("./spot.js"),
  "hidden-instruction": () => import("./spot.js"),
  "bug-hunt": () => import("./spot.js"),
  "deepfake-clues": () => import("./spot.js"),
  "timeline": () => import("./reveal.js"),
  "tiles": () => import("./reveal.js"),
  "values-rose": () => import("./reveal.js"),
  "balance-sheet": () => import("./reveal.js"),
  "task-split": () => import("./reveal.js"),
  "dilemma": () => import("./dilemma.js"),
  "pledge": () => import("./dilemma.js"),
  "classifier": () => import("./ml.js"),
  "neural-toy": () => import("./ml.js"),
  "tokenizer": () => import("./ml.js"),
  "next-word": () => import("./ml.js"),
  "context-bucket": () => import("./ml.js"),
  "size-slider": () => import("./ml.js"),
  "bias-sort": () => import("./ml.js"),
  "calibration": () => import("./ml.js"),
  "dc-bars": () => import("./energy.js"),
  "multiplier": () => import("./energy.js"),
  "energy-calc": () => import("./energy.js"),
  "water-explorer": () => import("./energy.js"),
  "grid-switch": () => import("./energy.js"),
  "giant-vs-bird": () => import("./energy.js"),
  "energy-map": () => import("./energy.js"),
  "prompt-builder": () => import("./work.js"),
  "versions": () => import("./work.js"),
  "framing": () => import("./work.js"),
  "roi-calc": () => import("./work.js"),
};

/** Mount the widget `key` in `el`; false when the key is unknown or its module fails to load. */
export async function mountWidget(el, key, props, ctx) {
  const load = REGISTRY[key];
  if (!load) return false;
  try {
    const mod = await load();
    mod.mount(el, key, props || {}, ctx);
    return true;
  } catch (err) {
    console.error("academy widget", key, err);
    return false;
  }
}
