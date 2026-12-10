// Schools card under an answer (find_school): the schools of a French commune or postcode, from the Ministry of
// Education's open directory (« Annuaire de l'éducation »). Counts by type (public and private said in words), then
// the establishments asked for: name, nature in the directory's words, address, telephone and website when given.
// A directory: no ranking, no opinion, and not the catchment area. Data come only from the server's widget (the
// tool's result), never from model text; built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const FIRST = 6; // establishments shown before « show the others »

export const SCHOOLS_STRINGS = {
  fr: {
    title: "Annuaire de l'éducation",
    postcode: "Code postal {code}",
    all: "{n} établissements dans l'annuaire",
    all1: "1 établissement dans l'annuaire",
    sample: "Exemple de démonstration : établissements fictifs, pas l'annuaire réel.",
    "bucket.ecole": "Écoles",
    "bucket.college": "Collèges",
    "bucket.lycee": "Lycées",
    "bucket.other": "Autres",
    split: "{pub} publics · {priv} privés",
    "split.f": "{pub} publiques · {priv} privées",
    "kind.": "Tous les établissements",
    "kind.ecole": "Écoles",
    "kind.maternelle": "Écoles maternelles",
    "kind.elementaire": "Écoles élémentaires",
    "kind.college": "Collèges",
    "kind.lycee": "Lycées",
    "sector.public": "secteur public",
    "sector.prive": "secteur privé",
    results: "{n} résultats, par ordre alphabétique",
    results1: "1 résultat",
    none: "Aucun résultat dans l'annuaire pour cette demande.",
    public: "Public",
    prive: "Privé",
    pupils: "{n} élèves",
    phone: "Tél. {phone}",
    web: "Site web",
    onisep: "Fiche Onisep",
    others: "Voir les {n} autres",
    others1: "Voir 1 autre",
    more: "{n} autres établissements figurent dans l'annuaire.",
    more1: "1 autre établissement figure dans l'annuaire.",
    row: "{name} ({nature})",
    note: "Un annuaire officiel, pas un classement ni un avis. Il n'indique pas de quel établissement dépend une adresse (carte scolaire).",
    directory: "Ouvrir l'annuaire",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    asof: "consulté le {date}",
    "ask.college": "Collèges à {name}",
    "ask.lycee": "Lycées à {name}",
    "ask.maternelle": "Écoles maternelles à {name}",
    "ask.college.code": "Collèges dans le {name}",
    "ask.lycee.code": "Lycées dans le {name}",
    "ask.maternelle.code": "Écoles maternelles dans le {name}",
    data: "Données",
  },
  en: {
    title: "French education directory",
    postcode: "Postcode {code}",
    all: "{n} establishments in the directory",
    all1: "1 establishment in the directory",
    sample: "Demo sample: made-up schools, not the real directory.",
    "bucket.ecole": "Primary schools",
    "bucket.college": "Collèges",
    "bucket.lycee": "Lycées",
    "bucket.other": "Others",
    split: "{pub} public · {priv} private",
    "split.f": "{pub} public · {priv} private",
    "kind.": "Every establishment",
    "kind.ecole": "Nursery and primary schools",
    "kind.maternelle": "Nursery schools",
    "kind.elementaire": "Elementary schools",
    "kind.college": "Collèges (middle schools)",
    "kind.lycee": "Lycées (high schools)",
    "sector.public": "public sector",
    "sector.prive": "private sector",
    results: "{n} results, in name order",
    results1: "1 result",
    none: "No result in the directory for this request.",
    public: "Public",
    prive: "Private",
    pupils: "{n} pupils",
    phone: "Tel. {phone}",
    web: "Website",
    onisep: "Onisep page",
    others: "Show the {n} others",
    others1: "Show 1 other",
    more: "{n} more establishments are in the directory.",
    more1: "1 more establishment is in the directory.",
    row: "{name} ({nature})",
    note: "An official directory, not a ranking or an opinion. It does not say which school an address depends on (catchment areas).",
    directory: "Open the directory",
    copy: "Copy the result",
    copied: "Result copied",
    asof: "read on {date}",
    "ask.college": "Middle schools in {name}",
    "ask.lycee": "High schools in {name}",
    "ask.maternelle": "Nursery schools in {name}",
    "ask.college.code": "Middle schools in {name}",
    "ask.lycee.code": "High schools in {name}",
    "ask.maternelle.code": "Nursery schools in {name}",
    data: "Data",
  },
};

