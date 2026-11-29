// Scientific graph card under an answer (plot_function): curves y = f(x), parametric and polar, sampled by the harness
// (birds/harness/plotmath.py), with their roots, extrema and intersections computed there too. The browser only
// draws the points it is sent: axes with graded ticks (π multiples when the bounds are, decades on a log axis), a
// light grid, the legend in readable notation, the points marked and listed, a text description for screen readers,
// PNG and SVG exports (chart.js). Built with h() and createElementNS only (no innerHTML, no style attribute: CSP).
import { button, copyText, h, icon, state } from "./core.js";
import { exportPng, exportSvg, niceTicks, textWidth } from "./chart.js";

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
    hint: "Flèches : parcourir les points",
    data: "Données",
    png: "PNG",
    svg: "SVG",
    copy: "Copier les points",
    copied: "Points copiés",
    next: "Pour continuer",
    "tip.at": "{var} = {v}",
    and: " et ",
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
    hint: "Arrow keys: step through the points",
    data: "Data",
    png: "PNG",
    svg: "SVG",
    copy: "Copy the points",
    copied: "Points copied",
    next: "Next",
    "tip.at": "{var} = {v}",
    and: " and ",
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

/** « π/2 », « −3π/2 », « 2π » for a multiple of π/d (d in 1, 2, 4), else "". */
export function piText(v) {
  for (const d of [1, 2, 4]) {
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

let seq = 0;

function draw(w, width, uid) {
  const W = Math.round(Math.max(260, Math.min(900, width)));
  const equal = !!w.view.equal;
  const H0 = Math.round(
    Math.max(220, Math.min(420, W * (equal ? 0.75 : 0.62))),
  );
  // the y ticks decide the left margin; the view (equal units) depends on the plot size
  const m = { t: 12, r: 14, b: 28, l: 40 };
  let v = fitView(w, W - m.l - m.r, H0 - m.t - m.b);
  const yTicks = () =>
    v.yscale === "log"
      ? logTicks(v.y[0], v.y[1]).map((y) => ({ y, t: decadeText(y) }))
      : (() => {
          const r = linearTicks(v.y[0], v.y[1]);
          return r.ticks.map((y) => ({ y, t: r.pi ? piText(y) : fmtNum(y) }));
        })();
  let yt = yTicks();
  m.l = Math.round(
    Math.max(
      30,
      Math.min(W * 0.3, Math.max(...yt.map((k) => textWidth(k.t))) + 14),
    ),
  );
  const pw = W - m.l - m.r;
  const ph = H0 - m.t - m.b;
  v = fitView(w, pw, ph);
  yt = yTicks();
  const lx = (x) => (v.xscale === "log" ? Math.log10(x) : x);
  const ly = (y) => (v.yscale === "log" ? Math.log10(y) : y);
  const [ax, bx] = [lx(v.x[0]), lx(v.x[1])];
  const [ay, by] = [ly(v.y[0]), ly(v.y[1])];
  const X = (x) => m.l + ((lx(x) - ax) / (bx - ax)) * pw;
  const Y = (y) => m.t + ph - ((ly(y) - ay) / (by - ay)) * ph;
  const xr = v.xscale === "log" ? null : linearTicks(v.x[0], v.x[1]);
  let xt =
    v.xscale === "log"
      ? logTicks(v.x[0], v.x[1]).map((x) => ({ x, t: decadeText(x) }))
      : xr.ticks.map((x) => ({ x, t: xr.pi ? piText(x) : fmtNum(x) }));
  const widest = Math.max(...xt.map((k) => textWidth(k.t)));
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
        x1: X(k.x),
        x2: X(k.x),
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
        y1: Y(k.y),
        y2: Y(k.y),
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
          x: X(k.x),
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
          y: Y(k.y) + 4,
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
          class: `chart-line plot-curve stroke-${(j % 6) + 1}`,
          d,
          "stroke-dasharray": c.role === "derivative" ? "6 4" : null,
        }),
      );
  });
  g.append(curves);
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
    const k = ((p.curve || 0) % 6) + 1;
    const mark = s("circle", {
      class: `plot-pt plot-pt-${p.kind} stroke-${k}${["max", "min", "cross"].includes(p.kind) ? ` plot-pt-solid series-${k}` : ""}`,
      cx: cx.toFixed(1),
      cy: cy.toFixed(1),
      r: 4.5,
    });
    marks.push({ i, el: mark, cx, cy });
    g.append(mark);
  });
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
  return { svg, marks, X, Y, v, m, pw, ph, W, H0 };
}

// ------------------------------------------------------------------ the card

function ask(q) {
  document.dispatchEvent(new CustomEvent("bird:ask", { detail: q }));
}

