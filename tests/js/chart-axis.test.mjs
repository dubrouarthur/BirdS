// The line chart's time axis and its summary (chart.js): dates and years named in the UI language, the last
// point always labelled, a summary that reads in time order, one precision for every value. Under Node with the tiny
// DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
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

const { chartSummary, formatter, pickLabels, seriesDigits, timeAxis } = await import("../../birds/web/static/chart.js");
const { state } = await import("../../birds/web/static/core.js");
state.prefs.lang = "fr";
const sp = (x) => String(x).replace(/\s/g, " "); // Intl's narrow no-break spaces, as plain spaces

test("ISO days, months and years are named in the UI language, never as raw ISO strings", () => {
  const days = ["2026-06-02", "2026-06-09", "2026-07-01", "2026-08-04", "2026-11-24"];
  const fr = timeAxis(days, "fr");
  assert.equal(fr.kind, "day");
  assert.ok(fr.monthly); // six months of points: one label per month
  assert.equal(fr.tick(0), "juin");
  assert.equal(fr.tick(2), "juil.");
  assert.equal(fr.tick(4), "24 nov."); // the last point by its day: where the series ends
  assert.equal(fr.full(0), "2 juin 2026");
  assert.deepEqual([0, 1, 2, 3, 4].map(fr.newPeriod), [true, false, true, true, true]);
  const en = timeAxis(days, "en");
  assert.equal(en.tick(2), "Jul");
  assert.equal(en.full(0), "2 June 2026");
  // a short span: the day on every tick; a span across two years: the month and its year
  assert.equal(timeAxis(["2026-11-02", "2026-11-09", "2026-11-16"], "fr").tick(1), "9 nov.");
  assert.equal(timeAxis(["2025-11-02", "2026-01-09", "2026-03-16"], "fr").tick(1), "janv. 2026");
  assert.equal(timeAxis(["2026-01", "2026-02"], "fr").full(1), "février 2026");
  const years = timeAxis(["2010", "2011", "2025"], "fr");
  assert.equal(years.kind, "year");
  assert.equal(years.tick(2), "2025");
  assert.equal(timeAxis(["T1", "T2", "T3"], "fr"), null); // categories keep their own names
  assert.equal(timeAxis(["2010", "Total"], "fr"), null);
});

test("the last label is always drawn; the one just before it goes when they would touch", () => {
  const pos = (i) => i * 10;
  // 16 years, one label every 8 points: 2025 (the last, at 150) is too close to the one at 80? no; at 140 it is
  assert.deepEqual(pickLabels(16, { step: 8, pos, width: () => 30 }), [0, 8, 15]);
  assert.deepEqual(pickLabels(15, { step: 7, pos, width: () => 30 }), [0, 7, 14]);
  assert.deepEqual(pickLabels(10, { step: 8, pos, width: () => 30 }), [0, 9]); // 8 would touch 9: it goes
  // never two labels overlapping, the last always kept
  for (const n of [5, 12, 26, 130]) {
    const ks = pickLabels(n, { step: 3, pos, width: () => 24 });
    assert.equal(ks[ks.length - 1], n - 1);
    for (let k = 1; k < ks.length; k++) assert.ok(pos(ks[k]) - pos(ks[k - 1]) >= 24 + 8);
  }
});

test("one precision for every value of a chart (6 333,8 and 4 190,0, not 4 190,01)", () => {
  assert.equal(seriesDigits([6333.8, 4190.01]), 1);
  assert.equal(seriesDigits([12.5, 3]), 1);
  assert.equal(seriesDigits([0.125, 3]), 2);
  assert.equal(seriesDigits([120, 150]), 0);
  const f = formatter("fr", "Md$", [6333.8, 4190.01]);
  assert.equal(sp(f(4190.01)), "4 190,0 Md$");
  assert.equal(sp(f(6333.8)), "6 333,8 Md$");
});

test("over time the summary reads first → last, with the peak; categories keep lowest / highest", () => {
  const spec = {
    columns: ["Année", "France", "Japon"],
    rows: [["2010", 2645.2, 5759.07], ["2012", 2683.8, 6333.8], ["2024", 3160.4, 4190.01], ["2025", 3211.3, 4186.4]],
  };
  const fmt = formatter("fr", "Md$", spec.rows.flatMap((r) => r.slice(1)));
  const axis = timeAxis(spec.rows.map((r) => r[0]), "fr");
  const text = sp(chartSummary(spec, ["France", "Japon"], fmt, (i) => axis.full(i), axis));
  assert.match(text, /^France : 2 645,2 Md\$ en 2010 → 3 211,3 Md\$ en 2025\. /);
  assert.match(text, /Japon : 5 759,1 Md\$ en 2010 → 4 186,4 Md\$ en 2025 \(plus haut 6 333,8 Md\$ en 2012\)$/);
  const days = { columns: ["Date", "Bitcoin"], rows: [["2026-06-02", 1], ["2026-11-24", 2]] };
  const dx = timeAxis(days.rows.map((r) => r[0]), "fr");
  assert.equal(sp(chartSummary(days, ["Bitcoin"], formatter("fr", ""), dx.full, dx)), "Bitcoin : 1 le 2 juin 2026 → 2 le 24 novembre 2026");
  const cats = { columns: ["Mois", "A", "B"], rows: [["janvier", 3, 1], ["février", 1, 5]] };
  assert.equal(
    sp(chartSummary(cats, ["A", "B"], formatter("fr", ""), (i) => cats.rows[i][0], null)),
    "A : plus bas 1 (février), plus haut 3 (janvier). B : plus bas 1 (janvier), plus haut 5 (février)",
  );
});
