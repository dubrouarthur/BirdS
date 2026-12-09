// Medicine card under an answer (find_medicine): the official reference record of a medicine sold in France, from
// the public medicines database (ANSM, HAS, UNCAM): name, form, active substances, holder, marketing status,
// prescription conditions, packs with reimbursement and price, generic group, the HAS opinions in the source's own
// words, the ANSM's safety information, the link to the official page. Reference information, never advice: the
// card always says so and sends the reader to their doctor or pharmacist. Two modes: one speciality, or the list of
// the specialities a name matches (the reader picks; Bird never picks a strength for them). Data come only from the
// server's widget (the tool's result), never from model text; built with h() only (no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const MEDICINE_STRINGS = {
  fr: {
    title: "Médicament : fiche officielle",
    "title.list": "Médicaments : base officielle",
    watch: "Surveillance renforcée",
    "amm.date": "AMM du {date}",
    atc: "Code ATC {code}",
    substances: "Substances actives",
    per: "pour {per}",
    rx: "Prescription et délivrance",
    "rx.none": "Aucune condition particulière n'est inscrite dans la base.",
    packs: "Présentations, remboursement et prix",
    rate: "Remboursement : {rate}",
    "rate.none": "Remboursement : non indiqué dans la base",
    price: "Prix : {price} €",
    fee: "dont honoraire de dispensation {fee} €",
    since: "{state}, le {date}",
    "packs.more": "+ {n} autres présentations sur la fiche officielle",
    "packs.more1": "+ 1 autre présentation sur la fiche officielle",
    generic: "Groupe générique",
    "g.princeps": "Princeps (médicament de référence)",
    "g.generic": "Générique",
    "g.generic_dose": "Générique par complémentarité posologique",
    "g.generic_sub": "Générique substituable",
    has: "Avis de la Haute Autorité de santé",
    smr: "Service médical rendu (SMR) : {value}",
    asmr: "Amélioration du service médical rendu (ASMR) : {value}",
    opinion: "Avis complet de la HAS",
    info: "Informations de sécurité (ANSM)",
    supply: "Disponibilité (ANSM)",
    "supply.since": "depuis le {date}",
    "supply.back": "remise à disposition prévue le {date}",
    page: "Fiche officielle (notice, RCP)",
    note: "Information officielle de référence, pas un avis médical. Bird ne donne ni posologie ni conseil de prise. Pour tout usage, demandez à votre médecin ou à votre pharmacien.",
    stale: "Import ancien : vérifiez sur la fiche officielle.",
    updated: "base mise à jour le {date}",
    built: "importée le {date}",
    "list.name": "{n} spécialités correspondent à « {q} »",
    "list.name1": "1 spécialité correspond à « {q} »",
    "list.substance": "{n} spécialités contiennent « {q} »",
    "list.substance1": "1 spécialité contient « {q} »",
    "list.pick": "Choisissez la spécialité exacte : le dosage et la forme changent la fiche.",
    "list.more": "+ {n} autres dans la base officielle",
    "list.off": "non commercialisée",
    "list.open": "Ouvrir la fiche de {name}",
    site: "Base de données publique des médicaments",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    "ask.one": "Fiche du médicament {name} (CIS {cis})",
    "ask.all": "Toutes les spécialités du médicament {name}",
    data: "Données",
  },
  en: {
    title: "Medicine: official record",
    "title.list": "Medicines: official database",
    watch: "Additional monitoring",
    "amm.date": "authorised on {date}",
    atc: "ATC code {code}",
    substances: "Active substances",
    per: "per {per}",
    rx: "Prescription and supply",
    "rx.none": "No particular condition is recorded in the database.",
    packs: "Packs, reimbursement and price",
    rate: "Reimbursement: {rate}",
    "rate.none": "Reimbursement: not stated in the database",
    price: "Price: €{price}",
    fee: "including a dispensing fee of €{fee}",
    since: "{state}, on {date}",
    "packs.more": "+ {n} more packs on the official page",
    "packs.more1": "+ 1 more pack on the official page",
    generic: "Generic group",
    "g.princeps": "Originator (reference medicine)",
    "g.generic": "Generic",
    "g.generic_dose": "Generic by dose complementarity",
    "g.generic_sub": "Substitutable generic",
    has: "Opinions of the French health authority (HAS)",
    smr: "Medical benefit (SMR): {value}",
    asmr: "Improvement in medical benefit (ASMR): {value}",
    opinion: "Full HAS opinion",
    info: "Safety information (ANSM)",
    supply: "Availability (ANSM)",
    "supply.since": "since {date}",
    "supply.back": "expected back on {date}",
    page: "Official page (leaflet, SmPC)",
    note: "Official reference information, not medical advice. Bird gives no dosage and no advice on taking a medicine. For any use, ask your doctor or pharmacist.",
    stale: "Old import: check the official page.",
    updated: "database updated on {date}",
    built: "imported on {date}",
    "list.name": "{n} products match “{q}”",
    "list.name1": "1 product matches “{q}”",
    "list.substance": "{n} products contain “{q}”",
    "list.substance1": "1 product contains “{q}”",
    "list.pick": "Pick the exact product: the strength and the form change the record.",
    "list.more": "+ {n} more in the official database",
    "list.off": "not marketed",
    "list.open": "Open the record of {name}",
    site: "French public medicines database",
    copy: "Copy the result",
    copied: "Result copied",
    "ask.one": "Record of the medicine {name} (CIS {cis})",
    "ask.all": "All products of the medicine {name}",
    data: "Data",
  },
};

