// « Énergie maintenant » card under an answer (energy_now, birds/harness/tools/opendata/energy.py): the French
// national electricity mix right now, from RTE's éCO2mix as ODRÉ publishes it (Licence Ouverte v2.0). The carbon
// intensity in big figures with a verdict in words and an icon (colour only supports it), the week's range, the mix by
// source as one segmented bar with a legend, the past 24 hours measured and the next hours ESTIMATED (dashed, said so)
// with the greener two-hour slot highlighted, a table view of the same figures, the honest note (the grid's mix, not
// Bird's electricity), source, licence and time of the last point. Data come only from the server's widget (the
// tool's result), never from the model's text; built with h() and SVG nodes only (text nodes, no innerHTML).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const ENERGY_STRINGS = {
  fr: {
    title: "Énergie maintenant",
    head: "Électricité en France",
    measured: "Mesure publiée à {time}",
    lag: "il y a {n} min",
    lagH: "il y a {h} h {m}",
    unit: "g CO₂/kWh",
    "verdict.green": "Heure verte",
    "verdict.usual": "Dans la moyenne",
    "verdict.higher": "Plus carboné que d'habitude",
    "verdict.unknown": "Sans comparaison",
    "sub.green": "Parmi les heures les plus décarbonées de la semaine : un bon moment pour vos usages lourds.",
    "sub.usual": "Ni parmi les heures les plus vertes, ni parmi les plus carbonées de la semaine (médiane\u00a0: {m}\u00a0g).",
    "sub.higher": "Plus carboné que la plupart des heures de la semaine (médiane\u00a0: {m}\u00a0g).",
    "sub.slot": "Un créneau plus vert est estimé plus tard : voir ci-dessous.",
    "sub.unknown": "Pas assez d'heures publiées pour comparer à la semaine.",
    week: "Semaine : de {min} à {max} g",
    low: "{p} bas carbone",
    slot: "Créneau plus vert",
    "slot.est": "estimé",
    "slot.when": "{day} de {from} à {to}",
    "slot.value": "≈ {v} g ({d} par rapport à maintenant)",
    "slot.none": "Pas de créneau nettement plus vert d'ici là : maintenant est déjà un bon moment.",
    "slot.flat": "Pas d'heure nettement plus verte estimée sur cette période.",
    "slot.unknown": "Estimation indisponible : pas assez de jours publiés à ces heures.",
    "slot.short": "Il reste moins de 2 h aujourd'hui : créneau cherché sur les 24 h à venir.",
    today: "aujourd'hui",
    tomorrow: "demain",
    "win.next": "sur 24 h",
    "win.tonight": "ce soir et cette nuit",
    "win.today": "d'ici ce soir",
    "win.tomorrow": "demain",
    curve: "24 h mesurées, puis estimation",
    "curve.label": "Intensité carbone de l'électricité : {n} heures mesurées jusqu'à {last} ({v} g), puis estimation des heures suivantes ; créneau plus vert {slot}.",
    "legend.measured": "Mesuré",
    "legend.estimate": "Estimation",
    "legend.slot": "Créneau plus vert",
    now: "maintenant",
    table: "Voir les valeurs heure par heure",
    "table.hour": "Heure",
    "table.value": "g CO₂/kWh",
    "table.kind": "Type",
    mix: "Production par source",
    "mix.label": "Production d'électricité par source : {list}.",
    exports: "Exportations : {mw}",
    imports: "Importations : {mw}",
    consumption: "Consommation : {mw}",
    gw: "{v}\u00a0GW",
    note: "Mix du réseau national (France métropolitaine), pas l'électricité de Bird. Rapprocher les besoins de l'énergie disponible : décaler un usage lourd vers une heure plus verte.",
    "note.est": "Estimation d'après les 7 derniers jours à la même heure : une habitude du réseau, pas une prévision de RTE.",
    copy: "Copier",
    copied: "Résumé copié",
    data: "Données",
    "ask.tonight": "Et ce soir ?",
    "ask.tonight.q": "Quand l'électricité sera-t-elle la plus verte ce soir ?",
    "ask.tomorrow": "Et demain ?",
    "ask.tomorrow.q": "Quand l'électricité sera-t-elle la plus verte demain ?",
    "ask.next": "Sur les 24 h",
    "ask.next.q": "Quel est le créneau le plus vert pour l'électricité sur les 24 h ?",
    "ask.brief": "Mon brief du matin",
    "ask.brief.q": "Fais-moi mon brief du matin",
  },
  en: {
    title: "Energy now",
    head: "Electricity in France",
    measured: "Published at {time}",
    lag: "{n} min ago",
    lagH: "{h} h {m} ago",
    unit: "g CO₂/kWh",
    "verdict.green": "Green hour",
    "verdict.usual": "Around average",
    "verdict.higher": "More carbon than usual",
    "verdict.unknown": "No comparison",
    "sub.green": "Among the greenest hours of the week: a good time for your heavy uses.",
    "sub.usual": "Neither among the week's greenest hours nor among its most carbon-heavy (median: {m}\u00a0g).",
    "sub.higher": "More carbon than most of the week's hours (median: {m}\u00a0g).",
    "sub.slot": "A greener slot is estimated later: see below.",
    "sub.unknown": "Not enough published hours to compare with the week.",
    week: "Week: {min} to {max} g",
    low: "{p} low-carbon",
    slot: "Greener slot",
    "slot.est": "estimated",
    "slot.when": "{day} from {from} to {to}",
    "slot.value": "≈ {v} g ({d} vs now)",
    "slot.none": "No clearly greener slot ahead: now is already a good time.",
    "slot.flat": "No clearly greener hour estimated over this period.",
    "slot.unknown": "Estimate unavailable: not enough published days at those hours.",
    "slot.short": "Less than 2 h left today: slot looked for over the next 24 hours.",
    today: "today",
    tomorrow: "tomorrow",
    "win.next": "next 24 h",
    "win.tonight": "tonight",
    "win.today": "rest of today",
    "win.tomorrow": "tomorrow",
    curve: "24 h measured, then estimate",
    "curve.label": "Carbon intensity of electricity: {n} hours measured up to {last} ({v} g), then an estimate of the next hours; greener slot {slot}.",
    "legend.measured": "Measured",
    "legend.estimate": "Estimate",
    "legend.slot": "Greener slot",
    now: "now",
    table: "Show the hourly values",
    "table.hour": "Hour",
    "table.value": "g CO₂/kWh",
    "table.kind": "Kind",
    mix: "Production by source",
    "mix.label": "Electricity production by source: {list}.",
    exports: "Exports: {mw}",
    imports: "Imports: {mw}",
    consumption: "Consumption: {mw}",
    gw: "{v}\u00a0GW",
    note: "The national grid's mix (mainland France), not Bird's own electricity. Bringing needs closer to available energy: move a heavy use to a greener hour.",
    "note.est": "Estimated from the same hour over the past 7 days: a habit of the grid, not an RTE forecast.",
    copy: "Copy",
    copied: "Summary copied",
    data: "Data",
    "ask.tonight": "What about tonight?",
    "ask.tonight.q": "When will electricity be greenest tonight?",
    "ask.tomorrow": "And tomorrow?",
    "ask.tomorrow.q": "When will electricity be greenest tomorrow?",
    "ask.next": "Next 24 hours",
    "ask.next.q": "When is electricity greenest over the next 24 hours?",
    "ask.brief": "My morning brief",
    "ask.brief.q": "Give me my morning brief",
  },
};

