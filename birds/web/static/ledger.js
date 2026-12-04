// « Carte comptes » under an answer (« Mes comptes en 2 minutes », birds/harness/analysis/ledger_*.py): the user's
// FEC read and computed by the harness, to the cent. The SIG cascade (each balance opens on its accounts and its
// formula), the bank's month-end balances as a sparkline, DSO / DPO with the top customers and suppliers (the FEC line
// of their largest invoice), the debit = credit check per journal (an imbalance is shown first, never hidden), the
// method (the versioned PCG mapping, « not a tax return ») and the source line « Votre FEC, exercice N, n écritures ».
// Every figure comes from the server's card (the engine's output), never from the model's text; built with h() only.
import { h, state } from "./core.js";

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const langOf = (w) => (w?.lang === "en" ? "en" : w?.lang === "fr" ? "fr" : lang());

export const LEDGER_STRINGS = {
  fr: {
    title: "Carte comptes",
    span: "Du {start} au {end}",
    counts: "{entries} écritures, {lines} lignes",
    turnover: "Chiffre d'affaires",
    net: "Résultat net",
    ebe: "EBE",
    cash: "Trésorerie fin d'exercice",
    sig: "Soldes intermédiaires de gestion",
    "sig.formula": "Calcul",
    "sig.accounts": "Comptes",
    "sig.prev": "N-1 : {v}",
    bank: "Trésorerie (compte 512)",
    "bank.low": "Point bas {v} en {m}",
    "bank.high": "point haut {v} en {m}",
    "bank.aria": "Trésorerie de fin de mois, de {a} en {ma} à {b} en {mb} ; point bas {lo} en {mlo}.",
    "bank.months": "Voir les soldes mois par mois",
    "bank.month": "Mois",
    "bank.balance": "Solde",
    tiers: "Clients et fournisseurs",
    dso: "DSO",
    dpo: "DPO",
    "dso.long": "délai moyen de paiement des clients",
    "dpo.long": "délai moyen de paiement des fournisseurs",
    days: "{n} jours",
    day: "{n} jour",
    customers: "Top clients",
    suppliers: "Top fournisseurs",
    "tier.line": "plus grosse facture {v}, ligne {n} du FEC",
    "tier.due": "reste dû {v}",
    "tier.more": "{n} autres",
    balance: "Contrôle débit = crédit",
    "balance.ok": "FEC équilibré : {v} au débit comme au crédit, journal par journal.",
    "balance.bad": "FEC déséquilibré : écart de {v} entre débit et crédit",
    "balance.where": "Journaux en cause : {list}.",
    "balance.entries": "Écritures déséquilibrées",
    "balance.entry": "{journal} {num}, ligne {line} : écart {v}",
    journal: "Journal",
    debit: "Débit",
    credit: "Crédit",
    gap: "Écart",
    compare: "Comparé à {label}",
    "compare.missing": "Joignez le FEC de l'exercice précédent pour comparer à N-1 : Bird calcule les deux de la même façon.",
    "compare.col.n": "N",
    "compare.col.n1": "N-1",
    "compare.col.d": "Écart",
    check: "{n} chiffres du commentaire retrouvés dans le calcul",
    check1: "1 chiffre du commentaire retrouvé dans le calcul",
    "check.dropped": "{n} phrase retirée : chiffre introuvable dans le calcul",
    "check.dropped.many": "{n} phrases retirées : chiffres introuvables dans le calcul",
    "check.harness": "Texte écrit par Bird à partir du calcul",
    export: "{name} joint à cette réponse, formules incluses",
    method: "Méthode",
    "method.intro": "Chaque compte des classes 6 et 7 est rattaché à un solde par son plus long préfixe du plan comptable général (table {v}). Montants calculés au centime, sur toutes les lignes du FEC.",
    "method.dso": "DSO = solde clients (411) ÷ facturé aux clients TTC (hors à-nouveaux) × {n} jours ; DPO de même avec le 401.",
    "method.bank": "Trésorerie : solde cumulé des comptes 512 à chaque fin de mois, à-nouveaux compris.",
    "method.checks": "Vérifications : {list}.",
    "method.ok": "vérifié",
    "method.map": "PCG {pcg} · dans votre FEC : {found}",
    "balance.detail": "Voir le détail par journal",
    "id.net": "résultat net = produits (classe 7) − charges (classe 6)",
    "id.ebe": "EBE = valeur ajoutée + subventions − impôts − personnel",
    "method.ko": "écart",
    "method.not": "Lecture de gestion de votre FEC, pas une liasse fiscale.",
    "method.format": "Format lu : {sep}, {enc}, {variant}.",
    "sep.tab": "tabulations",
    "sep.pipe": "barres verticales",
    "sep.semicolon": "points-virgules",
    "variant.debit_credit": "colonnes Débit et Crédit",
    "variant.amount_sens": "colonnes Montant et Sens",
    skipped: "{n} lignes illisibles ignorées (première : ligne {line}).",
    "skipped.alarm": "{n} lignes du FEC illisibles, laissées de côté (première : ligne {line}) : les totaux ne les comptent pas",
    "skipped.alarm1": "1 ligne du FEC illisible, laissée de côté (ligne {line}) : les totaux ne la comptent pas",
    closing: "{n} écritures de clôture (classes 6 et 7 soldées en 120/129) écartées : les soldes montrent l'activité de l'exercice",
    closing1: "1 écriture de clôture (classes 6 et 7 soldées en 120/129) écartée : les soldes montrent l'activité de l'exercice",
    "compare.earlier": "Comparé à {label} (exercice antérieur, pas l'exercice juste avant)",
    source: "Source",
    error: "Ce FEC n'a pas pu être lu",
    copy: "Copier",
  },
  en: {
    title: "Accounts card",
    span: "From {start} to {end}",
    counts: "{entries} entries, {lines} lines",
    turnover: "Turnover",
    net: "Net result",
    ebe: "EBITDA",
    cash: "Cash at year end",
    sig: "Intermediate management balances",
    "sig.formula": "Formula",
    "sig.accounts": "Accounts",
    "sig.prev": "N-1: {v}",
    bank: "Cash (account 512)",
    "bank.low": "Low {v} in {m}",
    "bank.high": "high {v} in {m}",
    "bank.aria": "Month-end cash, from {a} in {ma} to {b} in {mb}; low {lo} in {mlo}.",
    "bank.months": "See the month-end balances",
    "bank.month": "Month",
    "bank.balance": "Balance",
    tiers: "Customers and suppliers",
    dso: "DSO",
    dpo: "DPO",
    "dso.long": "average customer payment time",
    "dpo.long": "average supplier payment time",
    days: "{n} days",
    day: "{n} day",
    customers: "Top customers",
    suppliers: "Top suppliers",
    "tier.line": "largest invoice {v}, FEC line {n}",
    "tier.due": "still due {v}",
    "tier.more": "{n} more",
    balance: "Debit = credit check",
    "balance.ok": "FEC in balance: {v} in debit as in credit, journal by journal.",
    "balance.bad": "FEC NOT in balance: a gap of {v} between debit and credit",
    "balance.where": "Journals concerned: {list}.",
    "balance.entries": "Unbalanced entries",
    "balance.entry": "{journal} {num}, line {line}: gap {v}",
    journal: "Journal",
    debit: "Debit",
    credit: "Credit",
    gap: "Gap",
    compare: "Compared with {label}",
    "compare.missing": "Attach the previous year's FEC to compare with N-1: Bird computes both the same way.",
    "compare.col.n": "N",
    "compare.col.n1": "N-1",
    "compare.col.d": "Change",
    check: "{n} figures of the commentary found in the computation",
    check1: "1 figure of the commentary found in the computation",
    "check.dropped": "{n} sentence removed: figure not found in the computation",
    "check.dropped.many": "{n} sentences removed: figures not found in the computation",
    "check.harness": "Text written by Bird from the computation",
    export: "{name} attached to this answer, formulas included",
    method: "Method",
    "method.intro": "Every class 6 and 7 account goes to one balance by its longest prefix in the French chart of accounts (table {v}). Amounts computed to the cent, over every line of the FEC.",
    "method.dso": "DSO = customers' balance (411) ÷ invoiced to customers incl. VAT (opening entries excluded) × {n} days; DPO likewise with 401.",
    "method.bank": "Cash: cumulative balance of the 512 accounts at each month end, opening entries included.",
    "method.checks": "Checks: {list}.",
    "method.ok": "verified",
    "method.map": "PCG {pcg} · in your FEC: {found}",
    "balance.detail": "See the detail by journal",
    "id.net": "net result = income (class 7) − expenses (class 6)",
    "id.ebe": "EBITDA = value added + subsidies − taxes − staff",
    "method.ko": "gap",
    "method.not": "A management reading of your FEC, not a tax return.",
    "method.format": "Format read: {sep}, {enc}, {variant}.",
    "sep.tab": "tabs",
    "sep.pipe": "pipes",
    "sep.semicolon": "semicolons",
    "variant.debit_credit": "Debit and Credit columns",
    "variant.amount_sens": "Amount and Direction columns",
    skipped: "{n} unreadable lines skipped (first: line {line}).",
    "skipped.alarm": "{n} lines of the FEC could not be read and were left out (first: line {line}): the totals do not count them",
    "skipped.alarm1": "1 line of the FEC could not be read and was left out (line {line}): the totals do not count it",
    closing: "{n} closing entries (classes 6 and 7 cleared to 120/129) left out: the balances show the year's activity",
    closing1: "1 closing entry (classes 6 and 7 cleared to 120/129) left out: the balances show the year's activity",
    "compare.earlier": "Compared with {label} (an earlier year, not the one just before)",
    source: "Source",
    error: "This FEC could not be read",
    copy: "Copy",
  },
};

