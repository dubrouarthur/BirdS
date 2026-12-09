// The scientific grapher's sampling and remarkable points in the browser: the harness's method
// (birds/harness/plotmath.py: compute, roots_of, extrema_of, _cuts…) written the same way, so that the points the
// card recomputes after a zoom or an edit are the ones the harness would give on that window. Pure: no DOM.
// tests/test_plot_parity.py compares both sides on the same curves.
import { compileFn, functions, numText, roundSig } from "./plot-eval.js";

export const N_CARTESIAN = 241; // points per function (the x grid is implied by the view: x0, x1, n)
export const N_CURVE = 301; // points per parametric or polar curve
export const N_FINE = 2001; // grid of the root and extremum search
export const MAX_POINTS = 8; // remarkable points per kind and curve
export const DEFAULT_X = [-10, 10];
const TRIG = ["sin", "cos", "tan"];
const fin = Number.isFinite;

export function grid(a, b, n, log) {
  const out = new Array(n);
  if (log) {
    const la = Math.log10(a);
    const lb = Math.log10(b);
    for (let i = 0; i < n; i++) out[i] = 10 ** (la + ((lb - la) * i) / (n - 1));
  } else for (let i = 0; i < n; i++) out[i] = a + ((b - a) * i) / (n - 1);
  return out;
}

/** A value on its axis: itself, its log10 on a log axis, null when it has no place there. */
export function tf(v, log) {
  if (v === null || !fin(v)) return null;
  if (log) return v > 0 ? Math.log10(v) : null;
  return v;
}

/** The bounds of what to show: every value, unless a few huge ones (an asymptote) would flatten the rest. */
export function robust(vals) {
  const v = [...vals].sort((p, q) => p - q);
  let lo = v[0];
  let hi = v[v.length - 1];
  const q1 = v[Math.trunc(0.03 * (v.length - 1))];
  const q9 = v[Math.trunc(0.97 * (v.length - 1))];
  const core = q9 - q1;
  if (core > 0 && hi - lo > 6 * core) {
    lo = q1 - 0.25 * core;
    hi = q9 + 0.25 * core;
  }
  return [lo, hi];
}

export function pad(lo, hi, withZero) {
  if (hi - lo < 1e-12) {
    const d = Math.max(1, Math.abs(lo) * 0.5);
    [lo, hi] = [lo - d, hi + d];
  }
  let span = hi - lo;
  if (withZero && lo > 0 && lo < 0.35 * span) lo = 0;
  if (withZero && hi < 0 && -hi < 0.35 * span) hi = 0;
  span = hi - lo;
  return [lo - 0.06 * span, hi + 0.06 * span];
}

/** Indices i where the segment i → i+1 must not be drawn: a hole, or a jump the midpoint does not bridge
 * (tan, 1/x): a continuous segment's middle lies between its ends, an asymptote's does not. */
export function cuts(xs, ys, f, span, tx, ty) {
  const out = [];
  for (let i = 0; i < ys.length - 1; i++) {
    const a = ys[i];
    const b = ys[i + 1];
    if (a === null || b === null) {
      out.push(i);
      continue;
    }
    if (Math.abs(b - a) <= 0.25 * span) continue;
    const lo = Math.min(a, b) - 1e-9 * span;
    const hi = Math.max(a, b) + 1e-9 * span;
    for (const k of [0.25, 0.5, 0.75]) {
      const m = ty(f(tx(xs[i], xs[i + 1], k)));
      if (m === null || !(lo <= m && m <= hi)) {
        out.push(i);
        break;
      }
    }
  }
  return out;
}

export function clamp(v, lo, hi) {
  if (v === null) return null;
  const span = hi - lo;
  return Math.max(lo - 4 * span, Math.min(hi + 4 * span, v));
}

