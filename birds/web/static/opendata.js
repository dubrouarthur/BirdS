// Open-data cards under an answer: holidays and working days, entity (Wikipedia + Wikidata), public tenders
// (BOAMP), scholarly works (OpenAlex, Crossref), communes and addresses (geo.api.gouv.fr, BAN), and the source
// line of a statistics chart. Data come only from the server's widgets (tool results, never model text).
// Built with h() only (text nodes, no innerHTML with data); every card shows « Données : … » with the licence.
import { button, copyText, download, h, icon, state } from "./core.js";
import { buildIcsCalendar, icsName } from "./ics.js";
import { safeUrl } from "./markdown.js";

export const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
export const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");
const nf = (o) => new Intl.NumberFormat(locale(), o);
const IMG_SRC = /^\/api\/img\?u=[^"'\s<>]+$/;
const MAP_SRC =
  /^(\/api\/map\?t=[A-Za-z0-9_\-.]+|\/static\/demo\/[0-9a-f]{16}\.webp)$/;

export const OPENDATA_STRINGS = {
  fr: {
    data: "Données",
    "cal.title": "Calendrier",
    "cal.workdays": "jours ouvrés",
    "cal.workable": "jours ouvrables",
    "cal.holidays": "jours fériés",
    "cal.workdays.hint": "lundi-vendredi, fériés exclus",
    "cal.workable.hint": "lundi-samedi, fériés exclus",
    "cal.year": "Jours fériés {year}",
    "cal.regional": "régional",
    "cal.regional.note":
      "Les jours marqués « régional » ne sont fériés que dans une partie du pays : ils ne sont pas retirés du décompte.",
    "cal.holiday": "Férié",
    "cal.weekend": "Week-end",
    "cal.workday": "Jour ouvré",
    "cal.deadline": "{n} jours ouvrés après le {start}",
    "cal.range": "Du {start} au {end} inclus",
    "cal.range.days": "{n} jours calendaires",
    "cal.range.weekend": "{n} de week-end",
    "cal.range.off": "{n} fériés en semaine",
    "cal.range.off1": "1 férié en semaine",
    "cal.range.copy": "Copier le décompte",
    "cal.legend.bounds": "début et fin",
    "ask.work.deadline": "J+{n} ouvrés à partir du {start}",
    "cal.skipped": "Fériés sautés",
    "cal.none": "Aucun jour férié sur la période",
    "cal.copy": "Copier la date",
    "cal.ics": "Ajouter à l'agenda (.ics)",
    "cal.ics.hint": "Fichier créé dans votre navigateur, rien n'est envoyé.",
    "cal.ics.source": "Source : {source} ({license})",
    "cal.ics.resume": "Reprise des cours le {d}.",
    "cal.legend.holiday": "férié",
    "cal.legend.target": "date cherchée",
    "ent.title": "Fiche",
    "ent.more": "Lire sur Wikipédia",
    "ent.extract": "Extrait de Wikipédia",
    "ent.facts": "Données Wikidata",
    "ent.own.title": "Fiche officielle",
    "ent.own.more": "Lire la page presse de Bird Models",
    "ent.own.source": "Source :",
    "ent.own.date": "à jour du {date}",
    "ent.fixed": "Orthographe corrigée (demandé : « {asked} »)",
    "ask.own.can": "Que sait faire Bird ?",
    "ask.own.install": "Où peut-on installer Bird ?",
    "ask.own.news": "Actualités récentes sur Bird Models",
    "ent.image": "Image",
    "ten.title": "Appels d'offres publics",
    "ten.count": "{n} avis publiés depuis le {since}",
    "ten.count1": "1 avis publié depuis le {since}",
    "ten.none":
      "Aucun avis publié depuis le {since}. Élargissez la période ou les mots-clés.",
    "ten.deadline": "Réponse avant le {date}",
    "ten.closed": "Clôturé",
    "ten.left": "J-{n}",
    "ten.today": "Dernier jour",
    "ten.published": "Publié le {date}",
    "ten.open": "Voir l'avis",
    "pap.title": "Publications",
    "pap.count": "{n} résultats",
    "pap.cited": "Les plus citées parmi les {n} plus pertinentes",
    "pap.recent": "Publiées depuis 3 ans",
    "pap.cites": "{n} citations",
    "pap.cites1": "1 citation",
    "pap.oa": "Accès ouvert",
    "pap.doi.ok": "DOI vérifié",
    "pap.doi.ko": "DOI introuvable",
    "pap.doi.ko.note":
      "Crossref ne connaît pas ce DOI : il n'existe pas ou il est mal recopié.",
    "pap.none": "Aucune publication trouvée.",
    "com.title": "Commune",
    "com.homonyms": "{n} communes portent ce nom",
    "com.address": "Adresse normalisée",
    "com.insee": "Code INSEE",
    "com.cp": "Code postal",
    "com.cps": "Codes postaux",
    "com.pop": "Population",
    "com.dept": "Département",
    "com.region": "Région",
    "com.surface": "Superficie",
    "com.score": "Correspondance {s} %",
    "com.weak": "Correspondance faible : à vérifier",
    "com.copy": "Copier l'adresse",
    "com.inh": "{n} hab.",
    "map.alt": "Carte de {name}",
    "chart.data": "Données : {label}",
    next: "Pour continuer",
    "ask.hol.year": "Jours fériés {year}{zone}",
    "ask.work.month": "Combien de jours ouvrés en {month} ?",
    "sch.title": "Vacances scolaires",
    "sch.next": "Prochaines vacances scolaires",
    "sch.year": "Vacances scolaires {year}",
    "sch.now": "En cours",
    "sch.soon": "Dans {n} jours",
    "sch.tomorrow": "Demain",
    "sch.past": "Passées",
    "sch.from": "À partir du {d}",
    "sch.range": "{a} → {b}",
    "sch.resume": "Reprise des cours {d}",
    "sch.leave": "{n} j. ouvrés",
    "sch.leave1": "1 j. ouvré",
    "sch.leave.hint": "{n} jours ouvrés, soit les jours de congés à poser",
    "sch.month.leave": "pendant les vacances",
    "sch.month.leave.hint": "jours de congés à poser ce mois-ci",
    "sch.day.in": "Vacances scolaires",
    "sch.day.out": "Période de classe",
    "sch.legend": "vacances scolaires",
    "sch.note":
      "Jours ouvrés : du lundi au vendredi, jours fériés exclus — les jours de congés à poser pour couvrir les vacances.",
    "sch.holidays": "jours fériés",
    "ask.sch.year": "Vacances scolaires {sy} {zone}",
    "ask.sch.compare": "{full} {year}, zones A, B et C",
    "ask.sch.next": "Prochaines vacances scolaires {zone}",
    "ask.ent.map": "Où se trouve {name} ?",
    "ask.ent.company": "Fiche entreprise {name}",
    "ask.ent.gdp": "PIB : {name}, depuis 2010",
    "ask.ent.news": "Actualités récentes sur {name}",
    "chip.ent.news": "Actualités : {name}",
    "ask.ent.photos": "Montre-moi des photos {de}{name}",
    "chip.ent.photos": "Photos : {name}",
    "ask.ten.week": "Appels d'offres {query} publiés cette semaine",
    "ask.ten.today": "Appels d'offres {query} publiés aujourd'hui",
    "ask.ten.france": "Appels d'offres {query} dans toute la France",
    "ask.pap.cited": "Articles les plus cités sur {query}",
    "ask.pap.recent": "Publications récentes sur {query}",
    "chip.ten.week": "Publiés cette semaine",
    "chip.ten.today": "Publiés aujourd'hui",
    "chip.ten.france": "Dans toute la France",
    "chip.pap.cited": "Les plus cités",
    "chip.pap.recent": "Les plus récents",
    "ask.com.pop": "Évolution de la population de {name}",
    "ask.com.weather": "Météo à {name} demain",
    "ask.com.near": "Restaurants près du {address}",
    "chart.updated": "mise à jour {date}",
  },
  en: {
    data: "Data",
    "cal.title": "Calendar",
    "cal.workdays": "working days",
    "cal.workable": "working days incl. Saturdays",
    "cal.holidays": "public holidays",
    "cal.workdays.hint": "Monday to Friday, holidays excluded",
    "cal.workable.hint": "Monday to Saturday, holidays excluded",
    "cal.year": "Public holidays {year}",
    "cal.regional": "regional",
    "cal.regional.note":
      "Days marked “regional” are holidays in part of the country only: they stay in the count.",
    "cal.holiday": "Holiday",
    "cal.weekend": "Weekend",
    "cal.workday": "Working day",
    "cal.deadline": "{n} working days after {start}",
    "cal.range": "From {start} to {end}, both included",
    "cal.range.days": "{n} calendar days",
    "cal.range.weekend": "{n} weekend days",
    "cal.range.off": "{n} weekday holidays",
    "cal.range.off1": "1 weekday holiday",
    "cal.range.copy": "Copy the count",
    "cal.legend.bounds": "first and last day",
    "ask.work.deadline": "{n} working days from {start}",
    "cal.skipped": "Holidays skipped",
    "cal.none": "No public holiday in between",
    "cal.copy": "Copy the date",
    "cal.ics": "Add to calendar (.ics)",
    "cal.ics.hint": "File made in your browser, nothing is sent.",
    "cal.ics.source": "Source: {source} ({license})",
    "cal.ics.resume": "Classes resume on {d}.",
    "cal.legend.holiday": "holiday",
    "cal.legend.target": "date asked",
    "ent.title": "Entry",
    "ent.more": "Read on Wikipedia",
    "ent.extract": "From Wikipedia",
    "ent.facts": "Wikidata facts",
    "ent.own.title": "Official card",
    "ent.own.more": "Read Bird Models' press page",
    "ent.own.source": "Source:",
    "ent.own.date": "as of {date}",
    "ent.fixed": "Spelling corrected (asked: “{asked}”)",
    "ask.own.can": "What can Bird do?",
    "ask.own.install": "Where can Bird be installed?",
    "ask.own.news": "Recent news about Bird Models",
    "ent.image": "Image",
    "ten.title": "Public tenders",
    "ten.count": "{n} notices published since {since}",
    "ten.count1": "1 notice published since {since}",
    "ten.none":
      "No notice published since {since}. Widen the period or the keywords.",
    "ten.deadline": "Reply by {date}",
    "ten.closed": "Closed",
    "ten.left": "{n} days left",
    "ten.today": "Last day",
    "ten.published": "Published {date}",
    "ten.open": "Open the notice",
    "pap.title": "Scholarly works",
    "pap.count": "{n} results",
    "pap.cited": "Most cited of the {n} most relevant",
    "pap.recent": "Published in the last 3 years",
    "pap.cites": "{n} citations",
    "pap.cites1": "1 citation",
    "pap.oa": "Open access",
    "pap.doi.ok": "DOI checked",
    "pap.doi.ko": "DOI not found",
    "pap.doi.ko.note":
      "Crossref does not know this DOI: it does not exist or is mistyped.",
    "pap.none": "No work found.",
    "com.title": "Commune",
    "com.homonyms": "{n} communes have this name",
    "com.address": "Normalised address",
    "com.insee": "INSEE code",
    "com.cp": "Postcode",
    "com.cps": "Postcodes",
    "com.pop": "Population",
    "com.dept": "Department",
    "com.region": "Region",
    "com.surface": "Area",
    "com.score": "{s}% match",
    "com.weak": "Weak match: check it",
    "com.copy": "Copy the address",
    "com.inh": "{n}",
    "map.alt": "Map of {name}",
    "chart.data": "Data: {label}",
    next: "Next steps",
    "ask.hol.year": "Public holidays {year}{zone}",
    "ask.work.month": "How many working days in {month}?",
    "sch.title": "School holidays",
    "sch.next": "Next school holidays",
    "sch.year": "School holidays {year}",
    "sch.now": "Under way",
    "sch.soon": "In {n} days",
    "sch.tomorrow": "Tomorrow",
    "sch.past": "Over",
    "sch.from": "From {d}",
    "sch.range": "{a} → {b}",
    "sch.resume": "Classes resume {d}",
    "sch.leave": "{n} working days",
    "sch.leave1": "1 working day",
    "sch.leave.hint": "{n} working days, the days of leave to take",
    "sch.month.leave": "during the holidays",
    "sch.month.leave.hint": "days of leave to take this month",
    "sch.day.in": "School holidays",
    "sch.day.out": "School day period",
    "sch.legend": "school holidays",
    "sch.note":
      "Working days: Monday to Friday, public holidays excluded — the days of leave that cover the holidays.",
    "sch.holidays": "public holidays",
    "ask.sch.year": "School holidays {sy} {zone}",
    "ask.sch.compare": "{full} {year}, zones A, B and C",
    "ask.sch.next": "Next school holidays {zone}",
    "ask.ent.map": "Where is {name}?",
    "ask.ent.company": "Look up the company {name}",
    "ask.ent.gdp": "GDP of {name} since 2010",
    "ask.ent.news": "Recent news about {name}",
    "chip.ent.news": "News: {name}",
    "ask.ent.photos": "Show me pictures of {de}{name}",
    "chip.ent.photos": "Pictures: {name}",
    "ask.ten.week": "Public tenders for {query} published this week",
    "ask.ten.today": "Public tenders for {query} published today",
    "ask.ten.france": "Public tenders for {query} across France",
    "ask.pap.cited": "Most cited papers on {query}",
    "ask.pap.recent": "Recent papers on {query}",
    "chip.ten.week": "Published this week",
    "chip.ten.today": "Published today",
    "chip.ten.france": "Across France",
    "chip.pap.cited": "Most cited",
    "chip.pap.recent": "Most recent",
    "ask.com.pop": "Population of {name} since 1968",
    "ask.com.weather": "Weather in {name} tomorrow",
    "ask.com.near": "Restaurants near {address}",
    "chart.updated": "updated {date}",
  },
};

export function tt(key, vars) {
  let s = OPENDATA_STRINGS[lang()][key] ?? OPENDATA_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {}))
    s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

