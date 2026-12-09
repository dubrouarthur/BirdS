// Risks card under an answer (natural_risks): the natural and technological risks Géorisques knows at a French
// address or in a commune, each with its official status in words (an icon and a three-step level mark support it,
// never a colour alone), the link to the full official report, and what this is: information, not the regulatory
// « état des risques ». Data come only from the server's widget (the tool's result), never from model text; built
// with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const RISKS_STRINGS = {
  fr: {
    title: "Risques naturels et technologiques",
    commune: "Commune : {name}",
    asof: "Géorisques, consulté le {date}",
    "sum.here": "{n} risques identifiés à cette adresse",
    "sum.here1": "1 risque identifié à cette adresse",
    "sum.here0": "Aucun risque identifié à cette adresse même",
    "sum.commune": "{n} recensés dans la commune",
    "sum.commune1": "1 recensé dans la commune",
    "sum.only": "{n} risques recensés dans la commune",
    "sum.only1": "1 risque recensé dans la commune",
    "g.natural": "Risques naturels",
    "g.tech": "Risques technologiques",
    "s.present": "Existant",
    "s.concerned": "Concerné",
    "s.not_concerned": "Non concerné",
    "s.not_known": "Non connu",
    "s.unknown": "Inconnu",
    "l.low": "faible",
    "l.moderate": "modéré",
    "l.high": "important",
    here: "À l'adresse",
    "in.commune": "Commune : {status}",
    absent: "Non signalés ici ({n})",
    report: "Rapport complet sur Géorisques",
    note: "Information reprise de Géorisques : ce n'est pas l'état des risques réglementaire (vente, location). « Non connu » ou « inconnu » ne veut pas dire « sans risque ».",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    "ask.commune": "Risques naturels à {name}",
    "ask.air": "Qualité de l'air à {name}",
    "ask.card": "Code postal et population de {name}",
    data: "Données",
  },
  en: {
    title: "Natural and technological risks",
    commune: "Commune: {name}",
    asof: "Géorisques, read on {date}",
    "sum.here": "{n} risks identified at this address",
    "sum.here1": "1 risk identified at this address",
    "sum.here0": "No risk identified at this very address",
    "sum.commune": "{n} recorded in the commune",
    "sum.commune1": "1 recorded in the commune",
    "sum.only": "{n} risks recorded in the commune",
    "sum.only1": "1 risk recorded in the commune",
    "g.natural": "Natural risks",
    "g.tech": "Technological risks",
    "s.present": "Present",
    "s.concerned": "Concerned",
    "s.not_concerned": "Not concerned",
    "s.not_known": "None known",
    "s.unknown": "Unknown",
    "l.low": "low",
    "l.moderate": "moderate",
    "l.high": "high",
    here: "At the address",
    "in.commune": "Commune: {status}",
    absent: "Not reported here ({n})",
    report: "Full report on Géorisques (in French)",
    note: "Information taken from Géorisques: it is not the regulatory risk statement (« état des risques ») for a sale or a lease. 'None known' or 'unknown' does not mean 'no risk'.",
    copy: "Copy the result",
    copied: "Result copied",
    "ask.commune": "Natural risks in {name}",
    "ask.air": "Air quality in {name}",
    "ask.card": "Postcode and population of {name}",
    data: "Data",
  },
};

// the report's risks in English, by Géorisques' own key (French: Géorisques' label as it is)
export const RISK_NAMES_EN = {
  inondation: "Flood",
  remonteeNappe: "Rising groundwater",
  risqueCotier: "Coastal risks (marine flooding, tsunami)",
  seisme: "Earthquake",
  mouvementTerrain: "Ground movement",
  reculTraitCote: "Coastline retreat",
  retraitGonflementArgile: "Clay shrink-swell",
  avalanche: "Avalanche",
  feuForet: "Wildfire",
  eruptionVolcanique: "Volcano",
  cyclone: "Violent wind (cyclone)",
  radon: "Radon",
  icpe: "Classified industrial sites (ICPE)",
  nucleaire: "Nuclear",
  canalisationsMatieresDangereuses: "Hazardous-material pipelines",
  pollutionSols: "Polluted soils",
  ruptureBarrage: "Dam failure",
  risqueMinier: "Mining risks",
};