const mt = (key, vars = {}) =>
  String(MEDICINE_STRINGS[lang()][key] ?? MEDICINE_STRINGS.fr[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const arr = (x) => (Array.isArray(x) ? x : []);
const GENERIC = ["princeps", "generic", "generic_dose", "generic_sub"];

export function fmtDay(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))) return "";
  return new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
    new Date(`${iso}T12:00:00Z`),
  );
}

/** « PARACÉTAMOL 1000 mg (pour un comprimé) »: the database's own words. */
export function substanceLine(s) {
  const per = s?.per ? ` (${mt("per", { per: s.per })})` : "";
  return [s?.name, s?.dose].filter(Boolean).join(" ") + (s?.dose ? per : "");
}

/** A pack's reimbursement and price: the rate, the price and the dispensing fee it includes, as the database has them. */
export function packLine(p) {
  const out = [p?.rate ? mt("rate", { rate: p.rate }) : mt("rate.none")];
  if (p?.price) out.push(mt("price", { price: p.price }) + (p.fee ? ` (${mt("fee", { fee: p.fee })})` : ""));
  return out.join(" · ");
}

const packState = (p) => (p?.state && fmtDay(p.date) ? mt("since", { state: p.state, date: fmtDay(p.date) }) : String(p?.state || ""));
const genericType = (g) => (GENERIC.includes(g?.type) ? mt(`g.${g.type}`) : "");
const opinionHead = (kind, o) => [mt(kind, { value: o?.value || "—" }), fmtDay(o?.date)].filter(Boolean).join(" · ");
const stamp = (w) =>
  [fmtDay(w?.updated) && mt("updated", { date: fmtDay(w.updated) }), fmtDay(w?.built) && mt("built", { date: fmtDay(w.built) })]
    .filter(Boolean)
    .join(" · ");

/** The brand or the substance a name starts with (« DOLIPRANE 1000 mg, comprimé » → « DOLIPRANE »). */
export function brandOf(name) {
  const m = /^[^\d,]+/.exec(String(name || ""));
  const x = (m ? m[0] : "").trim();
  return /[A-Za-zÀ-ÿ]{3,}/.test(x) && x.length <= 60 ? x : "";
}

