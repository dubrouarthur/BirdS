// Energy-label card under an answer (energy_label): how the energy performance diagnostics (DPE) of a French commune
// or postcode spread over the labels A to G, from ADEME's open data. An aggregate only: never one dwelling, and no
// figure at all under the minimum count. Each bar carries its letter, its share and its count in text; the official
// label colours only support them. Data come only from the server's widget (the tool's result), never from model
// text; built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const DPE_STRINGS = {
  fr: {
    title: "Étiquettes énergie des logements",
    postcode: "Code postal {code}",
    communes: "{names}",
    "communes.more": "{names} et {n} autres",
    "communes.more1": "{names} et 1 autre",
    count: "{n} diagnostics",
    period: "du {from} au {to}",
    top: "Étiquette la plus fréquente",
    sieves: "Passoires énergétiques (F et G)",
    "sieves.value": "{pct} %",
    "sieves.count": "{n} diagnostics",
    spread: "Répartition par étiquette",
    row: "Étiquette {k} : {pct} %, {n} diagnostics",
    scale: "A : très performant · G : très peu performant",
    conso: "Consommation médiane",
    "conso.unit": "kWh/m²/an",
    "conso.note": "énergie primaire",
    ges: "Émissions médianes",
    "ges.unit": "kg CO₂/m²/an",
    "ges.note": "gaz à effet de serre",
    note: "Seuls les logements diagnostiqués depuis juillet 2021 sont comptés : ce n'est pas tout le parc, et un logement diagnostiqué deux fois compte deux fois. Bird n'affiche jamais le DPE d'une adresse.",
    small: "Moins de {min} diagnostics ici : la répartition n'est pas affichée, pour ne jamais laisser deviner le DPE d'un logement.",
    dataset: "Jeu de données de l'ADEME",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    asof: "consulté le {date}",
    "ask.risks": "Risques naturels à {name}",
    "ask.air": "Qualité de l'air à {name}",
    "ask.commune": "Étiquettes énergie à {name}",
    data: "Données",
  },
  en: {
    title: "Home energy labels",
    postcode: "Postcode {code}",
    communes: "{names}",
    "communes.more": "{names} and {n} more",
    "communes.more1": "{names} and 1 more",
    count: "{n} diagnostics",
    period: "from {from} to {to}",
    top: "Most frequent label",
    sieves: "Energy sieves (F and G)",
    "sieves.value": "{pct}%",
    "sieves.count": "{n} diagnostics",
    spread: "Spread by label",
    row: "Label {k}: {pct}%, {n} diagnostics",
    scale: "A: very efficient · G: very inefficient",
    conso: "Median consumption",
    "conso.unit": "kWh/m²/yr",
    "conso.note": "primary energy",
    ges: "Median emissions",
    "ges.unit": "kg CO₂/m²/yr",
    "ges.note": "greenhouse gases",
    note: "Only dwellings diagnosed since July 2021 are counted: this is not the whole housing stock, and a dwelling diagnosed twice counts twice. Bird never shows the label of an address.",
    small: "Fewer than {min} diagnostics here: the spread is not shown, so that no dwelling's label can be guessed.",
    dataset: "ADEME dataset",
    copy: "Copy the result",
    copied: "Result copied",
    asof: "read on {date}",
    "ask.risks": "Natural risks in {name}",
    "ask.air": "Air quality in {name}",
    "ask.commune": "Energy labels in {name}",
    data: "Data",
  },
};