function legend(w) {
  return h(
    "ul",
    { class: "chart-legend plot-legend" },
    (w.curves || []).map((c, j) =>
      h(
        "li",
        null,
        h("span", {
          class: `chart-swatch is-line series-bg-${(j % 6) + 1}${c.role === "derivative" ? " plot-swatch-deriv" : ""}`,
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
  return parts.join(" · ");
}

function pointsList(w) {
  const list = w.points || [];
  return h(
    "details",
    {
      class: "chart-data plot-points",
      open: list.length > 0 && list.length <= 6 ? "" : null,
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
                class: `plot-dot series-bg-${((p.curve || 0) % 6) + 1}`,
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

function nextAsks(w) {
  const list = [...new Set((w.asks || []).filter(Boolean))].slice(0, 3);
  if (!list.length) return null;
  return h(
    "div",
    { class: "od-next", role: "group", "aria-label": pt("next") },
    list.map((q) =>
      h(
        "button",
        { type: "button", class: "od-next-chip", onclick: () => ask(q) },
        h("span", { text: q }),
      ),
    ),
  );
}

export function renderPlot(w) {
  if (!w || !w.view || !Array.isArray(w.curves) || !w.curves.length)
    return null;
  const uid = `plot-${++seq}`;
  const title = (w.curves || [])
    .filter((c) => c.role !== "derivative")
    .map((c) => c.label)
    .join(pt("and"));
  const tip = h("div", {
    class: "chart-tip plot-tip",
    role: "status",
    "aria-live": "polite",
  });
  const plot = h(
    "div",
    {
      class: "chart-plot plot-area",
      tabindex: "0",
      role: "group",
      "aria-roledescription": pt("role"),
      "aria-label": pt("aria", {
        title: pt("title"),
        curves: title,
        var: w.var || "x",
        a: rangeText((w.range || w.view.x)[0]),
        b: rangeText((w.range || w.view.x)[1]),
      }),
      "aria-describedby": `${uid}-desc`,
    },
    tip,
  );
  let cur = null;
  let active = -1;
  const order = () => [...(cur?.marks || [])].sort((p, q) => p.cx - q.cx);
  const showMark = (k) => {
    const list = order();
    if (!list.length) return;
    active = (k + list.length) % list.length;
    const mk = list[active];
    for (const x of cur.marks) x.el.classList.toggle("is-active", x === mk);
    tip.textContent = pointText(w, w.points[mk.i]);
    place(mk.cx, mk.cy);
  };
  const place = (cx, cy) => {
    tip.classList.add("is-shown");
    const k = plot.clientWidth / cur.W || 1;
    const tw = tip.offsetWidth;
    const left = Math.max(
      4,
      Math.min(plot.clientWidth - tw - 4, cx * k - tw / 2),
    );
    const top = Math.max(2, cy * k - tip.offsetHeight - 10);
    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;
  };
  const hide = () => {
    tip.classList.remove("is-shown");
    tip.textContent = "";
    for (const x of cur?.marks || []) x.el.classList.remove("is-active");
    active = -1;
  };
  let drawnW = 0;
  const redraw = (width) => {
    const next = draw(w, width, uid);
    drawnW = next.W;
    for (const mk of next.marks) {
      mk.el.addEventListener("pointerenter", () => {
        cur = next;
        showMark(order().indexOf(mk));
      });
      mk.el.addEventListener("pointerdown", () =>
        showMark(order().indexOf(mk)),
      );
    }
    next.svg.addEventListener("pointerleave", (e) => {
      if (e.pointerType !== "touch") hide();
    });
    if (cur) cur.svg.replaceWith(next.svg);
    else plot.prepend(next.svg);
    cur = next;
  };
  const vw = typeof window !== "undefined" ? window.innerWidth || 640 : 640;
  redraw(Math.min(720, vw - (vw < 560 ? 46 : 120)));
  if (typeof ResizeObserver !== "undefined") {
    let pending = 0;
    new ResizeObserver((entries) => {
      const width = entries[entries.length - 1].contentRect.width;
      if (!width || Math.abs(Math.round(width) - drawnW) < 2) return;
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(() => redraw(width));
    }).observe(plot);
  }
  plot.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === "ArrowDown") showMark(active + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp")
      showMark(active < 0 ? -1 : active - 1);
    else if (e.key === "Home") showMark(0);
    else if (e.key === "End") showMark(-1);
    else if (e.key === "Escape") hide();
    else return;
    e.preventDefault();
  });
  plot.addEventListener("blur", hide);
  const legendItems = (w.curves || []).map((c, j) => [
    curveName(c),
    (j % 6) + 1,
  ]);
  const foot = () => [
    `${metaLine(w)} · ${pt("data")}${lang() === "fr" ? " : " : ": "}${(w.source || {}).label || ""} · Bird`,
  ];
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
      h("p", { class: "plot-name", id: `${uid}-title`, text: title }),
      h("p", { class: "card-meta muted plot-meta", text: metaLine(w) }),
    ),
    legend(w),
    plot,
    h("p", { id: `${uid}-desc`, class: "sr-only", text: describe(w) }),
    (w.points || []).length > 0 &&
      h("p", {
        class: "plot-hint muted",
        "aria-hidden": "true",
        text: pt("hint"),
      }),
    (w.kind === "cartesian" || (w.points || []).length > 0) && pointsList(w),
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
          exportPng(cur.svg, title, { legend: legendItems, foot: foot() });
        },
        { "data-act": "plot-png" },
      ),
      button(
        "btn-outline btn-small",
        "download",
        pt("svg"),
        () => {
          hide();
          exportSvg(cur.svg, title, { legend: legendItems, foot: foot() });
        },
        { "data-act": "plot-svg" },
      ),
      (w.points || []).length > 0 &&
        button(
          "btn-outline btn-small",
          "copy",
          pt("copy"),
          () => copyText(plotText(w), pt("copied")),
          { "data-act": "plot-copy" },
        ),
    ),
    nextAsks(w),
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
