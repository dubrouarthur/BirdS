// Only metering runs on each answer. The receipt and footprint page share one on-demand renderer.
import { h, store } from "./core.js";
import * as F from "./footprint-data.js";

export const LEDGER_KEY = "bird.ledger"; // views.js owns it; read here only to seed the device totals once

// ------------------------------------------------------------------ device totals

/** This device's running totals; seeded once from the local ledger so earlier answers are not lost. */
export function deviceTotals() {
  const totals = F.readTotals(store);
  if (totals.since) return totals;
  const ledger = store
    .json(LEDGER_KEY, [])
    .filter((u) => u && typeof u.prompt_tokens === "number");
  if (!ledger.length) return totals;
  for (const u of ledger) F.recordTotals(store, u, u.ts || Date.now());
  return F.readTotals(store);
}

/** Hook of views.js ledgerAdd(): called once per finished answer, after the ledger holds it. */
export function recordFootprint(usage) {
  const totals = F.readTotals(store);
  if (!totals.since)
    deviceTotals(); // the seed already contains this answer
  else F.recordTotals(store, usage);
  // the answer is metered: delight.js lands the bird and sprouts the receipt's leaf
  document.dispatchEvent(new CustomEvent("bird:answer-metered", { detail: usage }));
}

let panel;
const loadPanel = () => import("./footprint-panel.js").then((m) => (panel = m));

/** Keep the basic receipt usable even when the optional figures cannot load. */
export function footprintAnswer(usage, conv, options) {
  if (!F.hasEnergy(usage)) return null;
  if (panel) return panel.footprintAnswer(usage, conv, options);
  const slot = h("span", { hidden: true });
  loadPanel()
    .then((m) => {
      if (slot.isConnected) slot.replaceWith(m.footprintAnswer(usage, conv, options) || "");
    })
    .catch(() => slot.remove());
  return slot;
}

/** The detailed totals are already visible. A new scope, conversation or language replaces
 * the first child, so an earlier load cannot put old figures back on the page. */
export function mountFootprintPage(body, options) {
  if (!body) return;
  if (panel) return panel.mountFootprintPage(body, options);
  const head = body.firstElementChild;
  loadPanel().then(
    (m) => {
      if (!body.isConnected || body.firstElementChild !== head) return;
      const active = document.activeElement;
      m.mountFootprintPage(body, options);
      if (head?.contains(active)) active.focus({ preventScroll: true });
    },
    () => {}, // The complete per-period ledger is the fallback.
  );
}

/**
 * green.js hook, loaded on first need: « Votre empreinte avec Bird » (drop, battery, saving, carte sobriété) after the
 * figures; with no answer yet, its drawing takes the place of the empty figures.
 */
export function greenSlot(heroEl, sum, ctx) {
  const slot = h("div", { class: "fp-green-slot", hidden: true });
  import("./green.js")
    .then((g) => g.ready.then(() => g))
    .then((g) => {
      if (!slot.isConnected) return;
      if (!sum.n) {
        heroEl.replaceWith(g.emptyPanel());
        slot.remove();
      } else slot.replaceWith(g.greenPanel(sum, ctx) || "");
    })
    .catch(() => slot.remove());
  return slot;
}
