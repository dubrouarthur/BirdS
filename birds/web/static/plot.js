// Scientific graph card under an answer (plot_function): curves y = f(x), parametric and polar. The first picture is
// the harness's result, drawn as it was sent (birds/harness/plotmath.py samples the curves and computes their roots,
// extrema and intersections): axes with graded ticks (π multiples when the bounds are, decades on a log axis), a light
// grid, the formulas in readable notation, the points marked and listed, a text description for screen readers, PNG
// and SVG exports (chart.js).
// Then the card is a grapher: drag to move, wheel or pinch to zoom, a point that follows the curve, formulas edited in
// place, free letters turned into sliders, the derivative and a tangent. Everything after the first picture is computed
// from the reader's own formulas with the harness's grammar and method (plot-eval.js, plot-calc.js, plot-live.js) and
// « Réinitialiser » returns to the harness's result. Built with h() and createElementNS only (no innerHTML, no
// style attribute: CSP).
import { button, copyText, h, icon, state } from "./core.js";
import { exportPng, exportSvg, niceTicks, textWidth } from "./chart.js";
import { derivativeOf, grid } from "./plot-calc.js";
import { numText, roundSig } from "./plot-eval.js";
import { PlotModel } from "./plot-live.js";

const NS = "http://www.w3.org/2000/svg";
const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const PLOT_STRINGS = {
  fr: {
    title: "Graphique scientifique",
    "kind.cartesian": "Fonctions",
    "kind.parametric": "Courbe paramétrique",
    "kind.polar": "Courbe polaire",
    "scale.log": "échelle log",
    "axis.x": "axe des x logarithmique",
    "axis.y": "axe des y logarithmique",
    derivative: "dérivée",
    points: "Points remarquables",
    "pt.root": "Racine",
    "pt.max": "Maximum local",
    "pt.min": "Minimum local",
    "pt.cross": "Intersection",
    "pt.yint": "Ordonnée à l'origine",
    "pt.at": "Valeur",
    "pt.more": "{name} : {n} racines en tout",
    "pt.none": "Aucun point remarquable sur cet intervalle.",
    with: "avec {name}",
    role: "graphique scientifique",
    aria: "{title} : {curves}, pour {var} de {a} à {b}",
    desc: "{curves}, tracées pour {var} de {a} à {b} ; y affiché de {lo} à {hi}.",
    "desc.points": "Points calculés : {list}.",
    "desc.none": "Aucune courbe affichée.",
    hint: "Page suivante : parcourir les points",
    "hint.live": "Glisser : déplacer · clic puis molette : zoomer · T : suivre la courbe",
    "hint.touch": "Glisser : déplacer · pincer : zoomer · toucher : lire un point",
    moved: "vue déplacée",
    keys: "Au clavier : flèches pour déplacer la vue, + et − pour zoomer, 0 pour recentrer, T pour suivre la courbe (puis flèches gauche et droite, haut et bas pour changer de courbe), Page suivante et Page précédente pour les points remarquables, Échap pour quitter.",
    data: "Données",
    png: "PNG",
    svg: "SVG",
    copy: "Copier les points",
    copied: "Points copiés",
    next: "Pour continuer",
    "tip.at": "{var} = {v}",
    "tip.trace": "{name} : ({x} ; {y})",
    "tip.undef": "{name} : pas de valeur en {var} = {x}",
    slope: "pente {m}",
    and: " et ",
    tools: "Vue du graphique",
    "zoom.in": "Zoomer",
    "zoom.out": "Dézoomer",
    "zoom.fit": "Recentrer la vue",
    formulas: "Formules",
    formula: "Formule {n}",
    "ph.cartesian": "f(x) = …",
    "ph.polar": "r = …",
    "ph.parametric": "(x(t), y(t))",
    hide: "Masquer {name}",
    show: "Afficher {name}",
    remove: "Supprimer {name}",
    add: "Fonction",
    "add.long": "Ajouter une fonction",
    "opt.derivative": "Dérivée",
    "opt.tangent": "Tangente",
    reset: "Réinitialiser",
    "reset.long": "Revenir au graphique de Bird",
    edited: "modifié dans la fiche",
    param: "Paramètre {name}",
    "param.more": "Bornes et pas de {name}",
    "param.min": "min",
    "param.max": "max",
    "param.step": "pas",
    "err.syntax": "Formule non reconnue.",
    "err.char": "Caractère non reconnu : {d}",
    "err.name": "Nom inconnu : {d}. Écrivez avec x, des nombres, sin, cos, ln, √…",
    "err.number": "Nombre trop grand.",
    "err.long": "Formule trop longue.",
    "err.deep": "Trop de parenthèses imbriquées.",
    "err.factorial": "La factorielle n'est pas tracée.",
    "err.argument": "{d} attend un argument, par exemple {d}(x).",
    "err.incomplete": "Formule incomplète.",
    "err.unexpected": "Symbole inattendu : {d}",
    "err.missing": "Il manque {d}",
    "err.empty": "Formule vide.",
    "err.many": "Une seule courbe par ligne.",
    "err.param-t": "Une courbe paramétrique s'écrit avec t seulement.",
    "err.x-alone": "x = … demande aussi y = … (courbe paramétrique).",
    "err.polar-theta": "Une courbe polaire s'écrit avec θ seulement.",
    "err.use-x": "Écrivez la fonction avec x.",
    "err.kind": "Un seul type de courbe par graphique : fonctions, paramétrique ou polaire.",
    "err.params": "Au plus {d} paramètres.",
    "err.bound": "Un nombre est attendu.",
  },
  en: {
    title: "Scientific graph",
    "kind.cartesian": "Functions",
    "kind.parametric": "Parametric curve",
    "kind.polar": "Polar curve",
    "scale.log": "log scale",
    "axis.x": "logarithmic x axis",
    "axis.y": "logarithmic y axis",
    derivative: "derivative",
    points: "Remarkable points",
    "pt.root": "Root",
    "pt.max": "Local maximum",
    "pt.min": "Local minimum",
    "pt.cross": "Intersection",
    "pt.yint": "y-intercept",
    "pt.at": "Value",
    "pt.more": "{name}: {n} roots in all",
    "pt.none": "No remarkable point on this interval.",
    with: "with {name}",
    role: "scientific graph",
    aria: "{title}: {curves}, for {var} from {a} to {b}",
    desc: "{curves}, drawn for {var} from {a} to {b}; y shown from {lo} to {hi}.",
    "desc.points": "Computed points: {list}.",
    "desc.none": "No curve shown.",
    hint: "Page Down: step through the points",
    "hint.live": "Drag: move · click then wheel: zoom · T: follow the curve",
    "hint.touch": "Drag: move · pinch: zoom · tap: read a point",
    moved: "view moved",
    keys: "Keyboard: arrow keys move the view, + and − zoom, 0 recentres, T follows the curve (then left and right arrows, up and down to change curve), Page Down and Page Up step through the remarkable points, Escape leaves.",
    data: "Data",
    png: "PNG",
    svg: "SVG",
    copy: "Copy the points",
    copied: "Points copied",
    next: "Next",
    "tip.at": "{var} = {v}",
    "tip.trace": "{name}: ({x}, {y})",
    "tip.undef": "{name}: no value at {var} = {x}",
    slope: "slope {m}",
    and: " and ",
    tools: "Graph view",
    "zoom.in": "Zoom in",
    "zoom.out": "Zoom out",
    "zoom.fit": "Recentre the view",
    formulas: "Formulas",
    formula: "Formula {n}",
    "ph.cartesian": "f(x) = …",
    "ph.polar": "r = …",
    "ph.parametric": "(x(t), y(t))",
    hide: "Hide {name}",
    show: "Show {name}",
    remove: "Remove {name}",
    add: "Function",
    "add.long": "Add a function",
    "opt.derivative": "Derivative",
    "opt.tangent": "Tangent",
    reset: "Reset",
    "reset.long": "Back to Bird's graph",
    edited: "edited in the card",
    param: "Parameter {name}",
    "param.more": "Bounds and step of {name}",
    "param.min": "min",
    "param.max": "max",
    "param.step": "step",
    "err.syntax": "Formula not recognised.",
    "err.char": "Unknown character: {d}",
    "err.name": "Unknown name: {d}. Write with x, numbers, sin, cos, ln, √…",
    "err.number": "Number too large.",
    "err.long": "Formula too long.",
    "err.deep": "Too many nested brackets.",
    "err.factorial": "The factorial is not drawn.",
    "err.argument": "{d} needs an argument, for example {d}(x).",
    "err.incomplete": "Incomplete formula.",
    "err.unexpected": "Unexpected symbol: {d}",
    "err.missing": "Missing {d}",
    "err.empty": "Empty formula.",
    "err.many": "One curve per line.",
    "err.param-t": "A parametric curve is written with t only.",
    "err.x-alone": "x = … also needs y = … (a parametric curve).",
    "err.polar-theta": "A polar curve is written with θ only.",
    "err.use-x": "Write the function with x.",
    "err.kind": "One kind of curve per graph: functions, parametric or polar.",
    "err.params": "At most {d} parameters.",
    "err.bound": "A number is expected.",
  },
};

