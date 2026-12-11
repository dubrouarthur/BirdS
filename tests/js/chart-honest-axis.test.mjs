// Honest value axes (owner's report 11/12/2026: Saint-Cloud's population drawn on 29 000 → 30 200, read as a
// collapse). One rule for the chat card (chart.js lineAxis), the canvas (previews.js chartSvg) and the Word / PDF
// images (office_media.chart_png): from zero for a stock the tool marked, else a visible break on the axis; census
// years at their distance in time. Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const document = install();
document.createElementNS = (_ns, tag) => document.createElement(tag);
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif", getPropertyValue: () => "" });
globalThis.CustomEvent = class {};

const { lineAxis, timeAxis, yearSpacing } = await import("../../birds/web/static/chart.js");
const { chartSvg } = await import("../../birds/web/static/previews.js");

const all = (el) => [el, ...(el.childNodes || []).flatMap((c) => all(c))];
const attr = (e, k) => (e.getAttribute ? e.getAttribute(k) : e.attributes?.[k]);

// Insee, populations historiques, Saint-Cloud (COM-92064): censuses 1968-1999, then yearly
const YEARS = ["1968", "1975", "1982", "1990", "1999", "2006", "2007", "2008", "2013", "2016", "2023"];
const POP = [28158, 28139, 28561, 28597, 28157, 29385, 29542, 29772, 29109, 30193, 29855];
const SPEC = { type: "line", columns: ["Année", "Saint-Cloud"], rows: YEARS.map((y, i) => [y, POP[i]]) };

test("a population the tool marked as a stock starts at zero: no break, the true scale", () => {
  const { ticks, broken } = lineAxis({ ...SPEC, zero: true });
  assert.equal(ticks[0], 0);
  assert.ok(ticks[ticks.length - 1] >= 30193);
  assert.equal(broken, false);
});

test("an unmarked series far from zero keeps its range, and says so: broken", () => {
  const { ticks, broken } = lineAxis(SPEC);
  assert.ok(ticks[0] > 0 && ticks[0] <= 28139);
  assert.equal(broken, true);
  // a series close to zero starts at zero, as before (min < max - min)
  assert.equal(lineAxis({ columns: ["x", "v"], rows: [["a", 2], ["b", 9]] }).ticks[0], 0);
  // negative values: the range is the data's
  assert.ok(lineAxis({ columns: ["x", "v"], rows: [["a", -3], ["b", 4]] }).ticks[0] <= -3);
});

test("census years stand at their distance in time; even years keep one band each", () => {
  const frac = yearSpacing(timeAxis(YEARS, "fr"), YEARS);
  assert.equal(frac[0], 0);
  assert.equal(frac[frac.length - 1], 1);
  // 1968 → 1975 (7 years) is seven times 2006 → 2007 (1 year)
  assert.ok(Math.abs((frac[1] - frac[0]) / (frac[6] - frac[5]) - 7) < 1e-9);
  const even = ["2019", "2020", "2021", "2022"];
  assert.equal(yearSpacing(timeAxis(even, "fr"), even), null);
  assert.equal(yearSpacing(timeAxis(["T1", "T2", "T3"], "fr"), ["T1", "T2", "T3"]), null);
});

test("the canvas chart draws the break on its axis and places census years by time", () => {
  const ch = { t: "line", u: "hab.", cats: YEARS, pal: ["1E5BD8"], ser: [{ n: "Saint-Cloud", v: POP }],
               lk: { ymin: 28000, ymax: 30500, step: 500, break: true, labels: "axis" } }; // prettier-ignore
  const svg = chartSvg(ch, 960, 420);
  assert.ok(all(svg).some((e) => attr(e, "class") === "sh-break" && String(e.tagName).toLowerCase() === "path"));
  const xs = all(svg).filter((e) => String(e.tagName).toLowerCase() === "circle").map((e) => Number(attr(e, "cx")));
  assert.equal(xs.length, YEARS.length);
  assert.ok(Math.abs((xs[1] - xs[0]) / (xs[6] - xs[5]) - 7) < 1e-6); // 7 years against 1
  // the last year is always labelled, and no two year labels overlap
  const labels = all(svg).filter((e) => /^\d{4}$/.test(e.textContent || "") && String(e.tagName).toLowerCase() === "text");
  assert.ok(labels.some((e) => e.textContent === "2023"));
  const lx = labels.map((e) => Number(attr(e, "x"))).sort((a, b) => a - b);
  for (let i = 1; i < lx.length; i++) assert.ok(lx[i] - lx[i - 1] >= 4 * 20 * 0.6, `labels ${lx[i - 1]} / ${lx[i]}`);
  // from zero: no break drawn
  const zero = chartSvg({ ...ch, lk: { ymin: 0, ymax: 35000, step: 5000, break: false, zero: true, labels: "axis" } }, 960, 420);
  assert.ok(!all(zero).some((e) => attr(e, "class") === "sh-break"));
});