// The data cards show the day as published, without the calendar grid’s French ordinal.
export function cardDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

export const cardText = (strings) => (key, vars = {}) =>
  String(strings[lang()][key] ?? strings.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

export const ext = (href, label, cls = "widget-link") => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        {
          class: cls,
          href: url,
          target: "_blank",
          rel: "noopener noreferrer",
          referrerpolicy: "no-referrer",
        },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { text: label });
};

function section(type, title, ...body) {
  const id = `w-${type}-${Math.random().toString(36).slice(2, 8)}`;
  return h(
    "section",
    {
      class: `widget widget-${type} od-card`,
      "aria-labelledby": id,
      "data-widget": type,
    },
    h("h3", { class: "eyebrow widget-title", id, text: title }),
    ...body,
  );
}

/** « Données : <source> · <licence> », both linked; extra parts after. */
function dataFooter(w, ...extra) {
  return h(
    "footer",
    { class: "widget-source od-source" },
    h("span", {
      text: `${tt("data")} : `.replace(" :", lang() === "en" ? ":" : " :"),
    }),
    ext(w.source?.url, w.source?.label || ""),
    w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    ...extra.filter(Boolean).map((x) => [" · ", x]),
  );
}

/** The 2 or 3 next asks of an open-data card, built from its own fields (tool results), never from the model's
 * text. They are drawn in the shared chip row under the answer (followups.js, through widgets.widgetAsks), not in
 * the card: one anatomy for every card (title, key figure, body, actions, then the source line last). */
