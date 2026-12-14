// Rendering snapshots of the v2 charts (charts2.js) and of the data card (datakit.js) under Node, with the tiny DOM
// of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
document.createElementNS = (_ns, tag) => document.createElement(tag);
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif", getPropertyValue: () => "" });
globalThis.CustomEvent = class {};
// what fakedom does not have and the charts use: prepend / replaceWith, and a click that bubbles to the svg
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
  if (k === "class") this.className = String(v); // SVG elements get their classes as an attribute
};
proto.dispatchEvent = function () {
  return true;
};
Object.defineProperty(proto, "clientWidth", { get: () => 600 });
Object.defineProperty(proto, "offsetWidth", { get: () => 100 });

const { renderChart2, chartCsv, chartMarkdown2, fmtValue, niceTicks, CHART_TYPES } = await import("../../birds/web/static/charts2.js");
const { renderDataCard } = await import("../../birds/web/static/datakit.js");
const { state } = await import("../../birds/web/static/core.js");
state.prefs.lang = "fr";

const all = (el, cls) => el.querySelectorAll(`.${cls}`);
const texts = (el) => el._all().filter((e) => e.tagName === "TEXT").map((e) => e.textContent);
const base = { v: 2, title: "T", unit: "€", source: "analysis", x: { name: "Région", kind: "category" }, annotations: [] };
const bars = { ...base, type: "bar", labels: ["Nord", "Sud", "Est"], series: [{ name: "CA", values: [120, 99.5, 80] }] };

test("number formatting is French by default, English on demand", () => {
  assert.equal(fmtValue(1234.5, "€", "fr"), "1 234,5 €".replace(",5", ",5").replace("1 234,5", new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 }).format(1234.5)));
  assert.equal(fmtValue(12.5, "%", "en"), "12.5%");
  assert.equal(fmtValue(null, "€", "fr"), "—");
  assert.deepEqual(niceTicks(0, 243), [0, 50, 100, 150, 200, 250]);
});

test("every type draws marks and a stable structure (snapshot)", () => {
  const specs = {
    bar: bars,
    stacked: { ...bars, type: "stacked", series: [{ name: "A", values: [1, 2, 3] }, { name: "B", values: [3, 2, 1] }] },
    hbar: { ...bars, type: "hbar" },
    stacked_hbar: { ...bars, type: "stacked_hbar", series: [{ name: "A", values: [1, 2, 3] }, { name: "B", values: [3, 2, 1] }] },
    radar: { ...bars, type: "radar" },
    radar_filled: { ...bars, type: "radar_filled" },
    line: { ...bars, type: "line", labels: ["janv.", "févr.", "mars", "avr."], series: [{ name: "CA", values: [1, 3, 2, 4] }], annotations: [{ kind: "max" }] },
    area: { ...bars, type: "area", labels: ["a", "b", "c"] },
    stacked_area: { ...bars, type: "stacked_area", series: [{ name: "A", values: [1, 2, 3] }, { name: "B", values: [3, 2, 1] }] },
    scatter: { ...base, type: "scatter", labels: [], series: [], points: [["a", 1, 2], ["b", 2, 4], ["c", 3, 5]], axes: ["x", "y"], stat: { r: 0.99, n: 3 } },
    bubble: { ...base, type: "bubble", labels: [], series: [], points: [["a", 1, 2, 10], ["b", 2, 4, 40]], axes: ["x", "y"] },
    pie: { ...bars, type: "pie" },
    donut: { ...bars, type: "donut" },
    histogram: { ...base, type: "histogram", labels: [], series: [], bins: { counts: [1, 4, 2], lo: 0, hi: 30 } },
    box: { ...base, type: "box", labels: [], series: [], box: { min: 1, q1: 2, median: 3, mean: 3.2, q3: 4, max: 9, outliers: [9] } },
    heatmap: { ...bars, type: "heatmap", series: [{ name: "Matin", values: [1, 2, 3] }, { name: "Soir", values: [3, 2, 1] }] },
    waterfall: { ...bars, type: "waterfall", series: [{ name: "Δ", values: [100, -30, -20] }] },
    funnel: { ...bars, type: "funnel", series: [{ name: "N", values: [100, 40, 10] }] },
    combo: { ...bars, type: "combo", series: [{ name: "CA", values: [1, 2, 3], mark: "bar" }, { name: "Marge", values: [30, 31, 35], unit: "%", mark: "line", axis: "y2" }] },
    kpi: { ...bars, type: "kpi", kpi: { value: 502602, label: "CA 2025", spark: [1, 3, 2] } },
  }; // prettier-ignore
  assert.deepEqual(Object.keys(specs).sort(), [...CHART_TYPES].sort());
  const snapshot = {};
  for (const [type, spec] of Object.entries(specs)) {
    const card = renderChart2(spec, { lang: "fr" });
    assert.ok(card, type);
    const svg = card.querySelector("svg");
    assert.ok(svg && svg.getAttribute("viewBox"), `${type}: an svg with a viewBox`);
    snapshot[type] = all(card, "c2-mark").length;
  }
  assert.deepEqual(snapshot, {
    bar: 3, stacked: 6, hbar: 3, stacked_hbar: 6, radar: 3, radar_filled: 3,
    line: 4, area: 3, stacked_area: 6, scatter: 3, bubble: 2, pie: 3, donut: 3,
    histogram: 3, box: 1, heatmap: 6, waterfall: 4, funnel: 3, combo: 6, kpi: 0,
  }); // prettier-ignore
});