export const et = (key, vars = {}) =>
  String(ENERGY_STRINGS[lang()][key] ?? ENERGY_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

const VERDICTS = ["green", "usual", "higher", "unknown"];
const verdictOf = (v) => (VERDICTS.includes(v) ? v : "unknown");
const VERDICT_ICON = { green: "leaf", usual: "minus", higher: "alert", unknown: "info" };
// « now is already a good time » only when the verdict says so (green or usual), never at a carbon-heavy hour
const goodNow = (w) => ["green", "usual"].includes(w?.now?.verdict);
/** The slot box's line when there is no greener slot: a good time now, no greener hour, or no estimate. */
export function slotNone(w) {
  if (!w?.slot) return et("slot.unknown");
  return et(goodNow(w) ? "slot.none" : "slot.flat");
}
/** The verdict's second line: never a cause the tool did not compute (gas, wind…), a coming slot only when there is one. */
export function verdictSub(w) {
  const v = verdictOf(w?.now?.verdict);
  const m = w?.week?.median;
  const base = (v === "usual" || v === "higher") && m == null ? "" : et(`sub.${v}`, { m });
  return [base, v === "higher" && w.slot?.better ? et("sub.slot") : ""].filter(Boolean).join(" ");
}
const winOf = (w) => w.slot_window || w.when || "next";
// a colour per source (the entity, never its rank): the theme's series tokens, low-carbon first
export const SOURCE_COLOR = {
  nucleaire: "var(--series-6)",
  hydraulique: "var(--series-1)",
  eolien: "var(--series-3)",
  solaire: "var(--series-4)",
  bioenergies: "var(--series-5)",
  gaz: "var(--series-2)",
  charbon: "var(--series-7)",
  fioul: "var(--series-8)",
};
const nf = (o) => new Intl.NumberFormat(locale(), o);
const pct = (share) => nf({ style: "percent", maximumFractionDigits: share < 0.1 ? 1 : 0 }).format(share);
const gw = (mw) => et("gw", { v: nf({ maximumFractionDigits: 1 }).format(mw / 1000) });

/** « 13 h » / « 13 h 30 » (FR), « 1 pm » (EN) of a local « YYYY-MM-DDTHH:MM » (the server's local time, Paris). */
export function hm(iso) {
  const m = /T(\d{2}):(\d{2})/.exec(String(iso || ""));
  if (!m) return "";
  const hh = Number(m[1]);
  const mm = Number(m[2]);
  if (lang() === "fr") return `${hh} h${mm ? ` ${String(mm).padStart(2, "0")}` : ""}`;
  return `${hh % 12 || 12}${mm ? `:${String(mm).padStart(2, "0")}` : ""} ${hh < 12 ? "am" : "pm"}`;
}

const dayOf = (iso) => String(iso || "").slice(0, 10);
/** « aujourd'hui », « demain », or the date, relative to the card's own time (asof). */
export function dayWord(iso, asof) {
  const d = dayOf(iso);
  const a = dayOf(asof);
  if (!d || !a) return "";
  if (d === a) return et("today");
  const next = new Date(`${a}T12:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  if (d === next.toISOString().slice(0, 10)) return et("tomorrow");
  return new Date(`${d}T12:00:00Z`).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
}

/** The publication lag in words (« il y a 45 min »). */
export function lagText(min) {
  const n = Number(min);
  if (!Number.isFinite(n) || n < 0) return "";
  if (n < 60) return et("lag", { n: Math.max(1, Math.round(n)) });
  return et("lagH", { h: Math.floor(n / 60), m: String(Math.round(n % 60)).padStart(2, "0") });
}

/** The slot in words, or "" (« aujourd'hui de 12 h à 14 h »). */
export function slotText(slot, asof) {
  if (!slot?.start || !slot?.end) return "";
  return et("slot.when", { day: dayWord(slot.start, asof), from: hm(slot.start), to: hm(slot.end) });
}

const signed = (d) => `${d > 0 ? "+" : d < 0 ? "−" : ""}${Math.abs(d)}${lang() === "en" ? "%" : " %"}`;

/** The card's next asks: another window, the brief (a click sends the ask; followups.js shows them). */
export function energyAsks(w) {
  if (!w || w.type !== "energy") return [];
  const out = [];
  for (const k of ["tonight", "tomorrow", "next"])
    if (w.when !== k && out.length < 2) out.push({ label: et(`ask.${k}`), prompt: et(`ask.${k}.q`) });
  out.push({ label: et("ask.brief"), prompt: et("ask.brief.q") });
  return out;
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function energyText(w, markdown = false) {
  if (!w || w.type !== "energy" || !w.now) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const n = w.now;
  const v = verdictOf(n.verdict);
  const lines = [`${et("title")} — ${et("head")}${sep}${n.co2} ${et("unit")}, ${et(`verdict.${v}`)} (${et("measured", { time: hm(n.at) })})`];
  if (w.week?.min != null) lines.push(et("week", { min: w.week.min, max: w.week.max }));
  if (n.mix?.low_carbon_share != null) lines.push(et("low", { p: pct(n.mix.low_carbon_share) }));
  const s = w.slot;
  if (s?.better) lines.push(`${et("slot")} (${et("slot.est")}, ${et(`win.${winOf(w)}`)})${sep}${slotText(s, w.asof)}, ${et("slot.value", { v: s.co2, d: signed(s.vs_now_pct) })}`);
  else lines.push(slotNone(w));
  const parts = (n.mix?.parts || []).map((p) => `${p.name} ${pct(p.share)}`);
  if (parts.length) lines.push(`${et("mix")}${sep}${parts.join(", ")}`);
  lines.push(et("note"));
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${et("data")}${sep}${src}`);
  return lines.join("\n");
}

// ------------------------------------------------------------------ SVG

const SVG_NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) el.setAttribute(k, String(v));
  for (const c of children.flat()) if (c) el.append(c);
  return el;
}