const st = (key, vars = {}) =>
  String(SCHOOLS_STRINGS[lang()][key] ?? SCHOOLS_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const num = (n) => new Intl.NumberFormat(locale(), { maximumFractionDigits: 0 }).format(n);
const BUCKETS = ["ecole", "college", "lycee", "other"];
const KINDS = ["", "ecole", "maternelle", "elementaire", "college", "lycee"];

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** « Roubaix », or « Code postal 59100 ». */
export function placeTitle(w) {
  const p = w?.place || {};
  return p.kind === "postcode" ? st("postcode", { code: p.postcode || p.label || "" }) : String(p.label || "");
}

const counts = (w) =>
  BUCKETS.map((k) => (Array.isArray(w?.counts) ? w.counts : []).find((c) => c?.key === k)).filter(
    (c) => c && Number.isFinite(c.n) && c.n > 0,
  );

/** « 62 publiques · 16 privées » (nothing for « Autres »: administrative services have no sector worth a line). */
export function splitLine(c) {
  if (!c || c.key === "other" || !(Number(c.public) + Number(c.private) > 0)) return "";
  return st(c.key === "ecole" ? "split.f" : "split", { pub: num(c.public || 0), priv: num(c.private || 0) });
}

/** What was asked: « Collèges, secteur public ». */
export function askedLine(w) {
  const kind = KINDS.includes(w?.filter?.kind) ? w.filter.kind : "";
  const sector = w?.filter?.sector === "public" || w?.filter?.sector === "prive" ? w.filter.sector : "";
  return [st(`kind.${kind}`), sector && st(`sector.${sector}`)].filter(Boolean).join(", ");
}

const schools = (w) => (Array.isArray(w?.schools) ? w.schools : []).filter((s) => s && s.name).slice(0, 24);

export function moreLine(w) {
  const more = (Number(w?.total) || 0) - schools(w).length;
  return more > 0 ? st(more === 1 ? "more1" : "more", { n: num(more) }) : "";
}

const sectorText = (s) => (s.sector === "public" ? st("public") : s.sector === "prive" ? st("prive") : "");
const kindLine = (s) => [s.nature, [sectorText(s), s.contract].filter(Boolean).join(", "), s.state].filter(Boolean).join(" · ");
const addressLine = (s) => [s.address, [s.postcode, s.city].filter(Boolean).join(" ")].filter(Boolean).join(", ");

export function schoolsAsks(w) {
  const p = w?.place || {};
  const name = p.kind === "postcode" ? p.postcode || p.label : p.label;
  if (!name) return [];
  const have = new Set(counts(w).map((c) => c.key));
  const suffix = p.kind === "postcode" ? ".code" : "";
  const out = [];
  if (have.has("college") && w.filter?.kind !== "college") out.push(st(`ask.college${suffix}`, { name }));
  if (have.has("lycee") && w.filter?.kind !== "lycee") out.push(st(`ask.lycee${suffix}`, { name }));
  if (have.has("ecole") && w.filter?.kind !== "maternelle") out.push(st(`ask.maternelle${suffix}`, { name }));
  return out.slice(0, 2);
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function schoolsText(w, markdown = false) {
  if (!w || w.type !== "schools" || !w.place) return "";
  const sep = lang() === "en" ? ": " : " : ";
  const lines = [`${st("title")} — ${placeTitle(w)}`];
  if (w.sample) lines.push(st("sample"));
  lines.push(
    counts(w)
      .map((c) => `${st(`bucket.${c.key}`)}${sep}${num(c.n)}${splitLine(c) ? ` (${splitLine(c)})` : ""}`)
      .join(" ; "),
  );
  const list = schools(w);
  lines.push(`${askedLine(w)}${sep}${list.length ? st(w.total === 1 ? "results1" : "results", { n: num(w.total) }) : st("none")}`);
  for (const s of list) {
    const bits = [s.name, kindLine(s), addressLine(s), s.phone && st("phone", { phone: s.phone })];
    if (s.web) bits.push(markdown && safeUrl(s.web) ? `[${st("web")}](${s.web})` : s.web);
    lines.push(`- ${bits.filter(Boolean).join(" — ")}`);
  }
  const more = moreLine(w);
  if (more) lines.push(more);
  lines.push(st("note"));
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${st("data")}${sep}${[src, st("asof", { date: fmtDay(w.asof) })].join(" · ")}`);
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

function row(s) {
  const contact = [
    s.phone && h("span", { class: "num", text: st("phone", { phone: s.phone }) }),
    safeUrl(s.web || "") && ext(s.web, st("web")),
    safeUrl(s.onisep || "") && ext(s.onisep, st("onisep")),
    Number.isFinite(s.pupils) && s.pupils > 0 && h("span", { class: "num", text: st("pupils", { n: num(s.pupils) }) }),
  ].filter(Boolean);
  return h(
    "li",
    { class: "sch-row", "data-uai": s.uai || "", "data-sector": s.sector || "" },
    h("p", { class: "sch-name", text: s.name }),
    kindLine(s) && h("p", { class: "sch-kind muted", text: kindLine(s) }),
    addressLine(s) && h("p", { class: "sch-address", text: addressLine(s) }),
    contact.length > 0 && h("p", { class: "sch-contact muted" }, contact.map((c) => h("span", { class: "sch-item" }, c))),
  );
}

const tile = (c) =>
  h(
    "div",
    { class: "sch-tile", "data-bucket": c.key },
    h("dt", { class: "sch-tile-label muted", text: st(`bucket.${c.key}`) }),
    h("dd", { class: "sch-tile-value" }, h("span", { class: "sch-big num", text: num(c.n) })),
    splitLine(c) && h("dd", { class: "sch-tile-note muted num", text: splitLine(c) }),
  );

export function renderSchools(w) {
  if (!w || w.type !== "schools" || !w.place) return null;
  const id = `w-sch-${Math.random().toString(36).slice(2, 8)}`;
  const list = schools(w);
  const tiles = counts(w);
  const all = Number(w.all) || 0;
  const rest = list.slice(FIRST);
  const more = moreLine(w);
  return h(
    "section",
    { class: "widget widget-schools od-card", "aria-labelledby": id, "data-widget": "schools", "data-kind": w.filter?.kind || "" },
    h("h3", { class: "eyebrow widget-title", text: st("title") }),
    h(
      "div",
      { class: "sch-head" },
      h("h4", { class: "sch-place", id, text: placeTitle(w) }),
      all > 0 && h("p", { class: "sch-meta muted num", text: st(all === 1 ? "all1" : "all", { n: num(all) }) }),
    ),
    w.sample && h("p", { class: "sch-banner", role: "note" }, icon("info"), h("span", { text: st("sample") })),
    tiles.length > 0 && h("dl", { class: "sch-tiles", "data-n": String(tiles.length) }, tiles.map(tile)),
    h(
      "div",
      { class: "sch-block" },
      h(
        "h5",
        { class: "sch-label" },
        h("span", { class: "sch-asked", text: askedLine(w) }),
        list.length > 0 && h("span", { class: "muted num", text: ` · ${st(w.total === 1 ? "results1" : "results", { n: num(w.total) })}` }),
      ),
      list.length
        ? [
            h("ul", { class: "sch-list" }, list.slice(0, FIRST).map(row)),
            rest.length > 0 &&
              h(
                "details",
                { class: "sch-more" },
                h("summary", { class: "sch-more-sum", text: st(rest.length === 1 ? "others1" : "others", { n: num(rest.length) }) }),
                h("ul", { class: "sch-list" }, rest.map(row)),
              ),
            more && h("p", { class: "sch-rest muted", text: more }),
          ]
        : h("p", { class: "sch-none", role: "status" }, icon("info"), h("span", { text: st("none") })),
    ),
    h("p", { class: "widget-note", text: st("note") }),
    h(
      "p",
      { class: "place-actions sch-actions" },
      safeUrl(w.source?.url || "") && ext(w.source.url, st("directory"), "btn btn-outline btn-small sch-link"),
      button("btn-outline btn-small", "copy", st("copy"), () => copyText(schoolsText(w), st("copied"))),
    ),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${st("data")}${lang() === "en" ? ":" : " :"} ` }),
      ext(w.source?.url, w.source?.label || "data.education.gouv.fr"),
      w.license?.label && [" · ", ext(w.license.url, w.license.label)],
      fmtDay(w.asof) && h("span", { text: ` · ${st("asof", { date: fmtDay(w.asof) })}` }),
    ),
  );
}

export const SCHOOLS_RENDER = { schools: renderSchools };