export function pt(key, vars) {
  let s = PLOT_STRINGS[lang()][key] ?? PLOT_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {}))
    s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

// ------------------------------------------------------------------ numbers and ticks (pure, tested)

/** « 0,5 », « −1,25 », « 1 000 » with a real minus sign; at most 4 significant digits. */
export function fmtNum(v) {
  const x = Number(v);
  if (!Number.isFinite(x)) return "—";
  if (Math.abs(x) < 1e-12) return "0";
  const big = Math.abs(x) >= 1e5 || Math.abs(x) < 1e-3;
  const s = new Intl.NumberFormat(
    locale(),
    big
      ? { notation: "scientific", maximumSignificantDigits: 3 }
      : { maximumSignificantDigits: 4 },
  ).format(x);
  return s.replace("-", "−");
}

/** « π/2 », « −3π/2 », « 2π », « π/6 » for a multiple of π/d (d in 1, 2, 4, 3, 6, 12), else "". */
export function piText(v) {
  for (const d of [1, 2, 4, 3, 6, 12]) {
    const k = (v * d) / Math.PI;
    const r = Math.round(k);
    if (Math.abs(k - r) < 1e-6) {
      if (r === 0) return "0";
      const g = gcd(Math.abs(r), d);
      const n = r / g;
      const dd = d / g;
      const head = `${n < 0 ? "−" : ""}${Math.abs(n) === 1 ? "" : Math.abs(n)}π`;
      return dd === 1 ? head : `${head}/${dd}`;
    }
  }
  return "";
}

function gcd(a, b) {
  return b ? gcd(b, a % b) : a;
}

/** Ticks of a linear axis; multiples of π when both bounds are multiples of π/2 (the trigonometric window). */
export function linearTicks(lo, hi) {
  const span = hi - lo;
  const half = Math.PI / 2;
  const onPi = (v) =>
    Math.abs(v / half - Math.round(v / half)) < 1e-6 && Math.abs(v) > 1e-9;
  if (onPi(lo) && onPi(hi) && span >= Math.PI) {
    const step =
      [half, Math.PI, 2 * Math.PI, 4 * Math.PI].find((s) => span / s <= 8) ||
      8 * Math.PI;
    // whole multiples of the step: the bounds arrive rounded to 8 digits (−6,2831853 is −2π)
    const out = [];
    const last = Math.floor(hi / step + 1e-6);
    for (let k = Math.ceil(lo / step - 1e-6); k <= last; k++)
      out.push(k * step);
    return { ticks: out, pi: true };
  }
  const ticks = niceTicks(lo, hi).filter(
    (v) => v >= lo - span * 1e-9 && v <= hi + span * 1e-9,
  );
  return { ticks, pi: false };
}

/** Decades of a log axis (1, 10, 100…), every other one when there are many. */
export function logTicks(lo, hi) {
  const a = Math.ceil(Math.log10(lo) - 1e-9);
  const b = Math.floor(Math.log10(hi) + 1e-9);
  const n = b - a + 1;
  const step = n > 8 ? Math.ceil(n / 8) : 1;
  const out = [];
  for (let k = a; k <= b; k += step) out.push(10 ** k);
  return out.length >= 2 ? out : [lo, hi];
}

const SUP = {
  "-": "⁻",
  0: "⁰",
  1: "¹",
  2: "²",
  3: "³",
  4: "⁴",
  5: "⁵",
  6: "⁶",
  7: "⁷",
  8: "⁸",
  9: "⁹",
};

/** « 0,01 », « 1 », « 1 000 » up to 10⁴, then « 10⁵ ». */
export function decadeText(v) {
  const k = Math.round(Math.log10(v));
  if (Math.abs(k) <= 4)
    return new Intl.NumberFormat(locale(), { maximumFractionDigits: 4 }).format(
      10 ** k,
    );
  return `10${String(k)
    .split("")
    .map((c) => SUP[c] || c)
    .join("")}`;
}

/** The polylines of one curve: lists of [x, y] (x from the grid for a function), cut at holes and jumps. */
export function segments(curve, view) {
  const out = [];
  let cur = [];
  const cuts = new Set(curve.cuts || []);
  const n = Array.isArray(curve.y) ? curve.y.length : (curve.xy || []).length;
  const [x0, x1] = view.x;
  const logx = view.xscale === "log";
  for (let i = 0; i < n; i++) {
    let p = null;
    if (Array.isArray(curve.y)) {
      const y = curve.y[i];
      if (y !== null && y !== undefined && Number.isFinite(y)) {
        const k = n > 1 ? i / (n - 1) : 0;
        const x = logx
          ? 10 ** (Math.log10(x0) + (Math.log10(x1) - Math.log10(x0)) * k)
          : x0 + (x1 - x0) * k;
        p = [x, y];
      }
    } else {
      const q = curve.xy[i];
      if (Array.isArray(q) && Number.isFinite(q[0]) && Number.isFinite(q[1]))
        p = q;
    }
    if (p) cur.push(p);
    if (!p || cuts.has(i)) {
      if (cur.length > 1) out.push(cur);
      cur = [];
    }
  }
  if (cur.length > 1) out.push(cur);
  return out;
}

/** The view to draw: the server's, with equal units on both axes for a parametric or polar curve. */
export function fitView(w, width, height) {
  const v = {
    x: [...w.view.x],
    y: [...w.view.y],
    xscale: w.xscale,
    yscale: w.yscale,
  };
  if (w.view.equal) {
    const sx = (v.x[1] - v.x[0]) / width;
    const sy = (v.y[1] - v.y[0]) / height;
    if (sx > sy) {
      const c = (v.y[0] + v.y[1]) / 2;
      const half = (sx * height) / 2;
      v.y = [c - half, c + half];
    } else {
      const c = (v.x[0] + v.x[1]) / 2;
      const half = (sy * width) / 2;
      v.x = [c - half, c + half];
    }
  }
  return v;
}

/** What a screen reader hears: the curves, the window and the points (the server's own figures). */
export function describe(w) {
  if (!(w.curves || []).length) return pt("desc.none");
  const curves = (w.curves || []).map(curveName).join(pt("and"));
  const [a, b] = w.range || w.view.x;
  const base = pt("desc", {
    curves,
    var: w.var || "x",
    a: rangeText(a),
    b: rangeText(b),
    lo: fmtNum(w.view.y[0]),
    hi: fmtNum(w.view.y[1]),
  });
  const list = (w.points || [])
    .filter((p) => p.kind !== "more_roots")
    .map((p) => pointText(w, p));
  return list.length
    ? `${base} ${pt("desc.points", { list: list.join(" ; ") })}`
    : base;
}