export function opendataAsks(w) {
  if (!w || typeof w !== "object") return [];
  let asks = [];
  if (w.type === "calendar") asks = w.school ? schoolAsks(w) : calendarAsks(w);
  else if (w.type === "entity") asks = entityAsks(w);
  // the search's own words are long: the chip says only what changes (« Publiés cette semaine »), the ask is whole
  const ask = (key, on = true) => on && { label: tt(`chip.${key}`), prompt: tt(`ask.${key}`, { query: w.query }) };
  if (w.type === "tenders" && w.query)
    return [ask("ten.week", Number(w.days) > 7), ask("ten.today", Number(w.days) > 1), ask("ten.france", !!w.where)]
      .filter(Boolean).slice(0, 3);
  if (w.type === "papers" && w.mode !== "doi" && w.query)
    return [ask("pap.cited", w.order !== "cited"), ask("pap.recent", w.order !== "recent")].filter(Boolean);
  if (w.type === "commune") {
    const rows = (w.communes || []).filter(Boolean);
    const a = w.address;
    if (w.mode === "address" && a) {
      if (a.line1)
        asks = [
          tt("ask.com.near", { address: `${a.line1} ${a.line2 || ""}`.trim() }),
          rows[0]?.name && tt("ask.com.weather", { name: rows[0].name }),
        ];
    } else if (w.mode !== "homonyms" && rows[0])
      asks = [tt("ask.com.pop", { name: rows[0].name }), tt("ask.com.weather", { name: rows[0].name })];
  }
  return [...new Set(asks.filter(Boolean))].slice(0, 3);
}

const monthName = (y, m) =>
  new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString(locale(), {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });

/** The entity card's next asks, on the name the user asked for (« Unesco », not the article's long title). */
export function entityAsks(w) {
  // Bird's own card (about_bird): what Bird does and where it runs, then the web for the news
  if (w.first_party)
    return [tt("ask.own.can"), tt("ask.own.install"), tt("ask.own.news")];
  const name = String(w.name || w.title || "").trim();
  if (!name || name.length > 60) return [];
  return [
    w.kind === "company" && tt("ask.ent.company", { name }),
    w.kind === "country" && tt("ask.ent.gdp", { name }),
    w.kind === "city" && tt("ask.ent.map", { name }),
    // the chip names the subject without an article (« Photos : Unesco », never « photos de Unesco »); the request
    // sent is a sentence the router reads, elided before a vowel (« des photos d'Amsterdam »)
    (w.kind === "city" || w.kind === "other") && {
      label: tt("chip.ent.photos", { name }),
      prompt: tt("ask.ent.photos", { name, de: lang() === "en" ? "" : /^[aeiouyhàâéèêëîïôöûü]/i.test(name) ? "d'" : "de " }),
    },
    { label: tt("chip.ent.news", { name }), prompt: tt("ask.ent.news", { name }) },
  ].filter(Boolean);
}

export function calendarAsks(w) {
  const zone =
    w.zone?.code && !/^metropole$/.test(w.zone.code) && w.zone.label
      ? ` ${lang() === "en" ? "in" : "—"} ${w.zone.label}`.replace(" — ", " ")
      : "";
  const y = Number(w.year) || new Date().getFullYear();
  if (w.mode === "year") {
    const first = (w.holidays || [])[0];
    const m = first ? Number(String(first.d).slice(5, 7)) : 5;
    return [
      tt("ask.hol.year", { year: y + 1, zone }),
      tt("ask.work.month", { month: monthName(y, m) }),
    ];
  }
  const m = Number(w.month) || 1;
  if (w.mode === "range" && w.range)
    return [
      tt("ask.work.deadline", { n: 30, start: fmtDay(w.range.start) }),
      tt("ask.work.month", { month: monthName(y, m) }),
      tt("ask.hol.year", { year: y, zone }),
    ];
  const [ny, nm] = m === 12 ? [y + 1, 1] : [y, m + 1];
  return [
    tt("ask.hol.year", { year: y, zone }),
    tt("ask.work.month", {
      month: monthName(w.mode === "month" ? ny : y, w.mode === "month" ? nm : m),
    }),
  ];
}

const iso = (s) =>
  /^\d{4}-\d{2}-\d{2}/.test(String(s || "")) ? String(s).slice(0, 10) : "";
/** A day in the reader's language; in French the first of a month is « 1er » (« ven. 1er janv. », « 1er mai »), as
 * the answer writes it (audit 4: the list said « ven. 1 janv. » beside « 1er janvier » in the text). */
export function fmtDay(d, opts = { day: "numeric", month: "long", year: "numeric" }) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(d || ""));
  if (!m) return "";
  const f = new Intl.DateTimeFormat(locale(), { timeZone: "UTC", ...opts });
  const at = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  if (!/^fr/i.test(locale()) || +m[3] !== 1 || !opts.day) return f.format(at);
  return f
    .formatToParts(at)
    .map((x) => (x.type === "day" ? `${x.value}er` : x.value))
    .join("");
}
const fmtInt = (n) => nf({ maximumFractionDigits: 0 }).format(n);

// ------------------------------------------------------------------ calendar

