// Air-quality card under an answer (air_quality): the European Air Quality Index at a place, now and over four days,
// its pollutants and the pollens (Open-Meteo Air Quality API, CAMS / Copernicus forecasts). The band is always said
// in words with an icon and its place on the scale (colour only supports it). Data come only from the server's
// widget (the tool's result), never from model text; built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const AIR_STRINGS = {
  fr: {
    title: "Qualité de l'air",
    "band.good": "Bon",
    "band.fair": "Moyen",
    "band.moderate": "Dégradé",
    "band.poor": "Mauvais",
    "band.very_poor": "Très mauvais",
    "band.extreme": "Extrêmement mauvais",
    index: "Indice européen (EAQI)",
    "index.value": "indice {n}",
    at: "à {time}, heure locale",
    lead: "Polluant dominant : {name}",
    pollutants: "Polluants maintenant",
    "p.pm2_5": "Particules fines PM2,5",
    "p.pm10": "Particules PM10",
    "p.nitrogen_dioxide": "Dioxyde d'azote (NO₂)",
    "p.ozone": "Ozone (O₃)",
    hours: "24 prochaines heures",
    "hours.range": "Indice entre {min} et {max}",
    "hours.peak": "au plus haut vers {time} ({band})",
    days: "Jours à venir",
    "day.today": "Aujourd'hui",
    "day.range": "indice {min} à {max}",
    "day.pollen": "pollen : {name}",
    pollens: "Pollens",
    "pollens.none": "Aucun pollen modélisé sur ces quatre jours.",
    "pollens.nowhere": "Pollens : disponibles en Europe seulement.",
    "pollens.peak": "pic à venir {v}",
    "pl.alder": "Aulne",
    "pl.birch": "Bouleau",
    "pl.grass": "Graminées",
    "pl.mugwort": "Armoise",
    "pl.olive": "Olivier",
    "pl.ragweed": "Ambroisie",
    scale: "Échelle de l'indice européen : {list}",
    note: "Repère, pas un avis médical : prévision modélisée (CAMS), pas une mesure de station. Les pollens sont des concentrations, sans niveau de risque.",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    "ask.weather": "Météo à {name} demain",
    "ask.risks": "Risques naturels à {name}",
    "ask.entity": "Où se trouve {name} ?",
    data: "Données",
  },
  en: {
    title: "Air quality",
    "band.good": "Good",
    "band.fair": "Fair",
    "band.moderate": "Moderate",
    "band.poor": "Poor",
    "band.very_poor": "Very poor",
    "band.extreme": "Extremely poor",
    index: "European index (EAQI)",
    "index.value": "index {n}",
    at: "at {time}, local time",
    lead: "Main pollutant: {name}",
    pollutants: "Pollutants now",
    "p.pm2_5": "Fine particles PM2.5",
    "p.pm10": "PM10 particles",
    "p.nitrogen_dioxide": "Nitrogen dioxide (NO₂)",
    "p.ozone": "Ozone (O₃)",
    hours: "Next 24 hours",
    "hours.range": "Index between {min} and {max}",
    "hours.peak": "highest around {time} ({band})",
    days: "Coming days",
    "day.today": "Today",
    "day.range": "index {min} to {max}",
    "day.pollen": "pollen: {name}",
    pollens: "Pollens",
    "pollens.none": "No pollen modelled over these four days.",
    "pollens.nowhere": "Pollens: available in Europe only.",
    "pollens.peak": "coming peak {v}",
    "pl.alder": "Alder",
    "pl.birch": "Birch",
    "pl.grass": "Grass",
    "pl.mugwort": "Mugwort",
    "pl.olive": "Olive",
    "pl.ragweed": "Ragweed",
    scale: "Scale of the European index: {list}",
    note: "A landmark, not medical advice: a modelled forecast (CAMS), not a station measurement. Pollens are concentrations, with no risk level.",
    copy: "Copy the result",
    copied: "Result copied",
    "ask.weather": "Weather in {name} tomorrow",
    "ask.risks": "Natural risks in {name}",
    "ask.entity": "Where is {name}?",
    data: "Data",
  },
};

