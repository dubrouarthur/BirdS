// Tap-water card under an answer (water_quality): the latest official sanitary check of a French commune's network
// (regional health agency, via Hub'Eau). The verdict is the agency's own, said in words with an icon (colour only
// supports it), its conclusion quoted word for word, the key results with their limit, the twelve months of samples,
// the network and its operator. Data come only from the server's widget (the tool's result), never from model text;
// built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const WATER_STRINGS = {
  fr: {
    title: "Eau du robinet",
    "verdict.ok": "Conforme",
    "verdict.refs": "Conforme aux limites",
    "verdict.bad": "Non conforme",
    "verdict.unknown": "Conformité non précisée",
    "sub.ok": "Limites et références de qualité respectées.",
    "sub.refs": "Limites sanitaires respectées ; une référence de qualité (indicateur de fonctionnement) est dépassée.",
    "sub.bad": "Une limite de qualité est dépassée : suivez les consignes de la mairie ou de l'ARS.",
    "sub.unknown": "Le prélèvement ne précise pas sa conformité.",
    sampled: "Prélèvement du {date}",
    conclusion: "Conclusion de l'ARS",
    results: "Résultats",
    "measured.more": "{n} paramètres analysés au total",
    limit: "limite {v}",
    reference: "référence {v}",
    "p.ecoli": "E. coli",
    "p.enterococci": "Entérocoques",
    "p.nitrates": "Nitrates",
    "p.pesticides": "Pesticides (total)",
    "p.ph": "pH",
    "p.hardness": "Dureté (TH)",
    "p.conductivity": "Conductivité",
    "p.turbidity": "Turbidité",
    "p.chlorine": "Chlore libre",
    year: "12 derniers mois",
    "year.samples": "{n} prélèvements",
    "year.samples1": "1 prélèvement",
    "year.ok": "{n} conformes aux limites",
    "year.ok1": "1 conforme aux limites",
    "year.bad": "{n} non conformes",
    "year.bad1": "1 non conforme",
    "year.since": "depuis le {date}",
    network: "Réseau",
    operator: "Exploitant",
    owner: "Responsable",
    others: "Autres réseaux",
    "results.more": "{n} autres résultats",
    "tick.ok": "conforme",
    "tick.refs": "conforme aux limites, référence dépassée",
    "tick.bad": "non conforme",
    "tick.unknown": "non précisé",
    note: "Verdict officiel du contrôle sanitaire, repris tel quel : Bird ne donne pas d'avis médical.",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    next: "Pour continuer",
    "ask.commune": "Code postal et population de {name}",
    "ask.weather": "Météo à {name} demain",
    data: "Données",
  },
  en: {
    title: "Tap water",
    "verdict.ok": "Compliant",
    "verdict.refs": "Within the limits",
    "verdict.bad": "Not compliant",
    "verdict.unknown": "Compliance not given",
    "sub.ok": "Quality limits and references are met.",
    "sub.refs": "Health limits are met; one quality reference (an operating indicator) is exceeded.",
    "sub.bad": "A quality limit is exceeded: follow the town hall's or the health agency's instructions.",
    "sub.unknown": "The sample does not state its compliance.",
    sampled: "Sampled on {date}",
    conclusion: "Health agency's conclusion",
    results: "Results",
    "measured.more": "{n} parameters analysed in all",
    limit: "limit {v}",
    reference: "reference {v}",
    "p.ecoli": "E. coli",
    "p.enterococci": "Enterococci",
    "p.nitrates": "Nitrates",
    "p.pesticides": "Pesticides (total)",
    "p.ph": "pH",
    "p.hardness": "Hardness (TH)",
    "p.conductivity": "Conductivity",
    "p.turbidity": "Turbidity",
    "p.chlorine": "Free chlorine",
    year: "Last 12 months",
    "year.samples": "{n} samples",
    "year.samples1": "1 sample",
    "year.ok": "{n} within the limits",
    "year.ok1": "1 within the limits",
    "year.bad": "{n} not compliant",
    "year.bad1": "1 not compliant",
    "year.since": "since {date}",
    network: "Network",
    operator: "Operator",
    owner: "Responsible body",
    others: "Other networks",
    "results.more": "{n} more results",
    "tick.ok": "compliant",
    "tick.refs": "within the limits, reference exceeded",
    "tick.bad": "not compliant",
    "tick.unknown": "not given",
    note: "The official sanitary check's verdict, as published: Bird gives no medical advice.",
    copy: "Copy the result",
    copied: "Result copied",
    next: "Next steps",
    "ask.commune": "Postcode and population of {name}",
    "ask.weather": "Weather in {name} tomorrow",
    data: "Data",
  },
};