function lt(key, vars = {}, lg = lang()) {
  const s = LEDGER_STRINGS[lg]?.[key] ?? LEDGER_STRINGS.fr[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
}

const num = (v) => typeof v === "number" && Number.isFinite(v);

/** « 46 000 € » / « €46,000 »; `cents`: « 202 900,00 € ». A minus sign, never a hyphen. */
export function money(v, lg = lang(), cents = false) {
  if (!num(v)) return "—";
  const d = cents ? 2 : 0;
  const s = new Intl.NumberFormat(lg === "en" ? "en-GB" : "fr-FR", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  }).format(Math.abs(v));
  return (v < 0 && Math.abs(v) >= (cents ? 0.005 : 0.5) ? "−" : "") + s;
}

export function daysText(v, lg = lang()) {
  const n = Math.round(v);
  const one = lg === "en" ? Math.abs(n) === 1 : Math.abs(n) < 2; // « 0 jour », « 1 jour »; « 0 days », « 1 day »
  return lt(one ? "day" : "days", { n }, lg);
}

const pct = (v, lg) =>
  num(v)
    ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${new Intl.NumberFormat(lg === "en" ? "en-GB" : "fr-FR", { maximumFractionDigits: 1 }).format(Math.abs(v))}${lg === "en" ? "%" : " %"}`
    : "";

function fmtDate(iso, lg) {
  const [y, m, d] = String(iso || "").split("-");
  return y && m && d ? (lg === "en" ? `${d}/${m}/${y}` : `${d}/${m}/${y}`) : "";
}

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

// ------------------------------------------------------------------ the sparkline (inline SVG, no library)

const SVG = "http://www.w3.org/2000/svg";
function s(tag, attrs = {}) {
  const el = typeof document.createElementNS === "function" ? document.createElementNS(SVG, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) el.setAttribute(k, String(v));
  return el;
}

/** Points of the month-end balances in a W×H box (y down), with the zero line's y when the range crosses it. */
export function sparkPoints(values, W = 300, H = 64, pad = 4) {
  const vals = values.filter(num);
  if (vals.length < 2) return null;
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const span = hi - lo || 1;
  const y = (v) => pad + (H - 2 * pad) * (1 - (v - lo) / span);
  const pts = vals.map((v, i) => [pad + ((W - 2 * pad) * i) / (vals.length - 1), y(v)]);
  return { pts, zero: y(0), lo, hi };
}

function sparkline(w, lg) {
  const months = w.cash?.months || [];
  const sp = sparkPoints(months.map((m) => m.balance));
  if (!sp) return null;
  const W = 300;
  const H = 64;
  const d = sp.pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  const area = `${d}L${sp.pts.at(-1)[0].toFixed(1)},${sp.zero.toFixed(1)}L${sp.pts[0][0].toFixed(1)},${sp.zero.toFixed(1)}Z`;
  const low = w.cash.low || months[0];
  const label = lt("bank.aria", {
    a: money(months[0].balance, lg),
    ma: months[0].label,
    b: money(months.at(-1).balance, lg),
    mb: months.at(-1).label,
    lo: money(low.balance, lg),
    mlo: low.label,
  }, lg); // prettier-ignore
  const svg = s("svg", { class: "lg-spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": label });
  svg.append(s("path", { class: "lg-spark-area", d: area }));
  if (sp.lo < 0) svg.append(s("line", { class: "lg-spark-zero", x1: 0, x2: W, y1: sp.zero, y2: sp.zero }));
  svg.append(s("path", { class: "lg-spark-line", d, "vector-effect": "non-scaling-stroke" }));
  const lowIdx = months.findIndex((m) => m.m === low.m);
  for (const [i, cls] of [[lowIdx, "is-low"], [months.length - 1, "is-end"]]) {
    if (i < 0) continue;
    const [x, y] = sp.pts[i];
    svg.append(s("circle", { class: `lg-spark-dot ${cls}`, cx: x, cy: y, r: 3.2, "vector-effect": "non-scaling-stroke" }));
  }
  return svg;
}

// ------------------------------------------------------------------ blocks

/** A proportional bar: its width set through CSSOM (the strict CSP refuses style attributes). */
function bar(width, cls = "") {
  const fill = h("span", { class: "lg-bar-fill" });
  if (fill.style) fill.style.inlineSize = `${Math.min(100, Math.max(0, width)).toFixed(1)}%`;
  return h("span", { class: `lg-bar ${cls}`.trim(), "aria-hidden": "true" }, fill);
}

function kpis(w, lg) {
  const ebe = (w.sig || []).find((r) => r.key === "ebe");
  const tiles = [
    [lt("turnover", {}, lg), w.turnover],
    [lt("net", {}, lg), w.net],
    [lt("ebe", {}, lg), ebe?.value],
    [lt("cash", {}, lg), w.cash?.closing],
  ].filter(([, v]) => num(v));
  return h(
    "dl",
    { class: "lg-kpis" },
    tiles.map(([k, v]) =>
      h("div", { class: "lg-kpi" }, h("dt", { text: k }), h("dd", { class: `num${v < 0 ? " is-neg" : ""}`, text: money(v, lg) })),
    ),
  );
}

function prevOf(w, key) {
  return (w.compare?.rows || []).find((r) => r.key === key) || null;
}

function cascade(w, lg) {
  const rows = w.sig || [];
  if (!rows.length) return null;
  const top = Math.max(Math.abs(w.turnover || 0), ...rows.map((r) => Math.abs(r.value || 0))) || 1;
  const list = h(
    "ol",
    { class: "lg-cascade" },
    rows.map((r) => {
      const width = Math.max(1.5, (100 * Math.abs(r.value)) / top);
      const p = prevOf(w, r.key);
      const parts = (r.parts || []).filter((x) => !x.subtotal);
      return h(
        "li",
        { class: `lg-row${r.key === "resultat_net" ? " is-net" : ""}${r.value < 0 ? " is-neg" : ""}`, "data-key": r.key },
        h(
          "details",
          { class: "lg-row-d" },
          h(
            "summary",
            { class: "lg-row-s" },
            h("span", { class: "lg-row-label", text: r.label }),
            h("span", { class: "lg-row-value num", text: money(r.value, lg) }),
            bar(width),
            p && h("span", { class: "lg-row-prev muted num", text: `${lt("sig.prev", { v: money(p.n1, lg) }, lg)}${p.pct !== null && p.pct !== undefined ? ` · ${pct(p.pct, lg)}` : ""}` }),
          ),
          h(
            "div",
            { class: "lg-row-body" },
            parts.length > 0 &&
              h(
                "ul",
                { class: "lg-parts" },
                parts.map((x) =>
                  h(
                    "li",
                    {},
                    h("span", { class: "lg-part-label", text: `${x.sign < 0 ? "− " : "+ "}${x.label}` }),
                    h("span", { class: "lg-part-value num", text: money(x.value, lg) }),
                    x.accounts?.length > 0 && h("span", { class: "lg-part-acc muted num", text: `${lt("sig.accounts", {}, lg)} ${x.accounts.join(", ")}` }),
                  ),
                ),
              ),
            h("p", { class: "lg-formula muted", text: `${lt("sig.formula", {}, lg)}${lg === "en" ? ": " : " : "}${r.formula}` }),
          ),
        ),
      );
    }),
  ); // prettier-ignore
  return h("section", { class: "lg-block", "data-block": "sig" }, h("h5", { class: "lg-label", text: lt("sig", {}, lg) }), list);
}

function bank(w, lg) {
  const c = w.cash;
  if (!c?.months?.length) return null;
  const sep = lg === "en" ? ": " : " : ";
  return h(
    "section",
    { class: "lg-block", "data-block": "cash" },
    h("h5", { class: "lg-label", text: lt("bank", {}, lg) }),
    h("div", { class: "lg-spark-wrap" }, sparkline(w, lg),
      h("p", { class: "lg-spark-axis muted num", "aria-hidden": "true" }, h("span", { text: c.months[0].label }), h("span", { text: c.months.at(-1).label }))),
    c.low && c.high && h("p", { class: "lg-line num", text: `${lt("bank.low", { v: money(c.low.balance, lg), m: c.low.label }, lg)} · ${lt("bank.high", { v: money(c.high.balance, lg), m: c.high.label }, lg)}` }),
    h(
      "details",
      { class: "lg-more" },
      h("summary", { text: lt("bank.months", {}, lg) }),
      h("table", { class: "lg-table num" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col", text: lt("bank.month", {}, lg) }), h("th", { scope: "col", text: lt("bank.balance", {}, lg) }))),
        h("tbody", {}, c.months.map((m) => h("tr", {}, h("th", { scope: "row", text: m.label }), h("td", { class: m.balance < 0 ? "is-neg" : "", text: money(m.balance, lg) }))))),
      c.accounts?.length > 0 && h("p", { class: "muted lg-small", text: `${lt("sig.accounts", {}, lg)}${sep}${c.accounts.join(", ")}` }),
    ),
  ); // prettier-ignore
}

function tierList(list, kind, lg) {
  if (!list?.length) return null;
  const shown = list.slice(0, 5);
  const rest = list.slice(5);
  const item = (t) =>
    h(
      "li",
      { class: "lg-tier" },
      h("span", { class: "lg-tier-name", text: t.label }),
      h("span", { class: "lg-tier-amount num", text: money(t.amount, lg) }),
      bar(Math.max(2, t.share || 0), "lg-bar-thin"),
      h("span", { class: "lg-tier-meta muted num", text: [num(t.share) ? pct(t.share, lg).replace(/^\+/, "") : "", t.line ? lt("tier.line", { v: money(t.biggest, lg), n: t.line }, lg) : "", Math.abs(t.balance) >= 0.5 ? lt("tier.due", { v: money(Math.abs(t.balance), lg) }, lg) : ""].filter(Boolean).join(" · ") }),
    ); // prettier-ignore
  return h(
    "div",
    { class: "lg-tiers-col" },
    h("h6", { class: "lg-sub", text: lt(kind, {}, lg) }),
    h("ol", { class: "lg-tiers" }, shown.map(item)),
    rest.length > 0 && h("details", { class: "lg-more" }, h("summary", { text: lt("tier.more", { n: rest.length }, lg) }), h("ol", { class: "lg-tiers", start: 6 }, rest.map(item))),
  ); // prettier-ignore
}

function tiers(w, lg) {
  if (!w.customers?.length && !w.suppliers?.length && !w.dso && !w.dpo) return null;
  const terms = [["dso", w.dso], ["dpo", w.dpo]].filter(([, d]) => d && num(d.days));
  return h(
    "section",
    { class: "lg-block", "data-block": "tiers" },
    h("h5", { class: "lg-label", text: lt("tiers", {}, lg) }),
    terms.length > 0 &&
      h("dl", { class: "lg-terms" },
        terms.map(([k, d]) => h("div", { class: "lg-term" }, h("dt", {}, h("abbr", { title: lt(`${k}.long`, {}, lg), text: lt(k, {}, lg) })), h("dd", { class: "num", text: daysText(d.days, lg) }), h("p", { class: "muted lg-small", text: lt(`${k}.long`, {}, lg) })))), // prettier-ignore
    h("div", { class: "lg-tiers-grid" }, tierList(w.customers, "customers", lg), tierList(w.suppliers, "suppliers", lg)),
  );
}

function balanceBlock(w, lg) {
  const b = w.balance;
  if (!b) return null;
  const bad = (b.journals || []).filter((j) => Math.abs(j.gap) >= 0.005);
  return h(
    "section",
    { class: "lg-block", "data-block": "balance" },
    h("h5", { class: "lg-label", text: lt("balance", {}, lg) }),
    b.ok
      ? h("p", { class: "lg-ok", text: lt("balance.ok", { v: money(b.debit, lg, true) }, lg) })
      : null,
    h(
      "details",
      { class: "lg-more", open: !b.ok || w.intent === "balance" ? true : null },
      h("summary", { text: lt("balance.detail", {}, lg) }),
      h("div", { class: "lg-scroll" },
        h("table", { class: "lg-table num" },
          h("thead", {}, h("tr", {}, ["journal", "debit", "credit", "gap"].map((k) => h("th", { scope: "col", text: lt(k, {}, lg) })))),
          h("tbody", {}, (b.journals || []).map((j) => h("tr", { class: Math.abs(j.gap) >= 0.005 ? "is-bad" : "" },
            h("th", { scope: "row", title: j.label || "", text: j.label ? `${j.code} · ${j.label}` : j.code }),
            h("td", { text: money(j.debit, lg, true) }), h("td", { text: money(j.credit, lg, true) }),
            h("td", { class: Math.abs(j.gap) >= 0.005 ? "is-neg" : "", text: money(j.gap, lg, true) })))))),
    ),
    !b.ok && b.unbalanced?.length > 0 &&
      h("div", {}, h("h6", { class: "lg-sub", text: lt("balance.entries", {}, lg) }),
        h("ul", { class: "lg-entries num" }, b.unbalanced.map((e) => h("li", { text: lt("balance.entry", { journal: e.journal, num: e.num, line: e.line, v: money(e.gap, lg, true) }, lg) })))),
    bad.length > 0 && h("p", { class: "muted lg-small", text: lt("balance.where", { list: bad.map((j) => j.code).join(", ") }, lg) }),
  ); // prettier-ignore
}

function warnings(w, lg) {
  const out = [];
  const sk = w.counts?.skipped || 0;
  if (sk > 0)
    out.push(h("p", { class: "lg-alarm lg-warn", role: "status", "data-alarm": "skipped" },
      h("span", { class: "lg-alarm-dot", "aria-hidden": "true", text: "!" }),
      h("span", { text: `${lt(sk === 1 ? "skipped.alarm1" : "skipped.alarm", { n: sk, line: (w.counts.skipped_lines || [])[0] || "" }, lg)}.` }))); // prettier-ignore
  const cl = w.closing?.count || 0;
  if (cl > 0)
    out.push(h("p", { class: "lg-note", "data-alarm": "closing", text: `${lt(cl === 1 ? "closing1" : "closing", { n: cl }, lg)}.` }));
  return out;
}

function alarm(w, lg) {
  const b = w.balance;
  if (!b || b.ok) return null;
  const bad = (b.journals || []).filter((j) => Math.abs(j.gap) >= 0.005).map((j) => j.code);
  return h(
    "p",
    { class: "lg-alarm", role: "status" },
    h("span", { class: "lg-alarm-dot", "aria-hidden": "true", text: "!" }),
    h("span", { text: `${lt("balance.bad", { v: money(Math.abs(b.gap), lg, true) }, lg)}${bad.length ? ` (${bad.join(", ")})` : ""}.` }),
  );
}

function compareBlock(w, lg) {
  if (w.compare_missing) return h("p", { class: "lg-note", text: lt("compare.missing", {}, lg) });
  const c = w.compare;
  if (!c?.rows?.length) return null;
  return h(
    "section",
    { class: "lg-block", "data-block": "compare" },
    h("h5", { class: "lg-label", text: lt(c.adjacent === false ? "compare.earlier" : "compare", { label: c.label }, lg) }),
    h("div", { class: "lg-scroll" },
      h("table", { class: "lg-table num lg-cmp" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col", text: "" }), ["compare.col.n1", "compare.col.n", "compare.col.d"].map((k) => h("th", { scope: "col", text: lt(k, {}, lg) })))),
        h("tbody", {}, c.rows.map((r) => {
          const days = r.unit === "days";
          const f = (v) => (days ? daysText(v, lg) : money(v, lg));
          return h("tr", {}, h("th", { scope: "row", text: r.label }), h("td", { text: f(r.n1) }), h("td", { text: f(r.n) }),
            h("td", { class: r.delta < 0 ? "is-neg" : "is-pos", text: num(r.pct) ? pct(r.pct, lg) : `${r.delta > 0 ? "+" : r.delta < 0 ? "−" : ""}${days ? daysText(Math.abs(r.delta), lg) : money(Math.abs(r.delta), lg)}` }));
        })))),
  ); // prettier-ignore
}

function checkLine(w, lg) {
  const c = w.check;
  if (!c) return null;
  const parts = [];
  if (c.harness) parts.push(lt("check.harness", {}, lg));
  else if (c.matched > 0) parts.push(c.matched === 1 ? lt("check1", {}, lg) : lt("check", { n: c.matched }, lg));
  if (c.dropped > 0) parts.push(lt(c.dropped > 1 ? "check.dropped.many" : "check.dropped", { n: c.dropped }, lg));
  if (!parts.length) return null;
  return h("p", { class: "lg-check", text: parts.join(" · ") });
}

function method(w, lg) {
  const m = w.method || {};
  const sep = lg === "en" ? ": " : " : ";
  const checks = (w.identities || []).map((c) => `${lt(`id.${c.key}`, {}, lg)} (${c.ok ? lt("method.ok", {}, lg) : lt("method.ko", {}, lg)})`).join(lg === "en" ? "; " : " ; ");
  const f = w.format || {};
  const days = w.dso?.period_days || w.dpo?.period_days || w.period?.days;
  return h(
    "details",
    { class: "lg-method" },
    h("summary", { text: lt("method", {}, lg) }),
    h("p", { text: lt("method.intro", { v: m.version || "" }, lg) }),
    (m.headings || []).length > 0 &&
      h("ul", { class: "lg-map" }, m.headings.map((x) => h("li", {}, h("span", { text: x.label }), h("span", { class: "muted num lg-map-acc", text: lt("method.map", { pcg: x.pcg, found: x.found.join(", ") }, lg) })))),
    h("p", { text: lt("method.bank", {}, lg) }),
    days && h("p", { text: lt("method.dso", { n: days }, lg) }),
    checks && h("p", { text: lt("method.checks", { list: checks }, lg) }),
    f.separator && h("p", { class: "muted", text: lt("method.format", { sep: lt(`sep.${f.separator}`, {}, lg), enc: f.encoding === "cp1252" ? "Windows-1252" : "UTF-8", variant: lt(`variant.${f.variant}`, {}, lg) }, lg) }),
    w.counts?.skipped > 0 && h("p", { class: "muted", text: lt("skipped", { n: w.counts.skipped, line: (w.counts.skipped_lines || [])[0] || "" }, lg) }),
    h("p", { class: "lg-strong", text: lt("method.not", {}, lg) }),
  ); // prettier-ignore
}

const ORDER = {
  overview: ["sig", "cash", "tiers", "balance"],
  sig: ["sig", "cash", "tiers", "balance"],
  cash: ["cash", "sig", "tiers", "balance"],
  tiers: ["tiers", "sig", "cash", "balance"],
  balance: ["balance", "sig", "cash", "tiers"],
  compare: ["compare", "sig", "cash", "tiers", "balance"],
  export: ["sig", "cash", "tiers", "balance"],
  slides: ["sig", "cash", "tiers", "balance"],
};

export function renderLedger(w) {
  if (!w || w.type !== "ledger") return null;
  const lg = langOf(w);
  const id = `w-ledger-${Math.random().toString(36).slice(2, 8)}`;
  if (w.error)
    return h(
      "section",
      { class: "widget widget-ledger", "data-widget": "ledger", "aria-labelledby": id },
      h("h3", { class: "eyebrow widget-title", text: lt("title", {}, lg) }),
      h("h4", { class: "lg-title", id, text: lt("error", {}, lg) }),
      h("p", { class: "lg-note", text: w.error }),
      h("footer", { class: "widget-source" }, h("span", { text: w.name || "" })),
    );
  const blocks = {
    sig: () => cascade(w, lg),
    cash: () => bank(w, lg),
    tiers: () => tiers(w, lg),
    balance: () => balanceBlock(w, lg),
    compare: () => compareBlock(w, lg),
  };
  const order = ORDER[w.intent] || ORDER.overview;
  const p = w.period || {};
  return h(
    "section",
    { class: "widget widget-ledger", "data-widget": "ledger", "data-intent": w.intent || "overview", "aria-labelledby": id },
    h("h3", { class: "eyebrow widget-title", text: lt("title", {}, lg) }),
    h(
      "div",
      { class: "lg-head" },
      h("h4", { class: "lg-title", id, text: cap(p.label || "") }),
      h("p", { class: "lg-meta muted num", text: [lt("span", { start: fmtDate(p.start, lg), end: fmtDate(p.end, lg) }, lg), lt("counts", w.counts || {}, lg)].join(" · ") }),
    ),
    alarm(w, lg),
    warnings(w, lg),
    kpis(w, lg),
    w.intent !== "compare" && w.compare_missing ? compareBlock(w, lg) : null,
    order.map((k) => blocks[k]?.()),
    w.export?.name && h("p", { class: "lg-export", text: lt("export", { name: w.export.name }, lg) }),
    checkLine(w, lg),
    method(w, lg),
    h(
      "footer",
      { class: "widget-source" },
      h("span", { text: `${lt("source", {}, lg)}${lg === "en" ? ": " : " : "}` }),
      h("strong", { text: w.source?.label || "" }),
      w.source?.detail ? `, ${w.source.detail}` : "",
      w.license?.label ? ` · ${w.license.label}` : "",
    ),
  ); // prettier-ignore
}

/** The card's next steps (the engine wrote them: « Comparer à N-1 », « 3 diapos pour le CA », « Exporter… »). */
export function ledgerAsks(w) {
  return (w?.asks || []).filter((a) => a && typeof a.label === "string" && typeof a.prompt === "string");
}

/** Plain-text summary (copy, Markdown export). */
export function ledgerText(w, markdown = false) {
  if (!w || w.type !== "ledger") return "";
  const lg = langOf(w);
  if (w.error) return `${lt("title", {}, lg)} — ${w.error}`;
  const sep = lg === "en" ? ": " : " : ";
  const b = markdown ? (x) => `**${x}**` : (x) => x;
  const lines = [`${b(lt("title", {}, lg))} — ${cap(w.period?.label || "")} (${lt("counts", w.counts || {}, lg)})`];
  if (w.counts?.skipped > 0) lines.push(`${lt(w.counts.skipped === 1 ? "skipped.alarm1" : "skipped.alarm", { n: w.counts.skipped, line: (w.counts.skipped_lines || [])[0] || "" }, lg)}.`);
  lines.push(`${lt("turnover", {}, lg)}${sep}${money(w.turnover, lg)}`);
  for (const r of w.sig || []) lines.push(`${r.label}${sep}${money(r.value, lg)}`);
  if (w.cash?.months?.length) lines.push(`${lt("cash", {}, lg)}${sep}${money(w.cash.closing, lg)}`);
  if (w.dso) lines.push(`DSO${sep}${daysText(w.dso.days, lg)}`);
  if (w.dpo) lines.push(`DPO${sep}${daysText(w.dpo.days, lg)}`);
  if (w.balance)
    lines.push(w.balance.ok ? lt("balance.ok", { v: money(w.balance.debit, lg, true) }, lg) : `${lt("balance.bad", { v: money(Math.abs(w.balance.gap), lg, true) }, lg)}.`);
  lines.push(`${lt("source", {}, lg)}${sep}${w.source?.label || ""}, ${w.source?.detail || ""} · ${lt("method.not", {}, lg)}`);
  return lines.join("\n");
}

export const LEDGER_RENDER = { ledger: renderLedger };
