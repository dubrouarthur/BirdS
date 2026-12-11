// Unit tests of the medicine card (medicine.js): strings in both languages, the record of one speciality (the
// database's own words kept in French, the mandatory « not medical advice, ask your doctor or pharmacist » note, the
// official page, source, licence and the base's update date), the list of the specialities a name matches (the reader
// picks; a pick sends an ask with the database's code), the plain-text copy, nothing from a hostile string interpreted.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const sent = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};
globalThis.document.dispatchEvent = (e) => sent.push([e.type, e.detail]);

const { state } = await import("../../birds/web/static/core.js");
const { MEDICINE_STRINGS, brandOf, fmtDay, listTitle, medicineAsks, medicineText, packLine, renderMedicine, substanceLine } = await import(
  "../../birds/web/static/medicine.js"
);

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = MEDICINE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("both languages carry the mandatory wording: reference, not advice, no dosage, ask a doctor or pharmacist", () => {
  assert.match(MEDICINE_STRINGS.fr.note, /pas un avis médical/);
  assert.match(MEDICINE_STRINGS.fr.note, /ni posologie ni conseil de prise/);
  assert.match(MEDICINE_STRINGS.fr.note, /demandez à votre médecin ou à votre pharmacien/);
  assert.match(MEDICINE_STRINGS.en.note, /not medical advice/);
  assert.match(MEDICINE_STRINGS.en.note, /ask your doctor or pharmacist/);
});

const STAMP = {
  updated: "2026-11-30",
  built: "2026-12-09",
  stale: false,
  asof: "2026-12-09",
  source: { label: "Base de données publique des médicaments (ANSM, HAS, UNCAM)", url: "https://base-donnees-publique.medicaments.gouv.fr/" },
  license: { label: "Licence Ouverte", url: "https://base-donnees-publique.medicaments.gouv.fr/telechargement" },
};
// a record as the tool builds it from the database's real rows of 2026-12-09 (clomipramine Viatris 75 mg), with one
// real HAS opinion of another speciality added to cover that block
const W = {
  type: "medicine",
  v: 1,
  mode: "medicine",
  query: "clomipramine",
  med: {
    cis: "63066063",
    name: "CLOMIPRAMINE VIATRIS 75 mg, comprimé pelliculé sécable",
    form: "comprimé pelliculé sécable",
    routes: ["orale"],
    holders: ["VIATRIS SANTE"],
    amm: { status: "Autorisation active", procedure: "Procédure nationale", date: "1999-12-16", eu: "" },
    marketed: "Commercialisée",
    flag: "",
    watch: false,
    atc: "N06AA04",
    substances: [{ name: "CHLORHYDRATE DE CLOMIPRAMINE", dose: "75 mg", per: "un comprimé" }],
    rx: ["liste I"],
    packs: [
      { label: "plaquette(s) thermoformée(s) PVC-aluminium de 20 comprimé(s)", state: "Déclaration de commercialisation", date: "2000-10-03", rate: "65 %", price: "3,61", fee: "1,02", agreed: "oui", note: "" },
    ],
    more_packs: 2,
    generic: { id: "279", label: "CLOMIPRAMINE (CHLORHYDRATE DE) 75 mg - ANAFRANIL 75 mg, comprimé pelliculé sécable.", type: "generic", size: 1 },
    smr: [{ date: "2026-09-16", value: "Important", reason: "Réévaluation SMR et ASMR", text: "Le service médical rendu est important dans l'indication de l'AMM.", url: "https://www.has-sante.fr/jcms/p_4455487" }],
    asmr: [{ date: "2026-09-16", value: "V", reason: "Réévaluation SMR et ASMR", text: "", url: "" }],
    info: [{ from: "2026-10-07", to: "2027-10-07", title: "Rapport de pharmacovigilance", url: "https://ansm.sante.fr/actualites/rapport" }],
    supply: [{ code: "2", status: "Tension d'approvisionnement", since: "2026-12-07", updated: "2026-12-09", back: "", url: "https://ansm.sante.fr/disponibilites-des-produits-de-sante/medicaments/clomipramine", cip13: "" }],
    page: "https://base-donnees-publique.medicaments.gouv.fr/medicament/63066063/extrait",
  },
  ...STAMP,
};
const LIST = {
  type: "medicine",
  v: 1,
  mode: "list",
  query: "spasfon",
  how: "name",
  total: 14,
  items: [
    { cis: "62944693", name: "SPASFON LYOC 80 mg, lyophilisat oral", substances: "PHLOROGLUCINOL HYDRATÉ", marketed: true },
    { cis: "64970338", name: "SPASFON LYOC 160 mg, lyophilisat oral", substances: "PHLOROGLUCINOL DIHYDRATÉ", marketed: false },
  ],
  page: "https://base-donnees-publique.medicaments.gouv.fr/",
  ...STAMP,
};

