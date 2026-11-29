// Unit tests of the scientific graph card's pure parts (plot.js): strings in both languages, π and decade ticks,
// the polylines cut at holes and jumps, equal units for a polar curve, the text description and the plain-text copy.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import {
  PLOT_STRINGS,
  decadeText,
  describe,
  fitView,
  linearTicks,
  logTicks,
  piText,
  plotText,
  pointText,
  segments,
} from "../../birds/web/static/plot.js";

state.prefs.lang = "fr";

const W = {
  type: "plot",
  kind: "cartesian",
  var: "x",
  xscale: "linear",
  yscale: "linear",
  view: { x: [-1.5, 5.5], y: [-1.7, 12], n: 5 },
  range: [-1.5, 5.5],
  curves: [{ label: "y = x² − 4x + 3", role: "f", y: [8, 3, null, 0, 1], cuts: [3] }],
  points: [
    { kind: "root", curve: 0, x: 1, y: 0, xt: "1", yt: "0" },
    { kind: "min", curve: 0, x: 2, y: -1, xt: "2", yt: "−1" },
  ],
  source: { label: "Calcul de Bird sur votre expression", license: "Libre réutilisation (vos formules)" },
};

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = PLOT_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("a trigonometric window is graded in multiples of π, bounds included", () => {
  const { ticks, pi } = linearTicks(-6.2831853, 6.2831853); // the server's rounding of ±2π
  assert.ok(pi);
  assert.equal(piText(ticks[0]), "−2π");
  assert.equal(piText(ticks[ticks.length - 1]), "2π");
  assert.equal(piText(Math.PI / 2), "π/2");
  assert.equal(piText(-3 * Math.PI / 2), "−3π/2");
  assert.equal(piText(1), "");
  assert.equal(linearTicks(-1.5, 5.5).pi, false);
});

test("a log axis is graded in decades", () => {
  assert.deepEqual(logTicks(0.01, 100), [0.01, 0.1, 1, 10, 100]);
  assert.equal(decadeText(1e6), "10⁶");
  assert.equal(decadeText(1e-6), "10⁻⁶");
  assert.ok(logTicks(1e-12, 1e12).length <= 9);
});

test("a curve is cut at a hole and at a jump the server marked", () => {
  const segs = segments(W.curves[0], { x: W.view.x, xscale: "linear" });
  assert.equal(segs.length, 1); // [8, 3] then a hole; [0] then the cut at 3 leaves [0] and [1] alone
  assert.deepEqual(segs[0].map((p) => p[1]), [8, 3]);
  const xy = segments({ xy: [[0, 0], [1, 1], null, [2, 2], [3, 3]], cuts: [] }, { x: [0, 3] });
  assert.equal(xy.length, 2);
});

test("a polar or parametric curve keeps equal units on both axes", () => {
  const w = { view: { x: [-1, 3], y: [-1, 1], equal: true }, xscale: "linear", yscale: "linear" };
  const v = fitView(w, 400, 400);
  assert.equal(v.x[1] - v.x[0], v.y[1] - v.y[0]);
});

test("the description says the curves, the window and the computed points; the copy too", () => {
  const d = describe(W);
  assert.match(d, /y = x² − 4x \+ 3/);
  assert.match(d, /Racine · y = x² − 4x \+ 3 : x = 1/);
  assert.match(d, /Minimum local .*\(2\u00a0;\u00a0−1\)/);
  assert.equal(pointText(W, W.points[0]), "Racine · y = x² − 4x + 3 : x = 1");
  const text = plotText(W);
  assert.match(text, /Graphique scientifique/);
  assert.match(text, /Calcul de Bird sur votre expression — Libre réutilisation/);
  state.prefs.lang = "en";
  assert.equal(pointText(W, W.points[1]), "Local minimum · y = x² − 4x + 3: (2,\u00a0−1)");
  state.prefs.lang = "fr";
});