const HOUR_MS = 3600 * 1000;
const tms = (t) => Date.parse(`${t}:00Z`); // a local « YYYY-MM-DDTHH:MM » as a number: only for an older card

/** The points of the curve: measured hours then estimated ones, each {t, co2, est, x} where x is the hours from the
 * latest measure (the server's, in real time: a missing hour stays a gap, never squeezed out). The estimate is cut
 * at 24 points, or further when the greener slot lies further (« demain 22 h » asked at 11 h). */
export function curvePoints(w) {
  const measured = (w?.curve || []).filter((p) => Number.isFinite(p?.co2)).map((p) => ({ t: p.t, co2: p.co2, est: false, x: p.x }));
  const last = measured.length ? measured[measured.length - 1].t : "";
  let est = (w?.estimate || []).filter((p) => Number.isFinite(p?.co2) && p.t > last).map((p) => ({ t: p.t, co2: p.co2, est: true, x: p.x }));
  const k = w?.slot?.better ? est.findIndex((p) => p.t === w.slot.start) : -1;
  est = est.slice(0, Math.max(24, k + 2));
  const pts = [...measured, ...est];
  const ref = tms(last);
  for (const p of pts) if (!Number.isFinite(p.x)) p.x = Number.isFinite(ref) && Number.isFinite(tms(p.t)) ? (tms(p.t) - ref) / HOUR_MS : NaN;
  return pts.filter((p) => Number.isFinite(p.x));
}