export function listTitle(w) {
  const n = Number(w?.total) || 0;
  const key = w?.how === "substance" ? "list.substance" : "list.name";
  return mt(n === 1 ? `${key}1` : key, { n, q: w?.query || "" });
}

const askOne = (it) => mt("ask.one", { name: it.name, cis: it.cis });

export function medicineAsks(w) {
  if (w?.mode === "list") return arr(w.items).slice(0, 3).filter((it) => it?.name && it?.cis).map(askOne);
  const brand = brandOf(w?.med?.name);
  return brand ? [mt("ask.all", { name: brand })] : [];
}

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function medicineText(w, markdown = false) {
  if (!w || w.type !== "medicine") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const link = (label, url) => (safeUrl(url || "") ? (markdown ? `[${label}](${url})` : `${label}${sep}${url}`) : label);
  const lines = [];
  if (w.mode === "list") {
    lines.push(listTitle(w));
    for (const it of arr(w.items)) lines.push(`- ${it.name}${it.substances ? ` (${it.substances})` : ""}${it.marketed ? "" : ` — ${mt("list.off")}`}`);
    const more = (Number(w.total) || 0) - arr(w.items).length;
    if (more > 0) lines.push(mt("list.more", { n: more }));
    lines.push(link(mt("site"), w.page));
  } else {
    const m = w.med || {};
    lines.push(m.name || "");
    lines.push([m.form, arr(m.routes).join(", "), arr(m.holders).join(", ")].filter(Boolean).join(" · "));
    lines.push([m.marketed, m.amm?.status, m.watch && mt("watch")].filter(Boolean).join(" · "));
    for (const s of arr(m.supply)) lines.push(`${mt("supply")}${sep}${s.status}${fmtDay(s.since) ? `, ${mt("supply.since", { date: fmtDay(s.since) })}` : ""}`);
    if (arr(m.substances).length) lines.push(`${mt("substances")}${sep}${arr(m.substances).map(substanceLine).join(" ; ")}`);
    lines.push(`${mt("rx")}${sep}${arr(m.rx).join(" ; ") || mt("rx.none")}`);
    for (const p of arr(m.packs)) lines.push(`- ${p.label}${sep}${packLine(p)}`);
    if (m.generic?.label) lines.push(`${mt("generic")}${sep}${[genericType(m.generic), m.generic.label].filter(Boolean).join(" — ")}`);
    for (const o of arr(m.smr)) lines.push(`${opinionHead("smr", o)}${o.text ? `${sep}${o.text}` : ""}`);
    for (const o of arr(m.asmr)) lines.push(`${opinionHead("asmr", o)}${o.text ? `${sep}${o.text}` : ""}`);
    for (const i of arr(m.info)) lines.push(`${mt("info")}${sep}${link(i.title, i.url)}`);
    lines.push(link(mt("page"), m.page));
  }
  lines.push(mt("note"));
  const src = [w.source, w.license]
    .filter((x) => x?.label)
    .map((x) => (markdown && safeUrl(x.url || "") ? `[${x.label}](${x.url})` : x.label))
    .join(" · ");
  if (src) lines.push(`${mt("data")}${sep}${[src, stamp(w)].filter(Boolean).join(" · ")}`);
  return lines.filter(Boolean).join("\n");
}

const ext = (href, label, cls = "widget-link", attrs = {}) => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", referrerpolicy: "no-referrer", ...attrs },
        h("span", { text: label }),
        icon("mail", "ext"),
      )
    : h("span", { ...attrs, text: label });
};

const block = (label, ...kids) => h("div", { class: "med-block" }, h("h5", { class: "med-label muted", text: label }), ...kids);
const tag = (text, cls = "") => text && h("span", { class: `med-tag ${cls}`.trim(), lang: "fr", text });

