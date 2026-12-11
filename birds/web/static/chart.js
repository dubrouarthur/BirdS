// Charts drawn in the browser as SVG, from the spec the server normalised (birds/harness/tools/chart.py).
// No library. Colours are CSS classes (series-1..6) so the theme switches live and the CSP stays strict;
// the PNG export copies the computed colours into a standalone SVG before drawing it on a canvas.
import { button, copyText, download, h, icon, t, toast } from "./core.js";
// ---- data analysis extension: richer charts (spec v2) are drawn by charts2.js
import { chartMarkdown2, renderChart2 } from "./charts2.js";
import { chartSourceLine, chartSourceText } from "./opendata.js"; // open data

const NS = "http://www.w3.org/2000/svg";
// viewBox width = the plot's real width in CSS px, so 12px text is drawn at 12px on every screen (the chart is
// drawn again when its width changes). Set by renderChart before each draw.
let W = 640;
const MIN_W = 260;
const MAX_W = 900;
const MAX_SERIES = 6;

function s(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {}))
    if (v !== null && v !== undefined && v !== false)
      el.setAttribute(k, String(v));
  for (const c of children.flat())
    if (c) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}

const cut = (text, n) =>
  String(text).length > n ? `${String(text).slice(0, n - 1)}…` : String(text);

/** The number of decimals a series is written with, the same for all its values (« 6 333,8 » and « 4 190,0 », not
 * « 4 190,01 » next to « 6 333,8 »): as many as the values carry, at most one from 100 up and two below. */
export function seriesDigits(values) {
  const vs = (values || []).filter((v) => typeof v === "number" && Number.isFinite(v));
  if (!vs.length) return 0;
  const carried = Math.max(...vs.map((v) => (String(Math.round(v * 100) / 100).split(".")[1] || "").length));
  return Math.min(carried, Math.max(...vs.map((v) => Math.abs(v))) >= 100 ? 1 : 2);
}

/** A value formatter in the UI language; with ``values``, every value gets the same number of decimals. */
export function formatter(lang, unit, values = null) {
  const d = values ? seriesDigits(values) : null;
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR",
    d === null ? { maximumFractionDigits: 2 } : { minimumFractionDigits: d, maximumFractionDigits: d });
  const u = String(unit || "");
  const f = (v) => {
    if (v === null || v === undefined || Number.isNaN(v))
      return t("chart.missing");
    const n = nf.format(v);
    if (!u) return n;
    if (u === "%") return lang === "en" ? `${n}%` : `${n} %`;
    return `${n} ${u}`;
  };
  f.lang = lang;
  f.unit = u;
  return f;
}

/** Axis ticks: compact from 10 000 up (« 1,5 M € », "1.5M €"), so a long number never runs off the card. */
export function tickFormatter(lang, unit, ticks) {
  const big = Math.max(...ticks.map((v) => Math.abs(v))) >= 10000;
  if (!big) return formatter(lang, unit);
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", {
    notation: "compact",
    maximumFractionDigits: 1,
  });
  const u = String(unit || "");
  return (v) => {
    const n = nf.format(v);
    if (!u) return n;
    if (u === "%") return lang === "en" ? `${n}%` : `${n}\u202f%`;
    return `${n}\u00a0${u}`;
  };
}

let measureCtx = null;
/** Width of a 12px chart label in CSS px (canvas measure; an estimate where there is no canvas). */
export function textWidth(text) {
  const str = String(text);
  try {
    if (!measureCtx) {
      measureCtx = document.createElement("canvas").getContext("2d");
      const family = getComputedStyle(document.body).fontFamily || "sans-serif";
      measureCtx.font = `12px ${family}`;
    }
    const w = measureCtx?.measureText(str).width;
    if (w) return w;
  } catch {
    /* no canvas: estimate below */
  }
  return str.length * 6.6;
}

/** ``text`` cut with "…" to fit ``maxW`` px. */
function fitText(text, maxW) {
  let str = String(text);
  if (textWidth(str) <= maxW) return str;
  while (str.length > 1 && textWidth(`${str}…`) > maxW) str = str.slice(0, -1);
  return `${str.trimEnd()}…`;
}

/** A label on at most 2 lines of ``maxW`` px (words kept whole when they fit). */
function wrapLabel(label, maxW) {
  const lines = [""];
  for (const word of String(label).split(/\s+/).filter(Boolean)) {
    const last = lines[lines.length - 1];
    const cand = last ? `${last} ${word}` : word;
    if (!last || textWidth(cand) <= maxW) lines[lines.length - 1] = cand;
    else if (lines.length < 2) lines.push(word);
    else lines[1] = cand;
  }
  return lines.map((l) => fitText(l, maxW));
}

/** Show every k-th tick label so that two labels never touch (at least 12px apart). */
function tickStep(ticks, tf, spacing) {
  const widest = Math.max(...ticks.map((tk) => textWidth(tf(tk))));
  return Math.max(1, Math.ceil((widest + 12) / Math.max(1, spacing)));
}

/** Left margin that fits the longest y tick label (8px gap), within [36, 40% of the width]. */
function leftFor(ticks, tf) {
  const widest = Math.max(...ticks.map((tk) => textWidth(tf(tk))));
  return Math.round(Math.max(36, Math.min(W * 0.4, widest + 14)));
}

/** 4 to 6 "nice" ticks (steps of 1, 2 or 5 x 10^k) covering [lo, hi]. */
export function niceTicks(lo, hi) {
  if (lo === hi) hi = lo + 1;
  const raw = (hi - lo) / 5;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step =
    [1, 2, 5, 10].map((m) => m * mag).find((x) => (hi - lo) / x <= 6) ||
    10 * mag;
  const start = Math.floor(lo / step) * step;
  const out = [];
  for (let v = start; v <= hi + step * 0.001; v += step)
    out.push(Math.round(v / step) * step);
  if (out[out.length - 1] < hi) out.push(out[out.length - 1] + step);
  return out;
}

function roundedBar(x, y, w, hgt, up) {
  // a rectangle whose data end (top when up, bottom when down) has 4px rounded corners
  const r = Math.max(0, Math.min(4, w / 2, Math.abs(hgt)));
  if (hgt <= 0) return "";
  if (up)
    return `M${x},${y + hgt}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt}Z`;
  return `M${x},${y}V${y + hgt - r}Q${x},${y + hgt} ${x + r},${y + hgt}H${x + w - r}Q${x + w},${y + hgt} ${x + w},${y + hgt - r}V${y}Z`;
}

