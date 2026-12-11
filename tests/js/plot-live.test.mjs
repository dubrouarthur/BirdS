// Unit tests of the grapher behind the scientific graph card (plot-live.js on plot-eval.js and plot-calc.js): the
// first state is the harness's result, formulas edited in place (the last valid curve stays on an error), free
// letters as sliders, at most four curves of one kind, zoom and pan around a point on linear and log axes, the
// remarkable points of the window on screen, « Réinitialiser ». The parity with the harness itself is measured by
// tests/test_plot_parity.py. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { compute, withTexts } from "../../birds/web/static/plot-calc.js";
import { PlotError, evaluate, parse, readCurves } from "../../birds/web/static/plot-eval.js";
import { MAX_CURVES, PlotModel } from "../../birds/web/static/plot-live.js";

/** A widget shaped like the tool's (tools/opendata/plot.py), computed with the harness's method. */
function widget(spec, rng = null, opts = {}) {
  const curves = readCurves(spec, "fr", 4);
  const got = compute(curves, rng, opts);
  got.curves.forEach((c, j) => {
    if (curves[j] && c.role === "f") c.src = curves[j].source;
  });
  return {
    type: "plot",
    kind: got.kind,
    var: { cartesian: "x", parametric: "t", polar: "θ" }[got.kind],
    xscale: got.xscale,
    yscale: got.yscale,
    view: got.view,
    curves: got.curves,
    points: withTexts(got.points, "fr"),
    range: got.range,
    derivative: !!opts.derivative,
    source: { label: "Calcul de Bird sur votre expression", license: "Libre réutilisation (vos formules)" },
  };
}

const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) <= eps * Math.max(1, Math.abs(b)), `${a} ≠ ${b}`);

test("the first state is the harness's result: nothing is recomputed until the reader touches the card", () => {
  const w = widget("x^2 - 4x + 3");
  const m = PlotModel.from(w, "fr");
  assert.ok(m);
  assert.equal(m.live, false);
  assert.equal(m.view, null);
  assert.deepEqual(m.rows.map((r) => [r.text, r.k, r.hidden, r.error]), [["y = x² − 4x + 3", 1, false, null]]);
  assert.deepEqual(m.functions().map((c) => [c.label, c.role]), [["y = x² − 4x + 3", "f"]]);
  // a widget whose values are not its formula's, or that names no formula the browser reads, stays a picture
  const other = structuredClone(w);
  other.curves[0].y = other.curves[0].y.map((v) => (v === null ? v : v + 5));
  assert.equal(PlotModel.from(other, "fr"), null);
  const unread = structuredClone(w);
  Object.assign(unread.curves[0], { src: "gamma(x)", label: "y = Γ(x)" });
  assert.equal(PlotModel.from(unread, "fr"), null);
  assert.equal(PlotModel.from({ ...w, curves: [] }, "fr"), null);
  assert.equal(PlotModel.from(null, "fr"), null);
});

test("a formula is edited in place: read at once, and the last valid curve stays while it does not parse", () => {
  const m = PlotModel.from(widget("x^2 - 4x + 3"), "fr");
  const id = m.rows[0].id;
  m.setText(id, "x^3 - 3x");
  assert.equal(m.rows[0].label, "y = x³ − 3x");
  assert.equal(m.rows[0].error, null);
  assert.ok(m.live && m.edited && m.view);
  const pts = m.computePoints().map((p) => [p.kind, p.xt]);
  assert.ok(pts.some(([k, x]) => k === "max" && x === "−1") && pts.some(([k, x]) => k === "min" && x === "1"), JSON.stringify(pts));
  m.setText(id, "x^3 - 3x +");
  assert.deepEqual(m.rows[0].error, { code: "incomplete", detail: "" });
  assert.equal(m.rows[0].label, "y = x³ − 3x"); // still drawn
  assert.equal(m.functions().length, 1);
  near(m.functions()[0].f(2), 2);
  for (const [text, code] of [["sin(x", "missing"], ["foo(x)", "name"], ["x!", "factorial"], ["2 # x", "char"], ["x ; 2x", "many"],
                              ["sin", "argument"], ["x = 3", "x-alone"], ["x + t", "use-x"], ["r = x", "polar-theta"]]) { // prettier-ignore
    m.setText(id, text);
    assert.equal(m.rows[0].error?.code, code, text);
  }
  m.setText(id, "x^2-4x");
  assert.equal(m.rows[0].error, null);
  assert.equal(m.tidy(id), "y = x² − 4x"); // the box shows Bird's notation, which reads back as the same curve
  m.setText(id, "   ");
  assert.equal(m.rows[0].curve, null);
  assert.equal(m.rows[0].error, null);
  assert.equal(m.snapshot().curves.length, 0);
});