const rt = (key, vars = {}) =>
  String(RISKS_STRINGS[lang()][key] ?? RISKS_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const STATES = ["present", "concerned", "not_concerned", "not_known", "unknown"];
const LEVELS = { low: 1, moderate: 2, high: 3 };
const MARK = { present: "alert", concerned: "alert", not_concerned: "minus", not_known: "info", unknown: "info", other: "info" };

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** The risk's name: Géorisques' own label in French, Bird's English name for the report's known keys. */
export function riskName(r) {
  if (lang() === "en" && RISK_NAMES_EN[r?.key]) return RISK_NAMES_EN[r.key];
  return String(r?.label || r?.key || "");
}

/** Géorisques' status in words: « Existant · faible », « Non connu »; an unknown wording stays as written. */
export function statusText(s) {
  if (!s) return "";
  if (s.text || !STATES.includes(s.state)) return String(s.text || "");
  const level = LEVELS[s.level] ? rt(`l.${s.level}`) : "";
  return level ? `${rt(`s.${s.state}`)} · ${level}` : rt(`s.${s.state}`);
}

const many = (n, zero, one, more) => (n === 0 && zero ? rt(zero) : n === 1 ? rt(one) : rt(more, { n }));

export function summaryLine(w) {
  const c = w?.counts || {};
  if (w?.mode === "address" && typeof c.here === "number")
    return [many(c.here, "sum.here0", "sum.here1", "sum.here"), many(c.commune || 0, "", "sum.commune1", "sum.commune")].join(" · ");
  return many(c.commune || 0, "", "sum.only1", "sum.only");
}

export function risksAsks(w) {
  const name = w?.place?.commune;
  if (!name) return [];
  return w.mode === "address"
    ? [rt("ask.commune", { name }), rt("ask.air", { name })]
    : [rt("ask.air", { name }), rt("ask.card", { name })];
}

const primary = (w, r) => (w.mode === "address" ? r.here : r.commune);

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function risksText(w, markdown = false) {
  if (!w || w.type !== "risks" || !Array.isArray(w.risks)) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const p = w.place || {};
  const lines = [`${rt("title")} — ${p.label || p.commune || ""}`];
  if (w.mode === "address" && p.commune) lines.push(rt("commune", { name: [p.commune, p.postcode && `(${p.postcode})`].filter(Boolean).join(" ") }));
  lines.push(summaryLine(w));
  for (const g of ["natural", "tech"]) {
    const rows = w.risks.filter((r) => r.group === g);
    if (!rows.length) continue;
    lines.push(`${rt(`g.${g}`)}${sep.trimEnd()}`);
    for (const r of rows) {
      const here = statusText(primary(w, r)) || "—";
      const com = w.mode === "address" && r.commune ? ` (${rt("in.commune", { status: statusText(r.commune).toLowerCase() })})` : "";
      lines.push(`- ${riskName(r)}${sep}${here}${com}`);
    }
  }
  if ((w.absent || []).length) lines.push(`${rt("absent", { n: w.absent.length })}${sep}${w.absent.map(riskName).join(", ")}`);
  if (safeUrl(w.report || "")) lines.push(markdown ? `[${rt("report")}](${w.report})` : `${rt("report")}${sep}${w.report}`);
  lines.push(rt("note"));
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${rt("data")}${sep}${[src, rt("asof", { date: fmtDay(w.asof) })].join(" · ")}`);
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

/** Three small steps, as many filled as the level (low 1, moderate 2, high 3): the word beside it says the same. */
function levelMark(level) {
  const n = LEVELS[level] || 0;
  if (!n) return null;
  return h(
    "span",
    { class: `rk-level rk-level-${n}`, "aria-hidden": "true" },
    [1, 2, 3].map((i) => h("span", { class: `rk-level-step${i <= n ? " rk-level-on" : ""}` })),
  );
}

function row(w, r) {
  const s = primary(w, r);
  const state_ = s && STATES.includes(s.state) ? s.state : "other";
  const other = w.mode === "address" && r.commune ? statusText(r.commune) : "";
  return h(
    "li",
    { class: `rk-row rk-s-${state_}`, "data-key": r.key || "" },
    h("span", { class: "rk-mark", "aria-hidden": "true" }, icon(MARK[state_])),
    h("span", { class: "rk-name", text: riskName(r) }),
    h("span", { class: "rk-status" }, levelMark(s?.level), h("span", { class: "rk-status-text", text: statusText(s) || "—" })),
    other && h("span", { class: "rk-commune muted", text: rt("in.commune", { status: other.toLowerCase() }) }),
    r.detail && h("span", { class: "rk-commune muted", lang: "fr", text: r.detail }),
  );
}

export function renderRisks(w) {
  if (!w || w.type !== "risks" || !Array.isArray(w.risks) || !w.place) return null;
  const id = `w-risks-${Math.random().toString(36).slice(2, 8)}`;
  const p = w.place;
  const absent = Array.isArray(w.absent) ? w.absent : [];
  const meta = [
    w.mode === "address" && p.commune ? rt("commune", { name: [p.commune, p.postcode && `(${p.postcode})`].filter(Boolean).join(" ") }) : p.postcode,
    rt("asof", { date: fmtDay(w.asof) }),
  ];
  return h(
    "section",
    { class: "widget widget-risks od-card", "aria-labelledby": id, "data-widget": "risks", "data-mode": w.mode || "" },
    h("h3", { class: "eyebrow widget-title", text: rt("title") }),
    h(
      "div",
      { class: "rk-head" },
      h("h4", { class: "rk-place", id, text: p.label || p.commune || "" }),
      h("p", { class: "rk-meta muted num", text: meta.filter(Boolean).join(" · ") }),
    ),
    h("p", { class: "rk-summary", role: "status", text: summaryLine(w) }),
    ["natural", "tech"].map((g) => {
      const rows = w.risks.filter((r) => r.group === g);
      return (
        rows.length > 0 &&
        h(
          "div",
          { class: "rk-block" },
          h(
            "h5",
            { class: "rk-label muted" },
            h("span", { text: rt(`g.${g}`) }),
            w.mode === "address" && h("span", { class: "rk-label-col", text: rt("here") }),
          ),
          h("ul", { class: "rk-list" }, rows.map((r) => row(w, r))),
        )
      );
    }),
    absent.length > 0 &&
      h(
        "details",
        { class: "rk-absent" },
        h("summary", { text: rt("absent", { n: absent.length }) }),
        h("p", { class: "rk-absent-list muted", text: absent.map(riskName).join(" · ") }),
      ),
    h("p", { class: "widget-note", text: rt("note") }),
    h(
      "p",
      { class: "place-actions rk-actions" },
      safeUrl(w.report || "") && ext(w.report, rt("report"), "btn btn-outline btn-small rk-report"),
      button("btn-outline btn-small", "copy", rt("copy"), () => copyText(risksText(w), rt("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${rt("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "Géorisques"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ),
  );
}

export const RISKS_RENDER = { risks: renderRisks };