const wt = (key, vars = {}) =>
  String(WATER_STRINGS[lang()][key] ?? WATER_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) =>
    vars[k] ?? "",
  );
const VERDICTS = ["ok", "refs", "bad", "unknown"];
const verdictOf = (v) => (VERDICTS.includes(v) ? v : "unknown");

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** A result as the lab wrote it (« <0,5 », « 7,6 »), or its number in the reader's locale. */
export function resultText(p) {
  const v = String(p?.value ?? "").trim();
  const shown = v || (typeof p?.number === "number" ? new Intl.NumberFormat(locale()).format(p.number) : "—");
  return p?.unit ? `${shown} ${p.unit}` : shown;
}

export function paramName(p) {
  const key = `p.${p?.key}`;
  return WATER_STRINGS.fr[key] ? wt(key) : String(p?.label || "");
}

const plural = (n, one, many) => (n === 1 ? wt(one) : wt(many, { n }));

/** « 5 prélèvements · 4 conformes aux limites · 1 non conforme ». */
export function yearLine(y) {
  if (!y || !y.samples) return "";
  const good = (y.ok || 0) + (y.refs || 0);
  return [
    plural(y.samples, "year.samples1", "year.samples"),
    plural(good, "year.ok1", "year.ok"),
    y.bad ? plural(y.bad, "year.bad1", "year.bad") : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** [[label, value]]: the network, its operator and owner, the commune's other networks. */
export function factRows(w) {
  const s = w?.sample || {};
  const rows = [];
  if (s.network?.name) rows.push([wt("network"), s.network.code ? `${s.network.name} (${s.network.code})` : s.network.name]);
  if (s.operator) rows.push([wt("operator"), s.operator]);
  if (s.owner && s.owner !== s.operator) rows.push([wt("owner"), s.owner]);
  for (const n of (w?.networks?.others || []).slice(0, 3))
    if (n?.name) rows.push([wt("others"), [n.name, fmtDay(n.date), wt(`tick.${verdictOf(n.verdict)}`)].filter(Boolean).join(" · ")]);
  return rows;
}

export function waterAsks(w) {
  const name = w?.commune?.name;
  return name ? [wt("ask.commune", { name }), wt("ask.weather", { name })] : [];
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function waterText(w, markdown = false) {
  if (!w || w.type !== "water") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const s = w.sample || {};
  const v = verdictOf(s.verdict);
  const lines = [
    `${wt("title")} — ${w.commune?.name || ""}${sep}${wt(`verdict.${v}`)} (${wt("sampled", { date: fmtDay(s.date) })})`,
    wt(`sub.${v}`),
  ];
  if (s.conclusion) lines.push(`${wt("conclusion")}${sep}« ${s.conclusion} »`);
  for (const p of s.params || [])
    lines.push(`- ${paramName(p)}${sep}${resultText(p)}${p.limit ? ` (${wt("limit", { v: p.limit })})` : p.reference ? ` (${wt("reference", { v: p.reference })})` : ""}`);
  const yl = yearLine(w.year);
  if (yl) lines.push(`${wt("year")}${sep}${yl}`);
  for (const [k, val] of factRows(w)) lines.push(`${k}${sep}${val}`);
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${wt("data")}${sep}${src}`);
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

function nextSteps(asks) {
  const list = [...new Set(asks.filter(Boolean))].slice(0, 3);
  if (!list.length) return null;
  return h(
    "div",
    { class: "od-next", role: "group", "aria-label": wt("next") },
    list.map((q) =>
      h(
        "button",
        {
          type: "button",
          class: "od-next-chip",
          onclick: () => document.dispatchEvent(new CustomEvent("bird:ask", { detail: q })),
        },
        h("span", { text: q }),
      ),
    ),
  );
}

const SHOWN = 5; // bacteria, nitrates, pesticides, hardness first; the rest one click away (an uncluttered card)
const VERDICT_ICON = { ok: "check", refs: "alert", bad: "cross", unknown: "minus" };

function gauge(p, ratio) {
  const fill = h("span", { class: "wq-gauge-fill" });
  fill.style.inlineSize = `${(ratio * 100).toFixed(1)}%`; // CSSOM: allowed by the strict CSP (no style attribute)
  return h("span", { class: `wq-gauge${p.ratio > 1 ? " is-over" : ""}`, "aria-hidden": "true" }, fill);
}

function paramRow(p) {
  const bound = p.limit ? wt("limit", { v: p.limit }) : p.reference ? wt("reference", { v: p.reference }) : "";
  const ratio = typeof p.ratio === "number" && p.ratio >= 0 ? Math.min(p.ratio, 1) : null;
  return h(
    "li",
    { class: "wq-param", "data-key": p.key || "" },
    h("span", { class: "wq-param-name", title: p.label || null, text: paramName(p) }),
    h("span", { class: "wq-param-value num", text: resultText(p) }),
    bound && h("span", { class: "wq-param-bound muted num", text: bound }),
    ratio !== null && gauge(p, ratio),
  );
}

export function renderWater(w) {
  if (!w || w.type !== "water" || !w.sample) return null;
  const id = `w-water-${Math.random().toString(36).slice(2, 8)}`;
  const s = w.sample;
  const v = verdictOf(s.verdict);
  const c = w.commune || {};
  const dept = c.dept?.name ? (c.dept.code ? `${c.dept.name} (${c.dept.code})` : c.dept.name) : "";
  const params = Array.isArray(s.params) ? s.params : [];
  const ticks = Array.isArray(w.year?.timeline) ? w.year.timeline : [];
  const facts = factRows(w);
  return h(
    "section",
    { class: "widget widget-water od-card", "aria-labelledby": id, "data-widget": "water", "data-verdict": v },
    h("h3", { class: "eyebrow widget-title", text: wt("title") }),
    h(
      "div",
      { class: "wq-head" },
      h("h4", { class: "wq-commune", id, text: c.name || "" }),
      h("p", { class: "wq-meta muted num", text: [dept, wt("sampled", { date: fmtDay(s.date) })].filter(Boolean).join(" · ") }),
    ),
    h(
      "div",
      { class: `wq-verdict is-${v}`, role: "status" },
      h("span", { class: "wq-verdict-icon", "aria-hidden": "true" }, icon(VERDICT_ICON[v])),
      h(
        "div",
        {},
        h("p", { class: "wq-verdict-main", text: wt(`verdict.${v}`) }),
        h("p", { class: "wq-verdict-sub", text: wt(`sub.${v}`) }),
      ),
    ),
    s.conclusion &&
      h(
        "figure",
        { class: "wq-conclusion" },
        h("figcaption", { class: "wq-label muted", text: wt("conclusion") }),
        h("blockquote", { lang: "fr", text: s.conclusion }),
      ),
    params.length > 0 &&
      h(
        "div",
        { class: "wq-block" },
        h("h5", { class: "wq-label muted", text: wt("results") }),
        h("ul", { class: "wq-params" }, params.slice(0, SHOWN).map(paramRow)),
        params.length > SHOWN &&
          h(
            "details",
            { class: "wq-rest" },
            h("summary", { text: wt("results.more", { n: params.length - SHOWN }) }),
            h("ul", { class: "wq-params" }, params.slice(SHOWN).map(paramRow)),
          ),
        s.measured > params.length &&
          h("p", { class: "wq-more muted num", text: wt("measured.more", { n: s.measured }) }),
      ),
    w.year?.samples > 0 &&
      h(
        "div",
        { class: "wq-block" },
        h("h5", { class: "wq-label muted", text: wt("year") }),
        h("p", { class: "wq-year num", text: yearLine(w.year) }),
        ticks.length > 1 &&
          h(
            "div",
            { class: "wq-ticks", "aria-hidden": "true" },
            ticks.map((t) =>
              h("span", {
                class: `wq-tick is-${verdictOf(t.verdict)}`,
                title: `${fmtDay(t.date)} · ${wt(`tick.${verdictOf(t.verdict)}`)}`,
              }),
            ),
          ),
      ),
    facts.length > 0 &&
      h(
        "dl",
        { class: "kv wq-facts" },
        facts.map(([k, val]) => h("div", {}, h("dt", { text: k }), h("dd", { text: val }))),
      ),
    h("p", { class: "widget-note", text: wt("note") }),
    h(
      "p",
      { class: "place-actions wq-actions" },
      button("btn-outline btn-small", "copy", wt("copy"), () => copyText(waterText(w), wt("copied"))),
    ),
    nextSteps(waterAsks(w)),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${wt("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "Hub'Eau"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ),
  );
}

export const WATER_RENDER = { water: renderWater };