function bisect(g, a, b, ga) {
  for (let n = 0; n < 80; n++) {
    const m = (a + b) / 2;
    const gm = g(m);
    if (!fin(gm)) return NaN;
    if (gm === 0) return m;
    if (gm > 0 === ga > 0) [a, ga] = [m, gm];
    else b = m;
    if (b - a <= 1e-15 * Math.max(1, Math.abs(a))) break;
  }
  return (a + b) / 2;
}

function goldenMin(g, a, b) {
  const r = (Math.sqrt(5) - 1) / 2;
  let c = b - r * (b - a);
  let d = a + r * (b - a);
  for (let n = 0; n < 90; n++) {
    if (g(c) < g(d)) b = d;
    else a = c;
    c = b - r * (b - a);
    d = a + r * (b - a);
  }
  return (a + b) / 2;
}

function dedupe(xs, eps) {
  const out = [];
  for (const x of [...xs].sort((p, q) => p - q)) if (!out.length || x - out[out.length - 1] > eps) out.push(x);
  return out;
}

/** Zeros of g on [a, b]: sign changes refined by bisection (a pole is not a zero: |g| must be small there),
 * and touching zeros (« x² ») found as small minima of |g|. */
export function rootsOf(g, a, b, log, tol) {
  const xs = grid(a, b, N_FINE, log);
  const gs = xs.map(g);
  const out = [];
  for (let i = 0; i < xs.length - 1; i++) {
    const ga = gs[i];
    const gb = gs[i + 1];
    if (!(fin(ga) && fin(gb))) continue;
    if (ga === 0) out.push(xs[i]);
    else if (ga > 0 !== gb > 0 && gb !== 0) {
      const r = bisect(g, xs[i], xs[i + 1], ga);
      if (fin(r) && Math.abs(g(r)) <= tol) out.push(r);
    } else if (
      i > 0 &&
      fin(gs[i - 1]) &&
      Math.abs(ga) <= Math.abs(gs[i - 1]) &&
      Math.abs(ga) < Math.abs(gb) &&
      ga > 0 === gb > 0 &&
      gb > 0 === gs[i - 1] > 0
    ) {
      const r = goldenMin((x) => Math.abs(g(x)), xs[i - 1], xs[i + 1]);
      if (Math.abs(g(r)) <= tol * 1e-3) out.push(r);
    }
  }
  const n = xs.length;
  for (const [k, outX] of [[0, xs[0] - (xs[1] - xs[0])], [n - 1, xs[n - 1] + (xs[n - 1] - xs[n - 2])]]) {
    // a zero on a bound (« sin x » on [−2π, 2π]): tiny there and of the other sign just beyond it (« e^(−x²) »
    // is tiny at ±10 too, but never crosses)
    const gOut = !log || outX > 0 ? g(outX) : NaN;
    if (fin(gs[k]) && Math.abs(gs[k]) <= tol * 1e-3 && fin(gOut) && (gs[k] === 0 || gOut > 0 !== gs[k] > 0)) out.push(xs[k]);
  }
  return dedupe(out, (b - a) * 1e-7);
}

/** After a flat run from i: +1 if the curve goes up, −1 if down, 0 if it stays flat or stops. */
function next(ys, i) {
  for (let j = i + 1; j < ys.length; j++) {
    const v = ys[j];
    if (!fin(v)) return 0;
    if (v !== ys[i]) return v > ys[i] ? 1 : -1;
  }
  return 0;
}

/** Local maxima and minima strictly inside [a, b]: a sign change of the slope, refined as a zero of the
 * symmetric difference; none next to a hole or a jump. A list of [kind, x]. */
