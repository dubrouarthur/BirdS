// Unit tests of the verification card's pure parts (identifier.js): strings in both languages, the verdict line,
// the checks and facts rows, the next asks and the plain-text copy. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import {
  IDENT_STRINGS,
  checkRows,
  factRows,
  identifierAsks,
  identifierText,
  verdictLine,
} from "../../birds/web/static/identifier.js";

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = IDENT_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

const IBAN = {
  type: "identifier",
  kind: "iban",
  status: "valid",
  local: true,
  value: "FR14 2004 1010 0505 0001 3M02 606",
  country: { code: "FR", name: "France" },
  expected_length: 27,
  length: 27,
  bank_code: "20041",
  branch_code: "01005",
  bank: "La Banque Postale",
  checks: [
    { id: "country", ok: true },
    { id: "length", ok: true },
    { id: "mod97", ok: true },
    { id: "rib", ok: true },
    { id: "<b>", ok: true },
  ],
  sources: [{ label: "Calcul de Bird (ISO 13616, ISO 7064, clé de Luhn)", url: "", license: { label: "normes publiques, aucun envoi" } }],
};

test("an IBAN card: every check with its result, the bank from its code, nothing unknown shown", () => {
  const rows = checkRows(IBAN);
  assert.deepEqual(rows.map((r) => r.id), ["country", "length", "mod97", "rib"]);
  assert.equal(rows[1].detail, "27 caractères, 27 attendus");
  assert.ok(rows.every((r) => r.state === true));
  assert.deepEqual(factRows(IBAN), [
    ["Pays", "France (FR)"],
    ["Banque", "La Banque Postale (code banque 20041)"],
    ["Code guichet", "01005"],
  ]);
  assert.deepEqual(factRows({ ...IBAN, bank: undefined })[1], ["Banque", "Code banque 20041"]);
  assert.equal(verdictLine(IBAN), IDENT_STRINGS.fr["sub.iban.valid"]);
  assert.deepEqual(identifierAsks(IBAN), []);
});

test("a wrong check is said in words; a check that could not be made is « non vérifié »", () => {
  const bad = { ...IBAN, status: "invalid", checks: [{ id: "length", ok: false }, { id: "mod97", ok: null }], length: 26 };
  const rows = checkRows(bad);
  assert.equal(rows[0].detail, "26 caractères, 27 attendus");
  assert.deepEqual([rows[1].state, rows[1].detail], [null, "non vérifié"]);
  assert.match(identifierText(bad), /^IBAN FR14 2004 1010 0505 0001 3M02 606 : Non valide\n/);
});

const SIRET = {
  type: "identifier",
  kind: "siret",
  status: "valid",
  value: "383 474 814 00027",
  siren: "383474814",
  vat: "FR89383474814",
  company: { found: true, name: "AIRBUS", status: "active", commune: "BLAGNAC", url: "https://annuaire-entreprises.data.gouv.fr/entreprise/383474814" },
  checks: [{ id: "digits", ok: true }, { id: "luhn", ok: true }, { id: "siren", ok: true }, { id: "register", ok: true }],
  sources: [
    { label: "Calcul de Bird", url: "", license: { label: "normes publiques" } },
    { label: "Annuaire des entreprises", url: "https://annuaire-entreprises.data.gouv.fr/", license: { label: "Licence Ouverte 2.0", url: "https://www.etalab.gouv.fr/licence-ouverte-open-licence/" } },
  ],
};

test("a SIRET card names its company, gives the computed VAT number and offers both next asks", () => {
  assert.deepEqual(factRows(SIRET), [["Entreprise", "AIRBUS · active · BLAGNAC"], ["N° de TVA calculé", "FR89383474814"]]);
  assert.equal(checkRows(SIRET)[3].detail, "numéro trouvé");
  assert.deepEqual(identifierAsks(SIRET), ["Fiche de la société 383474814", "Vérifie le numéro de TVA FR89383474814"]);
  const text = identifierText(SIRET, true);
  assert.match(text, /SIRET 383 474 814 00027 : Valide/);
  assert.match(text, /\[Annuaire des entreprises \(Licence Ouverte 2\.0\)\]\(https:\/\/annuaire-entreprises\.data\.gouv\.fr\/\)$/);
  assert.equal(checkRows({ ...SIRET, checks: [{ id: "register", ok: null }] })[0].detail, "service injoignable");
});

test("a VAT card: VIES's holder and date, « format only » when VIES is down, the two kinds of invalid", () => {
  const vat = {
    type: "identifier",
    kind: "vat",
    status: "valid",
    local: true,
    value: "FR 89383474814",
    siren: "383474814",
    country: { code: "FR", name: "France" },
    vies: { state: "registered", name: "SAS AIRBUS", address: "2 RPT EMILE DEWOITINE 31700 BLAGNAC", date: "2026-11-30" },
    checks: [{ id: "country", ok: true }, { id: "format", ok: true }, { id: "key", ok: true }, { id: "vies", ok: true }],
  };
  const facts = Object.fromEntries(factRows(vat));
  assert.equal(facts["Titulaire (VIES)"], "SAS AIRBUS");
  assert.equal(facts["Vérifié le"], "30 novembre 2026");
  assert.deepEqual(identifierAsks(vat), ["Fiche de la société 383474814"]);
  const down = { ...vat, status: "format_only", vies: { state: "unavailable" }, checks: [{ id: "vies", ok: null }] };
  assert.equal(verdictLine(down), IDENT_STRINGS.fr["sub.vat.format_only"]);
  assert.equal(checkRows(down)[0].detail, "service ou État membre indisponible");
  assert.ok(!factRows(down).some(([k]) => k.includes("VIES")));
  assert.equal(verdictLine({ ...vat, status: "invalid", local: false }), IDENT_STRINGS.fr["sub.vat.invalid.local"]);
  assert.equal(verdictLine({ ...vat, status: "invalid", local: true }), IDENT_STRINGS.fr["sub.vat.invalid.vies"]);
  assert.equal(factRows({ ...vat, vies: { state: "registered", name: "", date: "2026-11-30" } })[2][1], "non communiqué par l'État membre");
  state.prefs.lang = "en";
  assert.match(identifierText(vat), /^VAT number FR 89383474814: Valid\n/);
  state.prefs.lang = "fr";
});

// WCAG contrast of the verdict colours on their backgrounds, light and dark (app.css tokens)
function lum(hex) {
  const v = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}
const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);

test("the verdict's ink holds 4.5:1 on its soft background in both themes", () => {
  const css = readFileSync(new URL("../../birds/web/static/app.css", import.meta.url), "utf8");
  const root = css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {")));
  const dark = css.slice(css.indexOf(':root[data-theme="dark"]'));
  const tok = (block, name) => new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(block)[1];
  for (const block of [root, dark])
    for (const [ink, bg] of [["eco", "eco-soft"], ["danger-ink", "danger-bg"], ["warn-ink", "warn-bg"]])
      assert.ok(ratio(tok(block, ink), tok(block, bg)) >= 4.5, `${ink} on ${bg}`);
});