/** The weeks of a month (Monday first): [[{d: 'YYYY-MM-DD', day, wd} | null, ...7], ...]. */
export function monthWeeks(year, month) {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const lead = (first.getUTCDay() + 6) % 7;
  const cells = Array(lead).fill(null);
  for (let d = 1; d <= days; d++) {
    const wd = (lead + d - 1) % 7;
    cells.push({
      d: `${year}-${String(month).padStart(2, "0")}-${String(d).padStart(2, "0")}`,
      day: d,
      wd,
    });
  }
  while (cells.length % 7) cells.push(null);
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

function monthGrid(year, month, holidays, marks = {}, school = null) {
  const byDay = Object.fromEntries((holidays || []).map((x) => [x.d, x]));
  const off = school ? schoolDays(school) : {};
  const multi = (school?.zones || []).length > 1;
  const dow = [...Array(7)].map((_, i) =>
    new Date(Date.UTC(2024, 0, 1 + i)).toLocaleDateString(locale(), {
      weekday: "narrow",
      timeZone: "UTC",
    }),
  );
  const dowLong = [...Array(7)].map((_, i) =>
    new Date(Date.UTC(2024, 0, 1 + i)).toLocaleDateString(locale(), {
      weekday: "long",
      timeZone: "UTC",
    }),
  );
  const title = new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString(
    locale(),
    {
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    },
  );
  return h(
    "table",
    { class: "od-month" },
    h("caption", { class: "od-month-cap", text: title }),
    h(
      "thead",
      null,
      h(
        "tr",
        null,
        dow.map((d, i) => h("th", { scope: "col", abbr: dowLong[i], text: d })),
      ),
    ),
    h(
      "tbody",
      null,
      monthWeeks(year, month).map((week) =>
        h(
          "tr",
          null,
          week.map((c) => {
            if (!c) return h("td", { class: "od-day is-empty" });
            const hol = byDay[c.d];
            const cls = ["od-day"];
            if (c.wd >= 5) cls.push("is-weekend");
            if (hol) cls.push(hol.regional ? "is-regional" : "is-holiday");
            if (marks[c.d]) cls.push(marks[c.d]);
            const sch = off[c.d];
            if (sch) cls.push("is-school");
            const label = `${fmtDay(c.d, { weekday: "long", day: "numeric", month: "long" })}${hol ? ` — ${hol.name}` : ""}${sch ? ` — ${sch.names.join(", ")}` : ""}`;
            return h(
              "td",
              { class: cls.join(" "), title: hol ? hol.name : null },
              h("span", {
                class: "od-day-n num",
                "aria-hidden": "true",
                text: String(c.day),
              }),
              sch &&
                multi &&
                h("span", {
                  class: "od-day-z",
                  "aria-hidden": "true",
                  text: sch.zones.join(""),
                }),
              h("span", { class: "sr-only", text: label }),
            );
          }),
        ),
      ),
    ),
  );
}

function holidayList(w) {
  const rows = w.holidays || [];
  if (!rows.length) return null;
  return h(
    "ul",
    { class: "od-hol-list" },
    rows.map((x) =>
      h(
        "li",
        { class: x.regional ? "is-regional" : "" },
        h("span", {
          class: "od-hol-date num",
          text: fmtDay(x.d, {
            weekday: "short",
            day: "numeric",
            month: "short",
          }),
        }),
        h(
          "span",
          { class: "od-hol-name" },
          x.name,
          x.alt && h("span", { class: "muted", text: ` · ${x.alt}` }),
        ),
        x.regional && h("span", { class: "tag", text: tt("cal.regional") }),
      ),
    ),
  );
}

function kpis(c) {
  if (!c) return null;
  const tile = (n, label, hint) =>
    h(
      "div",
      { class: "kpi" },
      h("span", { class: "kpi-label", text: label }),
      h("span", { class: "kpi-value num", text: fmtInt(n) }),
      hint && h("span", { class: "od-kpi-hint muted", text: hint }),
    );
  return h(
    "div",
    { class: "kpi-row od-kpis" },
    tile(c.workdays, tt("cal.workdays"), tt("cal.workdays.hint")),
    tile(c.workable, tt("cal.workable"), tt("cal.workable.hint")),
  );
}

function legend(withTarget, label = "cal.legend.target") {
  return h(
    "p",
    { class: "od-legend muted", "aria-hidden": "true" },
    h("span", { class: "od-swatch is-holiday" }),
    tt("cal.legend.holiday"),
    withTarget && [h("span", { class: "od-swatch is-target" }), tt(label)],
  );
}

/** The months a range covers (at most two are drawn) and, for their grids, the days outside it. */
export function rangeMonths(start, end) {
  const a = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(start || ""));
  const b = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(end || ""));
  if (!a || !b || start > end) return { months: [], marks: {} };
  const span = (+b[1] - +a[1]) * 12 + (+b[2] - +a[2]);
  if (span > 1) return { months: [], marks: {} };
  const months = [[+a[1], +a[2]]];
  if (span === 1) months.push([+b[1], +b[2]]);
  const marks = {};
  for (const [y, m] of months) {
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
    for (let d = 1; d <= last; d++) {
      const k = `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      if (k < start || k > end) marks[k] = "is-out";
    }
  }
  marks[start] = "is-target";
  marks[end] = "is-target";
  return { months, marks };
}

/** « 46 jours calendaires · 14 de week-end · 1 férié en semaine »: where the days of a range went. */
export function rangeSplit(c) {
  if (!c) return "";
  const off = Number(c.holidays_weekday) || 0;
  return [
    tt("cal.range.days", { n: fmtInt(c.days) }),
    tt("cal.range.weekend", { n: fmtInt(c.weekend) }),
    off === 1 ? tt("cal.range.off1") : tt("cal.range.off", { n: off }),
  ].join(" · ");
}

// ------------------------------------------------------------------ school holidays (work_calendar « school »)

const zoneShort = (code) => (/^[ABC]$/.test(code) ? code : "");
const zoneName = (w, code) =>
  (w.school?.zones || []).find((z) => z.code === code)?.label || code;

/** {iso day: {zones: ["A"], names: ["Vacances d'Hiver (Zone A)"]}} for the days without class of the periods. */
function schoolDays(s) {
  const out = {};
  for (const p of s.periods || []) {
    const a = iso(p.start);
    const b = iso(p.last);
    if (!a || !b) continue;
    const d = new Date(`${a}T00:00:00Z`);
    for (let i = 0; i < 400 && d.toISOString().slice(0, 10) <= b; i++) {
      const k = d.toISOString().slice(0, 10);
      const zs = p.zones || [p.zone];
      const cur = (out[k] = out[k] || { zones: [], names: [] });
      for (const z of zs) if (!cur.zones.includes(zoneShort(z) || z)) cur.zones.push(zoneShort(z) || z);
      cur.names.push(
        (s.zones || []).length > 1
          ? `${p.name} (${zs.map((z) => (s.zones.find((x) => x.code === z) || {}).label || z).join(", ")})`
          : p.name,
      );
      d.setUTCDate(d.getUTCDate() + 1);
    }
  }
  return out;
}

const daysBetween = (a, b) =>
  Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);

function schoolStatus(p, today) {
  if (p.status === "current") return [tt("sch.now"), "pill-active"];
  if (p.status === "past") return [tt("sch.past"), "od-pill-we"];
  const n = daysBetween(today, p.start);
  if (n === 1) return [tt("sch.tomorrow"), "od-pill-soon"];
  return n > 0 && n <= 60 ? [tt("sch.soon", { n }), "od-pill-soon"] : null;
}

function schoolList(w) {
  const s = w.school || {};
  const multi = (s.zones || []).length > 1;
  const today = s.today || "";
  const first = (s.periods || []).find((p) => p.status !== "past");
  const short = { weekday: "short", day: "numeric", month: "short" };
  const long = { weekday: "short", day: "numeric", month: "short", year: "numeric" };
  return h(
    "ul",
    { class: "od-sch-list" },
    (s.periods || []).map((p) => {
      const zs = p.zones || [p.zone];
      const sameYear = String(p.start).slice(0, 4) === String(p.last).slice(0, 4);
      const span = p.open
        ? tt("sch.from", { d: fmtDay(p.start, long) })
        : p.start === p.last
          ? fmtDay(p.start, long)
          : tt("sch.range", {
              a: fmtDay(p.start, sameYear ? short : long),
              b: fmtDay(p.last, long),
            });
      const st = p === first || p.status === "current" ? schoolStatus(p, today) : null;
      return h(
        "li",
        { class: `od-sch-item${p === first ? " is-next" : ""}${p.status === "past" ? " is-past" : ""}` },
        h(
          "div",
          { class: "od-sch-main" },
          h(
            "p",
            { class: "od-sch-name" },
            multi &&
              h(
                "span",
                { class: "od-sch-zones" },
                zs.map((z) =>
                  h("span", {
                    class: "od-zone",
                    title: zoneName(w, z),
                    "aria-label": zoneName(w, z),
                    text: zoneShort(z) || zoneName(w, z),
                  }),
                ),
              ),
            h("span", { text: p.name }),
            p.who && h("span", { class: "tag", text: p.who }),
            st && h("span", { class: `pill ${st[1]}`, text: st[0] }),
          ),
          h("p", { class: "od-sch-dates num", text: span }),
          p.resume &&
            h("p", {
              class: "od-sch-resume muted",
              text: tt("sch.resume", {
                d: fmtDay(p.resume, { weekday: "long", day: "numeric", month: "long" }),
              }),
            }),
        ),
        p.leave != null &&
          h("span", {
            class: "od-sch-leave num",
            title: tt("sch.leave.hint", { n: p.leave }),
            text: p.leave === 1 ? tt("sch.leave1") : tt("sch.leave", { n: p.leave }),
          }),
      );
    }),
  );
}

/** The school card's next asks, from its own fields: the whole school year, the three zones side by side, the
 * working days of the month of the next period. */
export function schoolAsks(w) {
  const s = w.school || {};
  const zones = s.zones || [];
  const one = zones.length === 1 ? zones[0] : null;
  const zl = s.academy || (one ? one.label : "");
  const first = (s.periods || []).find((p) => p.status !== "past") || (s.periods || [])[0];
  const sy = first?.year || (s.years || [])[0] || "";
  const asks = [];
  if (s.scope !== "schoolyear" && sy) asks.push(tt("ask.sch.year", { sy, zone: zl }).trim());
  else if (sy) {
    const a = Number(sy.slice(0, 4)) + 1;
    asks.push(tt("ask.sch.year", { sy: `${a}-${a + 1}`, zone: zl }).trim());
  }
  if (first && one && /^[ABC]$/.test(one.code))
    asks.push(tt("ask.sch.compare", { full: first.name, year: String(first.start).slice(0, 4) }));
  if (first && !first.open) {
    const y = Number(String(first.start).slice(0, 4));
    const m = Number(String(first.start).slice(5, 7));
    asks.push(tt("ask.work.month", { month: monthName(y, m) }));
  }
  if (s.scope !== "next" && asks.length < 3) asks.push(tt("ask.sch.next", { zone: zl }).trim());
  return asks.slice(0, 3);
}

function renderSchool(w) {
  const s = w.school || {};
  const head = (main, sub) =>
    h(
      "div",
      { class: "od-head" },
      h("p", { class: "od-main", text: main }),
      sub && h("p", { class: "muted od-sub", text: sub }),
    );
  const single = (s.zones || []).length === 1;
  let body = [];
  if (w.mode === "day" && w.day) {
    const d = w.day;
    const inside = d.school || [];
    const status = inside.length
      ? [tt("sch.day.in"), "od-pill-sch"]
      : d.wd >= 5
        ? [tt("cal.weekend"), "od-pill-we"]
        : [tt("sch.day.out"), "pill-active"];
    body = [
      head(
        fmtDay(d.d, { weekday: "long", day: "numeric", month: "long", year: "numeric" }),
        s.label,
      ),
      h(
        "p",
        { class: "od-chips" },
        h("span", { class: `pill ${status[1]}`, text: status[0] }),
        inside.map((x) =>
          h("span", {
            class: "od-hol-name",
            text: (s.zones || []).length > 1 ? `${zoneName(w, x.zone)} · ${x.name}` : x.name,
          }),
        ),
        d.holiday && h("span", { class: "pill od-pill-hol", text: d.holiday }),
      ),
      monthGrid(w.year, w.month, w.holidays, { [d.d]: "is-target" }, s),
      schoolLegend(true),
      schoolList(w),
    ];
  } else if (w.mode === "month") {
    const title = monthName(w.year, w.month);
    const c = w.counts;
    body = [
      head(title, s.label),
      c &&
        h(
          "div",
          { class: "kpi-row od-kpis" },
          kpiTile(c.workdays, tt("cal.workdays"), tt("cal.workdays.hint")),
          single && s.month_leave != null
            ? kpiTile(s.month_leave, tt("sch.month.leave"), tt("sch.month.leave.hint"))
            : kpiTile(c.workable, tt("cal.workable"), tt("cal.workable.hint")),
        ),
      monthGrid(w.year, w.month, w.holidays, {}, s),
      schoolLegend(false),
      schoolList(w),
    ];
  } else {
    const title =
      s.scope === "next" ? tt("sch.next") : tt("sch.year", { year: s.title || w.year });
    body = [head(title, s.label), schoolList(w)];
  }
  return section(
    "calendar",
    tt("sch.title"),
    ...body,
    h("p", { class: "widget-note", text: tt("sch.note") }),
    icsAction(w),
    dataFooter(
      w,
      w.source2?.url && [
        ext(w.source2.url, `${w.source2.label} (${tt("sch.holidays")})`),
        w.source2.license?.label && [" · ", ext(w.source2.license.url, w.source2.license.label)],
      ],
    ),
  );
}

function kpiTile(n, label, hint) {
  return h(
    "div",
    { class: "kpi" },
    h("span", { class: "kpi-label", text: label }),
    h("span", { class: "kpi-value num", text: fmtInt(n) }),
    hint && h("span", { class: "od-kpi-hint muted", text: hint }),
  );
}

function schoolLegend(withTarget) {
  return h(
    "p",
    { class: "od-legend muted", "aria-hidden": "true" },
    h("span", { class: "od-swatch is-school" }),
    tt("sch.legend"),
    h("span", { class: "od-swatch is-holiday" }),
    tt("cal.legend.holiday"),
    withTarget && [h("span", { class: "od-swatch is-target" }), tt("cal.legend.target")],
  );
}

/** The card's days as all-day events for an .ics file: the school periods (first to last day without class, the
 * zones in the title when several are shown) or the public holidays listed; the source goes in each description. */
export function calendarEvents(w) {
  const src = tt("cal.ics.source", {
    source: w?.source?.label || "",
    license: w?.license?.label || "",
  });
  if (w?.school) {
    const multi = (w.school.zones || []).length > 1;
    const label = w.school.academy || w.school.label || "";
    return (w.school.periods || [])
      .filter((p) => p && p.start)
      .map((p) => {
        const who = multi
          ? (p.zones || [p.zone]).map((z) => zoneName(w, z)).join(", ")
          : label;
        const resume = p.resume
          ? `${tt("cal.ics.resume", { d: fmtDay(p.resume, { weekday: "long", day: "numeric", month: "long", year: "numeric" }) })} `
          : "";
        return {
          title: who ? `${p.name} (${who})` : p.name,
          start: p.start,
          last: p.open ? p.start : p.last || p.start,
          description: `${resume}${src}`,
        };
      });
  }
  const zone = w?.zone?.label || "";
  return (w?.holidays || [])
    .filter((x) => x && x.d && x.name)
    .map((x) => ({
      title: zone && !w.zone?.fr ? `${x.name} (${zone})` : x.name,
      start: x.d,
      last: x.d,
      description: zone ? `${zone}. ${src}` : src,
    }));
}

function icsAction(w) {
  const events = calendarEvents(w);
  if (!events.length) return null;
  const name = w.school
    ? `${tt("sch.title")} ${w.school.label || ""}`.trim()
    : `${tt("cal.holidays")} ${w.zone?.label || ""}`.trim();
  return h(
    "p",
    { class: "place-actions od-ics" },
    button(
      "btn-outline btn-small",
      "download",
      tt("cal.ics"),
      () =>
        download(
          icsName(name, events[0].start),
          "text/calendar;charset=utf-8",
          buildIcsCalendar(events, { name }),
        ),
      { "data-act": "ics", title: tt("cal.ics.hint") },
    ),
  );
}

function renderCalendar(w) {
  if (w.school) return renderSchool(w);
  const zone = w.zone?.label || "";
  const hasRegional = (w.holidays || []).some((x) => x.regional);
  const head = (main, sub) =>
    h(
      "div",
      { class: "od-head" },
      h("p", { class: "od-main", text: main }),
      sub && h("p", { class: "muted od-sub", text: sub }),
    );
  let body = [];
  if (w.mode === "range" && w.range && w.counts) {
    const long = { weekday: "long", day: "numeric", month: "long", year: "numeric" };
    const title = tt("cal.range", {
      start: fmtDay(w.range.start, long),
      end: fmtDay(w.range.end, long),
    });
    const { months, marks } = rangeMonths(w.range.start, w.range.end);
    body = [
      head(title, zone),
      kpis(w.counts),
      h("p", { class: "muted od-range-split num", text: rangeSplit(w.counts) }),
      months.length
        ? h(
            "div",
            { class: "od-months" },
            months.map(([y, m]) => monthGrid(y, m, w.holidays, marks)),
          )
        : null,
      months.length ? legend(true, "cal.legend.bounds") : null,
      holidayList(w),
      !(w.holidays || []).length &&
        h("p", { class: "muted od-range-none", text: tt("cal.none") }),
      h(
        "p",
        { class: "place-actions" },
        button("btn-outline btn-small", "copy", tt("cal.range.copy"), () =>
          copyText(opendataText(w)),
        ),
      ),
    ];
  } else if (w.mode === "deadline" && w.deadline) {
    const dl = w.deadline;
    const end = fmtDay(dl.end, {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
    body = [
      head(
        end,
        `${tt("cal.deadline", { n: dl.days, start: fmtDay(dl.start) })} · ${zone}`,
      ),
      h(
        "p",
        { class: "od-chips" },
        (dl.skipped || []).length
          ? [
              h("span", {
                class: "muted",
                text: `${tt("cal.skipped")} : `.replace(
                  " :",
                  lang() === "en" ? ":" : " :",
                ),
              }),
              dl.skipped.map((s) =>
                h("span", {
                  class: "pill od-pill-hol",
                  text: `${s.name} (${fmtDay(s.d, { day: "numeric", month: "short" })})`,
                }),
              ),
            ]
          : h("span", { class: "muted", text: tt("cal.none") }),
      ),
      monthGrid(w.year, w.month, w.holidays, {
        [dl.end]: "is-target",
        [dl.start]: "is-start",
      }),
      legend(true),
      h(
        "p",
        { class: "place-actions" },
        button("btn-outline btn-small", "copy", tt("cal.copy"), () =>
          copyText(end),
        ),
      ),
    ];
  } else if (w.mode === "day" && w.day) {
    const d = w.day;
    const status = d.holiday
      ? [tt("cal.holiday"), "od-pill-hol"]
      : d.wd >= 5
        ? [tt("cal.weekend"), "od-pill-we"]
        : [tt("cal.workday"), "pill-active"];
    body = [
      head(
        fmtDay(d.d, {
          weekday: "long",
          day: "numeric",
          month: "long",
          year: "numeric",
        }),
        zone,
      ),
      h(
        "p",
        { class: "od-chips" },
        h("span", { class: `pill ${status[1]}`, text: status[0] }),
        d.holiday && h("span", { class: "od-hol-name", text: d.holiday }),
        d.regional && h("span", { class: "tag", text: tt("cal.regional") }),
      ),
      monthGrid(w.year, w.month, w.holidays, { [d.d]: "is-target" }),
      legend(true),
    ];
  } else if (w.mode === "month") {
    const title = new Date(Date.UTC(w.year, w.month - 1, 1)).toLocaleDateString(
      locale(),
      { month: "long", year: "numeric", timeZone: "UTC" },
    );
    body = [
      head(title, zone),
      kpis(w.counts),
      monthGrid(w.year, w.month, w.holidays),
      legend(false),
      holidayList(w),
    ];
  } else {
    body = [
      head(tt("cal.year", { year: w.year }), zone),
      kpis(w.counts),
      holidayList(w),
    ];
  }
  return section(
    "calendar",
    tt("cal.title"),
    ...body,
    hasRegional &&
      h("p", { class: "widget-note", text: tt("cal.regional.note") }),
    w.mode !== "deadline" && w.mode !== "day" && w.mode !== "range" && icsAction(w),
    dataFooter(w),
  );
}

// ------------------------------------------------------------------ entity

function renderEntity(w) {
  const img =
    w.image && IMG_SRC.test(String(w.image.src || "")) ? w.image : null;
  const pic =
    img &&
    h(
      "figure",
      { class: "od-ent-pic" },
      h("img", {
        src: img.src,
        alt: w.title || "",
        width: String(img.w || 160),
        height: String(img.h || 120),
        loading: "lazy",
        decoding: "async",
        referrerpolicy: "no-referrer",
      }),
    );
  const facts = (w.facts || []).filter((f) => f && f.value);
  const kv =
    facts.length > 0 &&
    h(
      "dl",
      { class: "kv od-kv" },
      facts.map((f) =>
        h(
          "div",
          null,
          h("dt", { text: f.label }),
          h(
            "dd",
            null,
            f.url
              ? ext(
                  f.url,
                  String(f.value)
                    .replace(/^https?:\/\/(www\.)?/, "")
                    .replace(/\/$/, ""),
                )
              : f.email && String(f.value).includes("@")
                ? // an address breaks at « @ » on a phone, never inside « gmail.co / m »
                  [
                    String(f.value).split("@")[0] + "@",
                    h("wbr"),
                    String(f.value).split("@").slice(1).join("@"),
                  ]
                : f.value,
            f.date &&
              h("span", { class: "muted od-date", text: ` (${f.date})` }),
          ),
        ),
      ),
    );
  const credit =
    img &&
    h(
      "span",
      { class: "od-credit" },
      " · ",
      `${tt("ent.image")} : `.replace(" :", lang() === "en" ? ":" : " :"),
      ext(
        img.page,
        [img.artist, img.license].filter(Boolean).join(", ") ||
          "Wikimedia Commons",
      ),
    );
  const box = h(
    "div",
    { class: `od-ent${pic ? " has-pic" : ""}` },
    pic,
    h(
      "div",
      { class: "od-ent-text" },
      h("p", { class: "od-main", text: w.title || "" }),
      w.description && h("p", { class: "muted od-sub", text: w.description }),
      // « george brassen » shown as Georges Brassens: said lightly, once (birds/harness/spelling.py)
      w.corrected?.from &&
        h("p", {
          class: "muted od-sub od-fixed",
          text: tt("ent.fixed", { asked: String(w.corrected.from).slice(0, 80) }),
        }),
      w.extract && h("p", { class: "od-extract", text: w.extract }),
      w.url &&
        h(
          "p",
          { class: "od-more" },
          ext(w.url, tt(w.first_party ? "ent.own.more" : "ent.more")),
        ),
    ),
  );
  // a picture the server could not fetch (502, 429 upstream) never shows its alt text or a broken glyph: its slot
  // and its credit go, the text takes the whole width
  pic?.querySelector("img").addEventListener("error", () => {
    pic.remove();
    box.classList.remove("has-pic");
    box.dataset.img = "failed";
    credit?.remove();
  });
  // Bird's own card (about_bird): Bird Models' press page and its official text, dated; no encyclopedia licence
  const own =
    w.first_party &&
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${tt("ent.own.source")} ` }),
      ext(w.source?.url, w.source?.label || "Bird Models"),
      " (",
      ext(w.license?.url, w.license?.label || "Bird Models"),
      ")",
      w.updated &&
        h("span", {
          text: ` · ${tt("ent.own.date", { date: fmtDay(w.updated) })}`,
        }),
    );
  return section(
    "entity",
    tt(w.first_party ? "ent.own.title" : "ent.title"),
    box,
    kv,
    own ||
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${tt("ent.extract")} (` }),
      ext(w.license?.url, w.license?.label || "CC BY-SA 4.0"),
      ")",
      w.wikidata && [
        " · ",
        ext(w.wikidata, tt("ent.facts")),
        " (",
        ext(w.data_license?.url, w.data_license?.label || "CC0"),
        ")",
      ],
      credit,
    ),
  );
}

// ------------------------------------------------------------------ tenders

export function daysLeft(deadline, today = new Date()) {
  const d = iso(deadline);
  if (!d) return null;
  const end = Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10));
  const now = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((end - now) / 86400000);
}

function renderTenders(w) {
  const items = (w.items || []).filter((i) => i && i.title);
  const since = fmtDay(w.since);
  const count =
    w.total === 1
      ? tt("ten.count1", { since })
      : tt("ten.count", { n: fmtInt(w.total || 0), since });
  const head = h(
    "div",
    { class: "od-head" },
    h("p", {
      class: "od-main",
      text: `« ${w.query || ""} »${w.where ? ` · ${w.where}` : ""}`,
    }),
    h("p", {
      class: "muted od-sub",
      text: items.length ? count : tt("ten.none", { since }),
    }),
  );
  const list = items.length
    ? h(
        "ol",
        { class: "od-list" },
        items.map((i) => {
          const left = daysLeft(i.deadline);
          const chip =
            left === null
              ? null
              : left < 0
                ? h("span", {
                    class: "pill pill-closed",
                    text: tt("ten.closed"),
                  })
                : h("span", {
                    class: `pill ${left <= 7 ? "od-pill-soon" : "pill-active"}`,
                    text:
                      left === 0
                        ? tt("ten.today")
                        : tt("ten.left", { n: left }),
                  });
          return h(
            "li",
            { class: "od-item" },
            h(
              "p",
              { class: "od-item-title" },
              ext(i.url, i.title, "widget-link od-item-link"),
            ),
            h(
              "p",
              { class: "od-item-meta muted" },
              [
                i.buyer,
                (i.deps || []).join(", "),
                i.published &&
                  tt("ten.published", {
                    date: fmtDay(i.published, {
                      day: "numeric",
                      month: "short",
                    }),
                  }),
              ]
                .filter(Boolean)
                .join(" · "),
            ),
            (i.deadline || i.procedure) &&
              h(
                "p",
                { class: "od-item-meta" },
                chip,
                i.deadline &&
                  h("span", {
                    class: "muted",
                    text: tt("ten.deadline", { date: fmtDay(i.deadline) }),
                  }),
                i.procedure &&
                  h("span", { class: "muted", text: ` · ${i.procedure}` }),
              ),
          );
        }),
      )
    : null;
  return section(
    "tenders",
    tt("ten.title"),
    head,
    list,
    dataFooter(w),
  );
}

// ------------------------------------------------------------------ papers

function renderPapers(w) {
  const items = (w.items || []).filter((i) => i && i.title);
  const doi = w.mode === "doi";
  const sub = doi
    ? null
    : w.pool
      ? tt("pap.cited", { n: w.pool })
      : w.order === "recent"
        ? tt("pap.recent")
        : tt("pap.count", { n: fmtInt(w.total || 0) });
  const head = h(
    "div",
    { class: "od-head" },
    h(
      "p",
      { class: "od-main" },
      doi &&
        h("span", {
          class: `pill ${w.found ? "pill-active" : "pill-closed"}`,
          text: tt(w.found ? "pap.doi.ok" : "pap.doi.ko"),
        }),
      doi
        ? h("span", { class: "num od-doi", text: ` ${w.query}` })
        : `« ${w.query || ""} »`,
    ),
    sub && h("p", { class: "muted od-sub", text: sub }),
  );
  const list =
    items.length > 0 &&
    h(
      "ol",
      { class: "od-list" },
      items.map((i) =>
        h(
          "li",
          { class: "od-item" },
          h(
            "p",
            { class: "od-item-title" },
            ext(i.url, i.title, "widget-link od-item-link"),
          ),
          h(
            "p",
            { class: "od-item-meta muted" },
            [
              (i.authors || []).join(", ") + (i.more ? " et al." : ""),
              i.venue,
              i.year,
            ]
              .filter(Boolean)
              .join(" · "),
          ),
          // plain micro-labels with « · » separators: a count is data, not a badge (no pill on static metadata)
          h(
            "p",
            { class: "od-item-meta od-paper-facts muted" },
            h("span", {
              class: "num od-cites",
              text:
                i.cites === 1
                  ? tt("pap.cites1")
                  : tt("pap.cites", { n: fmtInt(i.cites || 0) }),
            }),
            i.oa_url && [" · ", ext(i.oa_url, tt("pap.oa"), "widget-link od-oa")],
            i.doi && [" · ", h("span", { class: "num od-doi", text: `doi:${i.doi}` })],
          ),
        ),
      ),
    );
  return section(
    "papers",
    tt("pap.title"),
    head,
    doi &&
      !w.found &&
      h("p", { class: "widget-note", text: tt("pap.doi.ko.note") }),
    list || (!doi && h("p", { class: "widget-note", text: tt("pap.none") })),
    dataFooter(w),
  );
}

// ------------------------------------------------------------------ communes and addresses

let mapFrameFn = null;
/** widgets.js hands over its map frame (pins, zoom, broken-image fallback), so maps look the same everywhere. */
export function useMapFrame(fn) {
  mapFrameFn = fn;
}

function communeKv(c) {
  return h(
    "dl",
    { class: "kv od-kv" },
    [
      [tt("com.insee"), h("span", { class: "num", text: c.code })],
      (c.postcodes || []).length && [
        tt(c.postcodes.length > 1 ? "com.cps" : "com.cp"),
        h("span", { class: "num", text: c.postcodes.join(", ") }),
      ],
      c.population != null && [
        tt("com.pop"),
        h("span", {
          class: "num",
          text: tt("com.inh", { n: fmtInt(c.population) }),
        }),
      ],
      c.dept?.name && [tt("com.dept"), `${c.dept.name} (${c.dept.code})`],
      c.region?.name && [tt("com.region"), c.region.name],
      c.surface_km2 != null && [
        tt("com.surface"),
        h("span", {
          class: "num",
          text: `${nf({ maximumFractionDigits: 1 }).format(c.surface_km2)} km²`,
        }),
      ],
    ]
      .filter(Boolean)
      .map(([k, v]) => h("div", null, h("dt", { text: k }), h("dd", null, v))),
  );
}

function mapOf(w, lat, lon, name) {
  if (
    !mapFrameFn ||
    !w.map ||
    !MAP_SRC.test(String(w.map.src || "")) ||
    lat == null
  )
    return null;
  return mapFrameFn(w, [{ n: 1, lat, lon, name }], null, {
    alt: tt("map.alt", { name }),
  });
}

function renderCommune(w) {
  const rows = (w.communes || []).filter(Boolean);
  if (w.mode === "address" && w.address) {
    const a = w.address;
    const text = [a.line1, a.line2].filter(Boolean).join("\n");
    return section(
      "commune",
      tt("com.address"),
      h(
        "address",
        { class: "od-address" },
        h("span", { text: a.line1 }),
        h("br"),
        h("span", { text: a.line2 }),
      ),
      h(
        "p",
        { class: "od-chips" },
        h("span", {
          class: `pill ${a.sure ? "pill-active" : "od-pill-soon"}`,
          text: a.sure
            ? tt("com.score", { s: Math.round(a.score * 100) })
            : tt("com.weak"),
        }),
        a.context && h("span", { class: "muted", text: a.context }),
      ),
      rows[0] && communeKv(rows[0]),
      mapOf(w, a.lat, a.lon, a.label),
      h(
        "p",
        { class: "place-actions" },
        button("btn-outline btn-small", "copy", tt("com.copy"), () =>
          copyText(text),
        ),
      ),
      dataFooter(w),
    );
  }
  if (w.mode === "homonyms") {
    return section(
      "commune",
      tt("com.title"),
      h(
        "div",
        { class: "od-head" },
        h("p", { class: "od-main", text: w.query }),
        h("p", {
          class: "muted od-sub",
          text: tt("com.homonyms", { n: w.total }),
        }),
      ),
      h(
        "div",
        { class: "od-table-wrap" },
        h(
          "table",
          { class: "od-table" },
          h(
            "thead",
            null,
            h(
              "tr",
              null,
              [
                tt("com.dept"),
                tt("com.cp"),
                tt("com.insee"),
                tt("com.pop"),
              ].map((x) => h("th", { scope: "col", text: x })),
            ),
          ),
          h(
            "tbody",
            null,
            rows.map((c) =>
              h(
                "tr",
                null,
                h("th", {
                  scope: "row",
                  text: `${c.dept?.name || ""} (${c.dept?.code || ""})`,
                }),
                h("td", { class: "num", text: (c.postcodes || []).join(", ") }),
                h("td", { class: "num", text: c.code }),
                h("td", {
                  class: "num",
                  text: c.population != null ? fmtInt(c.population) : "—",
                }),
              ),
            ),
          ),
        ),
      ),
      dataFooter(w),
    );
  }
  const c = rows[0];
  if (!c) return null;
  return section(
    "commune",
    tt("com.title"),
    h(
      "div",
      { class: "od-head" },
      h("p", { class: "od-main", text: c.name }),
      h("p", {
        class: "muted od-sub",
        text: [c.dept?.name, c.region?.name].filter(Boolean).join(" · "),
      }),
    ),
    communeKv(c),
    mapOf(w, c.lat, c.lon, c.name),
    dataFooter(w),
  );
}

// ------------------------------------------------------------------ statistics chart source line

/** The « Données : Eurostat (une_rt_a) · licence » line under a chart of real series (chart.js). */
export function chartSourceLine(src) {
  if (!src || !src.label) return null;
  const label = src.dataset ? `${src.label} (${src.dataset})` : src.label;
  return h(
    "p",
    { class: "chart-note od-chart-src" },
    icon("info"),
    h(
      "span",
      null,
      `${tt("data")} : `.replace(" :", lang() === "en" ? ":" : " :"),
      ext(src.url, label),
      src.subtitle && ` — ${src.subtitle}`,
      src.license && [" · ", ext(src.license_url, src.license)],
      src.updated && ` · ${tt("chart.updated", { date: fmtDay(src.updated) })}`,
      src.note && ` · ${src.note}`,
    ),
  );
}

/** The same line as plain text (PNG export foot, copy). */
export function chartSourceText(src) {
  if (!src || !src.label) return "";
  return [
    tt("chart.data", {
      label: src.dataset ? `${src.label} (${src.dataset})` : src.label,
    }),
    src.license,
    src.note,
  ]
    .filter(Boolean)
    .join(" · ");
}

// ------------------------------------------------------------------ registry and plain text

export const OPENDATA_RENDER = {
  calendar: renderCalendar,
  entity: renderEntity,
  tenders: renderTenders,
  papers: renderPapers,
  commune: renderCommune,
};

/** The open-data cards as plain text (copy) or Markdown (export); "" for other widgets. */
export function opendataText(w, markdown = false) {
  const link = (label, url) =>
    markdown && safeUrl(url || "") ? `[${label}](${url})` : label;
  const src = () =>
    `${tt("data")} : ${w.source?.label || ""}${w.license?.label ? ` (${w.license.label})` : ""}`;
  if (w.type === "calendar" && w.school) {
    const multi = (w.school.zones || []).length > 1;
    const lines = (w.school.periods || []).map(
      (p) =>
        `${multi ? `${(p.zones || [p.zone]).join(", ")} · ` : ""}${p.name} : ${p.open ? tt("sch.from", { d: fmtDay(p.start) }) : `${fmtDay(p.start)} → ${fmtDay(p.last)}`}${p.resume ? ` (${tt("sch.resume", { d: fmtDay(p.resume) })})` : ""}${p.leave != null ? ` · ${p.leave === 1 ? tt("sch.leave1") : tt("sch.leave", { n: p.leave })}` : ""}`,
    );
    return [
      `${tt("sch.title")} · ${w.school.label || ""}`,
      ...lines,
      `${src()}${w.source2?.label ? ` · ${w.source2.label} (${w.source2.license?.label || ""})` : ""}`,
    ].join("\n");
  }
  if (w.type === "calendar") {
    if (w.mode === "deadline" && w.deadline)
      return `${tt("cal.deadline", { n: w.deadline.days, start: fmtDay(w.deadline.start) })} : ${fmtDay(w.deadline.end, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}\n${src()}`;
    if (w.mode === "range" && w.range && w.counts)
      return [
        `${tt("cal.range", { start: fmtDay(w.range.start), end: fmtDay(w.range.end) })} (${w.zone?.label || ""})`,
        `${w.counts.workdays} ${tt("cal.workdays")} · ${w.counts.workable} ${tt("cal.workable")}`,
        rangeSplit(w.counts),
        ...(w.holidays || []).map(
          (x) => `${x.d} ${x.name}${x.regional ? ` (${tt("cal.regional")})` : ""}`,
        ),
        src(),
      ].join("\n");
    if (w.mode === "day" && w.day)
      return `${fmtDay(w.day.d, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}${w.day.holiday ? ` — ${w.day.holiday}` : ""}\n${src()}`;
    const lines = (w.holidays || []).map(
      (x) => `${x.d} ${x.name}${x.regional ? ` (${tt("cal.regional")})` : ""}`,
    );
    if (w.counts)
      lines.unshift(
        `${w.counts.workdays} ${tt("cal.workdays")} · ${w.counts.workable} ${tt("cal.workable")}`,
      );
    return [...lines, src()].join("\n");
  }
  if (w.type === "entity")
    return [
      w.title,
      w.extract,
      ...(w.facts || []).map((f) => `${f.label} : ${f.value}`),
      link(w.url || "", w.url),
      src(),
    ]
      .filter(Boolean)
      .join("\n");
  if (w.type === "tenders" || w.type === "papers")
    return [
      ...(w.items || []).map(
        (i, n) =>
          `${n + 1}. ${link(i.title, i.url)}${i.buyer ? ` — ${i.buyer}` : ""}${i.year ? ` (${i.year})` : ""}`,
      ),
      src(),
    ].join("\n");
  if (w.type === "commune") {
    if (w.address) return `${w.address.line1}\n${w.address.line2}\n${src()}`;
    return [
      ...(w.communes || [])
        .filter(Boolean)
        .map(
          (c) =>
            `${c.name} (${c.dept?.code || ""}) — INSEE ${c.code} — ${(c.postcodes || []).join(", ")}${c.population != null ? ` — ${c.population}` : ""}`,
        ),
      src(),
    ].join("\n");
  }
  return "";
}
