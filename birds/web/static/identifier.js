// Verification card under an answer (check_identifier): an IBAN, a SIREN / SIRET or a VAT number, the verdict in
// words with an icon (never colour alone), each check made (country, length, mod 97, Luhn key, the register,
// VIES) with its result, what the number says (country, bank, company, VAT number), a copy button and the next
// asks. Data come only from the server's widget (computed by the harness, the company register, VIES), never from
// model text; built with h() only (text nodes, no innerHTML with data).
import { button, copyText, h, icon, state } from "./core.js";
import { safeUrl } from "./markdown.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
const locale = () => (lang() === "en" ? "en-GB" : "fr-FR");

export const IDENT_STRINGS = {
  fr: {
    title: "Vérification",
    "kind.iban": "IBAN",
    "kind.siren": "SIREN",
    "kind.siret": "SIRET",
    "kind.vat": "N° de TVA",
    "status.valid": "Valide",
    "status.invalid": "Non valide",
    "status.format_only": "Format correct, non confirmé",
    "sub.iban.valid": "Bien formé : pays, longueur et clé de contrôle sont justes.",
    "sub.iban.invalid": "Cet IBAN ne peut pas exister tel qu'il est écrit.",
    "sub.siren.valid": "La clé de contrôle est juste.",
    "sub.siren.invalid": "Ce numéro ne peut pas exister tel qu'il est écrit.",
    "sub.vat.valid": "Enregistré dans VIES pour les échanges intracommunautaires.",
    "sub.vat.invalid.local": "Ce numéro ne respecte pas les règles de son pays.",
    "sub.vat.invalid.vies": "VIES ne connaît pas ce numéro à la date demandée.",
    "sub.vat.format_only": "VIES n'a pas répondu : seule la forme du numéro est vérifiée. Réessayez plus tard.",
    checks: "Contrôles",
    "check.country": "Code pays",
    "check.length": "Longueur",
    "check.mod97": "Clé de contrôle (mod 97)",
    "check.rib": "Clé RIB",
    "check.digits": "Nombre de chiffres",
    "check.luhn": "Clé de Luhn",
    "check.siren": "SIREN (9 premiers chiffres)",
    "check.register": "Annuaire des entreprises",
    "check.format": "Format du pays",
    "check.key": "Clé française",
    "check.vies": "Registre VIES",
    "ok.true": "conforme",
    "ok.false": "non conforme",
    "ok.null": "non vérifié",
    "detail.length": "{n} caractères, {want} attendus",
    "detail.register.true": "numéro trouvé",
    "detail.register.false": "aucun établissement sous ce numéro",
    "detail.register.null": "service injoignable",
    "detail.vies.true": "numéro enregistré",
    "detail.vies.false": "numéro non enregistré",
    "detail.vies.null": "service ou État membre indisponible",
    "detail.key.letters": "clé en lettres : confirmée par VIES seulement",
    country: "Pays",
    bank: "Banque",
    "bank.code": "code banque {code}",
    "bank.unknown": "Code banque {code}",
    branch: "Code guichet",
    company: "Entreprise",
    "company.active": "active",
    "company.closed": "cessée",
    vat: "N° de TVA calculé",
    siren: "SIREN",
    holder: "Titulaire (VIES)",
    "holder.none": "non communiqué par l'État membre",
    address: "Adresse (VIES)",
    asof: "Vérifié le",
    "note.iban": "Un IBAN valide est bien formé ; cela ne prouve ni que le compte existe ni à qui il appartient.",
    "note.private.iban": "Calculé par Bird : cet IBAN n'a été envoyé à aucun service.",
    "note.private.vat": "Le numéro a été soumis à VIES pour ce contrôle ; Bird ne le conserve pas.",
    "note.private.siren": "La clé est calculée par Bird ; le numéro est cherché dans l'annuaire public.",
    copy: "Copier le résultat",
    copied: "Résultat copié",
    next: "Pour continuer",
    "ask.company": "Fiche de la société {siren}",
    "ask.vat": "Vérifie le numéro de TVA {vat}",
    data: "Données",
  },
  en: {
    title: "Verification",
    "kind.iban": "IBAN",
    "kind.siren": "SIREN",
    "kind.siret": "SIRET",
    "kind.vat": "VAT number",
    "status.valid": "Valid",
    "status.invalid": "Not valid",
    "status.format_only": "Right format, not confirmed",
    "sub.iban.valid": "Well formed: country, length and check digits are right.",
    "sub.iban.invalid": "This IBAN cannot exist as written.",
    "sub.siren.valid": "The check key is right.",
    "sub.siren.invalid": "This number cannot exist as written.",
    "sub.vat.valid": "Registered in VIES for intra-community trade.",
    "sub.vat.invalid.local": "This number does not follow its country's rules.",
    "sub.vat.invalid.vies": "VIES does not know this number on the date asked.",
    "sub.vat.format_only": "VIES did not answer: only the number's form is checked. Try again later.",
    checks: "Checks",
    "check.country": "Country code",
    "check.length": "Length",
    "check.mod97": "Check digits (mod 97)",
    "check.rib": "RIB key",
    "check.digits": "Number of digits",
    "check.luhn": "Luhn key",
    "check.siren": "SIREN (first 9 digits)",
    "check.register": "French company register",
    "check.format": "Country format",
    "check.key": "French key",
    "check.vies": "VIES register",
    "ok.true": "right",
    "ok.false": "wrong",
    "ok.null": "not checked",
    "detail.length": "{n} characters, {want} expected",
    "detail.register.true": "number found",
    "detail.register.false": "no establishment under this number",
    "detail.register.null": "service unreachable",
    "detail.vies.true": "number registered",
    "detail.vies.false": "number not registered",
    "detail.vies.null": "service or member state unavailable",
    "detail.key.letters": "a key with letters: confirmed by VIES only",
    country: "Country",
    bank: "Bank",
    "bank.code": "bank code {code}",
    "bank.unknown": "Bank code {code}",
    branch: "Branch code",
    company: "Company",
    "company.active": "active",
    "company.closed": "closed",
    vat: "Computed VAT number",
    siren: "SIREN",
    holder: "Holder (VIES)",
    "holder.none": "not given by the member state",
    address: "Address (VIES)",
    asof: "Checked on",
    "note.iban": "A valid IBAN is well formed; it proves neither that the account exists nor whose it is.",
    "note.private.iban": "Computed by Bird: this IBAN was sent to no service.",
    "note.private.vat": "The number was submitted to VIES for this check; Bird does not keep it.",
    "note.private.siren": "The key is computed by Bird; the number is looked up in the public register.",
    copy: "Copy the result",
    copied: "Result copied",
    next: "Next steps",
    "ask.company": "Company record {siren}",
    "ask.vat": "Check the VAT number {vat}",
    data: "Data",
  },
};

