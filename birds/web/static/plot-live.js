// The scientific graph card's state once a reader touches it (plot.js draws it): the list of formulas as they edit
// it, the sliders of their free letters, the window they zoom and pan, the derivative. The first state is the
// harness's result, untouched; everything after it is computed here from the reader's own formulas, with the
// harness's grammar (plot-eval.js) and method (plot-calc.js). Pure: no DOM.
import { PlotError, compileFn, parameters, readCurves } from "./plot-eval.js";
import * as C from "./plot-calc.js";

export const MAX_CURVES = 4; // as the tool (tools/opendata/plot.py)
export const MAX_PARAMS = 6;
export const SLIDER = { value: 1, min: -5, max: 5, step: 0.1 };
const VAR = { cartesian: "x", parametric: "t", polar: "θ" };
const fin = Number.isFinite;
const log10 = Math.log10;

function close(a, b) {
  return Math.abs(a - b) <= 2e-3 * Math.max(Math.abs(a), Math.abs(b)) + 1e-9;
}

/** The harness's curve, read again by the browser's grammar: null unless it gives the values that were sent. */
function reread(w, c, lang) {
  for (const text of [c.src, c.label]) {
    if (typeof text !== "string" || !text) continue;
    let curve;
    try {
      [curve] = readCurves(text, lang, 1);
    } catch (e) {
      if (e instanceof PlotError) continue;
      throw e;
    }
    if (curve.kind !== w.kind || !agrees(w, c, curve)) continue;
    return curve;
  }
  return null;
}

function agrees(w, c, curve) {
  const [a, b] = w.range || w.view.x;
  const logx = w.xscale === "log";
  const logy = w.yscale === "log";
  let bad = 0;
  let n = 0;
  if (curve.kind === "cartesian") {
    if (!Array.isArray(c.y) || c.y.length < 2 || (logx && !(a > 0))) return false;
    const f = compileFn(curve.trees[0]);
    const lo = C.tf(w.view.y[0], logy);
    const hi = C.tf(w.view.y[1], logy);
    C.grid(a, b, c.y.length, logx).forEach((x, i) => {
      const got = C.clamp(C.tf(f(x), logy), lo, hi);
      const sent = C.tf(c.y[i] ?? null, logy);
      n += 1;
      // a log axis is compared on both scales: the values were rounded as numbers, then placed as logarithms
      if ((got === null) !== (sent === null) || (got !== null && !close(got, sent) && !(logy && close(10 ** got, 10 ** sent)))) bad += 1;
    });
  } else {
    if (!Array.isArray(c.xy) || c.xy.length < 2) return false;
    const xy = C.curveXY(curve);
    C.grid(a, b, c.xy.length, false).forEach((t, i) => {
      const [x, y] = xy(t);
      const sent = c.xy[i];
      n += 1;
      const ok = fin(x) && fin(y);
      if (ok !== Array.isArray(sent)) bad += 1;
      else if (ok && !(close(C.clamp(x, ...w.view.x), sent[0]) && close(C.clamp(y, ...w.view.y), sent[1]))) bad += 1;
    });
  }
  return bad <= 0.01 * n; // a step function may differ by one sample
}

export class PlotModel {
  /** null when the browser cannot recompute what the harness drew (the card then stays a picture). */
  static from(w, lang = "fr") {
    if (!w || !w.view || !Array.isArray(w.curves) || !VAR[w.kind]) return null;
    const base = w.curves.filter((c) => c.role !== "derivative");
    if (!base.length || base.length > MAX_CURVES) return null;
    const curves = base.map((c) => reread(w, c, lang));
    if (curves.some((c) => !c)) return null;
    return new PlotModel(w, lang, curves);
  }

  constructor(w, lang, curves) {
    this.w = w;
    this.lang = lang;
    this.first = curves;
    this.seq = 0;
    this.reset();
  }