test("Excel radar preserves axis order, scale and series on legend toggles", () => {
  const series = [{ name: "Paris", values: [10, 20, 50] }, { name: "Lyon", values: [20, 100, 25] }];
  const card = renderChart2({ ...bars, type: "radar_filled", series });
  assert.equal(all(card, "c2-area").length, 2);
  assert.equal(all(card, "c2-line").length, 2);
  assert.equal(all(card, "c2-hit").length, 3);
  assert.equal(all(card, "c2-sort").length, 0);
  assert.deepEqual(all(card, "chart-label").map((el) => el.textContent), bars.labels);
  const path = all(card, "c2-line")[0].getAttribute("d");
  assert.ok(path.endsWith("Z") && !path.includes("NaN"));
  all(card, "c2-leg")[1].click();
  assert.equal(all(card, "c2-line").length, 1);
  assert.equal(all(card, "c2-line")[0].getAttribute("d"), path);
  for (const values of [[1, 2], [1, null, 3], Array(17).fill(1)]) {
    assert.equal(renderChart2({ ...bars, type: "radar", labels: values.map(String), series: [{ values }] }), null);
  }
});

test("Excel horizontal stacks join at the correct signed subtotal with a common zero", () => {
  const card = renderChart2({ ...bars, type: "stacked_hbar", labels: ["Nord"],
    series: [20, 30, -10, -5].map((value) => ({ name: String(value), values: [value] })) });
  const [a, b, c, d] = all(card, "c2-mark");
  const x = (el) => Number(el.getAttribute("x"));
  const end = (el) => x(el) + Number(el.getAttribute("width"));
  assert.ok(Math.abs(end(a) - x(b)) < .01 && Math.abs(end(c) - x(a)) < .01 && Math.abs(end(d) - x(c)) < .01);
  assert.equal(a.getAttribute("y"), d.getAttribute("y"));
});

test("Excel percentage plots stay on 0–100 when filtering and export original cells", () => {
  for (const type of ["stacked_hbar", "stacked_area", "stacked"]) {
    const spec = { ...base, type, labels: ["Est", "Sud"], unit: "%", percentStacked: true,
      columns: ["Région", "A", "B"], rows: [["Est", 3, 9], ["Sud", 2, 2]],
      series: [{ name: "A", values: [25, 50] }, { name: "B", values: [75, 50] }] };
    const card = renderChart2(spec, { lang: "en" });
    all(card, "c2-leg")[1].click();
    assert.ok(texts(card).includes("100%"));
    assert.equal(chartCsv(spec, "fr"), "Région;A;B\nEst;3;9\nSud;2;2");
    assert.match(chartMarkdown2(spec, "en"), /\| Est \| 3 \| 9 \|/);
  }
});