export function it(key, vars) {
  let s = IDENT_STRINGS[lang()][key] ?? IDENT_STRINGS.fr[key] ?? key;
  for (const [k, v] of Object.entries(vars || {}))
    s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

const KINDS = ["iban", "siren", "siret", "vat"];
const STATUSES = ["valid", "invalid", "format_only"];
const kindOf = (w) => (KINDS.includes(w?.kind) ? w.kind : "iban");
const statusOf = (w) => (STATUSES.includes(w?.status) ? w.status : "invalid");
const family = (kind) => (kind === "siret" ? "siren" : kind);
const tri = (ok) => (ok === true ? "true" : ok === false ? "false" : "null");

/** The sentence under the verdict, from the card's own fields. */
export function verdictLine(w) {
  const kind = family(kindOf(w));
  const st = statusOf(w);
  if (kind === "vat" && st === "invalid")
    return it(w.local === false ? "sub.vat.invalid.local" : "sub.vat.invalid.vies");
  return it(`sub.${kind}.${st}`);
}

/** [{label, state: true | false | null, detail}] for the checks the server made, in its order. */
export function checkRows(w) {
  return (Array.isArray(w?.checks) ? w.checks : [])
    .filter((c) => c && IDENT_STRINGS.fr[`check.${c.id}`])
    .map((c) => {
      const ok = c.ok === true ? true : c.ok === false ? false : null;
      let detail = it(`ok.${tri(ok)}`);
      if (c.id === "length" && w.expected_length)
        detail = it("detail.length", { n: w.length ?? "?", want: w.expected_length });
      if (c.id === "register" || c.id === "vies") detail = it(`detail.${c.id}.${tri(ok)}`);
      return { id: c.id, label: it(`check.${c.id}`), state: ok, detail };
    })
    .concat(
      w?.letter_key
        ? [{ id: "key", label: it("check.key"), state: null, detail: it("detail.key.letters") }]
        : [],
    );
}

/** [[label, value]] of what the number says: country, bank, company, VAT number, VIES holder. */
export function factRows(w) {
  const rows = [];
  const c = w?.country;
  if (c?.code) rows.push([it("country"), c.name ? `${c.name} (${c.code})` : c.code]);
  if (w?.bank_code)
    rows.push(
      w.bank
        ? [it("bank"), `${w.bank} (${it("bank.code", { code: w.bank_code })})`]
        : [it("bank"), it("bank.unknown", { code: w.bank_code })],
    );
  if (w?.branch_code) rows.push([it("branch"), w.branch_code]);
  const co = w?.company;
  if (co?.found && co.name) {
    const state = it(co.status === "active" ? "company.active" : "company.closed");
    rows.push([it("company"), [co.name, state, co.commune].filter(Boolean).join(" · ")]);
  }
  if (w?.vat) rows.push([it("vat"), w.vat]);
  if (kindOf(w) === "vat" && w?.siren) rows.push([it("siren"), w.siren]);
  const v = w?.vies;
  if (v?.state === "registered") {
    rows.push([it("holder"), v.name || it("holder.none")]);
    if (v.address) rows.push([it("address"), v.address]);
  }
  if (v?.date && /^\d{4}-\d{2}-\d{2}$/.test(v.date) && v.state !== "unavailable")
    rows.push([
      it("asof"),
      new Intl.DateTimeFormat(locale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(
        new Date(`${v.date}T12:00:00Z`),
      ),
    ]);
  return rows;
}

/** The card's next asks: the company record behind a number, the VAT number computed from a SIREN. */
export function identifierAsks(w) {
  const asks = [];
  const siren = /^\d{9}$/.test(String(w?.siren || "")) ? w.siren : "";
  if (siren && (w.company?.found || kindOf(w) === "vat")) asks.push(it("ask.company", { siren }));
  if (w?.vat && statusOf(w) === "valid") asks.push(it("ask.vat", { vat: w.vat }));
  return asks.slice(0, 3);
}

const sourcesOf = (w) =>
  (Array.isArray(w?.sources) ? w.sources : []).filter((s) => s && s.label).slice(0, 3);

/** Plain-text summary (copy button, « copier la réponse », Markdown export). */
export function identifierText(w, markdown = false) {
  if (!w || w.type !== "identifier") return "";
  const sep = lang() === "en" ? ": " : " : ";
  const lines = [
    `${it(`kind.${kindOf(w)}`)} ${w.value || ""}${sep}${it(`status.${statusOf(w)}`)}`,
    verdictLine(w),
    ...checkRows(w).map((c) => `- ${c.label}${sep}${c.detail}`),
    ...factRows(w).map(([k, v]) => `${k}${sep}${v}`),
  ];
  const src = sourcesOf(w)
    .map((s) => {
      const text = `${s.label}${s.license?.label ? ` (${s.license.label})` : ""}`;
      return markdown && safeUrl(s.url || "") ? `[${text}](${s.url})` : text;
    })
    .join(" ; ");
  if (src) lines.push(`${it("data")}${sep}${src}`);
  return lines.join("\n");
}

const ext = (href, label) => {
  const url = safeUrl(href || "");
  return url
    ? h(
        "a",
        {
          class: "widget-link",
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

function nextSteps(asks) {
  const list = [...new Set(asks.filter(Boolean))].slice(0, 3);
  if (!list.length) return null;
  return h(
    "div",
    { class: "od-next", role: "group", "aria-label": it("next") },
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

const STATE_ICON = { true: "check", false: "cross", null: "minus" };
const STATUS_ICON = { valid: "check", invalid: "cross", format_only: "alert" };

export function renderIdentifier(w) {
  if (!w || !w.value) return null;
  const id = `w-ident-${Math.random().toString(36).slice(2, 8)}`;
  const kind = kindOf(w);
  const st = statusOf(w);
  const checks = checkRows(w);
  const facts = factRows(w);
  const fam = family(kind);
  const co = w.company;
  return h(
    "section",
    {
      class: "widget widget-identifier od-card",
      "aria-labelledby": id,
      "data-widget": "identifier",
      "data-kind": kind,
      "data-status": st,
    },
    h("h3", { class: "eyebrow widget-title", id, text: it("title") }),
    h(
      "div",
      { class: "id-head" },
      h("span", { class: "pill id-kind", text: it(`kind.${kind}`) }),
      h("p", { class: "id-value num", translate: "no", text: w.value }),
    ),
    h(
      "div",
      { class: `id-verdict is-${st}`, role: "status" },
      h("span", { class: "id-verdict-icon", "aria-hidden": "true" }, icon(STATUS_ICON[st])),
      h(
        "div",
        { class: "id-verdict-text" },
        h("p", { class: "id-verdict-main", text: it(`status.${st}`) }),
        h("p", { class: "id-verdict-sub", text: verdictLine(w) }),
      ),
    ),
    checks.length > 0 &&
      h(
        "div",
        { class: "id-block" },
        h("h4", { class: "id-block-title muted", text: it("checks") }),
        h(
          "ul",
          { class: "id-checks" },
          checks.map((c) =>
            h(
              "li",
              { class: `id-check is-${tri(c.state)}` },
              h("span", { class: "id-check-icon", "aria-hidden": "true" }, icon(STATE_ICON[tri(c.state)])),
              h("span", { class: "id-check-label", text: c.label }),
              h("span", { class: "id-check-detail", text: c.detail }),
            ),
          ),
        ),
      ),
    facts.length > 0 &&
      h(
        "dl",
        { class: "kv id-facts" },
        facts.map(([k, v]) =>
          h("div", {}, h("dt", { text: k }), h("dd", { class: "id-fact", text: v })),
        ),
      ),
    fam === "iban" && st === "valid" && h("p", { class: "widget-note", text: it("note.iban") }),
    h(
      "p",
      { class: "id-private muted" },
      icon("shield"),
      h("span", { text: it(`note.private.${fam}`) }),
    ),
    h(
      "p",
      { class: "place-actions id-actions" },
      co?.found && co.url && ext(co.url, co.name),
      button("btn-outline btn-small", "copy", it("copy"), () => copyText(identifierText(w), it("copied"))),
    ),
    nextSteps(identifierAsks(w)),
    h(
      "footer",
      { class: "widget-source od-source" },
      h("span", { text: `${it("data")}${lang() === "en" ? ":" : " :"} ` }),
      sourcesOf(w).map((s, i) => [
        i > 0 && " · ",
        ext(s.url, s.label),
        s.license?.label && [" · ", ext(s.license.url, s.license.label)],
      ]),
    ),
  );
}

export const IDENT_RENDER = { identifier: renderIdentifier };