  /** Back to the harness's result. */
  reset() {
    const w = this.w;
    this.kind = w.kind;
    this.logx = w.xscale === "log";
    this.logy = w.yscale === "log";
    this.rows = this.first.map((curve, j) => ({
      id: ++this.seq,
      text: curve.label,
      label: curve.label,
      curve,
      error: null,
      hidden: false,
      k: (j % 6) + 1,
    }));
    this.params = {}; // name → { value, min, max, step }
    this.env = {}; // name → value, read by the compiled functions
    this.derivative = !!w.derivative || w.curves.some((c) => c.role === "derivative");
    this.tangent = false;
    const at = (w.points || []).find((p) => p.kind === "at");
    this.at = at ? (this.kind === "cartesian" ? at.x : at.t) ?? null : null;
    this.trange = [...(w.range || [0, 2 * Math.PI])];
    this.view = null; // { x: [a, b], y: [c, d] } on the axes' own scale (log10 on a log axis); null: the harness's
    this.loose = false; // the window is a curve's box, not yet fitted to equal units by the picture
    this.touched = false; // the reader moved the window
    this.edited = false; // the reader changed a formula, a slider or a switch
    this.points = null;
    this.fns = null;
  }

  get var() {
    return VAR[this.kind];
  }

  /** Something differs from what the harness sent. */
  get live() {
    return this.edited || this.view !== null;
  }

  get shown() {
    return this.rows.filter((r) => r.curve && !r.hidden);
  }

  row(id) {
    return this.rows.find((r) => r.id === id);
  }

  // ---------------------------------------------------------------- the formulas

  /** A formula as it is typed: read at once; when it does not parse, the row keeps its last curve and says why. */
  setText(id, text) {
    const row = this.row(id);
    if (!row) return;
    row.text = text;
    this.edited = true;
    if (!String(text).trim()) {
      Object.assign(row, { curve: null, label: "", error: null });
      this.#after();
      return;
    }
    try {
      const [curve] = readCurves(text, this.lang, 1, { params: true });
      const others = this.rows.filter((r) => r !== row && r.curve);
      if (others.length && curve.kind !== this.kind) throw new PlotError("one kind of curve per graph", "kind");
      const names = new Set(others.flatMap((r) => r.curve.trees.flatMap(parameters)));
      for (const p of curve.trees.flatMap(parameters)) names.add(p);
      if (names.size > MAX_PARAMS) throw new PlotError("too many parameters", "params", String(MAX_PARAMS));
      Object.assign(row, { curve, label: curve.label, error: null });
      if (curve.kind !== this.kind) this.#setKind(curve.kind);
    } catch (e) {
      if (!(e instanceof PlotError)) throw e;
      row.error = { code: e.code, detail: e.detail };
    }
    this.#after();
  }

  /** The row's text as Bird writes it (« x^2-4x » → « y = x² − 4x »), when that reads back as the same curve. */
  tidy(id) {
    const row = this.row(id);
    if (!row || row.error || !row.curve || row.text === row.label) return row?.text ?? "";
    try {
      const [again] = readCurves(row.label, this.lang, 1, { params: true });
      if (again.kind !== row.curve.kind || again.trees.length !== row.curve.trees.length) return row.text;
      for (let i = 0; i < again.trees.length; i++) {
        const f = compileFn(row.curve.trees[i], this.env);
        const g = compileFn(again.trees[i], this.env);
        for (const x of [-2.5, -0.3, 0.7, 1.9, 4.2]) {
          const [p, q] = [f(x), g(x)];
          if (fin(p) !== fin(q) || (fin(p) && Math.abs(p - q) > 1e-9 * Math.max(1, Math.abs(p)))) return row.text;
        }
      }
      row.text = row.label;
    } catch (e) {
      if (!(e instanceof PlotError)) throw e;
    }
    return row.text;
  }

  get canAdd() {
    return this.rows.length < MAX_CURVES;
  }

  add() {
    if (!this.canAdd) return null;
    const used = new Set(this.rows.map((r) => r.k));
    const k = [1, 2, 3, 4, 5, 6].find((c) => !used.has(c)) || 1;
    const row = { id: ++this.seq, text: "", label: "", curve: null, error: null, hidden: false, k };
    this.rows.push(row);
    this.edited = true;
    return row;
  }

  remove(id) {
    if (this.rows.length <= 1) return this.setText(id, ""); // the last row is emptied, never taken away
    this.rows = this.rows.filter((r) => r.id !== id);
    this.edited = true;
    this.#after();
  }

  toggle(id) {
    const row = this.row(id);
    if (!row) return;
    row.hidden = !row.hidden;
    this.edited = true;
    this.#after();
  }

  setDerivative(on) {
    this.derivative = !!on && this.kind === "cartesian";
    this.edited = true;
    this.#after();
  }