/** The 24 h curve (measured solid, estimate dashed, the slot as a band), with a tooltip per hour. The points sit at
 * their time; a missing hour (two hours between points) breaks the line. */
export function renderCurve(w, { width = 600, height = 170, compact = false, narrow = false } = {}) {
  const pts = curvePoints(w);
  if (pts.length < 2) return null;
  const pad = { l: compact ? 6 : 30, r: 8, t: compact ? 8 : 24, b: compact ? 6 : 22 };
  const max = Math.max(...pts.map((p) => p.co2)) * 1.15 || 1;
  const x0 = Math.min(...pts.map((p) => p.x));
  const x1 = Math.max(...pts.map((p) => p.x));
  const perH = (width - pad.l - pad.r) / (x1 - x0 || 1);
  const x = (p) => pad.l + (p.x - x0) * perH;
  const y = (v) => pad.t + (1 - v / max) * (height - pad.t - pad.b);
  const path = (list) => list.map((p, i) => `${i && p.x - list[i - 1].x < 1.9 ? "L" : "M"}${x(p).toFixed(1)} ${y(p.co2).toFixed(1)}`).join("");
  const meas = pts.filter((p) => !p.est);
  const est = pts.filter((p) => p.est);
  const nowP = meas.length ? meas[meas.length - 1] : pts[0];
  const g = svg("g", {});
  // recessive grid: two lines with their values
  if (!compact)
    for (const f of [0.5, 1]) {
      const v = Math.round((max / 1.15) * f);
      g.append(svg("line", { class: "en-grid", x1: pad.l, x2: width - pad.r, y1: y(v), y2: y(v) }));
      const lab = svg("text", { class: "en-axis", x: pad.l - 4, y: y(v) + 3, "text-anchor": "end" });
      lab.textContent = String(v);
      g.append(lab);
    }
  // the slot band: its two hours, drawn only when they are on the curve (the legend and the label follow)
  const s = w.slot;
  const a = s?.start && s?.better ? est.find((p) => p.t === s.start) : null;
  if (a) g.append(svg("rect", { class: "en-slot", x: x(a) - perH / 2, y: pad.t - 6, width: 2 * perH, height: height - pad.t - pad.b + 6, rx: 4 }));
  g.append(svg("line", { class: "en-base", x1: pad.l, x2: width - pad.r, y1: height - pad.b, y2: height - pad.b }));
  if (meas.length > 1) g.append(svg("path", { class: "en-line", d: path(meas) }));
  if (est.length) g.append(svg("path", { class: "en-line is-est", d: path([nowP, ...est]) }));
  // now: a marker with a surface ring, on the latest measure itself (the big figure's value)
  g.append(svg("circle", { class: "en-now", cx: x(nowP), cy: y(nowP.co2), r: 4.5 }));
  if (!compact) {
    for (const p of pts)
      if (/T(00|06|12|18):00/.test(p.t)) {
        const lab = svg("text", { class: "en-axis", x: x(p), y: height - 6, "text-anchor": "middle" });
        lab.textContent = hm(p.t);
        g.append(lab);
      }
    // « maintenant » above the plot, joined to its point by a hairline: never over the curve
    g.append(svg("line", { class: "en-grid en-now-guide", x1: x(nowP), x2: x(nowP), y1: pad.t - 4, y2: y(nowP.co2) - 6 }));
    const nowLab = svg("text", { class: "en-axis en-now-label", x: x(nowP), y: pad.t - 8, "text-anchor": "middle" });
    nowLab.textContent = et("now");
    g.append(nowLab);
    // hover: one hit column per hour, wider than the mark, with its value
    for (const p of pts) {
      const hit = svg("rect", { class: "en-hit", x: x(p) - perH / 2, y: 0, width: perH, height });
      const tip = svg("title", {});
      tip.textContent = `${dayWord(p.t, w.asof)} ${hm(p.t)} · ${Math.round(p.co2)} ${et("unit")}${p.est ? ` (${et("legend.estimate").toLowerCase()})` : ""}`;
      hit.append(tip);
      g.append(hit);
    }
  }
  return svg(
    "svg",
    {
      class: `en-curve${compact ? " is-compact" : ""}${narrow ? " en-narrow" : ""}`,
      viewBox: `0 0 ${width} ${height}`,
      role: "img",
      "data-slot": a ? "1" : null,
      "aria-label": et("curve.label", { n: meas.length, last: hm(nowP.t), v: Math.round(nowP.co2), slot: a ? slotText(s, w.asof) : "—" }),
    },
    g,
  );
}