function opinion(kind, o, open) {
  return h(
    "details",
    { class: "med-opinion", ...(open ? { open: "" } : {}) },
    h("summary", {}, h("span", { class: "med-opinion-head", text: opinionHead(kind, o) })),
    o.reason && h("p", { class: "med-opinion-reason muted", lang: "fr", text: o.reason }),
    o.text && h("blockquote", { class: "med-quote", lang: "fr", text: o.text }),
    safeUrl(o.url || "") && h("p", { class: "med-opinion-link" }, ext(o.url, mt("opinion"))),
  );
}

function footer(w) {
  return h(
    "footer",
    { class: "widget-source od-source" },
    h("span", { text: `${mt("data")}${lang() === "en" ? ":" : " :"} ` }),
    ext(w.source?.url, w.source?.label || mt("site")),
    w.license?.label && [" · ", ext(w.license.url, w.license.label)],
    stamp(w) && h("span", { class: "med-stamp", text: ` · ${stamp(w)}` }),
    w.stale && h("span", { class: "med-stale", text: ` · ${mt("stale")}` }),
  );
}

const note = () => h("p", { class: "widget-note med-note", role: "note" }, icon("info"), h("span", { text: mt("note") }));

function renderList(w, id) {
  const items = arr(w.items).filter((it) => it?.name && it?.cis);
  const more = (Number(w.total) || 0) - items.length;
  return h(
    "section",
    { class: "widget widget-medicine od-card", "aria-labelledby": id, "data-widget": "medicine", "data-mode": "list" },
    h("h3", { class: "eyebrow widget-title", text: mt("title.list") }),
    h("div", { class: "med-head" }, h("h4", { class: "med-name", id, text: listTitle(w) }), h("p", { class: "med-meta muted", text: mt("list.pick") })),
    h(
      "ul",
      { class: "med-list" },
      items.map((it) =>
        h(
          "li",
          { class: "med-item" },
          h(
            "button",
            {
              type: "button",
              class: "med-pick",
              "data-cis": it.cis,
              "aria-label": mt("list.open", { name: it.name }),
              onclick: () => document.dispatchEvent(new CustomEvent("bird:ask", { detail: askOne(it) })),
            },
            h("span", { class: "med-pick-name", lang: "fr", text: it.name }),
            h(
              "span",
              { class: "med-pick-sub muted" },
              it.substances && h("span", { lang: "fr", text: it.substances }),
              !it.marketed && h("span", { class: "med-tag med-tag-off", text: mt("list.off") }),
            ),
            icon("chevron"),
          ),
        ),
      ),
    ),
    more > 0 && h("p", { class: "med-more muted", text: mt("list.more", { n: more }) }),
    note(),
    h(
      "p",
      { class: "place-actions med-actions" },
      safeUrl(w.page || "") && ext(w.page, mt("site"), "btn btn-outline btn-small med-link"),
      button("btn-outline btn-small", "copy", mt("copy"), () => copyText(medicineText(w), mt("copied"))),
    ),
    footer(w),
  );
}