export function extremaOf(f, a, b, log, span) {
  const xs = grid(a, b, N_FINE, log);
  const ys = xs.map(f);
  const out = [];
  for (let i = 1; i < xs.length - 1; i++) {
    const y0 = ys[i - 1];
    const y1 = ys[i];
    const y2 = ys[i + 1];
    if (!(fin(y0) && fin(y1) && fin(y2))) continue;
    const d1 = y1 - y0;
    const d2 = y2 - y1;
    if (Math.abs(d1) + Math.abs(d2) > 0.5 * span) continue; // a jump, not a turn
    const kind =
      d1 > 0 && d2 <= 0 && (d2 < 0 || next(ys, i) < 0) ? "max" : d1 < 0 && d2 >= 0 && (d2 > 0 || next(ys, i) > 0) ? "min" : "";
    if (!kind) continue;
    const step = log ? xs[i] * 1e-7 : (b - a) * 1e-7;
    const slope = (x) => f(x + step) - f(x - step);
    const lo = xs[i - 1];
    const hi = xs[i + 1];
    const sl = slope(lo);
    const sh = slope(hi);
    const x = fin(sl) && fin(sh) && sl > 0 !== sh > 0 ? bisect(slope, lo, hi, sl) : goldenMin(kind === "max" ? (v) => -f(v) : f, lo, hi);
    if (fin(x) && fin(f(x))) out.push([kind, x]);
  }
  const seen = [];
  for (const [k, x] of out) if (!seen.length || Math.abs(x - seen[seen.length - 1][1]) > (b - a) * 1e-6) seen.push([k, x]);
  return seen;
}

/** Roots, extrema, y-intercept and value at `at` of each function, then the intersections of each pair. */
export function cartesianPoints(fns, a, b, logx, span, at = null) {
  const pts = [];
  const tol = Math.max(1e-9, 1e-7 * span);
  fns.forEach((f, j) => {
    const rs = rootsOf(f, a, b, logx, tol);
    for (const x of rs.slice(0, MAX_POINTS)) pts.push({ kind: "root", curve: j, x, y: 0 });
    if (rs.length > MAX_POINTS) pts.push({ kind: "more_roots", curve: j, n: rs.length });
    for (const [k, x] of extremaOf(f, a, b, logx, span).slice(0, MAX_POINTS)) pts.push({ kind: k, curve: j, x, y: f(x) });
    if (a < 0 && b > 0 && fin(f(0)) && !pts.some((p) => p.curve === j && Math.abs(p.x ?? 1) < 1e-12))
      pts.push({ kind: "yint", curve: j, x: 0, y: f(0) });
    if (at !== null && a <= at && at <= b) pts.push({ kind: "at", curve: j, x: at, y: f(at) });
  });
  for (let i = 0; i < fns.length; i++)
    for (let j = i + 1; j < fns.length; j++) {
      const xs = rootsOf((x) => fns[i](x) - fns[j](x), a, b, logx, tol);
      for (const x of xs.slice(0, MAX_POINTS)) pts.push({ kind: "cross", curve: i, with: j, x, y: fns[i](x) });
    }
  const clean = [];
  for (const p of pts)
    if (p.kind === "more_roots") clean.push(p);
    else if (fin(p.x) && fin(p.y)) clean.push({ ...p, x: roundSig(p.x, 12), y: roundSig(p.y, 12) });
  return clean;
}

/** The derivative the harness draws: a symmetric difference. */
export function derivativeOf(f) {
  return (x) => {
    const s = Math.max(Math.abs(x), 1) * 1e-6;
    return (f(x + s) - f(x - s)) / (2 * s);
  };
}

export const polarXY = (r) => (t) => {
  const v = r(t);
  return fin(v) ? [v * Math.cos(t), v * Math.sin(t)] : [NaN, NaN];
};
export const paramXY = (fx, fy) => (t) => [fx(t), fy(t)];

/** The (x, y) function of a parametric or polar curve; `params`: the values of its free letters. */
export function curveXY(curve, params = null) {
  return curve.kind === "polar"
    ? polarXY(compileFn(curve.trees[0], params))
    : paramXY(compileFn(curve.trees[0], params), compileFn(curve.trees[1], params));
}

export function defaultRange(curves, logx) {
  if (logx) return [0.01, 100];
  if (
    curves.length &&
    curves.every((c) => {
      const fs = c.kind === "cartesian" ? [...functions(c.trees[0])] : [];
      return fs.length && fs.every((n) => TRIG.includes(n));
    })
  )
    return [-2 * Math.PI, 2 * Math.PI];
  return DEFAULT_X;
}