function rangeText(v) {
  return piText(v) && Math.abs(v) > 1e-9 ? piText(v) : fmtNum(v);
}

function curveName(c) {
  return c.role === "derivative" ? `${c.label} (${pt("derivative")})` : c.label;
}

/** « Racine de y = x² − 4x + 3 : x = 1 », « Intersection avec y = cos x : (π/4 ; 0,7071) ». */
export function pointText(w, p) {
  const curves = w.curves || [];
  const name = curves[p.curve]?.label || "";
  if (p.kind === "more_roots") return pt("pt.more", { name, n: p.n });
  const sep = lang() === "en" ? ",\u00a0" : "\u00a0;\u00a0"; // a pair never breaks across lines
  const kind = pt(`pt.${p.kind}`);
  const where =
    p.kind === "root"
      ? `x = ${p.xt}`
      : p.kind === "at" && p.tt !== undefined
        ? `${w.var} = ${p.tt} → (${p.xt}${sep}${p.yt})`
        : `(${p.xt}${sep}${p.yt})`;
  const other =
    p.kind === "cross"
      ? ` ${pt("with", { name: curves[p.with]?.label || "" })}`
      : "";
  const colon = lang() === "en" ? ":" : " :";
  return `${kind} · ${name}${other}${colon} ${where}`;
}

// ------------------------------------------------------------------ drawing

function s(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {}))
    if (v !== null && v !== undefined && v !== false)
      el.setAttribute(k, String(v));
  for (const c of children.flat())
    if (c) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}

/** A tick's text with the digits its step needs (« 1,25 » between « 1,2 » and « 1,3 » would be lost at 4 digits). */
export function stepText(v, step) {
  if (!Number.isFinite(v)) return "—";
  if (Math.abs(v) < Math.abs(step) * 1e-9) return "0";
  const a = Math.abs(v);
  const sci = a >= 1e6 || a < 1e-4;
  const opts = sci
    ? {
        notation: "scientific",
        maximumSignificantDigits: Math.max(1, Math.min(10, Math.ceil(Math.log10(a / step) + 1e-9) + 1)),
      }
    : { maximumFractionDigits: Math.max(0, Math.min(12, Math.ceil(-Math.log10(step) - 1e-9))) };
  return new Intl.NumberFormat(locale(), opts).format(v).replace("-", "−");
}

/** Multiples of π/12 … 32π that grade [lo, hi] in at most 8 steps, or null when π says nothing at that zoom. */
export function piTicks(lo, hi) {
  const span = hi - lo;
  const step = [1 / 12, 1 / 6, 1 / 4, 1 / 2, 1, 2, 4, 8, 16, 32]
    .map((k) => k * Math.PI)
    .find((st) => span / st <= 8);
  if (!step || span / step < 2) return null;
  const out = [];
  for (let k = Math.ceil(lo / step - 1e-9); k <= Math.floor(hi / step + 1e-9); k++)
    out.push({ v: k * step, t: piText(k * step) || fmtNum(k * step) });
  return out;
}

/** The ticks of one axis, as { v, t }. The harness's first picture keeps its own grading; a window the reader chose
 * gets steps of 1, 2, 5 with the digits they need, π multiples when the graph started with them. */
export function axisTicks(lo, hi, scale, live = false, pi = false) {
  const inside = (v) => v >= lo - (hi - lo) * 1e-9 && v <= hi + (hi - lo) * 1e-9;
  if (scale === "log") {
    const a = Math.ceil(Math.log10(lo) - 1e-9);
    const b = Math.floor(Math.log10(hi) + 1e-9);
    // a window the reader chose shows 1, 2, 5 between the decades as long as few decades are in view
    if (live ? Math.log10(hi / lo) >= 3 : b - a >= 1) return logTicks(lo, hi).map((v) => ({ v, t: decadeText(v) }));
    const fine = [];
    for (let k = Math.floor(Math.log10(lo)); k <= Math.ceil(Math.log10(hi)); k++)
      for (const m of [1, 2, 5]) if (m * 10 ** k >= lo && m * 10 ** k <= hi) fine.push(m * 10 ** k);
    if (fine.length >= 2) return fine.map((v) => ({ v, t: fmtNum(v) }));
    live = true; // less than a decade in view: graded like a linear axis
  }
  if (!live) {
    const r = linearTicks(lo, hi);
    return r.ticks.map((v) => ({ v, t: r.pi ? piText(v) : fmtNum(v) }));
  }
  const byPi = pi && scale !== "log" ? piTicks(lo, hi) : null;
  if (byPi) return byPi;
  const ticks = niceTicks(lo, hi).filter(inside);
  const step = ticks.length > 1 ? ticks[1] - ticks[0] : hi - lo;
  return ticks.map((v) => ({ v, t: stepText(v, step) }));
}

let seq = 0;