test("free letters typed in the card are sliders: default 1, bounds and step, the curve follows", () => {
  const m = PlotModel.from(widget("x^2 - 4x + 3"), "fr");
  const id = m.rows[0].id;
  m.setText(id, "a x^2 + b x + c");
  assert.deepEqual(Object.keys(m.params), ["a", "b", "c"]);
  assert.deepEqual(m.params.a, { value: 1, min: -5, max: 5, step: 0.1 });
  const f = m.functions()[0].f;
  near(f(2), 7);
  assert.ok(m.setParam("a", "value", "-2"));
  near(f(2), -5); // the compiled function reads the slider: nothing is parsed again
  assert.ok(m.setParam("a", "value", 9));
  assert.equal(m.params.a.max, 9); // a value typed past a bound moves the bound
  assert.ok(m.setParam("b", "min", 7));
  assert.deepEqual([m.params.b.min, m.params.b.max, m.params.b.value], [7, 8, 7]);
  assert.equal(m.setParam("c", "step", 0), false);
  assert.equal(m.setParam("c", "value", "abc"), false);
  assert.equal(m.setParam("z", "value", 1), false);
  m.setText(id, "a x");
  assert.deepEqual(Object.keys(m.params), ["a"]); // a letter that left the formulas takes its slider away
  assert.equal(m.params.a.value, 9);
  m.setText(id, "a b c d k m n x");
  assert.equal(m.rows[0].error?.code, "params");
  // the harness's own grammar has no parameter: only the card's
  assert.throws(() => parse("a x"), PlotError);
  assert.equal(evaluate(parse("a x", { params: true }), { a: 3, x: 2 }), 6);
});

test("at most four curves of one kind; hide, show, remove; the last row is emptied, never removed", () => {
  const m = PlotModel.from(widget("sin(x) ; cos(x)", [-2 * Math.PI, 2 * Math.PI]), "fr");
  assert.equal(MAX_CURVES, 4);
  const third = m.add();
  assert.equal(third.k, 3);
  m.setText(third.id, "x/2");
  const fourth = m.add();
  assert.equal(m.canAdd, false);
  assert.equal(m.add(), null);
  m.setText(fourth.id, "r = 1 + cos θ");
  assert.equal(fourth.error?.code, "kind"); // functions and a polar curve do not share a graph
  m.toggle(m.rows[0].id);
  assert.deepEqual(m.functions().map((c) => c.label), ["y = cos x", "y = x/2"]);
  assert.deepEqual(m.snapshot().curves.map((c) => c.k), [2, 3]); // a curve keeps its colour when another is hidden
  m.toggle(m.rows[0].id);
  m.remove(m.rows[1].id);
  m.remove(fourth.id);
  assert.deepEqual(m.rows.map((r) => r.label), ["y = sin x", "y = x/2"]);
  assert.equal(m.add().k, 2); // the freed colour is taken again
  m.remove(m.rows[2].id);
  m.remove(m.rows[1].id);
  m.remove(m.rows[0].id);
  assert.equal(m.rows.length, 1);
  assert.equal(m.rows[0].text, "");
  // alone, a row may become another kind of curve: the window is then the harness's for that curve
  m.setText(m.rows[0].id, "r = 1 + cos θ");
  assert.equal(m.kind, "polar");
  assert.equal(m.var, "θ");
  const snap = m.snapshot();
  assert.ok(snap.view.equal && snap.curves[0].xy.length === 301);
  assert.deepEqual(snap.range, [0, 2 * Math.PI]);
});

