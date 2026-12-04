// Unit tests of « Énergie maintenant » (energy.js) and the brief's energy lines (brief.js): strings in both languages,
// hours and slots in words, next asks, the plain-text copy, the card and its curve under the tiny DOM (verdict in
// words, estimate said so, source and licence linked, no style attribute, nothing from a hostile string interpreted).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const doc = install();
// the tiny DOM has no SVG namespace: the same element model, its class attribute kept as className
doc.createElementNS = (_ns, tag) => {
  const el = doc.createElement(tag);
  const set = el.setAttribute.bind(el);
  el.setAttribute = (k, v) => (k === "class" ? (el.className = String(v)) : set(k, v));
  return el;
};
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { ENERGY_STRINGS, curvePoints, energyAsks, energyText, hm, lagText, renderCurve, renderEnergy, slotText } =
  await import("../../birds/web/static/energy.js");
const { energyLines } = await import("../../birds/web/static/brief.js");
const { BRIEF_STRINGS } = await import("../../birds/web/static/brief-i18n.js");

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  for (const { fr, en } of [ENERGY_STRINGS, BRIEF_STRINGS]) {
    assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
    for (const k of Object.keys(fr)) {
      assert.ok(fr[k] && en[k], k);
      const vars = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join();
      assert.equal(vars(fr[k]), vars(en[k]), k);
    }
  }
});

const hours = (from, n, est) =>
  Array.from({ length: n }, (_, i) => {
    const d = new Date(Date.UTC(2026, 11, 4, from + i));
    return { t: d.toISOString().slice(0, 16), co2: 30 + 10 * Math.sin(i / 3), ...(est ? { n: 7 } : {}) };
  });