function draw(w, width, uid, opts = {}) {
  const W = Math.round(Math.max(260, Math.min(900, width)));
  const equal = !!w.view.equal;
  const live = !!w.live;
  const H0 = Math.round(
    Math.max(220, Math.min(420, W * (equal ? 0.75 : 0.62))),
  );
  // the y ticks decide the left margin; the view (equal units) depends on the plot size
  const m = { t: 12, r: 14, b: 28, l: 40 };
  const fit = (pw, ph) => {
    if (!live || w.view.loose) return fitView(w, pw, ph);
    // a window the reader moved: kept as it is; with equal units its height follows its width
    const v = { x: [...w.view.x], y: [...w.view.y], xscale: w.xscale, yscale: w.yscale };
    if (equal) {
      const half = (((v.x[1] - v.x[0]) / pw) * ph) / 2;
      const c = (v.y[0] + v.y[1]) / 2;
      v.y = [c - half, c + half];
    }
    return v;
  };
  let v = fit(W - m.l - m.r, H0 - m.t - m.b);
  let yt = axisTicks(v.y[0], v.y[1], v.yscale, live);
  m.l =
    opts.left ??
    Math.round(
      Math.max(
        30,
        Math.min(W * 0.3, Math.max(0, ...yt.map((k) => textWidth(k.t))) + 14),
      ),
    );
  const pw = W - m.l - m.r;
  const ph = H0 - m.t - m.b;
  v = fit(pw, ph);
  yt = axisTicks(v.y[0], v.y[1], v.yscale, live);
  const lx = (x) => (v.xscale === "log" ? Math.log10(x) : x);
  const ly = (y) => (v.yscale === "log" ? Math.log10(y) : y);
  const [ax, bx] = [lx(v.x[0]), lx(v.x[1])];
  const [ay, by] = [ly(v.y[0]), ly(v.y[1])];
  const X = (x) => m.l + ((lx(x) - ax) / (bx - ax)) * pw;
  const Y = (y) => m.t + ph - ((ly(y) - ay) / (by - ay)) * ph;
  const unlog = (u, scale) => (scale === "log" ? 10 ** u : u);
  const invX = (px) => unlog(ax + ((px - m.l) / pw) * (bx - ax), v.xscale);
  const invY = (py) => unlog(ay + ((m.t + ph - py) / ph) * (by - ay), v.yscale);
  let xt = axisTicks(v.x[0], v.x[1], v.xscale, live, !!opts.pi);
  const widest = Math.max(0, ...xt.map((k) => textWidth(k.t)));
  const every = Math.max(
    1,
    Math.ceil((widest + 14) / Math.max(1, pw / Math.max(1, xt.length - 1))),
  );
  xt = xt.filter((_, i) => i % every === 0);
  const g = s("g", null);
  const clipId = `${uid}-clip`;
  g.append(
    s(
      "defs",
      null,
      s(
        "clipPath",
        { id: clipId },
        s("path", { d: `M${m.l} ${m.t}h${pw}v${ph}h${-pw}Z` }),
      ),
    ),
  );
  // grid, then the axes (through 0 when 0 is in view, else along the frame)
  for (const k of xt)
    g.append(
      s("line", {
        class: "chart-grid plot-grid",
        x1: X(k.v).toFixed(1),
        x2: X(k.v).toFixed(1),
        y1: m.t,
        y2: m.t + ph,
      }),
    );
  for (const k of yt)
    g.append(
      s("line", {
        class: "chart-grid plot-grid",
        x1: m.l,
        x2: m.l + pw,
        y1: Y(k.v).toFixed(1),
        y2: Y(k.v).toFixed(1),
      }),
    );
  const zeroY =
    v.yscale !== "log" && v.y[0] < 0 && v.y[1] > 0 ? Y(0) : m.t + ph;
  const zeroX = v.xscale !== "log" && v.x[0] < 0 && v.x[1] > 0 ? X(0) : m.l;
  g.append(
    s("line", {
      class: "chart-axis plot-axis",
      x1: m.l,
      x2: m.l + pw,
      y1: zeroY,
      y2: zeroY,
    }),
  );
  g.append(
    s("line", {
      class: "chart-axis plot-axis",
      x1: zeroX,
      x2: zeroX,
      y1: m.t,
      y2: m.t + ph,
    }),
  );
  for (const k of xt)
    g.append(
      s(
        "text",
        {
          class: "chart-tick",
          x: X(k.v).toFixed(1),
          y: m.t + ph + 18,
          "text-anchor": "middle",
        },
        k.t,
      ),
    );
  for (const k of yt)
    g.append(
      s(
        "text",
        {
          class: "chart-tick",
          x: m.l - 7,
          y: (Y(k.v) + 4).toFixed(1),
          "text-anchor": "end",
        },
        k.t,
      ),
    );
  // the curves, clipped to the frame; a derivative is dashed (its pattern is an attribute: kept by the export)
  const curves = s("g", { "clip-path": `url(#${clipId})` });
  (w.curves || []).forEach((c, j) => {
    const d = segments(c, v)
      .map((seg) =>
        seg
          .map(
            ([x, y], i) =>
              `${i ? "L" : "M"}${X(x).toFixed(1)} ${Y(Math.max(y, v.yscale === "log" ? 1e-300 : -Infinity)).toFixed(1)}`,
          )
          .join(""),
      )
      .join("");
    if (d)
      curves.append(
        s("path", {
          class: `chart-line plot-curve stroke-${colorOf(c, j)}`,
          d,
          "stroke-dasharray": c.role === "derivative" ? "6 4" : null,
        }),
      );
  });
  const under = s("g", { "clip-path": `url(#${clipId})`, class: "plot-under" }); // the tangent, under the curves
  g.append(under, curves);
  const marks = [];
  (w.points || []).forEach((p, i) => {
    if (
      p.kind === "more_roots" ||
      !Number.isFinite(p.x) ||
      !Number.isFinite(p.y)
    )
      return;
    if (v.xscale === "log" && p.x <= 0) return;
    if (v.yscale === "log" && p.y <= 0) return;
    const cx = X(p.x);
    const cy = Y(p.y);
    if (cx < m.l - 1 || cx > m.l + pw + 1 || cy < m.t - 1 || cy > m.t + ph + 1)
      return;
    const k = colorOf((w.curves || [])[p.curve || 0], p.curve || 0);
    const mark = s("circle", {
      class: `plot-pt plot-pt-${p.kind} stroke-${k}${["max", "min", "cross"].includes(p.kind) ? ` plot-pt-solid series-${k}` : ""}`,
      cx: cx.toFixed(1),
      cy: cy.toFixed(1),
      r: 4.5,
    });
    marks.push({ i, el: mark, cx, cy });
    g.append(mark);
  });
  const over = s("g", { class: "plot-over" }); // the point that follows the curve
  g.append(over);
  const svg = s(
    "svg",
    {
      viewBox: `0 0 ${W} ${H0}`,
      role: "img",
      "aria-labelledby": `${uid}-title ${uid}-desc`,
      focusable: "false",
      class: "chart-svg plot-svg",
    },
    g,
  );
  return { svg, marks, X, Y, invX, invY, v, m, pw, ph, W, H0, under, over };
}

const colorOf = (c, j) => c?.k || (j % 6) + 1;

// ------------------------------------------------------------------ the card

function legend(w) {
  return h(
    "ul",
    { class: "chart-legend plot-legend" },
    (w.curves || []).map((c, j) =>
      h(
        "li",
        null,
        h("span", {
          class: `chart-swatch is-line series-bg-${colorOf(c, j)}${c.role === "derivative" ? " plot-swatch-deriv" : ""}`,
          "aria-hidden": "true",
        }),
        h("span", { class: "plot-expr", text: c.label }),
        c.role === "derivative" &&
          h("span", { class: "muted", text: ` · ${pt("derivative")}` }),
      ),
    ),
  );
}

function metaLine(w) {
  const [a, b] = w.range || w.view.x;
  const sep = lang() === "en" ? ", " : " ; ";
  const parts = [
    pt(`kind.${w.kind}`),
    `${w.var || "x"} ∈ [${rangeText(a)}${sep}${rangeText(b)}]`,
  ];
  if (w.xscale === "log" && w.yscale === "log") parts.push(`log-log`);
  else if (w.xscale === "log") parts.push(pt("axis.x"));
  else if (w.yscale === "log") parts.push(pt("axis.y"));
  if (w.live) parts.push(pt(w.edited ? "edited" : "moved"));
  return parts.join(" · ");
}

function pointsList(w, open = null) {
  const list = w.points || [];
  return h(
    "details",
    {
      class: "chart-data plot-points",
      open: (open ?? (list.length > 0 && list.length <= 6)) ? "" : null,
    },
    h(
      "summary",
      null,
      icon("chevron", "chev"),
      `${pt("points")} (${list.filter((p) => p.kind !== "more_roots").length})`,
    ),
    list.length
      ? h(
          "ul",
          { class: "plot-pt-list" },
          list.map((p) =>
            h(
              "li",
              { "data-kind": p.kind },
              h("span", {
                class: `plot-dot series-bg-${colorOf((w.curves || [])[p.curve || 0], p.curve || 0)}`,
                "aria-hidden": "true",
              }),
              h("span", { text: pointText(w, p) }),
            ),
          ),
        )
      : h("p", { class: "muted plot-none", text: pt("pt.none") }),
  );
}

function sourceLine(w) {
  const src = w.source || {};
  return h(
    "footer",
    { class: "widget-source od-source plot-source" },
    `${pt("data")}${lang() === "fr" ? " : " : ": "}${src.label || ""}${src.license ? ` — ${src.license}` : ""}`,
  );
}

const titleOf = (w) =>
  (w.curves || [])
    .filter((c) => c.role !== "derivative")
    .map((c) => c.label)
    .join(pt("and"));

// the reader's edits live as long as the conversation's widget: a card drawn again finds them
const MODELS = new WeakMap();

function modelOf(w) {
  const known = MODELS.get(w);
  if (known !== undefined && (known === null || known.lang === lang())) return known;
  let model = null;
  try {
    model = PlotModel.from(w, lang());
  } catch {
    model = null; // a widget the browser cannot recompute stays a picture
  }
  MODELS.set(w, model);
  return model;
}

/** A value read on the graph, with the digits one pixel is worth. */
function readText(v, perPx) {
  if (!Number.isFinite(v)) return "—";
  if (Math.abs(v) >= 1e6 || !(perPx > 0)) return numText(roundSig(v, 6), lang(), 6);
  const d = Math.max(0, Math.min(12, Math.ceil(-Math.log10(perPx))));
  const r = Number(v.toFixed(d));
  return new Intl.NumberFormat(locale(), { maximumFractionDigits: d, useGrouping: false }).format(r === 0 ? 0 : r).replace("-", "−");
}

const valueText = (v) => numText(Number.isFinite(v) ? roundSig(v, 10) : v, lang(), 5);