/** One function on a window the reader chose: its values on the grid of `view` (x and y in real units), cut at
 * holes and jumps, held within the frame like the harness's. */
export function sampleFunction(f, view, n, logx, logy) {
  const xs = grid(view.x[0], view.x[1], n, logx);
  const ty = (v) => tf(v, logy);
  const tys = xs.map((x) => ty(f(x)));
  const lo = tf(view.y[0], logy);
  const hi = tf(view.y[1], logy);
  const tx = (x0, x1, k) => (logx ? 10 ** (Math.log10(x0) + (Math.log10(x1) - Math.log10(x0)) * k) : x0 + (x1 - x0) * k);
  const cut = cuts(xs, tys, f, hi - lo, tx, ty);
  const y = tys.map((v) => {
    const c = clamp(v, lo, hi);
    return c === null ? null : logy ? 10 ** c : c;
  });
  return { y, cuts: cut };
}

/** One parametric or polar curve on its parameter range, for the window `view`. */
export function sampleCurve(xy, range, view, n = N_CURVE) {
  const ts = grid(range[0], range[1], n, false);
  const pts = ts.map(xy);
  const span = Math.max(view.x[1] - view.x[0], view.y[1] - view.y[0]);
  return { xy: flat(pts, view), cuts: curveCuts(pts, ts, xy, span), ts };
}

function curveCuts(pts, ts, xy, span) {
  const out = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const p = pts[i];
    const q = pts[i + 1];
    if (![...p, ...q].every(fin)) out.push(i);
    else {
      const gap = Math.hypot(q[0] - p[0], q[1] - p[1]);
      if (gap > 0.25 * span) {
        const m = xy((ts[i] + ts[i + 1]) / 2);
        if (!m.every(fin) || Math.hypot(m[0] - p[0], m[1] - p[1]) > gap) out.push(i);
      }
    }
  }
  return out;
}

function flat(pts, view) {
  return pts.map(([x, y]) => (fin(x) && fin(y) ? [clamp(x, view.x[0], view.x[1]), clamp(y, view.y[0], view.y[1])] : null));
}

/** The harness's whole computation for a list of curves (plotmath.compute): what it would draw when asked for
 * these formulas, window chosen like it does. Throws a string code when nothing can be drawn. */