function roundedHBar(x, y, w, hgt, right) {
  const r = Math.max(0, Math.min(4, hgt / 2, Math.abs(w)));
  if (w <= 0) return "";
  if (right)
    return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt - r}Q${x + w},${y + hgt} ${x + w - r},${y + hgt}H${x}Z`;
  return `M${x + w},${y}H${x + r}Q${x},${y} ${x},${y + r}V${y + hgt - r}Q${x},${y + hgt} ${x + r},${y + hgt}H${x + w}Z`;
}

// ---- colours the user named (edit_chart, birds/harness/chartedit.py): a palette key per label or per series,
// drawn with CSS classes (strict CSP), light and dark (app.css --paint-*); the PNG copies the computed colours
const PAINTS = new Set(["blue", "orange", "green", "yellow", "pink", "purple", "grey", "red", "teal", "brown", "black"]);

/** The palette key of label ``label`` (bars of one series, slices) or of series ``j`` (0-based), or null. */
export function paintOf(spec, label, j) {
  const c = spec && spec.colors;
  if (!c) return null;
  const nS = (spec.columns || []).length - 1;
  const byPoint = c.points && nS === 1 ? c.points[String(label)] : null;
  const bySeries = c.series ? c.series[spec.columns[j + 1]] : null;
  const k = byPoint || bySeries;
  return PAINTS.has(k) ? k : null;
}

/** The fill class of one mark: the named colour, else the series colour. */
function fillClass(spec, label, j, fallback) {
  const k = paintOf(spec, label, j);
  return k ? `paint-${k}` : fallback;
}

/** The swatch class of a series (legend, tooltip): the named colour, else the series colour. */
function swatchClass(spec, j) {
  const k = paintOf(spec, null, j);
  return k ? `paint-bg-${k}` : `series-bg-${j + 1}`;
}

function valuesOf(spec) {
  return spec.rows
    .flatMap((r) => r.slice(1))
    .filter((v) => typeof v === "number");
}

// ------------------------------------------------------------------ the three forms

function drawBars(spec, fmt) {
  const labels = spec.rows.map((r) => String(r[0]));
  const nS = spec.columns.length - 1;
  const horizontal =
    spec.horizontal === true ||
    labels.length > 8 ||
    Math.max(...labels.map((l) => l.length)) > 12;
  const vals = valuesOf(spec);
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const ticks = niceTicks(lo, hi);
  const t0 = ticks[0];
  const t1 = ticks[ticks.length - 1];
  const marks = [];
  const hits = [];
  const g = s("g");
  const valueLabels = labels.length * nS <= 8;
  const tf = tickFormatter(fmt.lang, fmt.unit, ticks);
  if (!horizontal) {
    const H = 320;
    const m = { l: leftFor(ticks, tf), r: 12, t: 20, b: 46 };
    const pw = W - m.l - m.r;
    const ph = H - m.t - m.b;
    const y = (v) => m.t + ph - ((v - t0) / (t1 - t0)) * ph;
    for (const tk of ticks) {
      g.append(
        s("line", {
          class: "chart-grid",
          x1: m.l,
          x2: W - m.r,
          y1: y(tk),
          y2: y(tk),
        }),
      );
      g.append(
        s(
          "text",
          {
            class: "chart-tick",
            x: m.l - 8,
            y: y(tk) + 4,
            "text-anchor": "end",
          },
          tf(tk),
        ),
      );
    }
    const band = pw / labels.length;
    const inner = band * 0.72;
    const bw = Math.min(56, inner / nS);
    const rotate = labels.some((l) => cut(l, 18).length * 6.4 > band - 4);
    labels.forEach((label, i) => {
      const x0 = m.l + band * i + (band - bw * nS) / 2;
      const group = [];
      for (let j = 0; j < nS; j++) {
        const v = spec.rows[i][j + 1];
        if (typeof v !== "number") continue;
        const top = y(Math.max(0, v));
        const hgt = Math.abs(y(v) - y(0));
        const path = s("path", {
          class: `chart-mark ${fillClass(spec, label, j, `series-${j + 1}`)}`,
          d: roundedBar(x0 + j * bw + 1, top, Math.max(1, bw - 2), hgt, v >= 0),
        });
        group.push(path);
        g.append(path);
        if (valueLabels)
          g.append(
            s(
              "text",
              {
                class: "chart-value",
                x: x0 + j * bw + bw / 2,
                y: v >= 0 ? top - 6 : top + hgt + 14,
                "text-anchor": "middle",
              },
              fmt(v),
            ),
          );
      }
      marks.push(group);
      const cx = m.l + band * i + band / 2;
      g.append(
        rotate
          ? s(
              "text",
              {
                class: "chart-label",
                x: cx,
                y: H - m.b + 14,
                "text-anchor": "end",
                transform: `rotate(-35 ${cx} ${H - m.b + 14})`,
              },
              cut(label, 18),
            )
          : s(
              "text",
              {
                class: "chart-label",
                x: cx,
                y: H - m.b + 18,
                "text-anchor": "middle",
              },
              cut(label, 18),
            ),
      );
      hits.push({
        x: m.l + band * i,
        y: m.t,
        w: band,
        h: ph,
        tipX: cx / W,
        tipY: 0.04,
      });
    });
    g.append(
      s("line", {
        class: "chart-axis",
        x1: m.l,
        x2: W - m.r,
        y1: y(0),
        y2: y(0),
      }),
    );
    return { g, H, marks, hits };
  }
  // horizontal bars: one row per label, labels on the left
  // at least 22px per row so that 12px labels never shrink: a long list makes a taller card, never a smaller font
  const rowH =
    Math.max(22, Math.min(28, 240 / labels.length)) * Math.max(1, nS * 0.8);
  const tall = labels.length > 14; // ticks are repeated above the rows, so the scale stays in view
  // labels on up to 2 lines in at most ~36% of the width (170px on a wide card); the margin fits the longest line
  const wrapped = labels.map((l) => wrapLabel(l, W < 600 ? W * 0.36 - 14 : 170));
  const twoLines = wrapped.some((w) => w.length > 1);
  const rowHt = twoLines ? Math.max(rowH, 34) : rowH;
  const widestLabel = Math.max(...wrapped.flat().map((l) => textWidth(l)));
  const widestValue = valueLabels
    ? Math.max(...vals.map((v) => textWidth(fmt(v))))
    : 0;
  // the last tick is centred on the right edge of the plot: the margin holds half of it (« 8 000 Md$ » was cut at
  // 360 px, review of audit 4)
  const m = {
    l: Math.round(widestLabel + 14),
    r: Math.round(Math.max(valueLabels ? widestValue + 12 : 16, textWidth(tf(t1)) / 2 + 4)),
    t: tall ? 28 : 12,
    b: 32,
  };
  const H = Math.round(m.t + m.b + rowHt * labels.length + 8);
  const pw = W - m.l - m.r;
  const x = (v) => m.l + ((v - t0) / (t1 - t0)) * pw;
  const every = tickStep(ticks, tf, pw / Math.max(1, ticks.length - 1));
  for (const [k, tk] of ticks.entries()) {
    g.append(
      s("line", {
        class: "chart-grid",
        x1: x(tk),
        x2: x(tk),
        y1: m.t,
        y2: H - m.b,
      }),
    );
    if (k % every) continue;
    // a tick label never runs past the card's edge: the last one (« 8 000 Md$ ») ends at the edge instead of being
    // centred on its line and cut (audit 4)
    const half = textWidth(tf(tk)) / 2;
    const anchor = x(tk) + half > W ? "end" : x(tk) - half < 0 ? "start" : "middle";
    const tx = anchor === "end" ? W - 1 : anchor === "start" ? 1 : x(tk);
    g.append(
      s(
        "text",
        {
          class: "chart-tick",
          x: tx,
          y: H - m.b + 16,
          "text-anchor": anchor,
        },
        tf(tk),
      ),
    );
    if (tall)
      g.append(
        s(
          "text",
          { class: "chart-tick", x: tx, y: m.t - 10, "text-anchor": anchor },
          tf(tk),
        ),
      );
  }
  const bh = (rowH * 0.76) / nS;
  labels.forEach((label, i) => {
    const y0 = m.t + rowHt * i + (rowHt - bh * nS) / 2;
    const group = [];
    for (let j = 0; j < nS; j++) {
      const v = spec.rows[i][j + 1];
      if (typeof v !== "number") continue;
      const left = x(Math.min(0, v));
      const w = Math.abs(x(v) - x(0));
      const path = s("path", {
        class: `chart-mark ${fillClass(spec, label, j, `series-${j + 1}`)}`,
        d: roundedHBar(left, y0 + j * bh + 1, w, Math.max(1, bh - 2), v >= 0),
      });
      group.push(path);
      g.append(path);
      if (valueLabels)
        g.append(
          s(
            "text",
            {
              class: "chart-value",
              x: x(v) + (v >= 0 ? 6 : -6),
              y: y0 + j * bh + bh / 2 + 4,
              "text-anchor": v >= 0 ? "start" : "end",
            },
            fmt(v),
          ),
        );
    }
    marks.push(group);
    const lines = wrapped[i];
    const cy = m.t + rowHt * i + rowHt / 2;
    g.append(
      s(
        "text",
        {
          class: "chart-label",
          x: m.l - 8,
          y: lines.length > 1 ? cy - 3 : cy + 4,
          "text-anchor": "end",
        },
        lines.length > 1
          ? lines.map((line, k) =>
              s("tspan", { x: m.l - 8, dy: k ? 14 : 0 }, line),
            )
          : lines[0],
      ),
    );
    hits.push({
      x: 0,
      y: m.t + rowHt * i,
      w: W,
      h: rowHt,
      tipX: 0.5,
      tipY: (m.t + rowHt * i) / H,
    });
  });
  g.append(
    s("line", {
      class: "chart-axis",
      x1: x(0),
      x2: x(0),
      y1: m.t,
      y2: H - m.b,
    }),
  );
  return { g, H, marks, hits };
}

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const ISO_MONTH = /^\d{4}-\d{2}$/;
const YEAR = /^(1[89]|20|21)\d{2}$/;

/** A time-like x axis (ISO days, ISO months, years), or null: how its points are named on the ticks, in the
 * tooltip and in the data table, in the UI language (« 2 juin », « juil. 2026 », « 2018 »), never the raw ISO
 * string on a French page. ``tick(i)``: the axis label of point i (the month alone when the year does not change);
 * ``full(i)``: the whole date; ``monthly``: a long daily axis, labelled once per month (``newPeriod(i)``). */
export function timeAxis(labels, lang = "fr") {
  const xs = (labels || []).map((l) => String(l ?? "").trim());
  if (xs.length < 2) return null;
  const loc = lang === "en" ? "en-GB" : "fr-FR";
  const kind = xs.every((x) => ISO_DAY.test(x)) ? "day"
    : xs.every((x) => ISO_MONTH.test(x)) ? "month"
    : xs.every((x) => YEAR.test(x)) ? "year" : "";
  if (!kind) return null;
  const all = () => true;
  if (kind === "year") return { kind, monthly: false, tick: (i) => xs[i], full: (i) => xs[i], newPeriod: all };
  const ds = xs.map((x) => new Date(`${kind === "day" ? x : `${x}-01`}T12:00:00Z`));
  if (ds.some((d) => Number.isNaN(d.getTime()))) return null;
  const f = (d, o) => d.toLocaleDateString(loc, { timeZone: "UTC", ...o });
  const oneYear = ds.every((d) => d.getUTCFullYear() === ds[0].getUTCFullYear());
  const monthTick = (i) => f(ds[i], oneYear ? { month: "short" } : { month: "short", year: "numeric" });
  if (kind === "month")
    return { kind, monthly: false, tick: monthTick, full: (i) => f(ds[i], { month: "long", year: "numeric" }), newPeriod: all };
  // daily points: the day on a short span, the month (with its year when the axis crosses one) on a long one,
  // and the last point always by its day (« 24 nov. »: where the series ends)
  const monthly = (ds[ds.length - 1] - ds[0]) / 86400000 > 62;
  return {
    kind,
    monthly,
    tick: (i) => (!monthly || i === xs.length - 1 ? f(ds[i], { day: "numeric", month: "short" }) : monthTick(i)),
    full: (i) => f(ds[i], { day: "numeric", month: "long", year: "numeric" }),
    newPeriod: monthly ? (i) => i === 0 || ds[i].getUTCMonth() !== ds[i - 1].getUTCMonth() : all,
  };
}

/** The x labels drawn under a line chart: one every ``step`` points (or one per month on a long daily axis), never
 * two touching, and always the last point's (the reader's anchor): the labels just before it go when they would
 * overlap. ``pos(i)``: a label's centre; ``width(i)``: its width. Returns the indexes to label. */
export function pickLabels(n, { step = 1, pos, width, newPeriod = () => true, gap = 8 }) {
  const right = (i) => pos(i) + width(i) / 2 + gap;
  const kept = [];
  for (let i = 0; i < n; i++) {
    const prev = kept[kept.length - 1];
    if (!newPeriod(i) || (prev !== undefined && i - prev < step)) continue;
    if (prev === undefined || pos(i) - width(i) / 2 >= right(prev)) kept.push(i);
  }
  const last = n - 1;
  if (n > 0 && kept[kept.length - 1] !== last) {
    while (kept.length && pos(last) - width(last) / 2 < right(kept[kept.length - 1])) kept.pop();
    kept.push(last);
  }
  return kept;
}

function drawLine(spec, fmt) {
  const H = 320;
  const axis = timeAxis(spec.rows.map((r) => r[0]), fmt.lang);
  const labels = spec.rows.map((r, i) => (axis ? axis.tick(i) : String(r[0])));
  const nS = spec.columns.length - 1;
  const direct = nS >= 2 && nS <= 4;
  const { ticks, broken } = lineAxis(spec);
  const tf = tickFormatter(fmt.lang, fmt.unit, ticks);
  const m = { l: leftFor(ticks, tf), r: direct ? 92 : 16, t: 20, b: 46 };
  const pw = W - m.l - m.r;
  const ph = H - m.t - m.b;
  const t0 = ticks[0];
  const t1 = ticks[ticks.length - 1];
  const y = (v) => m.t + ph - ((v - t0) / (t1 - t0)) * ph;
  const band = pw / labels.length;
  // census years (1968, 1975 … 2006, 2007 …) stand at their distance in time, never one band each
  const frac = yearSpacing(axis, spec.rows.map((r) => r[0]));
  const x = frac ? (i) => m.l + band / 2 + frac[i] * (pw - band) : (i) => m.l + band * i + band / 2;
  const g = s("g");
  for (const tk of ticks) {
    g.append(
      s("line", {
        class: "chart-grid",
        x1: m.l,
        x2: W - m.r,
        y1: y(tk),
        y2: y(tk),
      }),
    );
    g.append(
      s(
        "text",
        { class: "chart-tick", x: m.l - 8, y: y(tk) + 4, "text-anchor": "end" },
        tf(tk),
      ),
    );
  }
  if (broken) g.append(breakMark(m.l + 9, m.t + ph)); // on the lowest grid line, clear of its tick label
  // one label every k points so that two never touch: the widest label decides (dates like 2026-06-02 are wider
  // than the 64px a month name needs)
  const widest = Math.max(axis ? 24 : 52, ...labels.map((l) => textWidth(cut(l, 12))));
  const step = axis?.monthly
    ? 1 // one label per month: pickLabels drops the ones that would touch
    : Math.ceil(labels.length / Math.max(1, Math.floor(pw / (widest + 12))));
  const wOf = (i) => textWidth(cut(labels[i], 12));
  // a label stays inside the card: the last one is pulled left when centring it would run past the edge
  const at = (i) => (i === labels.length - 1 ? Math.min(x(i), W - 2 - wOf(i) / 2) : x(i));
  const shown = pickLabels(labels.length, {
    step,
    pos: at,
    width: wOf,
    newPeriod: axis ? axis.newPeriod : undefined,
  });
  for (const i of shown)
    g.append(
      s(
        "text",
        { class: "chart-label", x: at(i), y: H - m.b + 18, "text-anchor": "middle" },
        cut(labels[i], 12),
      ),
    );
  const marks = labels.map(() => []);
  const ends = [];
  // a dot on every point only where they stand apart (22 px or more): 16 yearly points on a phone read as a dotted
  // line (audit 4). Otherwise the ends keep theirs, and the point hovered or focused shows its own
  const markers = pw / Math.max(1, labels.length) >= 22;
  for (let j = 0; j < nS; j++) {
    let d = "";
    let pen = false;
    spec.rows.forEach((r, i) => {
      const v = r[j + 1];
      if (typeof v !== "number") {
        pen = false; // a gap: the line breaks, nothing is interpolated
        return;
      }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    const paint = paintOf(spec, null, j);
    g.append(
      s("path", {
        class: `chart-line ${paint ? `paint-stroke-${paint}` : `stroke-${j + 1}`}`,
        d,
      }),
    );
    spec.rows.forEach((r, i) => {
      const v = r[j + 1];
      if (typeof v !== "number") return;
      const dot = s("circle", {
        class: `chart-mark chart-point ${paint ? `paint-${paint}` : `series-${j + 1}`}${markers || i === 0 || i === labels.length - 1 ? "" : " chart-point-hidden"}`,
        cx: x(i),
        cy: y(v),
        r: 4,
      });
      marks[i].push(dot);
      g.append(dot);
    });
    if (direct) {
      const lastIdx = spec.rows
        .map((r) => r[j + 1])
        .findLastIndex((v) => typeof v === "number");
      if (lastIdx >= 0)
        ends.push({
          x: x(lastIdx) + 8,
          y: y(spec.rows[lastIdx][j + 1]) + 4,
          text: cut(spec.columns[j + 1], 14),
        });
    }
  }
  // end labels: pushed apart to 14px at least (sorted by height); dropped if they cannot fit (the legend stays)
  ends.sort((p, q) => p.y - q.y);
  for (let k = 1; k < ends.length; k++)
    ends[k].y = Math.max(ends[k].y, ends[k - 1].y + 14);
  const over = ends.length ? ends[ends.length - 1].y - (H - m.b + 4) : 0;
  if (over > 0) for (const e of ends) e.y -= over;
  if (!ends.length || ends[0].y >= m.t + 4)
    for (const e of ends)
      g.append(s("text", { class: "chart-direct", x: e.x, y: e.y }, e.text));
  // each point's hover area reaches halfway to its neighbours (the same as one band each on an even axis)
  const edge = (i) => (i <= 0 ? m.l : i >= labels.length ? W - m.r : (x(i - 1) + x(i)) / 2);
  const hits = labels.map((_, i) => ({
    x: edge(i),
    y: m.t,
    w: Math.max(1, edge(i + 1) - edge(i)),
    h: ph,
    tipX: x(i) / W,
    tipY: 0.08,
  }));
  return { g, H, marks, hits };
}

// ---- honest value axes (owner's report 11/12/2026: a population line drawn on 29 000 → 30 200 read as a collapse).
// One rule with the documents' charts (birds/harness/chartsense.py look, canvas previews, Word/PDF images): from
// zero for a stock or a count the tool marked (``zero``) or when the lowest point is not far from zero; otherwise
// from near the lowest point, with a visible break drawn on the axis and said to screen readers.

/** {ticks, broken}: the value axis of a line chart. */
export function lineAxis(spec) {
  const vals = valuesOf(spec);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const zero = lo >= 0 && (spec.zero === true || spec.look?.zero === true || lo < hi - lo);
  const ticks = niceTicks(zero ? 0 : lo, hi);
  return { ticks, broken: ticks[0] > 0 };
}

/** The positions (0 to 1) of yearly points by their year, when the years are unevenly spaced (censuses); null
 * otherwise (one band each, as before). */
export function yearSpacing(axis, labels) {
  if (!axis || axis.kind !== "year" || labels.length < 3) return null;
  const ys = labels.map((l) => Number(String(l).trim()));
  const gaps = ys.slice(1).map((v, i) => v - ys[i]);
  if (gaps.some((d) => !(d > 0)) || gaps.every((d) => d === gaps[0])) return null;
  const span = ys[ys.length - 1] - ys[0];
  return ys.map((v) => (v - ys[0]) / span);
}

/** Two short slanted strokes across the foot of the value axis: the axis does not start at zero. */
function breakMark(x0, y0) {
  const g = s("g", { class: "chart-break", "aria-hidden": "true" });
  g.append(s("rect", { class: "chart-break-gap", x: x0 - 7, y: y0 - 9, width: 14, height: 8 }));
  g.append(s("path", { class: "chart-break-line", d: `M${x0 - 7},${y0 - 2}L${x0 - 1},${y0 - 9}M${x0 + 1},${y0 - 2}L${x0 + 7},${y0 - 9}` }));
  return g;
}

function drawPie(spec, fmt, lang) {
  // narrow: the outer labels are only the percentage (the names are in the legend), so the ring can stay big
  const narrow = W < 480;
  const R = narrow ? Math.max(56, Math.min(90, W / 2 - 48)) : 112;
  const H = Math.round(2 * R + (narrow ? 56 : 76));
  const cx = W / 2;
  const cy = H / 2;
  const r0 = R * 0.55;
  const total = spec.rows.reduce((a, r) => a + (r[1] || 0), 0);
  const g = s("g");
  const marks = [];
  const hits = [];
  let a = -Math.PI / 2;
  const nf = new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", {
    maximumFractionDigits: 0,
  });
  spec.rows.forEach((row, i) => {
    const v = row[1] || 0;
    const da = (v / total) * Math.PI * 2;
    const a1 = a + da;
    const large = da > Math.PI ? 1 : 0;
    const p = (rad, ang) =>
      `${(cx + rad * Math.cos(ang)).toFixed(2)},${(cy + rad * Math.sin(ang)).toFixed(2)}`;
    const d =
      da >= Math.PI * 2 - 1e-6
        ? `M${cx},${cy - R}A${R},${R} 0 1 1 ${cx - 0.01},${cy - R}L${cx - 0.01},${cy - r0}A${r0},${r0} 0 1 0 ${cx},${cy - r0}Z`
        : `M${p(R, a)}A${R},${R} 0 ${large} 1 ${p(R, a1)}L${p(r0, a1)}A${r0},${r0} 0 ${large} 0 ${p(r0, a)}Z`;
    const slice = s("path", {
      // 6 hues, then two neutral greys for slices 7-8 (the last one is "Autres"): never a cycled hue
      class: `chart-mark chart-slice ${fillClass(spec, row[0], 0, `series-${Math.min(i, 7) + 1}`)}`,
      d,
    });
    g.append(slice);
    marks.push([slice]);
    const mid = a + da / 2;
    if (v / total >= 0.05) {
      const lx = cx + (R + 16) * Math.cos(mid);
      const ly = cy + (R + 16) * Math.sin(mid);
      g.append(
        s(
          "text",
          {
            class: "chart-label",
            x: lx,
            y: ly + 4,
            "text-anchor": Math.cos(mid) >= 0 ? "start" : "end",
          },
          `${narrow ? "" : `${cut(row[0], 16)} `}${nf.format((v / total) * 100)}${lang === "en" ? "%" : " %"}`,
        ),
      );
    }
    hits.push({
      path: slice,
      tipX: (cx + R * 0.8 * Math.cos(mid)) / W,
      tipY: (cy + R * 0.8 * Math.sin(mid)) / H,
    });
    a = a1;
  });
  return { g, H, marks, hits, total };
}

// ------------------------------------------------------------------ exports

function sanitize(name) {
  return (
    String(name || "graphique")
      .normalize("NFKD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/[^A-Za-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "graphique"
  );
}

/** RFC 4180 CSV; ';' and decimal commas in French. Text cells starting with = + - @ get a leading quote. */
export function toCsv(spec, lang) {
  const sep = lang === "en" ? "," : ";";
  const text = (v) => {
    let x = String(v ?? "");
    if (/^[=+\-@\t\r]/.test(x)) x = `'${x}`;
    return /["\n\r;,]/.test(x) ? `"${x.replace(/"/g, '""')}"` : x;
  };
  const num = (v) =>
    typeof v === "number"
      ? lang === "en"
        ? String(v)
        : String(v).replace(".", ",")
      : "";
  const lines = [
    spec.columns.map(text).join(sep),
    ...spec.rows.map((r) => [text(r[0]), ...r.slice(1).map(num)].join(sep)),
  ];
  return lines.join("\n");
}

/** Computed light-theme styles of ``els``: the export is always light (it goes into documents), whatever the
 * screen shows. The theme attribute is switched and restored synchronously, so nothing is ever painted. */
function lightStyles(els, props, tokens) {
  const root = document.documentElement;
  const prev = root.dataset.theme;
  root.dataset.theme = "light";
  try {
    const rootCs = getComputedStyle(root);
    return {
      els: els.map((el) => {
        const cs = getComputedStyle(el);
        return Object.fromEntries(props.map((p) => [p, cs.getPropertyValue(p)]));
      }),
      tokens: Object.fromEntries(
        tokens.map((k) => [k, rootCs.getPropertyValue(k).trim()]),
      ),
    };
  } finally {
    if (prev === undefined) delete root.dataset.theme;
    else root.dataset.theme = prev;
  }
}

function standaloneSvg(svg, { title = "", foot = "", legend = [] } = {}) {
  // a standalone, light SVG: title on top, the plot, its legend, then the source line; colours and fonts are
  // copied from the computed styles, because the PNG is drawn without our stylesheet
  const props = ["fill", "stroke", "stroke-width", "opacity", "font-size", "font-weight"];
  const src = [svg, ...svg.querySelectorAll("*")];
  const swatches = legend.map(([, k]) => {
    const el = document.createElement("span");
    el.className = typeof k === "string" ? k : `series-bg-${k}`;
    document.body.append(el);
    return el;
  });
  const { els, tokens } = lightStyles(
    [...src, ...swatches],
    [...props, "background-color"],
    ["--surface", "--ink", "--muted", "--line"],
  );
  swatches.forEach((el) => el.remove());
  const plot = svg.cloneNode(true);
  const dst = [plot, ...plot.querySelectorAll("*")];
  dst.forEach((out, i) => {
    for (const p of props) if (els[i][p]) out.setAttribute(p, els[i][p]);
    out.removeAttribute("class");
  });
  for (const r of plot.querySelectorAll("rect")) r.remove(); // hit areas
  const vb = svg.viewBox.baseVal;
  const pad = 16;
  const ink = tokens["--ink"] || "#1a1a1a";
  const muted = tokens["--muted"] || "#666666";
  const titleLines = wrapLabel(title, (vb.width - 2 * pad) * 0.75).filter(Boolean); // 16px text
  const head = 14 + titleLines.length * 20;
  // legend: swatch + name, wrapped to the width
  const items = [];
  let lx = pad;
  let ly = 0;
  legend.forEach(([name, k], i) => {
    const label = fitText(name, vb.width - 2 * pad - 16);
    const w = 16 + textWidth(label) + 14;
    if (lx > pad && lx + w > vb.width - pad) {
      lx = pad;
      ly += 18;
    }
    items.push(
      s("rect", { x: lx, y: ly - 9, width: 10, height: 10, rx: 2, fill: els[src.length + i]["background-color"] }),
      s("text", { x: lx + 16, y: ly, "font-size": 12, fill: ink }, label),
    );
    lx += w;
  });
  const legendH = legend.length ? ly + 26 : 0;
  const footLines = [foot]
    .flat()
    .filter(Boolean)
    .flatMap((line) => wrapLabel(line, (vb.width - 2 * pad) * (12 / 11)).filter(Boolean)); // 11px text
  const H = head + vb.height + legendH + 10 + footLines.length * 16 + 10;
  const k = Math.max(2, 1280 / vb.width); // at least 1280 px wide, whatever the screen it was drawn for
  const out = s(
    "svg",
    {
      xmlns: NS,
      viewBox: `0 0 ${vb.width} ${H}`,
      width: Math.round(vb.width * k),
      height: Math.round(H * k),
      "font-family": "system-ui, sans-serif",
    },
    s("rect", { x: 0, y: 0, width: vb.width, height: H, fill: tokens["--surface"] || "#ffffff" }),
    titleLines.map((line, i) =>
      s("text", { x: pad, y: 24 + i * 20, "font-size": 16, "font-weight": 650, fill: ink }, line),
    ),
    s("g", { transform: `translate(0 ${head})` }, ...plot.childNodes),
    legend.length && s("g", { transform: `translate(0 ${head + vb.height + 18})` }, items),
    footLines.map((line, i) =>
      s(
        "text",
        { x: pad, y: head + vb.height + legendH + 22 + i * 16, "font-size": 11, fill: muted },
        line,
      ),
    ),
  );
  return {
    text: new XMLSerializer().serializeToString(out),
    w: Math.round(vb.width * k),
    h: Math.round(H * k),
  };
}

export function exportPng(svg, title, meta) {
  const { text, w, h: hh } = standaloneSvg(svg, { title, ...meta });
  const url = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = hh;
    canvas.getContext("2d").drawImage(img, 0, 0, w, hh);
    URL.revokeObjectURL(url);
    canvas.toBlob(
      (blob) => blob && download(`${sanitize(title)}.png`, "image/png", blob),
      "image/png",
    );
  };
  img.onerror = () => {
    URL.revokeObjectURL(url);
    toast(t("chart.png.error"), "error");
  };
  img.src = url;
}

/** The same standalone, light SVG as the PNG, saved as a vector file (the scientific graph, plot.js). */
export function exportSvg(svg, title, meta) {
  const { text } = standaloneSvg(svg, { title, ...meta });
  download(`${sanitize(title)}.svg`, "image/svg+xml", text);
}

// ------------------------------------------------------------------ the card

/** One reshaping the server did ({code, n, label, items}), in the UI language. An older stored conversation may
 * hold the server's English sentence: it is shown as it is. */
function reshapedText(item) {
  if (!item || typeof item !== "object") return String(item ?? "");
  const items = (Array.isArray(item.items) ? item.items : []).join(", ");
  const key = `chart.reshaped.${item.code}`;
  const text = t(key, { n: item.n ?? "", label: item.label ?? "", items });
  return text === key ? String(item.code || "") : text;
}

let seq = 0;

/** What a screen reader hears under a chart (and the sentence under it). Over time: where each series starts and
 * ends, in that order, and its peak when it is neither (« Japon : 6 233,1 Md$ en 2010 → 4 190,0 Md$ en 2025 (plus
 * haut 6 333,8 Md$ en 2012) »), never a min-to-max that reads like a change backwards in time. Over categories:
 * the lowest and the highest. ``fmt``: the chart's own formatter; ``xName(i)``: point i's name. */
export function chartSummary(spec, series, fmt, xName, axis = null) {
  const pointsOf = (j) =>
    spec.rows.map((r, i) => ({ i, v: r[j] })).filter((x) => typeof x.v === "number");
  const one = series.length === 1;
  const overTime = !!axis;
  // « en 2010 », « en juin 2026 », « le 2 juin 2026 »
  const when = (i) => t(axis?.kind === "day" ? "chart.when.on" : "chart.when.in", { x: xName(i) });
  return series
    .map((name, k) => {
      const pts = pointsOf(k + 1);
      if (!pts.length) return "";
      const max = pts.reduce((a, b) => (b.v > a.v ? b : a));
      const min = pts.reduce((a, b) => (b.v < a.v ? b : a));
      if (overTime && pts.length >= 2) {
        const first = pts[0];
        const last = pts[pts.length - 1];
        const peak = max.i !== first.i && max.i !== last.i
          ? t("chart.trend.peak", { max: fmt(max.v), maxLabel: when(max.i) }) : "";
        return t("chart.trend", {
          name,
          first: fmt(first.v),
          firstLabel: when(first.i),
          last: fmt(last.v),
          lastLabel: when(last.i),
          peak,
        }).trim();
      }
      if (one)
        return [t("chart.max", { label: xName(max.i), value: fmt(max.v) }),
          t("chart.min", { label: xName(min.i), value: fmt(min.v) })].join(". ");
      return t("chart.series.range", {
        name, min: fmt(min.v), minLabel: xName(min.i), max: fmt(max.v), maxLabel: xName(max.i) });
    })
    .filter(Boolean)
    .join(". ");
}

/** A chart card: title, plot (hover and keyboard), legend, data table and actions. ``onXlsx(spec)`` exports. */
export function renderChart(spec, { lang = "fr", onXlsx } = {}) {
  if (spec && spec.v === 2) return renderChart2(spec, { lang }); // data analysis extension (charts2.js)
  if (
    !spec ||
    !Array.isArray(spec.rows) ||
    !Array.isArray(spec.columns) ||
    spec.columns.length < 2
  )
    return null;
  const uid = `chart-${++seq}`;
  const type = ["bar", "line", "pie"].includes(spec.type) ? spec.type : "bar";
  const series = spec.columns.slice(1, 1 + MAX_SERIES);
  // one precision for every value of the chart (summary, tooltip, table): never 4 190,01 next to 6 333,8
  const fmt = formatter(lang, spec.unit, spec.rows.flatMap((r) => r.slice(1, 1 + MAX_SERIES)));
  const n = spec.rows.length;
  // a time-like x axis (dates, months, years) is named in the UI language everywhere, never as a raw ISO string
  const axis = type === "pie" ? null : timeAxis(spec.rows.map((r) => r[0]), lang);
  const xName = (i) => (axis ? axis.full(i) : String(spec.rows[i][0]));
  const lineFrom = type === "line" ? lineAxis(spec) : null;
  const summary = [chartSummary(spec, series, fmt, xName, axis),
    lineFrom?.broken ? t("chart.axisFrom", { v: fmt(lineFrom.ticks[0]) }) : ""].filter(Boolean).join(". ");
  const tip = h("div", {
    class: "chart-tip",
    role: "status",
    "aria-live": "polite",
  });
  const plot = h(
    "div",
    {
      class: "chart-plot",
      tabindex: "0",
      role: "group",
      "aria-roledescription": t("chart.role"),
      "aria-label": t("chart.aria", {
        title: spec.title,
        type: t(`chart.type.${type}`),
        n,
        s: type === "pie" ? 1 : series.length,
      }),
      "aria-describedby": `${uid}-sum`,
    },
    tip,
  );
  const pctFmt = formatter(lang, "%");
  let active = -1;
  let svg = null;
  let drawn = null;
  let drawnW = 0;
  const tipText = (i) => {
    const row = spec.rows[i];
    if (type === "pie") {
      // the share in the UI language; not repeated when the values already are percentages adding up to ~100
      const share = (row[1] / drawn.total) * 100;
      if (spec.unit === "%" && Math.abs(drawn.total - 100) <= 1)
        return `${row[0]} — ${fmt(row[1])}`;
      return `${row[0]} — ${fmt(row[1])} (${pctFmt(Math.round(share * 10) / 10)})`;
    }
    if (series.length === 1) return `${xName(i)} — ${fmt(row[1])}`;
    return null; // several series: one line each (tipLines)
  };
  const show = (i) => {
    if (i < 0 || i >= n || !drawn) return;
    drawn.marks.forEach((group, k) =>
      group.forEach((m) => m.classList.toggle("is-active", k === i)),
    );
    plot.classList.add("has-active");
    active = i;
    const text = tipText(i);
    const sep = lang === "en" ? ":" : "\u00a0:";
    tip.replaceChildren(
      ...(text !== null
        ? [text]
        : [
            h("span", { class: "chart-tip-head", text: xName(i) }),
            ...series.map((name, j) =>
              h(
                "span",
                { class: "chart-tip-row" },
                h("span", {
                  class: `chart-swatch ${swatchClass(spec, j)}`,
                  "aria-hidden": "true",
                }),
                `${name}${sep} ${fmt(spec.rows[i][j + 1])}`,
              ),
            ),
          ]),
    );
    tip.classList.add("is-shown");
    // placed in px against the plot after measuring: centred on the item, never past either edge
    const hit = drawn.hits[i];
    const pw = plot.clientWidth;
    const ph = plot.clientHeight;
    const tw = tip.offsetWidth;
    const th = tip.offsetHeight;
    // near an edge it flips to the other side of the item rather than covering it
    const cx = hit.tipX * pw;
    let left = cx - tw / 2;
    if (left + tw > pw - 4) left = cx - tw - 10;
    else if (left < 4) left = cx + 10;
    left = Math.max(4, Math.min(pw - tw - 4, left));
    const top = Math.max(2, Math.min(ph - th - 2, hit.tipY * ph));
    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;
  };
  const hide = () => {
    drawn?.marks.forEach((group) =>
      group.forEach((m) => m.classList.remove("is-active")),
    );
    plot.classList.remove("has-active");
    tip.classList.remove("is-shown");
    tip.textContent = "";
    active = -1;
  };
  let dismissing = false;
  const dismissOnOutsideTap = () => {
    if (dismissing) return;
    dismissing = true;
    const off = () => {
      dismissing = false;
      document.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("scroll", onScroll, true);
    };
    const outside = (e) => {
      if (!plot.contains(e.target)) (hide(), off());
    };
    const top = plot.getBoundingClientRect().top;
    const onScroll = () => {
      // a real scroll by the reader, not the small jump a tap's focus can cause
      if (Math.abs(plot.getBoundingClientRect().top - top) > 24) hide(), off();
    };
    document.addEventListener("pointerdown", outside, true);
    window.addEventListener("scroll", onScroll, { capture: true, passive: true });
  };
  const draw = (width) => {
    W = Math.round(Math.max(MIN_W, Math.min(MAX_W, width)));
    drawnW = W;
    drawn =
      type === "pie"
        ? drawPie(spec, fmt, lang)
        : type === "line"
          ? drawLine(spec, fmt)
          : drawBars(spec, fmt);
    const next = s(
      "svg",
      {
        viewBox: `0 0 ${W} ${drawn.H}`,
        role: "img",
        "aria-labelledby": `${uid}-title ${uid}-sum`,
        focusable: "false",
        class: `chart-svg chart-kind-${type}`,
      },
      drawn.g,
    );
    drawn.hits.forEach((hit, i) => {
      const target =
        hit.path ||
        s("rect", {
          class: "chart-hit",
          x: hit.x,
          y: hit.y,
          width: hit.w,
          height: hit.h,
        });
      if (!hit.path) drawn.g.append(target);
      target.addEventListener("pointerenter", (e) => {
        if (e.pointerType !== "touch") show(i);
      });
      target.addEventListener("pointerdown", (e) => {
        if (e.pointerType !== "touch") return show(i);
        // touch: a tap shows the value and keeps it (pointerleave follows every lift); a second tap hides it
        if (active === i) return hide();
        show(i);
        dismissOnOutsideTap();
      });
    });
    next.addEventListener("pointerleave", (e) => {
      if (e.pointerType !== "touch") hide();
    });
    if (svg) svg.replaceWith(next);
    else plot.prepend(next);
    svg = next;
    if (active >= 0) show(active);
  };
  // first draw at the width the card will most likely get; the observer corrects it before the first paint
  const vw = typeof window !== "undefined" ? window.innerWidth || 640 : 640;
  draw(Math.min(720, vw - (vw < 560 ? 46 : 120)));
  if (typeof ResizeObserver !== "undefined") {
    let pending = 0;
    new ResizeObserver((entries) => {
      const w = entries[entries.length - 1].contentRect.width;
      if (!w || Math.abs(Math.round(w) - drawnW) < 2) return;
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(() => draw(w));
    }).observe(plot);
  }
  plot.addEventListener("keydown", (e) => {
    const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    if (e.key in keys)
      show(
        active < 0
          ? keys[e.key] > 0
            ? 0
            : n - 1
          : Math.max(0, Math.min(n - 1, active + keys[e.key])),
      );
    else if (e.key === "Home") show(0);
    else if (e.key === "End") show(n - 1);
    else if (e.key === "Escape") hide();
    else return;
    e.preventDefault();
  });
  plot.addEventListener("blur", hide);

  // [name, swatch class]: the series colour, or the colour the user named
  const legendItems =
    type === "pie"
      ? spec.rows.map((r, i) => {
          const k = paintOf(spec, r[0], 0);
          return [String(r[0]), k ? `paint-bg-${k}` : `series-bg-${Math.min(i, 7) + 1}`];
        })
      : series.length >= 2
        ? series.map((name, j) => [name, swatchClass(spec, j)])
        : [];
  const legend =
    legendItems.length > 0 &&
    h(
      "ul",
      { class: "chart-legend" },
      legendItems.map(([name, k]) =>
        h(
          "li",
          null,
          h("span", {
            class: `chart-swatch ${k}${type === "line" ? " is-line" : ""}`,
            "aria-hidden": "true",
          }),
          h("span", { text: name }),
        ),
      ),
    );
  const table = h(
    "details",
    { class: "chart-data" },
    h("summary", null, icon("chevron", "chev"), t("chart.data")),
    h(
      "div",
      { class: "chart-table-wrap" },
      h(
        "table",
        null,
        h(
          "thead",
          null,
          h(
            "tr",
            null,
            spec.columns.map((c) => h("th", { scope: "col", text: c })),
          ),
        ),
        h(
          "tbody",
          null,
          spec.rows.map((r, i) =>
            h(
              "tr",
              null,
              h("th", { scope: "row", text: xName(i) }),
              r.slice(1).map((v) => h("td", { class: "num", text: fmt(v) })),
            ),
          ),
        ),
      ),
    ),
  );
  // open data: a series fetched by the harness (get_statistics) carries its own source line
  const dataSrc = spec.source === "data" && spec.data_source ? spec.data_source : null;
  // « example »: made-up figures the user asked for (« un exemple fictif »), tagged as such; « model » is only met in
  // conversations saved before make_chart refused figures no one gave (audit 4)
  const source = ["request", "file", "web", "model", "example", "answer"].includes(spec.source)
    ? spec.source
    : dataSrc || spec.source === "data" ? "data" : "model";
  // a new version of the chart of the previous answer (edit_chart): its number, the earlier one stays above
  const version = Number(spec.version) > 1 ? t("chart.version", { n: Number(spec.version) }) : "";
  const meta = [
    t(`chart.type.${type}`),
    version,
    spec.unit || "",
    !["model", "data", "example", "answer"].includes(source) ? t(`chart.source.${source}`) : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const reshapedNote =
    Array.isArray(spec.reshaped) && spec.reshaped.length > 0
      ? t("chart.reshaped", {
          notes: spec.reshaped.map(reshapedText).join(lang === "en" ? "; " : " ; "),
        })
      : "";
  let xlsxBusy = false;
  const xlsxBtn = button(
    "btn-outline btn-small",
    "make_sheet",
    t("chart.xlsx"),
    async () => {
      if (xlsxBusy || !onXlsx) return;
      xlsxBusy = true;
      xlsxBtn.disabled = true;
      try {
        await onXlsx(spec);
      } finally {
        xlsxBusy = false;
        xlsxBtn.disabled = false;
      }
    },
    { "data-act": "chart-xlsx" },
  );
  return h(
    "figure",
    { class: "card chart-card", "data-chart": spec.id || uid },
    h(
      "figcaption",
      { class: "chart-head" },
      h("p", { class: "card-name", id: `${uid}-title`, text: spec.title }),
      h(
        "p",
        { class: "card-meta" },
        meta,
        ["model", "example", "answer"].includes(source) &&
          h("span", {
            class: "tag tag-estimated",
            text: t(`chart.source.${source}`),
          }),
      ),
    ),
    plot,
    dataSrc && chartSourceLine(dataSrc), // open data
    h("p", { id: `${uid}-sum`, class: "sr-only", text: summary }),
    legend,
    reshapedNote &&
      h("p", { class: "chart-note" }, icon("info"), reshapedNote),
    table,
    h(
      "div",
      { class: "chart-actions" },
      button(
        "btn-outline btn-small",
        "download",
        t("chart.png"),
        () => {
          hide();
          exportPng(svg, spec.title, {
            legend: legendItems,
            // the honesty label travels with the image: where the numbers come from, or "not verified"
            foot: [
              [t(`chart.type.${type}`), spec.unit || "", dataSrc ? chartSourceText(dataSrc) : t(`chart.source.${source}`), "Bird"]
                .filter(Boolean)
                .join(" · "),
              reshapedNote,
            ],
          });
        },
        { "data-act": "chart-png" },
      ),
      button(
        "btn-outline btn-small",
        "copy",
        t("chart.csv"),
        () => copyText(toCsv(spec, lang), t("chart.csv.done")),
        { "data-act": "chart-csv" },
      ),
      onXlsx && xlsxBtn,
    ),
  );
}

/** Markdown table of a chart, for the conversation export. */
export function chartMarkdown(spec, lang) {
  if (spec && spec.v === 2) return chartMarkdown2(spec, lang); // data analysis extension (charts2.js)
  const fmt = formatter(lang, spec.unit);
  const cell = (v) => String(v).replace(/\|/g, "\\|");
  return [
    `| ${spec.columns.map(cell).join(" | ")} |`,
    `| ${spec.columns.map(() => "---").join(" | ")} |`,
    ...spec.rows.map(
      (r) =>
        `| ${[cell(r[0]), ...r.slice(1).map((v) => cell(fmt(v)))].join(" | ")} |`,
    ),
  ].join("\n");
}