export function renderPlot(w) {
  if (!w || !w.view || !Array.isArray(w.curves) || !w.curves.length)
    return null;
  const uid = `plot-${++seq}`;
  const model = modelOf(w);
  const pi = w.kind === "cartesian" && w.xscale !== "log" && linearTicks(w.view.x[0], w.view.x[1]).pi;
  let lw = model?.live ? null : w; // what is drawn: the harness's widget, or the model's picture of the same shape
  let cur = null;
  let shown = []; // the points on screen while the next ones are computed
  let left = null; // the left margin, held while a gesture lasts
  let active = -1;
  let trace = null; // { j, x } on a function, { j, i } on a parametric or polar curve; key: moved from the keyboard
  let raf = 0;
  let timer = 0;
  const vw = typeof window !== "undefined" ? window.innerWidth || 640 : 640;
  let width = Math.min(720, vw - (vw < 560 ? 46 : 120));

  const tip = h("div", {
    class: "chart-tip plot-tip",
    role: "status",
    "aria-live": "polite",
  });
  const tool = (key, name, run) =>
    button("btn-icon btn-small plot-tool", name, pt(key), run, { "data-act": `plot-${key.replace(".", "-")}` });
  const tools =
    model &&
    h(
      "div",
      { class: "plot-tools", role: "group", "aria-label": pt("tools") },
      tool("zoom.in", "plus", () => act(() => model.zoom(0.7))),
      tool("zoom.out", "minus", () => act(() => model.zoom(1 / 0.7))),
      tool("zoom.fit", "retry", () => recentre()),
    );
  const plot = h(
    "div",
    {
      class: `chart-plot plot-area${model ? " plot-live" : ""}`,
      tabindex: "0",
      role: "group",
      "aria-roledescription": pt("role"),
      "aria-describedby": model ? `${uid}-desc ${uid}-keys` : `${uid}-desc`,
    },
    tip,
    tools,
  );
  const nameEl = h("p", { class: "plot-name", id: `${uid}-title` });
  const metaEl = h("p", { class: "card-meta muted plot-meta" });
  const descEl = h("p", { id: `${uid}-desc`, class: "sr-only" });
  const hintEl = h(
    "p",
    { class: `plot-hint muted${model ? " plot-hint-live" : ""}`, "aria-hidden": "true" },
    model && [
      h("span", { class: "plot-hint-mouse", text: pt("hint.live") }),
      h("span", { class: "plot-hint-touch", text: pt("hint.touch") }),
    ],
  );
  const pointsSlot = h("div", { class: "plot-points-slot" });

  // ---------------------------------------------------------------- drawing

  const samples = () => Math.max(241, Math.min(641, Math.round(cur ? cur.pw : width)));
  const data = () => {
    if (!model || !model.live) return w;
    if (!model.view && cur) model.adopt(cur.v);
    if (!model.view) model.adopt({ x: w.view.x, y: w.view.y });
    const snap = model.snapshot(samples());
    snap.points = model.points || shown;
    return snap;
  };
  const paint = () => {
    raf = 0;
    lw = data();
    const next = draw(lw, width, uid, { left, pi });
    if (cur) cur.svg.replaceWith(next.svg);
    else plot.prepend(next.svg);
    cur = next;
    if (lw.live && lw.view.equal) {
      // equal units: the window that was drawn is the one the reader moves next
      model.view = { x: [...next.v.x], y: [...next.v.y] };
      model.loose = false;
    }
    showTrace();
  };
  const texts = () => {
    const title = titleOf(lw);
    nameEl.textContent = title || pt("desc.none");
    metaEl.textContent = metaLine(lw);
    descEl.textContent = describe(lw);
    plot.setAttribute(
      "aria-label",
      pt("aria", {
        title: pt("title"),
        curves: title || pt("desc.none"),
        var: lw.var || "x",
        a: rangeText((lw.range || lw.view.x)[0]),
        b: rangeText((lw.range || lw.view.x)[1]),
      }),
    );
    const has = (lw.points || []).length > 0;
    if (!model) hintEl.textContent = pt("hint");
    hintEl.hidden = !model && !has;
    const old = pointsSlot.querySelector("details");
    pointsSlot.replaceChildren(...(lw.kind === "cartesian" || has ? [pointsList(lw, old ? old.open : null)] : []));
    copyBtn.hidden = !has;
    if (model) syncPanel();
  };
  /** The slow part, once the window or the formulas stop moving: the remarkable points and the texts. */
  const settle = () => {
    timer = 0;
    left = null;
    if (model?.live) shown = model.computePoints();
    paint();
    texts();
  };
  const later = () => {
    if (!raf) raf = requestAnimationFrame(paint);
    clearTimeout(timer);
    timer = setTimeout(settle, 160);
  };
  /** One action of the reader on the model: the window on screen becomes the one to move, then the picture follows. */
  const act = (fn) => {
    if (!model) return;
    if (!model.view && cur) model.adopt(cur.v);
    unmark();
    fn();
    later();
  };
  const recentre = () => {
    if (!model) return;
    unmark();
    trace = null;
    model.fit();
    later();
  };

  // ---------------------------------------------------------------- the tip: a remarkable point, or the trace

  const order = () => [...(cur?.marks || [])].sort((p, q) => p.cx - q.cx);
  const place = (cx, cy) => {
    tip.classList.add("is-shown");
    const k = plot.clientWidth / cur.W || 1;
    const tw = tip.offsetWidth;
    const x = Math.max(4, Math.min(plot.clientWidth - tw - 4, cx * k - tw / 2));
    const top = cur.svg.offsetTop || 0; // the zoom tools sit above the picture on a phone
    let y = top + cy * k - tip.offsetHeight - 12;
    if (y < 2) y = Math.min(plot.clientHeight - tip.offsetHeight - 2, top + cy * k + 14); // no room above: below the point
    tip.style.left = `${Math.round(x)}px`;
    tip.style.top = `${Math.round(Math.max(2, y))}px`;
  };
  const unmark = () => {
    for (const x of cur?.marks || []) x.el.classList.remove("is-active");
    active = -1;
  };
  const showMark = (k, key = true) => {
    const list = order();
    if (!list.length) return;
    trace = null;
    cur.over.replaceChildren();
    cur.under.replaceChildren();
    active = (k + list.length) % list.length;
    const mk = list[active];
    for (const x of cur.marks) x.el.classList.toggle("is-active", x === mk);
    tip.setAttribute("aria-live", key ? "polite" : "off");
    tip.textContent = pointText(lw, lw.points[mk.i]);
    place(mk.cx, mk.cy);
  };
  const hide = () => {
    tip.classList.remove("is-shown");
    tip.textContent = "";
    unmark();
    trace = null;
    if (cur) {
      cur.over.replaceChildren();
      cur.under.replaceChildren();
    }
  };
  /** The traced point: a dot on its curve, its coordinates in the tip, the tangent when it is asked. */
  const showTrace = () => {
    if (!cur) return;
    cur.over.replaceChildren();
    cur.under.replaceChildren();
    if (!trace || !model) return;
    const fns = model.functions();
    const c = fns[trace.j];
    const { v, m, pw, ph } = cur;
    if (!c) {
      trace = null;
      return;
    }
    let x;
    let y;
    let text;
    if (lw.kind === "cartesian") {
      x = trace.x;
      y = c.f(x);
      const perPx = v.xscale === "log" ? (x * Math.log(10) * (Math.log10(v.x[1]) - Math.log10(v.x[0]))) / pw : (v.x[1] - v.x[0]) / pw;
      const xt = readText(x, perPx);
      if (!Number.isFinite(y) || (v.yscale === "log" && y <= 0)) {
        tip.textContent = pt("tip.undef", { name: c.label, var: "x", x: xt });
        place(cur.X(x), m.t + ph / 2);
        return;
      }
      text = pt("tip.trace", { name: c.label, x: xt, y: valueText(y) });
      if (model.tangent && v.xscale !== "log" && v.yscale !== "log") {
        const slope = derivativeOf(c.f)(x);
        if (Number.isFinite(slope)) {
          const at = (u) => y + slope * (u - x);
          cur.under.append(
            s("line", {
              class: `plot-tangent stroke-${c.k}`,
              x1: cur.X(v.x[0]).toFixed(1),
              y1: cur.Y(at(v.x[0])).toFixed(1),
              x2: cur.X(v.x[1]).toFixed(1),
              y2: cur.Y(at(v.x[1])).toFixed(1),
            }),
          );
          text += ` · ${pt("slope", { m: valueText(slope) })}`;
        }
      }
    } else {
      const curve = lw.curves[trace.j];
      const q = curve?.xy?.[trace.i];
      if (!Array.isArray(q)) return;
      const t = grid(lw.range[0], lw.range[1], curve.xy.length, false)[trace.i];
      [x, y] = lw.live ? c.xy(t) : q;
      const sep = lang() === "en" ? ", " : " ; ";
      text = `${c.label}${lang() === "en" ? ":" : " :"} ${pt("tip.at", { var: lw.var, v: valueText(t) })} → (${valueText(x)}${sep}${valueText(y)})`;
    }
    const cx = cur.X(x);
    const cy = cur.Y(y);
    const inFrame = cy >= m.t - 1 && cy <= m.t + ph + 1 && cx >= m.l - 1 && cx <= m.l + pw + 1;
    if (inFrame) cur.over.append(s("circle", { class: `plot-trace series-${c.k}`, cx: cx.toFixed(1), cy: cy.toFixed(1), r: 5 }));
    tip.setAttribute("aria-live", trace.key ? "polite" : "off");
    tip.textContent = text;
    place(cx, Math.max(m.t, Math.min(m.t + ph, cy)));
  };

  // ---------------------------------------------------------------- pointer: trace, drag, pinch, wheel

  const toSvg = (e) => {
    const r = cur.svg.getBoundingClientRect();
    const k = r.width / cur.W || 1;
    return [(e.clientX - r.left) / k, (e.clientY - r.top) / k, k];
  };
  const inFrame = (px, py, pad = 2) =>
    px >= cur.m.l - pad && px <= cur.m.l + cur.pw + pad && py >= cur.m.t - pad && py <= cur.m.t + cur.ph + pad;
  const nearMark = (px, py, r) => {
    let best = null;
    for (const mk of cur.marks) {
      const d = Math.hypot(mk.cx - px, mk.cy - py);
      if (d <= r && (!best || d < best.d)) best = { mk, d };
    }
    return best?.mk || null;
  };
  /** The curve under the pointer: for a function the one nearest at that x, for a curve its nearest sample. */
  const pick = (px, py) => {
    if (!model) return null;
    const fns = model.functions();
    if (lw.kind === "cartesian") {
      const x = cur.invX(px);
      let best = null;
      fns.forEach((c, j) => {
        const y = c.f(x);
        if (!Number.isFinite(y) || (cur.v.yscale === "log" && y <= 0)) return;
        const d = Math.abs(cur.Y(y) - py);
        if (!best || d < best.d) best = { j, d };
      });
      return best ? { j: best.j, x } : fns.length ? { j: trace?.j < fns.length ? trace.j : 0, x } : null;
    }
    let best = null;
    lw.curves.forEach((c, j) =>
      (c.xy || []).forEach((q, i) => {
        if (!Array.isArray(q)) return;
        const d = Math.hypot(cur.X(q[0]) - px, cur.Y(q[1]) - py);
        if (!best || d < best.d) best = { j, i, d };
      }),
    );
    return best && best.d <= 48 ? { j: best.j, i: best.i } : null;
  };
  const point = (e, touch) => {
    const [px, py] = toSvg(e);
    if (!inFrame(px, py)) {
      if (!trace?.key) hide();
      return;
    }
    const mk = nearMark(px, py, touch ? 16 : 9);
    if (mk) return showMark(order().indexOf(mk), false);
    const got = pick(px, py);
    if (!got) return hide();
    unmark();
    trace = got;
    showTrace();
  };

  const fingers = new Map(); // pointerId → { x, y }
  let drag = null; // { x, y, moved } of the one pointer that moves the window
  let pinch = null; // { d, x, y } of two fingers
  const two = () => {
    const [p, q] = [...fingers.values()];
    return { d: Math.hypot(p.x - q.x, p.y - q.y) || 1, x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 };
  };
  const frac = (clientX, clientY) => {
    const r = cur.svg.getBoundingClientRect();
    const k = r.width / cur.W || 1;
    return [((clientX - r.left) / k - cur.m.l) / cur.pw, 1 - ((clientY - r.top) / k - cur.m.t) / cur.ph, k];
  };
  const grab = (e) => {
    left = cur.m.l;
    plot.classList.add("plot-dragging");
    try {
      plot.setPointerCapture(e.pointerId);
    } catch {
      /* a pointer already gone */
    }
  };
  const release = (e) => {
    fingers.delete(e.pointerId);
    if (fingers.size < 2) pinch = null;
    if (!fingers.size) {
      plot.classList.remove("plot-dragging");
      const tapped = drag && !drag.moved;
      drag = null;
      if (tapped && e.type === "pointerup") point(e, e.pointerType === "touch");
    } else if (fingers.size === 1) {
      const [p] = [...fingers.values()];
      drag = { x: p.x, y: p.y, moved: true };
    }
  };
  if (model) {
    plot.addEventListener("pointerdown", (e) => {
      if (e.target.closest?.(".plot-tools") || (e.pointerType === "mouse" && e.button !== 0)) return;
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (fingers.size === 1) drag = { x: e.clientX, y: e.clientY, moved: false };
      else if (fingers.size === 2) {
        drag = null;
        pinch = two();
        grab(e);
      }
    });
    plot.addEventListener("pointermove", (e) => {
      if (!cur) return;
      const f = fingers.get(e.pointerId);
      if (!f) {
        if (e.pointerType === "mouse" && !fingers.size) point(e, false);
        return;
      }
      f.x = e.clientX;
      f.y = e.clientY;
      if (pinch && fingers.size >= 2) {
        const now = two();
        const [fx, fy, k] = frac(now.x, now.y);
        const dx = (now.x - pinch.x) / k / cur.pw;
        const dy = (now.y - pinch.y) / k / cur.ph;
        const ratio = pinch.d / now.d;
        pinch = now;
        act(() => {
          model.pan(-dx, dy);
          model.zoom(ratio, fx, fy);
        });
        return;
      }
      if (!drag) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      if (!drag.moved) {
        if (Math.hypot(dx, dy) < 5) return;
        drag.moved = true;
        hide();
        grab(e);
      }
      drag.x = e.clientX;
      drag.y = e.clientY;
      const k = cur.svg.getBoundingClientRect().width / cur.W || 1;
      act(() => model.pan(-dx / k / cur.pw, dy / k / cur.ph));
    });
    plot.addEventListener("pointerup", release);
    plot.addEventListener("pointercancel", release);
    plot.addEventListener("pointerleave", (e) => {
      if (e.pointerType === "mouse" && !fingers.size && !trace?.key) hide();
    });
    plot.addEventListener(
      "wheel",
      (e) => {
        // the page scrolls over a graph that was not asked anything: the wheel zooms once the graph has the focus
        // (a click, a Tab), or with Ctrl / ⌘ (a trackpad's pinch)
        if (!cur || !(e.ctrlKey || e.metaKey || plot.contains(document.activeElement))) return;
        const [fx, fy] = frac(e.clientX, e.clientY);
        if (fx < 0 || fx > 1 || fy < 0 || fy > 1) return;
        e.preventDefault();
        const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
        const f = Math.exp(Math.max(-1, Math.min(1, e.deltaY * unit * (e.ctrlKey ? 0.01 : 0.0015))));
        left ??= cur.m.l;
        hide();
        act(() => model.zoom(f, fx, fy));
      },
      { passive: false },
    );
  } else {
    // a picture only (the browser could not read the formulas back): its marked points answer the pointer
    plot.addEventListener("pointermove", (e) => {
      if (!cur) return;
      const [px, py] = toSvg(e);
      const mk = nearMark(px, py, e.pointerType === "touch" ? 16 : 9);
      if (mk) showMark(order().indexOf(mk), false);
      else if (e.pointerType !== "touch") hide();
    });
    plot.addEventListener("pointerdown", (e) => {
      const [px, py] = toSvg(e);
      const mk = nearMark(px, py, 16);
      if (mk) showMark(order().indexOf(mk), false);
    });
    plot.addEventListener("pointerleave", (e) => {
      if (e.pointerType !== "touch") hide();
    });
  }

  // ---------------------------------------------------------------- keyboard

  const startTrace = (key = true) => {
    const fns = model.functions();
    if (!fns.length) return;
    unmark();
    if (lw.kind === "cartesian") {
      const lx = (u) => (cur.v.xscale === "log" ? Math.log10(u) : u);
      const mid = (lx(cur.v.x[0]) + lx(cur.v.x[1])) / 2;
      trace = { j: 0, x: cur.v.xscale === "log" ? 10 ** mid : mid, key: true };
    } else trace = { j: 0, i: Math.floor((lw.curves[0]?.xy?.length || 1) / 2), key: true };
    if (key) follow();
    else {
      trace.key = false;
      showTrace();
    }
  };
  /** The point moved from the keyboard stays in the frame: the window follows it (never up an asymptote). */
  const follow = () => {
    const { m, pw, ph, v } = cur;
    let px = NaN;
    let py = NaN;
    if (lw.kind === "cartesian") {
      const y = model.functions()[trace.j]?.f(trace.x);
      px = cur.X(trace.x);
      if (Number.isFinite(y) && !(v.yscale === "log" && y <= 0)) py = cur.Y(y);
    } else {
      const q = lw.curves[trace.j]?.xy?.[trace.i];
      if (Array.isArray(q)) [px, py] = [cur.X(q[0]), cur.Y(q[1])];
    }
    let dx = Number.isFinite(px) && (px < m.l || px > m.l + pw) ? (px - (m.l + pw / 2)) / pw : 0;
    let dy = Number.isFinite(py) && (py < m.t + 2 || py > m.t + ph - 2) ? (m.t + ph / 2 - py) / ph : 0;
    if (Math.abs(dx) > 3) dx = 0;
    if (Math.abs(dy) > 3) dy = 0;
    if (dx || dy) act(() => model.pan(dx, dy));
    else showTrace();
  };
  const stepTrace = (dir) => {
    trace.key = true;
    if (lw.kind !== "cartesian") {
      const n = lw.curves[trace.j]?.xy?.length || 1;
      trace.i = Math.max(0, Math.min(n - 1, trace.i + dir * 2));
      return follow();
    }
    const log = cur.v.xscale === "log";
    const lx = (u) => (log ? Math.log10(u) : u);
    const [a, b] = [lx(cur.v.x[0]), lx(cur.v.x[1])];
    const step = (b - a) / 100;
    let u = lx(trace.x) + dir * step;
    if (!log) u = Math.round(u / step) * step; // whole steps: « 1,5 », not « 1,4999 »
    trace.x = log ? 10 ** u : Math.abs(u) < step * 1e-9 ? 0 : u;
    follow();
  };
  plot.addEventListener("keydown", (e) => {
    if (e.target !== plot || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
    if (k === "PageDown") showMark(active + 1);
    else if (k === "PageUp") showMark(active < 0 ? -1 : active - 1);
    else if (k === "Home") showMark(0);
    else if (k === "End") showMark(-1);
    else if (k === "Escape") hide();
    else if (!model) {
      // a picture only: the arrows step through its points, as they always did
      if (k === "ArrowRight" || k === "ArrowDown") showMark(active + 1);
      else if (k === "ArrowLeft" || k === "ArrowUp") showMark(active < 0 ? -1 : active - 1);
      else return;
    } else if (k === "+" || k === "=") act(() => model.zoom(0.7));
    else if (k === "-" || k === "−" || k === "_") act(() => model.zoom(1 / 0.7));
    else if (k === "0") recentre();
    else if (k === "t" || k === "T") {
      if (trace?.key) hide();
      else startTrace();
    } else if (arrows[k]) {
      const [dx, dy] = arrows[k];
      if (trace?.key && dx) stepTrace(dx);
      else if (trace?.key) {
        const n = model.functions().length;
        trace.j = (trace.j - dy + n) % n;
        if (lw.kind !== "cartesian") trace.i = Math.min(trace.i, (lw.curves[trace.j]?.xy?.length || 1) - 1);
        follow();
      } else {
        hide();
        act(() => model.pan(dx * 0.1, dy * 0.1));
      }
    } else return;
    e.preventDefault();
  });
  plot.addEventListener("blur", hide);

  // ---------------------------------------------------------------- the formulas, the sliders, the switches

  const rowsEl = h("ul", { class: "plot-rows", "aria-label": pt("formulas") });
  const derivEl = h("ul", { class: "chart-legend plot-legend plot-derivs" });
  const slidersEl = h("div", { class: "plot-sliders" });
  const rowEls = new Map();
  let sliderKey = "";
  const errText = (err) => {
    if (!err) return "";
    const key = `err.${err.code}`;
    return pt(PLOT_STRINGS.fr[key] ? key : "err.syntax", { d: err.detail || "" });
  };
  const buildRows = () => {
    rowEls.clear();
    rowsEl.replaceChildren(
      ...model.rows.map((row) => {
        const errId = `${uid}-err-${row.id}`;
        const input = h("input", {
          class: "plot-input",
          type: "text",
          value: row.text,
          spellcheck: "false",
          autocomplete: "off",
          autocapitalize: "off",
          autocorrect: "off",
          maxlength: "160",
          "aria-describedby": errId,
          oninput: () => {
            act(() => model.setText(row.id, input.value));
            syncPanel();
          },
          onchange: () => {
            input.value = model.tidy(row.id);
          },
          onkeydown: (e) => {
            if (e.key === "Enter") input.value = model.tidy(row.id);
          },
        });
        input.value = row.text;
        const vis = h(
          "button",
          { class: "plot-vis", type: "button", onclick: () => act(() => model.toggle(row.id)) },
          h("span", { class: `plot-chip series-bg-${row.k}`, "aria-hidden": "true" }),
        );
        const del = button("btn-icon btn-small btn-quiet plot-del", "cross", "", () => {
          const i = model.rows.findIndex((r) => r.id === row.id);
          act(() => model.remove(row.id));
          buildRows();
          syncPanel();
          const nextRow = model.rows[Math.min(i, model.rows.length - 1)];
          rowEls.get(nextRow?.id)?.input.focus();
        });
        const err = h("p", { class: "plot-err", id: errId, "aria-live": "polite" });
        const li = h("li", { class: "plot-row", "data-row": row.id }, vis, input, del, err);
        rowEls.set(row.id, { li, input, vis, del, err });
        return li;
      }),
    );
  };
  const buildSliders = () => {
    const names = Object.keys(model.params);
    slidersEl.hidden = !names.length;
    slidersEl.replaceChildren(
      ...names.map((name) => {
        const p = model.params[name];
        const id = `${uid}-p-${name}`;
        const out = h("output", { class: "plot-slider-value", for: id, text: valueText(p.value) });
        const range = h("input", {
          type: "range",
          id,
          class: "plot-range",
          min: p.min,
          max: p.max,
          step: p.step,
          "aria-label": pt("param", { name }),
          oninput: () => {
            act(() => model.setParam(name, "value", range.value));
            out.textContent = valueText(p.value);
            syncPanel();
          },
        });
        range.value = String(p.value);
        const number = (field) => {
          const el = h("input", {
            type: "number",
            class: "plot-num",
            step: "any",
            inputmode: "decimal",
            "aria-label": `${pt(`param.${field}`)} (${name})`,
            onchange: () => {
              act(() => model.setParam(name, field, el.value));
              for (const [key, box] of Object.entries(boxes)) box.value = String(p[key]);
              Object.assign(range, { min: String(p.min), max: String(p.max), step: String(p.step) });
              range.value = String(p.value);
              out.textContent = valueText(p.value);
              syncPanel();
            },
          });
          el.value = String(p[field]);
          return el;
        };
        const boxes = { min: number("min"), max: number("max"), step: number("step") };
        const more = h(
          "div",
          { class: "plot-slider-more", id: `${id}-more`, hidden: true },
          Object.entries(boxes).map(([field, el]) => h("label", { class: "plot-bound" }, h("span", { text: pt(`param.${field}`) }), el)),
        );
        const gear = button("btn-icon btn-small btn-quiet plot-gear", "gear", pt("param.more", { name }), () => {
          more.hidden = !more.hidden;
          gear.setAttribute("aria-expanded", String(!more.hidden));
        }, { "aria-expanded": "false", "aria-controls": `${id}-more` }); // prettier-ignore
        return h(
          "div",
          { class: "plot-slider", role: "group", "aria-label": pt("param", { name }) },
          h("label", { class: "plot-slider-name", for: id }, h("span", { class: "plot-param", text: name }), " = ", out),
          range,
          gear,
          more,
        );
      }),
    );
  };
  const pressed = (el, on) => el.setAttribute("aria-pressed", String(!!on));
  const addBtn =
    model &&
    button("btn-outline btn-small plot-add", "plus", pt("add"), () => {
      const row = model.add();
      if (!row) return;
      buildRows();
      syncPanel();
      later();
      rowEls.get(row.id)?.input.focus();
    }, { "aria-label": pt("add.long"), title: pt("add.long"), "data-act": "plot-add" }); // prettier-ignore
  const derivBtn =
    model &&
    button("btn-outline btn-small plot-opt", null, pt("opt.derivative"), () => act(() => model.setDerivative(!model.derivative)), {
      "data-act": "plot-derivative",
    });
  const tangentBtn =
    model &&
    button("btn-outline btn-small plot-opt", null, pt("opt.tangent"), () => {
      model.tangent = !model.tangent;
      syncPanel();
      if (model.tangent && !trace && cur) {
        // the tangent needs a point: the middle of the window, on the first curve
        startTrace(false);
      } else showTrace();
    }, { "data-act": "plot-tangent" }); // prettier-ignore
  const resetBtn =
    model &&
    button("btn-quiet btn-small plot-reset", "retry", pt("reset"), () => {
      hide();
      model.reset();
      shown = [];
      buildRows();
      sliderKey = "";
      syncPanel();
      settle();
      plot.focus();
    }, { title: pt("reset.long"), "data-act": "plot-reset" }); // prettier-ignore
  /** The panel follows the model: names, errors, switches; rows and sliders are only rebuilt when their list changes. */
  function syncPanel() {
    if ([...rowEls.keys()].join() !== model.rows.map((r) => r.id).join()) buildRows();
    model.rows.forEach((row, n) => {
      const el = rowEls.get(row.id);
      const name = row.label || pt("formula", { n: n + 1 });
      el.input.setAttribute("aria-label", pt("formula", { n: n + 1 }));
      el.input.setAttribute("placeholder", pt(`ph.${model.kind}`));
      el.input.toggleAttribute("aria-invalid", !!row.error);
      if (row.error) el.input.setAttribute("aria-invalid", "true");
      el.err.textContent = errText(row.error);
      el.li.classList.toggle("plot-off", row.hidden);
      el.li.classList.toggle("has-error", !!row.error);
      el.vis.setAttribute("aria-label", pt(row.hidden ? "show" : "hide", { name }));
      el.vis.setAttribute("title", pt(row.hidden ? "show" : "hide", { name }));
      pressed(el.vis, !row.hidden);
      el.vis.disabled = !row.curve;
      el.del.setAttribute("aria-label", pt("remove", { name }));
      el.del.setAttribute("title", pt("remove", { name }));
      el.del.hidden = model.rows.length <= 1 && !row.text;
    });
    const key = Object.keys(model.params).join();
    if (key !== sliderKey) {
      sliderKey = key;
      buildSliders();
    }
    const derivs = model.functions().filter((c) => c.role === "derivative");
    derivEl.hidden = !derivs.length;
    derivEl.replaceChildren(...legend({ curves: derivs }).children);
    addBtn.hidden = !model.canAdd;
    const fn = model.kind === "cartesian";
    derivBtn.hidden = tangentBtn.hidden = !fn;
    pressed(derivBtn, model.derivative);
    pressed(tangentBtn, model.tangent);
    resetBtn.hidden = !model.live;
  }

  // ---------------------------------------------------------------- the card

  const legendItems = () => (lw.curves || []).map((c, j) => [curveName(c), colorOf(c, j)]);
  const foot = () => [
    `${metaLine(lw)} · ${pt("data")}${lang() === "fr" ? " : " : ": "}${(w.source || {}).label || ""} · Bird`,
  ];
  const copyBtn = button(
    "btn-outline btn-small",
    "copy",
    pt("copy"),
    () => copyText(plotText(lw), pt("copied")),
    { "data-act": "plot-copy" },
  );
  if (model) buildRows();
  if (model?.live) shown = model.computePoints();
  paint();
  texts();
  if (typeof ResizeObserver !== "undefined") {
    let pending = 0;
    new ResizeObserver((entries) => {
      const next = entries[entries.length - 1].contentRect.width;
      if (!next || Math.abs(Math.round(next) - cur.W) < 2) return;
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(() => {
        width = next;
        paint();
      });
    }).observe(plot);
  }
  return h(
    "section",
    {
      class: "widget widget-plot od-card",
      "aria-labelledby": `${uid}-title`,
      "data-widget": "plot",
    },
    h(
      "div",
      { class: "plot-head" },
      h("h3", { class: "eyebrow widget-title", text: pt("title") }),
      nameEl,
      metaEl,
    ),
    model ? [rowsEl, derivEl, slidersEl] : legend(w),
    plot,
    descEl,
    model && h("p", { id: `${uid}-keys`, class: "sr-only", text: pt("keys") }),
    model && h("div", { class: "plot-opts" }, addBtn, derivBtn, tangentBtn, resetBtn),
    hintEl,
    pointsSlot,
    sourceLine(w),
    h(
      "div",
      { class: "plot-actions" },
      button(
        "btn-outline btn-small",
        "download",
        pt("png"),
        () => {
          hide();
          exportPng(cur.svg, titleOf(lw), { legend: legendItems(), foot: foot() });
        },
        { "data-act": "plot-png" },
      ),
      button(
        "btn-outline btn-small",
        "download",
        pt("svg"),
        () => {
          hide();
          exportSvg(cur.svg, titleOf(lw), { legend: legendItems(), foot: foot() });
        },
        { "data-act": "plot-svg" },
      ),
      copyBtn,
    ),
  );
}

/** The card as plain text (copy, conversation export). */
export function plotText(w) {
  const lines = [
    `${pt("title")} — ${(w.curves || []).map(curveName).join(pt("and"))} (${metaLine(w)})`,
  ];
  for (const p of w.points || []) lines.push(`- ${pointText(w, p)}`);
  const src = w.source || {};
  lines.push(
    `${pt("data")}${lang() === "fr" ? " : " : ": "}${src.label || ""}${src.license ? ` — ${src.license}` : ""}`,
  );
  return lines.join("\n");
}

export const PLOT_RENDER = { plot: renderPlot };