const W = {
  type: "energy",
  v: 1,
  scope: "france",
  when: "next",
  asof: "2026-12-04T10:30",
  now: {
    at: "2026-12-04T10:30",
    lag_min: 50,
    co2: 33,
    rank: 0.5,
    verdict: "usual",
    mix: {
      parts: [
        { key: "nucleaire", name: "Nucléaire", mw: 45000, low_carbon: true, share: 0.69 },
        { key: "hydraulique", name: "Hydraulique <b>", mw: 7800, low_carbon: true, share: 0.12 },
        { key: "gaz", name: "Gaz", mw: 3900, low_carbon: false, share: 0.06 },
        { key: "eolien", name: "Éolien", mw: 8300, low_carbon: true, share: 0.13 },
      ],
      total_mw: 65000,
      low_carbon_share: 0.94,
      consumption_mw: 58200,
      exports_mw: 9300,
      imports_mw: 0,
    },
  },
  week: { min: 18, max: 62, median: 31, hours: 168 },
  curve: hours(-13, 24, false),
  estimate: hours(11, 24, true),
  slot: { start: "2026-12-04T12:00", end: "2026-12-04T14:00", co2: 24, vs_now_pct: -28, better: true, estimate: true },
  window: { start: "2026-12-04T12:00", end: "2026-12-05T12:00" },
  source: { label: "RTE éCO2mix · ODRÉ", url: "https://odre.opendatasoft.com/explore/dataset/eco2mix-national-tr/" },
  license: { label: "Licence Ouverte v2.0 (Etalab)", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" },
};

test("hours, lags and slots in words, in both languages", () => {
  const sp = (x) => x.replace(/\s/g, " "); // French typography: narrow no-break spaces
  assert.equal(sp(hm("2026-12-04T12:00")), "12 h");
  assert.equal(sp(hm("2026-12-04T10:30")), "10 h 30");
  assert.equal(sp(lagText(50)), "il y a 50 min");
  assert.match(sp(slotText(W.slot, W.asof)), /aujourd'hui de 12 h à 14 h/);
  assert.match(slotText({ start: "2026-12-05T03:00", end: "2026-12-05T05:00" }, W.asof), /demain/);
  state.prefs.lang = "en";
  try {
    assert.equal(sp(hm("2026-12-04T00:00")), "12 am");
    assert.equal(sp(hm("2026-12-04T13:30")), "1:30 pm");
    assert.match(sp(slotText(W.slot, W.asof)), /today from 12 pm to 2 pm/);
  } finally {
    state.prefs.lang = "fr";
  }
  assert.equal(slotText(null, W.asof), "");
  assert.equal(hm("<img>"), "");
});

test("the next asks: two other windows and the brief, never the window already shown", () => {
  const asks = energyAsks(W);
  assert.equal(asks.length, 3);
  assert.ok(asks.every((a) => a.label && a.prompt));
  assert.ok(!asks.some((a) => a.label === ENERGY_STRINGS.fr["ask.next"]));
  assert.deepEqual(energyAsks({ type: "water" }), []);
});

test("the plain-text copy says the estimate, the grid's mix and the source", () => {
  const t = energyText(W);
  assert.match(t.replace(/\s/g, " "), /33 g CO₂\/kWh/);
  assert.match(t, /estimé/);
  assert.match(t, /pas l'électricité de Bird/);
  assert.match(t, /RTE éCO2mix · ODRÉ · Licence Ouverte/);
  assert.match(energyText(W, true), /\[RTE éCO2mix · ODRÉ\]\(https:\/\/odre\.opendatasoft\.com/);
  assert.equal(energyText({ type: "energy" }), "");
});

test("the curve: measured then estimated, a label for screen readers, the slot band", () => {
  const pts = curvePoints(W);
  assert.equal(pts.filter((p) => !p.est).length, 24);
  assert.ok(pts.filter((p) => p.est).every((p) => p.t > W.curve.at(-1).t));
  const svg = renderCurve(W);
  assert.equal(svg.getAttribute("role"), "img");
  assert.ok(svg.getAttribute("aria-label"));
  assert.equal(svg.querySelectorAll(".en-slot").length, 1);
  assert.equal(svg.querySelectorAll(".en-line").length, 2);
  assert.equal(renderCurve({ curve: [] }), null);
});

test("the card: the figure, the verdict in words, the mix, the estimate said so, the source and licence linked", () => {
  const el = renderEnergy(W);
  assert.equal(el.getAttribute("data-widget"), "energy");
  assert.equal(el.getAttribute("data-verdict"), "usual");
  const text = el.textContent;
  assert.match(text, /33/);
  assert.match(text, /Dans la moyenne/);
  assert.match(text, /estimé/);
  assert.match(text, /Hydraulique <b>/); // a string, never markup
  assert.match(text, /pas l'électricité de Bird/);
  assert.equal(el.querySelectorAll(".en-seg").length, 4);
  for (const seg of el.querySelectorAll(".en-seg")) assert.equal(seg.getAttribute("style"), null); // CSSOM only
  const links = el.querySelectorAll("a");
  assert.ok(links.some((a) => a.getAttribute("href") === W.source.url));
  assert.ok(links.some((a) => a.getAttribute("href") === W.license.url));
  assert.equal(renderEnergy({ ...W, now: { ...W.now, verdict: "<img>" } }).getAttribute("data-verdict"), "unknown");
  assert.equal(renderEnergy({ type: "energy" }), null);
});

test("the brief's energy lines: the measure, then the estimated slot or a calm line; nothing abroad", () => {
  const e = { ok: true, at: "2026-12-04T07:30", co2: 36, verdict: "higher", slot: W.slot, curve: W.curve, estimate: W.estimate };
  const lines = energyLines({ type: "brief", energy: e }).map((l) => l.replace(/\s/g, " "));
  assert.equal(lines.length, 2);
  assert.match(lines[0], /36 g CO₂\/kWh à 7 h 30/);
  assert.match(lines[1], /Créneau plus vert estimé : aujourd'hui de 12 h à 14 h/);
  assert.match(energyLines({ energy: { ...e, slot: { ...W.slot, better: false } } })[1], /déjà un bon moment/);
  assert.deepEqual(energyLines({ energy: { ok: false, why: "country" } }), []);
  assert.deepEqual(energyLines({}), []);
});