const dt = (key, vars = {}) =>
  String(DPE_STRINGS[lang()][key] ?? DPE_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const LETTERS = ["A", "B", "C", "D", "E", "F", "G"];
const num = (n, digits = 0) =>
  new Intl.NumberFormat(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n);
const pct = (v) => num(Number(v) || 0, 1);

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** « Roubaix », or « Code postal 75011 ». */
export function placeTitle(w) {
  const p = w?.place || {};
  return p.kind === "postcode" ? dt("postcode", { code: p.postcode || p.label || "" }) : String(p.label || "");
}

/** The communes of a postcode as the diagnostics name them (« Mende, Badaroux, Barjac et 9 autres »). */
export function communesLine(w) {
  const p = w?.place || {};
  const names = (Array.isArray(p.communes) ? p.communes : []).filter(Boolean).join(", ");
  if (p.kind !== "postcode" || !names) return "";
  const more = Number(p.more) || 0;
  return more > 1 ? dt("communes.more", { names, n: more }) : more === 1 ? dt("communes.more1", { names }) : names;
}

export function periodLine(w) {
  const from = fmtDay(w?.period?.from);
  const to = fmtDay(w?.period?.to);
  return from && to ? dt("period", { from, to }) : "";
}

const rows = (w) =>
  LETTERS.map((k) => (Array.isArray(w?.labels) ? w.labels : []).find((r) => r?.k === k)).filter(
    (r) => r && Number.isFinite(r.n) && Number.isFinite(r.pct),
  );

export function dpeAsks(w) {
  const p = w?.place || {};
  if (p.kind === "postcode") {
    const one = Array.isArray(p.communes) && p.communes.length === 1 && !p.more ? p.communes[0] : "";
    return one ? [dt("ask.commune", { name: one }), dt("ask.risks", { name: one })] : [];
  }
  return p.label ? [dt("ask.risks", { name: p.label }), dt("ask.air", { name: p.label })] : [];
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function dpeText(w, markdown = false) {
  if (!w || w.type !== "dpe" || !w.place) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const lines = [`${dt("title")} — ${placeTitle(w)}`];
  const communes = communesLine(w);
  if (communes) lines.push(communes);
  if (w.small || !rows(w).length) {
    lines.push(dt("small", { min: w.min_total || 30 }));
  } else {
    lines.push([dt("count", { n: num(w.total) }), periodLine(w)].filter(Boolean).join(", "));
    for (const r of rows(w)) lines.push(`- ${dt("row", { k: r.k, pct: pct(r.pct), n: num(r.n) })}`);
    if (w.top) lines.push(`${dt("top")}${sep}${w.top}`);
    if (w.sieves)
      lines.push(`${dt("sieves")}${sep}${dt("sieves.value", { pct: pct(w.sieves.pct) })} (${dt("sieves.count", { n: num(w.sieves.n) })})`);
    if (Number.isFinite(w.median?.conso)) lines.push(`${dt("conso")}${sep}${num(w.median.conso)} ${dt("conso.unit")} (${dt("conso.note")})`);
    if (Number.isFinite(w.median?.ges)) lines.push(`${dt("ges")}${sep}${num(w.median.ges)} ${dt("ges.unit")}`);
    lines.push(dt("note"));
  }
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${dt("data")}${sep}${[src, dt("asof", { date: fmtDay(w.asof) })].join(" · ")}`);
  return lines.join("\n");
}

const ext = (href, label, cls = "widget-link") => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer" },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

function bar(r, max) {
  // the bar's length is the label's share of the largest one; the share and the count are written beside it
  const width = max > 0 ? Math.max(r.n > 0 ? 1.5 : 0, (100 * r.pct) / max) : 0;
  const fill = h("span", { class: `dpe-fill dpe-${r.k}`, "data-width": width.toFixed(1) });
  fill.style.inlineSize = `${width.toFixed(1)}%`; // CSSOM: allowed by the strict CSP (no style attribute)
  return h(
    "li",
    { class: "dpe-row", "data-label": r.k, "aria-label": dt("row", { k: r.k, pct: pct(r.pct), n: num(r.n) }) },
    h("span", { class: `dpe-letter dpe-${r.k}`, "aria-hidden": "true", text: r.k }),
    h("span", { class: "dpe-track", "aria-hidden": "true" }, fill),
    h("span", { class: "dpe-pct num", "aria-hidden": "true", text: dt("sieves.value", { pct: pct(r.pct) }) }),
    h("span", { class: "dpe-n num muted", "aria-hidden": "true", text: num(r.n) }),
  );
}

const tile = (label, value, unit, note) =>
  h(
    "div",
    { class: "dpe-tile" },
    h("dt", { class: "dpe-tile-label muted", text: label }),
    h("dd", { class: "dpe-tile-value" }, h("span", { class: "dpe-big num", text: value }), unit && h("span", { class: "dpe-unit", text: ` ${unit}` })),
    note && h("dd", { class: "dpe-tile-note muted", text: note }),
  );

export function renderDpe(w) {
  if (!w || w.type !== "dpe" || !w.place) return null;
  const id = `w-dpe-${Math.random().toString(36).slice(2, 8)}`;
  const list = rows(w);
  const small = Boolean(w.small) || !list.length || !Number.isFinite(w.total);
  const max = Math.max(0, ...list.map((r) => r.pct));
  const communes = communesLine(w);
  const meta = small ? [] : [dt("count", { n: num(w.total) }), periodLine(w)];
  return h(
    "section",
    { class: "widget widget-dpe od-card", "aria-labelledby": id, "data-widget": "dpe", "data-small": small ? "1" : "0" },
    h("h3", { class: "eyebrow widget-title", text: dt("title") }),
    h(
      "div",
      { class: "dpe-head" },
      h("h4", { class: "dpe-place", id, text: placeTitle(w) }),
      communes && h("p", { class: "dpe-communes muted", text: communes }),
      meta.filter(Boolean).length > 0 && h("p", { class: "dpe-meta muted num", text: meta.filter(Boolean).join(" · ") }),
    ),
    small
      ? h("p", { class: "dpe-small", role: "status" }, icon("info"), h("span", { text: dt("small", { min: w.min_total || 30 }) }))
      : [
          h(
            "dl",
            { class: "dpe-tiles" },
            w.top && tile(dt("top"), w.top, "", ""),
            w.sieves &&
              tile(dt("sieves"), dt("sieves.value", { pct: pct(w.sieves.pct) }), "", dt("sieves.count", { n: num(w.sieves.n) })),
            Number.isFinite(w.median?.conso) && tile(dt("conso"), num(w.median.conso), dt("conso.unit"), dt("conso.note")),
            Number.isFinite(w.median?.ges) && tile(dt("ges"), num(w.median.ges), dt("ges.unit"), dt("ges.note")),
          ),
          h(
            "div",
            { class: "dpe-block" },
            h("h5", { class: "dpe-label muted", text: dt("spread") }),
            h("ol", { class: "dpe-bars" }, list.map((r) => bar(r, max))),
            h("p", { class: "dpe-scale muted", text: dt("scale") }),
          ),
          h("p", { class: "widget-note", text: dt("note") }),
        ],
    h(
      "p",
      { class: "place-actions dpe-actions" },
      safeUrl(w.source?.url || "") && ext(w.source.url, dt("dataset"), "btn btn-outline btn-small dpe-link"),
      button("btn-outline btn-small", "copy", dt("copy"), () => copyText(dpeText(w), dt("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${dt("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "ADEME"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
      fmtDay(w.asof) && h("span", { text: ` · ${dt("asof", { date: fmtDay(w.asof) })}` }),
    ),
  );
}

export const DPE_RENDER = { dpe: renderDpe };