function curveTable(w) {
  const pts = curvePoints(w);
  return h(
    "details",
    { class: "en-table" },
    h("summary", { text: et("table") }),
    h(
      "div",
      { class: "en-table-scroll" },
      h(
        "table",
        { class: "num" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col", text: et("table.hour") }), h("th", { scope: "col", text: et("table.value") }), h("th", { scope: "col", text: et("table.kind") }))),
        h(
          "tbody",
          {},
          pts.map((p) =>
            h("tr", {}, h("td", { text: `${dayWord(p.t, w.asof)} ${hm(p.t)}` }), h("td", { text: String(Math.round(p.co2)) }), h("td", { text: et(p.est ? "legend.estimate" : "legend.measured") })),
          ),
        ),
      ),
    ),
  );
}

function mixBar(mix) {
  const parts = (mix?.parts || []).filter((p) => p.share > 0);
  if (!parts.length) return null;
  const bar = h("div", { class: "en-mix-bar", role: "img", "aria-label": et("mix.label", { list: parts.map((p) => `${p.name} ${pct(p.share)}`).join(", ") }) });
  for (const p of parts) {
    const seg = h("span", { class: "en-seg", "data-key": p.key, title: `${p.name} · ${pct(p.share)} · ${gw(p.mw)}` });
    seg.style.flexGrow = String(p.share); // CSSOM: allowed by the strict CSP (no style attribute)
    seg.style.backgroundColor = SOURCE_COLOR[p.key] || "var(--series-7)";
    bar.append(seg);
  }
  const legend = h(
    "ul",
    { class: "en-legend" },
    parts.map((p) => {
      const sw = h("span", { class: "en-sw", "aria-hidden": "true" });
      sw.style.backgroundColor = SOURCE_COLOR[p.key] || "var(--series-7)";
      return h("li", { "data-key": p.key }, sw, h("span", { class: "en-leg-name", text: p.name }), h("span", { class: "en-leg-v num", text: pct(p.share) }));
    }),
  );
  const flows = [
    mix.consumption_mw != null && et("consumption", { mw: gw(mix.consumption_mw) }),
    mix.exports_mw > 0 && et("exports", { mw: gw(mix.exports_mw) }),
    mix.imports_mw > 0 && et("imports", { mw: gw(mix.imports_mw) }),
  ].filter(Boolean);
  return h("div", { class: "en-block" }, h("h5", { class: "en-label", text: et("mix") }), bar, legend, flows.length > 0 && h("p", { class: "en-flows muted num", text: flows.join(" · ") }));
}

const ext = (href, label) => {
  const url = safeUrl(href || "");
  return url
    ? h("a", { class: "widget-link", href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" }, h("span", { text: label }))
    : h("span", { text: label });
};

function slotBlock(w) {
  const s = w.slot;
  const head = h("p", { class: "en-label" }, et("slot"), " ", h("span", { class: "en-tag", text: et("slot.est") }), h("span", { class: "muted", text: ` · ${et(`win.${winOf(w)}`)}` }));
  const short = w.slot_note === "short_window" && h("p", { class: "en-slot-sub muted", text: et("slot.short") });
  if (!s) return h("div", { class: "en-slot-box is-none" }, head, h("p", { class: "en-slot-main", text: slotNone(w) }), short);
  if (!s.better) return h("div", { class: `en-slot-box ${goodNow(w) ? "is-now" : "is-none"}` }, head, h("p", { class: "en-slot-main", text: slotNone(w) }), short);
  return h(
    "div",
    { class: "en-slot-box" },
    head,
    short,
    h("p", { class: "en-slot-main num", text: slotText(s, w.asof) }),
    h("p", { class: "en-slot-sub muted num", text: et("slot.value", { v: s.co2, d: signed(s.vs_now_pct) }) }),
  );
}

export function renderEnergy(w) {
  if (!w || w.type !== "energy" || !w.now) return null;
  const id = `w-energy-${Math.random().toString(36).slice(2, 8)}`;
  const n = w.now;
  const v = verdictOf(n.verdict);
  const meta = [et("measured", { time: hm(n.at) }), lagText(n.lag_min)].filter(Boolean).join(" · ");
  const facts = [w.week?.min != null && et("week", { min: w.week.min, max: w.week.max }), n.mix?.low_carbon_share != null && et("low", { p: pct(n.mix.low_carbon_share) })].filter(Boolean);
  // a phone gets a narrower, taller drawing: drawn near its real size, the axis text stays readable
  const narrow = typeof matchMedia === "function" && matchMedia("(max-width: 520px)").matches;
  const curve = narrow ? renderCurve(w, { width: 340, height: 200, narrow: true }) : renderCurve(w);
  return h(
    "section",
    { class: "widget widget-energy od-card", "aria-labelledby": id, "data-widget": "energy", "data-verdict": v },
    h("h3", { class: "eyebrow widget-title", text: et("title") }),
    h("div", { class: "en-head" }, h("h4", { class: "en-place", id, text: et("head") }), h("p", { class: "en-meta muted num", text: meta })),
    h(
      "div",
      { class: "en-hero" },
      h("p", { class: "en-figure num" }, h("span", { class: "en-figure-v", text: String(n.co2) }), h("span", { class: "en-figure-u", text: et("unit") })),
      h(
        "div",
        { class: `en-verdict is-${v}`, role: "status" },
        h("span", { class: "en-verdict-icon", "aria-hidden": "true" }, icon(VERDICT_ICON[v])),
        h("div", {}, h("p", { class: "en-verdict-main", text: et(`verdict.${v}`) }), h("p", { class: "en-verdict-sub", text: verdictSub(w) })),
      ),
    ),
    facts.length > 0 && h("p", { class: "en-facts muted num", text: facts.join(" · ") }),
    slotBlock(w),
    curve &&
      h(
        "figure",
        { class: "en-block en-figure-curve" },
        h("figcaption", { class: "en-label", text: et("curve") }),
        curve,
        h(
          "ul",
          { class: "en-keys", "aria-hidden": "true" },
          h("li", {}, h("span", { class: "en-key is-measured" }), et("legend.measured")),
          h("li", {}, h("span", { class: "en-key is-est" }), et("legend.estimate")),
          curve.getAttribute("data-slot") === "1" && h("li", {}, h("span", { class: "en-key is-slot" }), et("legend.slot")),
        ),
        curveTable(w),
      ),
    mixBar(n.mix),
    h("p", { class: "widget-note en-note" }, icon("leaf"), h("span", { text: et("note") })),
    (w.estimate || []).length > 0 && h("p", { class: "widget-note en-note-est muted", text: et("note.est") }),
    h("p", { class: "place-actions en-actions" }, button("btn-outline btn-small", "copy", et("copy"), () => copyText(energyText(w), et("copied")))),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${et("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "RTE éCO2mix"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ),
  );
}

export const ENERGY_RENDER = { energy: renderEnergy };
