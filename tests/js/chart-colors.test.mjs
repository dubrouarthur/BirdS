// The chart card (chart.js, spec v1) with the colours the user named (edit_chart, birds/harness/chartedit.py):
// a class per bar or slice, horizontal bars on demand, the version in the meta line. Under Node with the tiny DOM
// of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
document.createElementNS = (_ns, tag) => document.createElement(tag);
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif", getPropertyValue: () => "" });
globalThis.CustomEvent = class {};
const proto = Object.getPrototypeOf(document.createElement("div"));
proto.prepend = function (...nodes) {
  const old = this.childNodes;
  this.childNodes = [];
  this.append(...nodes);
  for (const c of old) this.childNodes.push(c);
};
proto.replaceWith = function (node) {
  const p = this.parentNode;
  if (!p) return;
  const i = p.childNodes.indexOf(this);
  node.remove?.();
  node.parentNode = p;
  p.childNodes[i] = node;
  this.parentNode = null;
};
const setAttr = proto.setAttribute;
proto.setAttribute = function (k, v) {
  setAttr.call(this, k, v);
  if (k === "class") this.className = String(v);
};
proto.dispatchEvent = () => true;
Object.defineProperty(proto, "clientWidth", { get: () => 600 });
Object.defineProperty(proto, "offsetWidth", { get: () => 100 });

const chartMod = await import("../../birds/web/static/chart.js");
const { renderChart, paintOf } = chartMod;
const { state } = await import("../../birds/web/static/core.js");
state.prefs.lang = "fr";

const base = {
  id: "c2",
  title: "Ventes par trimestre",
  type: "bar",
  unit: "",
  columns: ["Libellé", "Valeur"],
  rows: [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]],
  source: "request",
}; // prettier-ignore
const marks = (card) =>
  card._all().filter((e) => String(e.className || "").includes("chart-mark")).map((e) => String(e.className));

test("named colours per bar become palette classes, the others keep the series colour", () => {
  const spec = { ...base, version: 2, colors: { points: { T1: "blue", T2: "green", T3: "orange", T4: "red" } } };
  const card = renderChart(spec, { lang: "fr" });
  assert.deepEqual(marks(card), [
    "chart-mark paint-blue",
    "chart-mark paint-green",
    "chart-mark paint-orange",
    "chart-mark paint-red",
  ]);
  const meta = card._all().find((e) => String(e.className) === "card-meta");
  assert.match(meta.textContent, /Version 2/);
  const some = renderChart({ ...base, colors: { points: { T4: "red" } } }, { lang: "fr" });
  assert.deepEqual(marks(some), ["chart-mark series-1", "chart-mark series-1", "chart-mark series-1", "chart-mark paint-red"]);
});

test("an unknown colour or a hostile key is ignored (never a class from data)", () => {
  assert.equal(paintOf({ ...base, colors: { points: { T1: "url(x)" } } }, "T1", 0), null);
  assert.equal(paintOf({ ...base, colors: { points: { T1: "red" } } }, "T1", 0), "red");
  const card = renderChart({ ...base, colors: { points: { T1: "evil injected" } } }, { lang: "fr" });
  assert.ok(marks(card).every((c) => c === "chart-mark series-1"));
});

test("series colours on a line, slice colours on a pie, horizontal bars on demand", () => {
  const two = { ...base, type: "line", columns: ["Mois", "A", "B"], rows: [["2024", 1, 2], ["2025", 2, 3], ["2026", 3, 1]],
    colors: { series: { B: "purple" } } }; // prettier-ignore
  const line = renderChart(two, { lang: "fr" });
  const paths = line._all().filter((e) => String(e.className || "").startsWith("chart-line")).map((e) => String(e.className));
  assert.deepEqual(paths, ["chart-line stroke-1", "chart-line paint-stroke-purple"]);
  const pie = renderChart({ ...base, type: "pie", colors: { points: { T2: "grey" } } }, { lang: "fr" });
  assert.ok(marks(pie)[1].includes("paint-grey") && marks(pie)[0].includes("series-1"));
  const swatches = pie._all().filter((e) => String(e.className || "").startsWith("chart-swatch")).map((e) => String(e.className));
  assert.ok(swatches.some((c) => c.includes("paint-bg-grey")));
  const flat = renderChart({ ...base, horizontal: true }, { lang: "fr" });
  // horizontal bars: the labels are on the left (text-anchor end), not under the bars
  const labels = flat._all().filter((e) => String(e.className) === "chart-label");
  assert.ok(labels.length === 4 && labels.every((e) => e.getAttribute("text-anchor") === "end"));
});

test("horizontal bars: no tick label runs past the card's edge (audit 4: « 8 000 Md » cut)", () => {
  const wide = { ...base, horizontal: true, unit: "Md$", rows: [["France", 2900], ["Japon", 4200], ["Chine", 7800]] };
  const card = renderChart(wide, { lang: "fr" });
  const ticks = card._all().filter((e) => String(e.className) === "chart-tick");
  assert.ok(ticks.length >= 2);
  const W = 600; // the fake DOM's clientWidth
  for (const tk of ticks) {
    const x = Number(tk.getAttribute("x"));
    const w = chartMod.textWidth(tk.textContent);
    const a = tk.getAttribute("text-anchor");
    const right = a === "end" ? x : a === "start" ? x + w : x + w / 2;
    assert.ok(right <= W + 0.5, `« ${tk.textContent} » ends at ${right}`);
  }
});

test("horizontal bars: the last tick of the scale stays inside the chart (« 8 000 Md$ » was cut, audit 4 review)", () => {
  const years = Array.from({ length: 16 }, (_, i) => [String(2010 + i), 2600 + i * 20, 5800 - i * 60]);
  const spec = { ...base, title: "PIB", unit: "Md$", columns: ["Année", "France", "Japon"], rows: years,
    horizontal: true, source: "data" }; // prettier-ignore
  const card = renderChart(spec, { lang: "fr" });
  const svg = card._all().find((e) => e.tagName?.toLowerCase() === "svg");
  const W = Number(String(svg.getAttribute("viewBox")).split(/\s+/)[2]);
  const ticks = card._all().filter((e) => String(e.className || "") === "chart-tick");
  assert.ok(ticks.length >= 2);
  for (const t of ticks) {
    const x = Number(t.getAttribute("x"));
    const half = (String(t.textContent).length * 6.6) / 2; // textWidth's estimate under Node (no canvas)
    assert.ok(x + half <= W + 0.5, `${t.textContent} at ${x} overflows ${W}`);
  }
});