test("the database's words in a line: a substance with its strength, a pack with its rate, price and fee", () => {
  assert.equal(substanceLine(W.med.substances[0]), "CHLORHYDRATE DE CLOMIPRAMINE 75 mg (pour un comprimé)");
  assert.equal(substanceLine({ name: "X", dose: "", per: "un comprimé" }), "X");
  assert.equal(packLine(W.med.packs[0]), "Remboursement : 65 % · Prix : 3,61 € (dont honoraire de dispensation 1,02 €)");
  assert.equal(packLine({ rate: "", price: "" }), "Remboursement : non indiqué dans la base"); // never « not reimbursed » on a guess
  assert.equal(brandOf("DOLIPRANE 1000 mg, comprimé"), "DOLIPRANE");
  assert.equal(brandOf("AMOXICILLINE ACIDE CLAVULANIQUE VIATRIS 500 mg/62,5 mg"), "AMOXICILLINE ACIDE CLAVULANIQUE VIATRIS");
  assert.equal(brandOf("5 FU"), "");
  assert.equal(fmtDay("2026-11-30"), "30 novembre 2026");
});

test("the record: every block in the source's words, the mandatory note, the official page, source, licence, dates", () => {
  const el = renderMedicine(W);
  assert.equal(el.getAttribute("data-widget"), "medicine");
  assert.equal(el.getAttribute("data-mode"), "medicine");
  assert.equal(el.getAttribute("data-cis"), "63066063");
  const text = el.textContent;
  assert.match(text, /CLOMIPRAMINE VIATRIS 75 mg, comprimé pelliculé sécable/);
  assert.match(text, /comprimé pelliculé sécable · orale · VIATRIS SANTE/);
  assert.match(text, /Commercialisée/);
  assert.match(text, /Autorisation active/);
  assert.match(text, /Procédure nationale · AMM du 16 décembre 1999 · Code ATC N06AA04/);
  assert.match(text, /Disponibilité \(ANSM\) : Tension d'approvisionnement, depuis le 7 décembre 2026/);
  assert.match(text, /Substances actives.*CHLORHYDRATE DE CLOMIPRAMINE 75 mg \(pour un comprimé\)/);
  assert.match(text, /Prescription et délivrance.*liste I/);
  assert.match(text, /Remboursement : 65 % · Prix : 3,61 €/);
  assert.match(text, /Déclaration de commercialisation, le 3 octobre 2000/);
  assert.match(text, /\+ 2 autres présentations sur la fiche officielle/);
  assert.match(text, /Groupe générique.*Générique · CLOMIPRAMINE \(CHLORHYDRATE DE\) 75 mg - ANAFRANIL/);
  assert.match(text, /Service médical rendu \(SMR\) : Important · 16 septembre 2026/);
  assert.match(text, /Amélioration du service médical rendu \(ASMR\) : V/);
  assert.match(text, /Informations de sécurité \(ANSM\).*Rapport de pharmacovigilance · 7 octobre 2026/);
  assert.match(text, /Information officielle de référence, pas un avis médical\. Bird ne donne ni posologie ni conseil de prise\. Pour tout usage, demandez à votre médecin ou à votre pharmacien\./);
  assert.match(text, /base mise à jour le 30 novembre 2026 · importée le 9 décembre 2026/); // the licence asks for the update date
  assert.doesNotMatch(text, /Import ancien/);
  // the HAS opinion is a quotation in French, whatever the interface language; the first one is open
  const quote = el.querySelectorAll("blockquote")[0];
  assert.equal(quote.getAttribute("lang"), "fr");
  assert.equal(quote.textContent, W.med.smr[0].text);
  const details = el.querySelectorAll("details");
  assert.equal(details.length, 2);
  assert.ok(details[0].getAttribute("open") != null && details[1].getAttribute("open") == null);
  assert.equal(el.querySelectorAll(".med-name")[0].getAttribute("lang"), "fr");
  const hrefs = el.querySelectorAll("a").map((a) => a.getAttribute("href"));
  for (const u of [W.med.page, W.source.url, W.license.url, W.med.smr[0].url, W.med.info[0].url, W.med.supply[0].url]) assert.ok(hrefs.includes(u), u);
  for (const a of el.querySelectorAll("a")) assert.equal(a.getAttribute("rel"), "noopener noreferrer");
});

test("no prescription row in the database is said as such; an old import says so; « surveillance renforcée » is words", () => {
  const el = renderMedicine({ ...W, stale: true, med: { ...W.med, rx: [], watch: true, marketed: "Non commercialisée", supply: [], smr: [], asmr: [], info: [], generic: null } });
  assert.match(el.textContent, /Aucune condition particulière n'est inscrite dans la base\./);
  assert.match(el.textContent, /Import ancien : vérifiez sur la fiche officielle\./);
  assert.match(el.textContent, /Surveillance renforcée/);
  assert.equal(el.querySelectorAll(".med-tag-off").length, 1);
  assert.equal(el.querySelectorAll("details").length + el.querySelectorAll(".med-supply").length, 0);
});

test("the list: the reader picks the exact speciality; a pick asks for it by the database's code", () => {
  const el = renderMedicine(LIST);
  assert.equal(el.getAttribute("data-mode"), "list");
  assert.equal(listTitle(LIST), "14 spécialités correspondent à « spasfon »");
  assert.equal(listTitle({ ...LIST, how: "substance", total: 1, query: "phloroglucinol" }), "1 spécialité contient « phloroglucinol »");
  assert.match(el.textContent, /Choisissez la spécialité exacte : le dosage et la forme changent la fiche\./);
  assert.match(el.textContent, /\+ 12 autres dans la base officielle/);
  assert.match(el.textContent, /pas un avis médical/);
  const picks = el.querySelectorAll(".med-pick");
  assert.equal(picks.length, 2);
  assert.match(picks[1].textContent, /SPASFON LYOC 160 mg.*non commercialisée/);
  assert.equal(picks[0].getAttribute("aria-label"), "Ouvrir la fiche de SPASFON LYOC 80 mg, lyophilisat oral");
  picks[0].click();
  assert.deepEqual(sent.pop(), ["bird:ask", "Fiche du médicament SPASFON LYOC 80 mg, lyophilisat oral (CIS 62944693)"]);
  assert.deepEqual(medicineAsks(LIST), [
    "Fiche du médicament SPASFON LYOC 80 mg, lyophilisat oral (CIS 62944693)",
    "Fiche du médicament SPASFON LYOC 160 mg, lyophilisat oral (CIS 64970338)",
  ]);
  assert.equal(renderMedicine({ ...LIST, items: [] }), null);
});

test("next asks never give advice: the other specialities of the same name, nothing else", () => {
  assert.deepEqual(medicineAsks(W), ["Toutes les spécialités du médicament CLOMIPRAMINE VIATRIS"]);
  assert.deepEqual(medicineAsks({ mode: "medicine", med: { name: "" } }), []);
  for (const a of [...medicineAsks(W), ...medicineAsks(LIST)]) assert.doesNotMatch(a, /prendre|dose|posologie|combien|avec/i);
});

test("the copy holds the record's facts, the official page, the note and the source with its dates", () => {
  const t = medicineText(W);
  assert.match(t, /^CLOMIPRAMINE VIATRIS 75 mg, comprimé pelliculé sécable\ncomprimé pelliculé sécable · orale · VIATRIS SANTE\nCommercialisée · Autorisation active/);
  assert.match(t, /Substances actives : CHLORHYDRATE DE CLOMIPRAMINE 75 mg \(pour un comprimé\)/);
  assert.match(t, /Prescription et délivrance : liste I/);
  assert.match(t, /- plaquette\(s\) thermoformée\(s\) PVC-aluminium de 20 comprimé\(s\) : Remboursement : 65 %/);
  assert.match(t, /Service médical rendu \(SMR\) : Important · 16 septembre 2026 : Le service médical rendu est important/);
  assert.match(t, /Fiche officielle \(notice, RCP\) : https:\/\/base-donnees-publique\.medicaments\.gouv\.fr\/medicament\/63066063\/extrait/);
  assert.match(t, /demandez à votre médecin ou à votre pharmacien\.\nDonnées : Base de données publique des médicaments \(ANSM, HAS, UNCAM\) · Licence Ouverte · base mise à jour le 30 novembre 2026 · importée le 9 décembre 2026$/);
  assert.match(medicineText(W, true), /\[Fiche officielle \(notice, RCP\)\]\(https:\/\/base-donnees-publique/);
  const l = medicineText(LIST);
  assert.match(l, /^14 spécialités correspondent à « spasfon »\n- SPASFON LYOC 80 mg, lyophilisat oral \(PHLOROGLUCINOL HYDRATÉ\)\n- SPASFON LYOC 160 mg, lyophilisat oral \(PHLOROGLUCINOL DIHYDRATÉ\) — non commercialisée\n\+ 12 autres/);
  assert.match(l, /pas un avis médical/);
  assert.equal(medicineText({ type: "other" }), "");
});

test("nothing without a record; hostile strings stay text; a link elsewhere than http(s) is no link", () => {
  assert.equal(renderMedicine({ type: "medicine" }), null);
  assert.equal(renderMedicine({ type: "medicine", mode: "medicine", med: {} }), null);
  assert.equal(renderMedicine({ type: "other", med: W.med }), null);
  const el = renderMedicine({
    ...W,
    med: {
      ...W.med,
      name: "<img src=x onerror=alert(1)>",
      rx: ["<script>alert(1)</script>"],
      generic: { label: "<b>g</b>", type: "evil\" onload=1" },
      smr: [{ date: "x", value: "<i>v</i>", reason: "", text: "<svg onload=1>", url: "javascript:alert(1)" }],
      info: [{ from: "", title: "<a href=x>t</a>", url: "javascript:alert(2)" }],
      page: "data:text/html,x",
    },
  });
  assert.match(el.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.match(el.textContent, /<script>alert\(1\)<\/script>/);
  for (const tag of ["script", "img", "svg", "b", "i"]) assert.equal(el.querySelectorAll(tag).length, 0, tag);
  assert.ok(!el.querySelectorAll("a").some((a) => /^(javascript|data):/.test(String(a.getAttribute("href")))));
});

test("English: Bird's labels in English, the database's words kept in French and marked as such", () => {
  state.prefs.lang = "en";
  const el = renderMedicine(W);
  const text = el.textContent;
  assert.match(text, /Medicine: official record/);
  assert.match(text, /Active substances.*CHLORHYDRATE DE CLOMIPRAMINE 75 mg \(per un comprimé\)/);
  assert.match(text, /Reimbursement: 65 % · Price: €3,61 \(including a dispensing fee of €1,02\)/);
  assert.match(text, /Generic group.*Generic · CLOMIPRAMINE/);
  assert.match(text, /Official reference information, not medical advice\. Bird gives no dosage and no advice on taking a medicine\. For any use, ask your doctor or pharmacist\./);
  assert.match(text, /database updated on 30 November 2026 · imported on 9 December 2026/);
  assert.equal(el.querySelectorAll("blockquote")[0].getAttribute("lang"), "fr");
  assert.equal(listTitle(LIST), "14 products match “spasfon”");
  assert.deepEqual(medicineAsks(W), ["All products of the medicine CLOMIPRAMINE VIATRIS"]);
  state.prefs.lang = "fr";
});