export function compute(curves, rng = null, { logx = false, logy = false, derivative = false, at = null, params = null } = {}) {
  const kind = curves[0].kind;
  if (curves.some((c) => c.kind !== kind)) throw new Error("kind");
  if (kind !== "cartesian") return computeCurve(curves, kind, rng, at, params);
  logy = logy || false;
  const [a, b] = rng || defaultRange(curves, logx);
  if (logx && a <= 0) throw new Error("logx");
  const fns = curves.map((c) => compileFn(c.trees[0], params));
  const labels = curves.map((c) => c.label);
  const roles = curves.map(() => "f");
  if (derivative)
    curves.forEach((c, i) => {
      fns.push(derivativeOf(fns[i]));
      labels.push(derivativeLabel(labels[i]));
      roles.push("derivative");
    });
  const xs = grid(a, b, N_CARTESIAN, logx);
  const ty = (v) => tf(v, logy);
  const tys = fns.map((f) => xs.map((x) => ty(f(x))));
  const finite = tys.flat().filter((v) => v !== null);
  if (!finite.length) throw new Error("empty");
  const [lo, hi] = pad(...robust(finite), !logy);
  const span = hi - lo;
  const tx = (x0, x1, k) => (logx ? 10 ** (Math.log10(x0) + (Math.log10(x1) - Math.log10(x0)) * k) : x0 + (x1 - x0) * k);
  const out = fns.map((f, j) => ({
    label: labels[j],
    role: roles[j],
    y: tys[j].map((v) => {
      const c = clamp(v, lo, hi);
      return c === null ? null : roundSig(logy ? 10 ** c : c, 4);
    }),
    cuts: cuts(xs, tys[j], f, span, tx, ty),
  }));
  const [ylo, yhi] = logy ? [10 ** lo, 10 ** hi] : [lo, hi];
  const view = { x: [roundSig(a, 8), roundSig(b, 8)], y: [roundSig(ylo, 6), roundSig(yhi, 6)], n: N_CARTESIAN };
  const points = cartesianPoints(fns.slice(0, curves.length), a, b, logx, logy ? yhi - ylo : span, at);
  if (rng === null && !logx && a === DEFAULT_X[0] && b === DEFAULT_X[1]) {
    // no interval asked: the window that shows the remarkable points (« x² − 4x + 3 »: [−1,5 ; 5,5], not ±10)
    const seen = points.filter((p) => ["root", "min", "max", "cross", "at"].includes(p.kind)).map((p) => p.x);
    if (seen.length) {
      const mn = Math.min(...seen);
      const mx = Math.max(...seen);
      const mid = (mn + mx) / 2;
      const half = (Math.max(mx - mn, 4) / 2) * 1.75;
      const na = Math.floor((mid - half) * 2) / 2;
      const nb = Math.ceil((mid + half) * 2) / 2;
      if (nb - na < 0.8 * (b - a)) return { ...compute(curves, [na, nb], { logx, logy, derivative, at, params }), auto_range: true };
    }
  }
  return { kind: "cartesian", xscale: logx ? "log" : "linear", yscale: logy ? "log" : "linear", view, curves: out, points, range: [a, b] };
}

export function derivativeLabel(label) {
  return label.startsWith("y = ") ? `(${label.slice(4)})′` : `${label}′`;
}

function computeCurve(curves, kind, rng, at, params) {
  const [a, b] = rng || [0, 2 * Math.PI];
  if (b - a > 200 * Math.PI) throw new Error("wide");
  const ts = grid(a, b, N_CURVE, false);
  const fxy = curves.map((c) => curveXY(c, params));
  const all = fxy.map((xy) => ts.map(xy));
  const good = all.flat().filter((p) => fin(p[0]) && fin(p[1]));
  if (!good.length) throw new Error("empty");
  const [xlo, xhi] = pad(...robust(good.map((p) => p[0])), true);
  const [ylo, yhi] = pad(...robust(good.map((p) => p[1])), true);
  const span = Math.max(xhi - xlo, yhi - ylo);
  const out = curves.map((c, j) => ({
    label: c.label,
    role: "f",
    xy: all[j].map(([x, y]) => (fin(x) && fin(y) ? [roundSig(clamp(x, xlo, xhi), 4), roundSig(clamp(y, ylo, yhi), 4)] : null)),
    cuts: curveCuts(all[j], ts, fxy[j], span),
  }));
  const points = [];
  if (at !== null && a <= at && at <= b)
    fxy.forEach((xy, j) => {
      const [x, y] = xy(at);
      if (fin(x) && fin(y)) points.push({ kind: "at", curve: j, t: roundSig(at, 12), x: roundSig(x, 12), y: roundSig(y, 12) });
    });
  const view = { x: [roundSig(xlo, 6), roundSig(xhi, 6)], y: [roundSig(ylo, 6), roundSig(yhi, 6)], equal: true };
  return { kind, xscale: "linear", yscale: "linear", view, curves: out, points, range: [a, b] };
}

/** The points as the card lists them: the harness's « xt », « yt », « tt » texts (5 significant digits). */
export function withTexts(points, lang) {
  const txt = (v) => numText(fin(v) ? roundSig(v, 10) : v, lang, 5);
  return points.map((p) => {
    if (p.kind === "more_roots") return p;
    const q = { ...p, xt: txt(p.x), yt: txt(p.y) };
    if ("t" in p) q.tt = txt(p.t);
    return q;
  });
}