  #setKind(kind) {
    this.kind = kind;
    if (kind !== "cartesian") {
      this.logx = this.logy = false;
      this.derivative = this.tangent = false;
    }
    this.trange = [0, 2 * Math.PI];
    this.at = null;
    this.touched = false; // another kind of curve: the window is chosen again
    this.view = null;
  }

  #after() {
    const names = [...new Set(this.rows.filter((r) => r.curve).flatMap((r) => r.curve.trees.flatMap(parameters)))].sort();
    for (const n of names) this.params[n] ||= { ...SLIDER };
    for (const n of Object.keys(this.params)) if (!names.includes(n)) delete this.params[n];
    for (const n of Object.keys(this.env)) delete this.env[n];
    for (const n of names) this.env[n] = this.params[n].value;
    this.points = null;
    this.fns = null;
    if (!this.touched) this.fit(); // the window was never moved: it follows the formulas, like the harness's
  }

  // ---------------------------------------------------------------- the sliders

  /** One field of a slider (value, min, max, step); the others follow so that min < max and min ≤ value ≤ max. */
  setParam(name, field, raw) {
    const p = this.params[name];
    const v = Number(raw);
    if (!p || !fin(v) || Math.abs(v) > 1e9) return false;
    if (field === "step") {
      if (!(v > 0)) return false;
      p.step = v;
    } else if (field === "min") {
      if (v >= p.max) p.max = v + Math.max(p.step, 1);
      p.min = v;
    } else if (field === "max") {
      if (v <= p.min) p.min = v - Math.max(p.step, 1);
      p.max = v;
    } else {
      p.value = v;
      if (v < p.min) p.min = v;
      if (v > p.max) p.max = v;
    }
    p.value = Math.max(p.min, Math.min(p.max, p.value));
    this.env[name] = p.value;
    this.edited = true;
    this.points = null;
    return true;
  }

  // ---------------------------------------------------------------- the window

  /** Take the window that is on screen (real units) as the one to move. */
  adopt(v) {
    if (this.view) return;
    const w = this.w;
    // the harness's own window: its exact bounds (the widget shows them rounded), so that a root on a bound stays one
    const own = this.kind === "cartesian" && w.kind === "cartesian" && w.range && v.x[0] === w.view.x[0] && v.x[1] === w.view.x[1];
    const x = own ? w.range : v.x;
    this.view = { x: x.map((u) => (this.logx ? log10(u) : u)), y: v.y.map((u) => (this.logy ? log10(u) : u)) };
  }

  #bound(range, log) {
    let [a, b] = range;
    const c = (a + b) / 2;
    const lim = log ? 300 : 2e9;
    const min = log ? 1e-6 : Math.max(1e-9, Math.abs(c) * 1e-10);
    let span = Math.max(min, Math.min(log ? 600 : 4e9, b - a));
    const mid = Math.max(-lim, Math.min(lim, c));
    if (!fin(span) || !fin(mid)) return range;
    [a, b] = [mid - span / 2, mid + span / 2];
    return [a, b];
  }

  /** Zoom by `f` (< 1: closer) around the point at fractions (fx, fy) of the frame, from its left and its bottom. */
  zoom(f, fx = 0.5, fy = 0.5) {
    const v = this.view;
    if (!v || !(f > 0)) return;
    const one = ([a, b], k, log) => {
      const c = a + (b - a) * k;
      return this.#bound([c + (a - c) * f, c + (b - c) * f], log);
    };
    const x = one(v.x, fx, this.logx);
    const y = one(v.y, fy, this.logy);
    // both axes or none: a limit reached on one never distorts the picture
    if (Math.abs(x[1] - x[0] - (v.x[1] - v.x[0]) * f) > 1e-9 * (x[1] - x[0]) || Math.abs(y[1] - y[0] - (v.y[1] - v.y[0]) * f) > 1e-9 * (y[1] - y[0]))
      return;
    this.view = { x, y };
    this.touched = true;
    this.points = null;
  }

  /** Move the window by fractions of its width and height (dx > 0: towards larger x). */
  pan(dx, dy) {
    const v = this.view;
    if (!v) return;
    const sx = (v.x[1] - v.x[0]) * dx;
    const sy = (v.y[1] - v.y[0]) * dy;
    this.view = { x: this.#bound([v.x[0] + sx, v.x[1] + sx], this.logx), y: this.#bound([v.y[0] + sy, v.y[1] + sy], this.logy) };
    this.touched = true;
    this.points = null;
  }

  /** The window the harness would choose for these formulas (its own when nothing was edited). */
  fit() {
    this.touched = false;
    this.points = null;
    if (!this.edited) {
      this.view = null;
      return;
    }
    const curves = this.shown.map((r) => r.curve);
    let got = null;
    if (curves.length) {
      const home = this.kind === this.w.kind ? this.w.range || null : null;
      const opts = { logx: this.logx, logy: this.logy, derivative: this.derivative, params: this.env };
      try {
        got = C.compute(curves, this.kind === "cartesian" ? home : this.trange, opts);
      } catch {
        got = null; // no value on this window: the one on screen stays
      }
    }
    const gx = got && this.kind === "cartesian" ? got.range : got?.view.x; // a function's exact bounds, not their rounding
    if (got) this.view = { x: gx.map((u) => (this.logx ? log10(u) : u)), y: got.view.y.map((u) => (this.logy ? log10(u) : u)) };
    else if (!this.view && this.kind !== this.w.kind) this.view = { x: [-10, 10], y: [-10, 10] };
    // a parametric or polar curve: the box of the curve, which the picture widens to equal units (as for the harness's)
    this.loose = !!got && this.kind !== "cartesian";
  }

  // ---------------------------------------------------------------- what to draw

  /** The functions on screen, in the order they are drawn: the visible rows, then their derivatives. */
  functions() {
    if (this.fns) return this.fns;
    const rows = this.shown;
    const used = new Set(this.rows.map((r) => r.k));
    const free = [1, 2, 3, 4, 5, 6].filter((k) => !used.has(k));
    const out = rows.map((r) => ({
      row: r.id,
      label: r.label,
      role: "f",
      k: r.k,
      f: this.kind === "cartesian" ? compileFn(r.curve.trees[0], this.env) : null,
      xy: this.kind === "cartesian" ? null : C.curveXY(r.curve, this.env),
    }));
    if (this.derivative && this.kind === "cartesian")
      rows.forEach((r, i) => {
        out.push({ row: r.id, label: C.derivativeLabel(r.label), role: "derivative", k: free.length ? free[i % free.length] : r.k, f: C.derivativeOf(out[i].f), xy: null });
      });
    this.fns = out;
    return out;
  }

  /** The card's data for the window on screen, shaped like the harness's widget (plot.js draws both alike).
   * `n`: samples per function. Needs a window (`adopt`, `fit`). */
  snapshot(n = C.N_CARTESIAN) {
    const v = this.view;
    const real = (u, log) => (log ? 10 ** u : u);
    const view = { x: v.x.map((u) => real(u, this.logx)), y: v.y.map((u) => real(u, this.logy)), n };
    const fns = this.functions();
    let curves;
    if (this.kind === "cartesian")
      curves = fns.map((c) => ({ label: c.label, role: c.role, k: c.k, row: c.row, ...C.sampleFunction(c.f, view, n, this.logx, this.logy) }));
    else {
      view.equal = true;
      view.loose = !!this.loose;
      curves = fns.map((c) => ({ label: c.label, role: c.role, k: c.k, row: c.row, ...C.sampleCurve(c.xy, this.trange, view) }));
    }
    return {
      type: "plot",
      live: true,
      edited: this.edited,
      kind: this.kind,
      var: this.var,
      xscale: this.logx ? "log" : "linear",
      yscale: this.logy ? "log" : "linear",
      view,
      range: this.kind === "cartesian" ? [...view.x] : [...this.trange],
      curves,
      points: this.points || [],
      derivative: this.derivative,
      source: this.w.source,
    };
  }

  /** Roots, extrema, intersections… of the functions on screen, on the window on screen (the harness's method). */
  computePoints() {
    if (this.points) return this.points;
    const fns = this.functions().filter((c) => c.role === "f");
    let pts = [];
    if (this.view && fns.length) {
      if (this.kind === "cartesian") {
        const real = (u, log) => (log ? 10 ** u : u);
        const [a, b] = this.view.x.map((u) => real(u, this.logx));
        const [lo, hi] = this.view.y.map((u) => real(u, this.logy));
        pts = C.cartesianPoints(fns.map((c) => c.f), a, b, this.logx, hi - lo, this.at);
      } else if (this.at !== null && this.trange[0] <= this.at && this.at <= this.trange[1])
        fns.forEach((c, j) => {
          const [x, y] = c.xy(this.at);
          if (fin(x) && fin(y)) pts.push({ kind: "at", curve: j, t: this.at, x, y });
        });
    }
    this.points = C.withTexts(pts, this.lang);
    return this.points;
  }
}