const at = (key, vars = {}) =>
  String(AIR_STRINGS[lang()][key] ?? AIR_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
export const AIR_BANDS = ["good", "fair", "moderate", "poor", "very_poor", "extreme"];
const BAND_TOPS = ["0–20", "20–40", "40–60", "60–80", "80–100", "100+"];
const BAND_ICON = { good: "check", fair: "check", moderate: "alert", poor: "alert", very_poor: "cross", extreme: "cross" };
const bandOf = (b) => (AIR_BANDS.includes(b) ? b : "");
export const bandName = (b) => (bandOf(b) ? at(`band.${b}`) : "—");

export const fmtNum = (v) => (typeof v === "number" && Number.isFinite(v) ? new Intl.NumberFormat(locale(), { maximumFractionDigits: 1 }).format(v) : "—");
const hm = (iso) => (/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(String(iso || "")) ? String(iso).slice(11, 16) : "");

export function dayName(iso, today = "") {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  if (iso === today) return at("day.today");
  const s = new Intl.DateTimeFormat(locale(), { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
  return s.charAt(0).toUpperCase() + s.slice(1);
}

const pollutantName = (key) => (AIR_STRINGS.fr[`p.${key}`] ? at(`p.${key}`) : String(key || ""));
const pollenName = (key) => (AIR_STRINGS.fr[`pl.${key}`] ? at(`pl.${key}`) : String(key || ""));

/** « Indice entre 22 et 41, au plus haut vers 08:00 (Dégradé) »: the coming hours in words. */
export function hoursLine(hours) {
  const rows = (Array.isArray(hours) ? hours : []).filter((x) => typeof x?.aqi === "number");
  if (!rows.length) return "";
  const top = rows.reduce((a, b) => (b.aqi > a.aqi ? b : a));
  const min = Math.min(...rows.map((x) => x.aqi));
  return `${at("hours.range", { min: fmtNum(min), max: fmtNum(top.aqi) })}, ${at("hours.peak", { time: hm(top.t), band: bandName(top.band) })}`;
}

export function dayLine(d, today = "") {
  const parts = [dayName(d?.d, today), bandName(d?.band), at("day.range", { min: fmtNum(d?.min), max: fmtNum(d?.max) })];
  if (d?.pollen?.key) parts.push(at("day.pollen", { name: pollenName(d.pollen.key).toLowerCase() }));
  return parts.filter(Boolean).join(" · ");
}

export function airAsks(w) {
  const name = w?.place?.name;
  if (!name) return [];
  return [at("ask.weather", { name }), at(w.place.country_code === "FR" ? "ask.risks" : "ask.entity", { name })];
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function airText(w, markdown = false) {
  if (!w || w.type !== "air" || !w.now) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const n = w.now;
  const today = String(w.at || "").slice(0, 10);
  const lines = [
    `${at("title")} — ${w.place?.name || ""}${sep}${bandName(n.band)} (${at("index.value", { n: fmtNum(n.aqi) })}, ${at("at", { time: hm(w.at) })})`,
  ];
  if (n.lead) lines.push(at("lead", { name: pollutantName(n.lead) }));
  for (const p of n.pollutants || [])
    lines.push(`- ${pollutantName(p.key)}${sep}${fmtNum(p.value)} ${w.unit || "µg/m³"}${bandOf(p.band) ? ` (${bandName(p.band)})` : ""}`);
  const hl = hoursLine(w.hours);
  if (hl) lines.push(`${at("hours")}${sep}${hl}`);
  for (const d of w.days || []) lines.push(`- ${dayLine(d, today)}`);
  const pl = w.pollen || {};
  if (!pl.covered) lines.push(at("pollens.nowhere"));
  else if (!(pl.items || []).length) lines.push(at("pollens.none"));
  else
    for (const i of pl.items)
      lines.push(`- ${pollenName(i.key)}${sep}${fmtNum(i.value)} ${w.pollen_unit || "grains/m³"} (${at("pollens.peak", { v: fmtNum(i.peak) })})`);
  lines.push(at("note"));
  const src = [w.source, w.provider, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${at("data")}${sep}${src}`);
  return lines.join("\n");
}

const ext = (href, label) => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        { class: "widget-link", href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

/** The six bands as a strip, the current one raised and named: position without relying on colour. */
function scale(band) {
  return h(
    "ol",
    { class: "aq-scale", "aria-label": at("scale", { list: AIR_BANDS.map((b, i) => `${at(`band.${b}`)} ${BAND_TOPS[i]}`).join(", ") }) },
    AIR_BANDS.map((b, i) =>
      h(
        "li",
        { class: `aq-step aq-b-${b}${b === band ? " aq-step-on" : ""}`, "aria-current": b === band ? "true" : null },
        h("span", { class: "aq-step-bar", "aria-hidden": "true" }),
        h("span", { class: "aq-step-name", text: b === band ? at(`band.${b}`) : BAND_TOPS[i] }),
      ),
    ),
  );
}

function hourBars(hours) {
  const rows = hours.filter((x) => typeof x?.aqi === "number");
  // the tallest bar fills most of the strip on a calm day (the words under it give the figures); from 50 up the
  // scale is the peak's own
  const top = Math.max(50, ...rows.map((x) => x.aqi)) * 1.15;
  return h(
    "div",
    { class: "aq-bars", "aria-hidden": "true" },
    rows.map((x) => {
      const bar = h("span", { class: `aq-bar aq-b-${bandOf(x.band) || "good"}`, title: `${hm(x.t)} · ${fmtNum(x.aqi)} · ${bandName(x.band)}` });
      bar.style.blockSize = `${Math.max(8, Math.min(100, (x.aqi / top) * 100)).toFixed(0)}%`; // CSSOM: allowed by the CSP
      return bar;
    }),
  );
}

export function renderAir(w) {
  if (!w || w.type !== "air" || !w.now || typeof w.now.aqi !== "number") return null;
  const id = `w-air-${Math.random().toString(36).slice(2, 8)}`;
  const n = w.now;
  const band = bandOf(n.band);
  const today = String(w.at || "").slice(0, 10);
  const hours = Array.isArray(w.hours) ? w.hours : [];
  const days = Array.isArray(w.days) ? w.days : [];
  const pols = Array.isArray(n.pollutants) ? n.pollutants : [];
  const pl = w.pollen || {};
  const items = Array.isArray(pl.items) ? pl.items : [];
  const unit = w.unit || "µg/m³";
  return h(
    "section",
    { class: "widget widget-air od-card", "aria-labelledby": id, "data-widget": "air", "data-band": band },
    h("h3", { class: "eyebrow widget-title", text: at("title") }),
    h(
      "div",
      { class: "aq-head" },
      h("h4", { class: "aq-place", id, text: w.place?.name || "" }),
      h("p", { class: "aq-meta muted num", text: [w.place?.region, at("at", { time: hm(w.at) })].filter(Boolean).join(" · ") }),
    ),
    h(
      "div",
      { class: `aq-now aq-b-${band || "good"}`, role: "status" },
      h("span", { class: "aq-now-icon", "aria-hidden": "true" }, icon(BAND_ICON[band] || "minus")),
      h(
        "div",
        { class: "aq-now-text" },
        h("p", { class: "aq-now-main", text: bandName(band) }),
        h("p", { class: "aq-now-sub num", text: `${at("index")}${lang() === "en" ? ": " : " : "}${fmtNum(n.aqi)}` }),
        n.lead && h("p", { class: "aq-now-sub", text: at("lead", { name: pollutantName(n.lead) }) }),
      ),
    ),
    scale(band),
    pols.length > 0 &&
      h(
        "div",
        { class: "aq-block" },
        h("h5", { class: "aq-label muted", text: at("pollutants") }),
        h(
          "ul",
          { class: "aq-rows" },
          pols.map((p) =>
            h(
              "li",
              { class: "aq-row", "data-key": p.key || "" },
              h("span", { class: "aq-row-name", text: pollutantName(p.key) }),
              h("span", { class: "aq-row-value num", text: `${fmtNum(p.value)} ${unit}` }),
              h("span", { class: `aq-row-band aq-b-${bandOf(p.band) || "none"}`, text: bandOf(p.band) ? bandName(p.band) : "" }),
            ),
          ),
        ),
      ),
    hours.length > 1 &&
      h(
        "div",
        { class: "aq-block" },
        h("h5", { class: "aq-label muted", text: at("hours") }),
        hourBars(hours),
        h(
          "p",
          { class: "aq-axis muted num", "aria-hidden": "true" },
          h("span", { text: hm(hours[0].t) }),
          h("span", { text: hm(hours[Math.floor(hours.length / 2)].t) }),
          h("span", { text: hm(hours[hours.length - 1].t) }),
        ),
        h("p", { class: "aq-line num", text: hoursLine(hours) }),
      ),
    days.length > 0 &&
      h(
        "div",
        { class: "aq-block" },
        h("h5", { class: "aq-label muted", text: at("days") }),
        h(
          "ol",
          { class: "aq-rows" },
          days.map((d) =>
            h(
              "li",
              { class: "aq-row aq-day" },
              h("span", { class: "aq-row-name", text: dayName(d.d, today) }),
              h("span", { class: "aq-row-value num", text: at("day.range", { min: fmtNum(d.min), max: fmtNum(d.max) }) }),
              h("span", { class: `aq-row-band aq-b-${bandOf(d.band) || "none"}`, text: bandName(d.band) }),
              d.pollen?.key &&
                h("span", { class: "aq-day-pollen muted", text: at("day.pollen", { name: pollenName(d.pollen.key).toLowerCase() }) }),
            ),
          ),
        ),
      ),
    h(
      "div",
      { class: "aq-block" },
      h("h5", { class: "aq-label muted", text: at("pollens") }),
      items.length > 0
        ? h(
            "ul",
            { class: "aq-rows" },
            items.map((i) =>
              h(
                "li",
                { class: "aq-row", "data-key": i.key || "" },
                h("span", { class: "aq-row-name", text: pollenName(i.key) }),
                h("span", { class: "aq-row-value num", text: `${fmtNum(i.value)} ${w.pollen_unit || "grains/m³"}` }),
                h("span", { class: "aq-row-band aq-b-none", text: at("pollens.peak", { v: fmtNum(i.peak) }) }),
              ),
            ),
          )
        : h("p", { class: "aq-line", text: at(pl.covered ? "pollens.none" : "pollens.nowhere") }),
    ),
    h("p", { class: "widget-note", text: at("note") }),
    h(
      "p",
      { class: "place-actions aq-actions" },
      button("btn-outline btn-small", "copy", at("copy"), () => copyText(airText(w), at("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${at("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "Open-Meteo.com"),
      w.provider?.label && [" · ", ext(w.provider.url, w.provider.label)],
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ),
  );
}

export const AIR_RENDER = { air: renderAir };