test("zoom keeps the point under the pointer, pan moves by fractions of the window, limits never distort", () => {
  const w = widget("x^2 - 4x + 3", [-2, 6]);
  const m = PlotModel.from(w, "fr");
  m.adopt({ x: w.view.x, y: w.view.y });
  const before = structuredClone(m.view);
  const ax = before.x[0] + 0.25 * (before.x[1] - before.x[0]);
  m.zoom(0.5, 0.25, 0.5);
  near(m.view.x[1] - m.view.x[0], 4);
  near(m.view.x[0] + 0.25 * (m.view.x[1] - m.view.x[0]), ax);
  near(m.view.y[1] - m.view.y[0], (before.y[1] - before.y[0]) / 2);
  assert.ok(m.live && m.touched && !m.edited);
  m.pan(0.5, -0.25);
  near(m.view.x[0], -1 + 2);
  for (let i = 0; i < 200; i++) m.zoom(0.5);
  const tiny = m.view.x[1] - m.view.x[0];
  assert.ok(tiny > 0 && Number.isFinite(tiny));
  for (let i = 0; i < 400; i++) m.zoom(2);
  assert.ok(m.view.x[1] - m.view.x[0] <= 4e9);
  const ratio = (m.view.y[1] - m.view.y[0]) / (m.view.x[1] - m.view.x[0]);
  near(ratio, (before.y[1] - before.y[0]) / (before.x[1] - before.x[0]), 1e-6);
  // « recentrer » on an unedited card is the harness's own picture again
  m.fit();
  assert.equal(m.view, null);
  assert.equal(m.live, false);
});

test("a log axis is zoomed and panned in decades and stays positive", () => {
  const w = widget("x^3", [0.1, 100], { logx: true, logy: true });
  const m = PlotModel.from(w, "fr");
  assert.ok(m && m.logx && m.logy);
  m.adopt({ x: w.view.x, y: w.view.y });
  near(m.view.x[0], -1);
  near(m.view.x[1], 2);
  m.pan(-1, 0);
  m.zoom(2);
  const snap = m.snapshot(100);
  assert.ok(snap.view.x[0] > 0 && snap.view.y[0] > 0);
  near(Math.log10(snap.view.x[1] / snap.view.x[0]), 6);
  assert.ok(snap.curves[0].y.every((v) => v === null || v > 0));
});

test("the remarkable points are those of the window on screen, with the harness's method and texts", () => {
  const w = widget("sin(x) ; cos(x)", [-2 * Math.PI, 2 * Math.PI]);
  const m = PlotModel.from(w, "fr");
  m.adopt({ x: w.view.x, y: w.view.y });
  assert.deepEqual(m.computePoints().map((p) => [p.kind, p.curve, p.xt, p.yt]), w.points.map((p) => [p.kind, p.curve, p.xt, p.yt]));
  m.view.x = [0.5, 3.5];
  m.points = null;
  const pts = m.computePoints();
  assert.deepEqual(pts.map((p) => [p.kind, p.curve, p.xt]), [["root", 0, "π"], ["max", 0, "π/2"], ["root", 1, "π/2"], ["min", 1, "π"], ["cross", 0, "π/4"]]); // prettier-ignore
  assert.equal(pts[4].yt, "0,70711");
  const en = PlotModel.from(w, "en");
  en.adopt({ x: [0.5, 3.5], y: [-1, 1] });
  assert.equal(en.computePoints()[4].yt, "0.70711");
});

test("the derivative is the harness's; « Réinitialiser » returns to the harness's result", () => {
  const w = widget("x^2 - 4x + 3", null, { derivative: true });
  const m = PlotModel.from(w, "fr");
  assert.equal(m.derivative, true);
  assert.deepEqual(m.functions().map((c) => [c.label, c.role, c.k]), [["y = x² − 4x + 3", "f", 1], ["(x² − 4x + 3)′", "derivative", 2]]); // prettier-ignore
  near(m.functions()[1].f(3), 2, 1e-6);
  m.setDerivative(false);
  m.setText(m.rows[0].id, "k x");
  m.setParam("k", "value", 3);
  m.add();
  assert.ok(m.live);
  m.reset();
  assert.equal(m.live, false);
  assert.equal(m.derivative, true);
  assert.deepEqual(m.rows.map((r) => r.text), ["y = x² − 4x + 3"]);
  assert.deepEqual(m.params, {});
  assert.equal(m.view, null);
});

test("a parametric curve keeps its range of t while the window moves", () => {
  const w = widget("x = cos t, y = sin 2t");
  const m = PlotModel.from(w, "fr");
  assert.equal(m.kind, "parametric");
  m.adopt({ x: [-2, 2], y: [-1.5, 1.5] });
  m.zoom(2);
  const snap = m.snapshot();
  assert.deepEqual(snap.range, [0, 2 * Math.PI]);
  assert.equal(snap.curves[0].xy.length, 301);
  near(snap.curves[0].xy[0][0], 1);
  assert.equal(snap.edited, false);
  m.setText(m.rows[0].id, "(a cos t, sin 2t)");
  assert.deepEqual(Object.keys(m.params), ["a"]);
  m.setParam("a", "value", 2);
  near(m.snapshot().curves[0].xy[0][0], 2);
});