export function renderMedicine(w) {
  if (!w || w.type !== "medicine") return null;
  const id = `w-med-${Math.random().toString(36).slice(2, 8)}`;
  if (w.mode === "list") return arr(w.items).length ? renderList(w, id) : null;
  const m = w.med;
  if (!m || !m.name) return null;
  const off = /non\s+commercialis/i.test(m.marketed || "");
  const amm = [m.amm?.procedure, fmtDay(m.amm?.date) && mt("amm.date", { date: fmtDay(m.amm.date) }), m.atc && mt("atc", { code: m.atc })];
  const packs = arr(m.packs);
  const opinions = [...arr(m.smr).map((o) => ["smr", o]), ...arr(m.asmr).map((o) => ["asmr", o])];
  return h(
    "section",
    { class: "widget widget-medicine od-card", "aria-labelledby": id, "data-widget": "medicine", "data-mode": "medicine", "data-cis": m.cis || "" },
    h("h3", { class: "eyebrow widget-title", text: mt("title") }),
    h(
      "div",
      { class: "med-head" },
      h("h4", { class: "med-name", id, lang: "fr", text: m.name }),
      h("p", { class: "med-meta muted", lang: "fr", text: [m.form, arr(m.routes).join(", "), arr(m.holders).join(", ")].filter(Boolean).join(" · ") }),
      h(
        "p",
        { class: "med-tags" },
        tag(m.marketed, off ? "med-tag-off" : "med-tag-on"),
        tag(m.amm?.status),
        m.watch && h("span", { class: "med-tag med-tag-warn" }, icon("alert"), h("span", { text: mt("watch") })),
      ),
      amm.filter(Boolean).length > 0 && h("p", { class: "med-meta muted num", text: amm.filter(Boolean).join(" · ") }),
    ),
    arr(m.supply).map((s) =>
      h(
        "p",
        { class: "med-supply", role: "status" },
        icon("alert"),
        h(
          "span",
          {},
          h("strong", { text: `${mt("supply")}${lang() === "en" ? ": " : " : "}` }),
          h("span", { lang: "fr", text: s.status || "" }),
          fmtDay(s.since) && h("span", { text: `, ${mt("supply.since", { date: fmtDay(s.since) })}` }),
          fmtDay(s.back) && h("span", { text: `, ${mt("supply.back", { date: fmtDay(s.back) })}` }),
          safeUrl(s.url || "") && [" · ", ext(s.url, "ANSM")],
        ),
      ),
    ),
    arr(m.substances).length > 0 &&
      block(mt("substances"), h("ul", { class: "med-rows" }, arr(m.substances).map((s) => h("li", { lang: "fr", text: substanceLine(s) })))),
    block(
      mt("rx"),
      arr(m.rx).length
        ? h("ul", { class: "med-rows" }, arr(m.rx).map((x) => h("li", { lang: "fr", text: x })))
        : h("p", { class: "med-plain muted", text: mt("rx.none") }),
    ),
    packs.length > 0 &&
      block(
        mt("packs"),
        h(
          "ul",
          { class: "med-packs" },
          packs.map((p) =>
            h(
              "li",
              { class: "med-pack" },
              h("span", { class: "med-pack-label", lang: "fr", text: p.label || "" }),
              h("span", { class: "med-pack-price num", text: packLine(p) }),
              packState(p) && h("span", { class: "med-pack-state muted", lang: "fr", text: packState(p) }),
              p.note && h("span", { class: "med-pack-note muted", lang: "fr", text: p.note }),
            ),
          ),
        ),
        m.more_packs > 0 && h("p", { class: "med-more muted", text: mt(m.more_packs === 1 ? "packs.more1" : "packs.more", { n: m.more_packs }) }),
      ),
    m.generic?.label &&
      block(
        mt("generic"),
        h("p", { class: "med-plain" }, genericType(m.generic) && h("strong", { text: `${genericType(m.generic)} · ` }), h("span", { lang: "fr", text: m.generic.label })),
      ),
    opinions.length > 0 && block(mt("has"), opinions.map(([kind, o], i) => opinion(kind, o, i === 0))),
    arr(m.info).length > 0 &&
      block(
        mt("info"),
        h(
          "ul",
          { class: "med-rows med-info" },
          arr(m.info).map((i) => h("li", {}, ext(i.url, i.title || "", "widget-link", { lang: "fr" }), fmtDay(i.from) && h("span", { class: "muted num", text: ` · ${fmtDay(i.from)}` }))),
        ),
      ),
    note(),
    h(
      "p",
      { class: "place-actions med-actions" },
      safeUrl(m.page || "") && ext(m.page, mt("page"), "btn btn-outline btn-small med-link"),
      button("btn-outline btn-small", "copy", mt("copy"), () => copyText(medicineText(w), mt("copied"))),
    ),
    footer(w),
  );
}

export const MEDICINE_RENDER = { medicine: renderMedicine };