test("Excel XY keeps colours, bubble sizes and names across group filters", () => {
  const points = [["First", 1, 2, 3], ["Second", 2, 4, 15], ["Third", 3, 6, 9]];
  const spec = { ...base, type: "bubble", labels: [], points, rows: points,
    columns: ["", "x", "y", "Size"], pointSeries: [0, 0, 1],
    series: [{ name: "Paris", values: [] }, { name: "Lyon", values: [] }] };
  const card = renderChart2(spec, { lang: "en" });
  assert.equal(all(card, "c2-leg").length, 2);
  const before = all(card, "c2-pt");
  assert.ok(Number(before[0].getAttribute("r")) < Number(before[1].getAttribute("r")));
  const radius = before[2].getAttribute("r");
  all(card, "c2-leg")[0].click();
  const after = all(card, "c2-pt");
  assert.equal(after.length, 1);
  assert.match(after[0].getAttribute("class"), /series-2/);
  assert.equal(after[0].getAttribute("r"), radius);
  assert.match(chartCsv(spec, "en"), /,x,y,Size\nFirst,1,2,3/);
  assert.match(chartMarkdown2(spec, "en"), /\| Third \| 3 \| 6 \| 9 \|/);
});

test("annotations, the type switch and the legend", () => {
  const card = renderChart2({ ...bars, alts: ["bar", "hbar", "donut"], annotations: [{ kind: "target", value: 100, label: "objectif" }] }, { lang: "fr" });
  assert.ok(texts(card).some((t) => t.startsWith("objectif")));
  const types = all(card, "c2-type");
  assert.equal(types.length, 3);
  types[2].click(); // donut
  assert.equal(all(card, "c2-slice").length, 3);
  const multi = renderChart2({ ...bars, series: [{ name: "2024", values: [1, 2, 3] }, { name: "2025", values: [2, 3, 4] }] }, { lang: "fr" });
  const legs = all(multi, "c2-leg");
  assert.equal(legs.length, 2);
  legs[1].click();
  assert.equal(all(multi, "c2-leg")[1].getAttribute("aria-pressed"), "false"); // redrawn, the series is off
  assert.equal(all(multi, "c2-mark").length, 3);
});

test("export text: CSV with ; and decimal commas, Markdown table", () => {
  assert.equal(chartCsv(bars, "fr"), "Région;CA\nNord;120\nSud;99,5\nEst;80");
  assert.match(chartMarkdown2(bars, "fr"), /\| Région \| CA \|\n\| --- \| --- \|\n\| Nord \| 120\s€ \|/);
});

test("a click on a bar fills the composer with « Détaille … »", () => {
  const input = document.createElement("textarea");
  input.id = "composer-input";
  input.value = "";
  input.setSelectionRange = () => {};
  document.body.append(input);
  const card = renderChart2(bars, { lang: "fr" });
  card.querySelectorAll("[data-hit]")[1].click();
  assert.match(input.value, /^Détaille « Sud »/);
  input.remove();
});

test("data card: header, column chips, analyses and the table", () => {
  const card = {
    type: "datacard", id: "d1", name: "ventes.csv", origin: "pasted", rows: 3, cols: 2, complete: 1, lang: "fr", meta: { separator: ";" },
    columns: [
      { name: "Région", type: "category", count: 3, missing: 0, distinct: 3, top: [["Nord", 1], ["Sud", 1], ["Est", 1]] },
      { name: "CA (€)", type: "number", unit: "€", count: 3, missing: 0, distinct: 3, stats: { sum: 299.5, mean: 99.8, min: 80, max: 120, median: 99.5 }, hist: [1, 0, 2] },
    ],
    sample: [["Nord", 120], ["Sud", 99.5], ["Est", 80]], totals: [{ count: 3 }, { sum: 299.5 }], complete_rows: true,
    suggestions: [{ id: "by", label: "Total par région", icon: "bar", result: { title: "T", kind: "ranking", columns: ["Région", "CA (€)"], rows: [["Nord", 120]], unit: "€" }, chart: bars }],
  }; // prettier-ignore
  const el = renderDataCard(card);
  assert.ok(el.textContent.includes("3 lignes × 2 colonnes"), el.textContent.slice(0, 200));
  assert.equal(all(el, "dk-col").length, 2);
  assert.equal(all(el, "dk-chip").length, 1);
  assert.equal(all(el, "c2-card").length, 1); // the first analysis is open at once
  assert.ok(el.textContent.includes("299,5"), "the totals row sums the measure");
});
