// Unit tests of the « Fichier modifié » card (officeedit.js): strings in both languages, the changes as before →
// after with a label said in words, what was refused, what was preserved or lost, the versions to go back to (one tap
// sends the request), and a hostile text from the file shown as text only.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const sent = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    Object.assign(this, { type }, init);
  }
};
globalThis.window ??= globalThis;
globalThis.window.dispatchEvent = (ev) => (sent.push(ev), false); // false: the page sent it (preventDefault)

const { state } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const oe = await import("../../birds/web/static/officeedit.js");
const sp = (x) => (typeof x === "string" ? x.replace(/[  ]/g, " ") : x);
const view = (w) => JSON.parse(sp(JSON.stringify(oe.officeEditView(w))));

// the card as birds/harness/officetools.py card() builds it
const CARD = {
  type: "officeedit", lang: "fr", file: "rapport_acme_2026-v2.docx", name: "rapport_acme_2026.docx", kind: "docx",
  version: 2, from: 1, how: "operations", versions: [1, 2], counts: { changed: 9, added: 1, removed: 0 },
  changes: [
    { what: "changed", lead: "paragraphe", before: "Rapport Acme 2026", after: "Rapport Orion 2026" },
    { what: "added", lead: "tableau 1, ligne", before: "", after: "Total | 3 | 4" },
    { what: "removed", lead: "diapo 6", before: "Annexe", after: "" },
    { what: "note", lead: "thème", before: "", after: "accent1 1F4E79 → 2E7D32" },
    { what: "more", lead: "", before: "", after: "… et 4 autre(s) changement(s)" },
  ],
  refused: ["set_text on s9.2 — no such item in this file"],
  kept: "1 tableau(x), 1 en-tête(s), 1 pied(s) de page", lost: "",
};

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const keys = (lang) => Object.keys(STRINGS[lang]).filter((k) => k.startsWith("oe."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 25);
  for (const k of ["tool.edit_office_file", "tool.run_office_script", "live.edit_office_file", "live.run_office_script"])
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
  for (const k of keys("fr")) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(STRINGS.fr[k]), vars(STRINGS.en[k]), k);
  }
});

test("an edit: the file and its version, the counts, each change, what was refused, what was kept", () => {
  state.prefs.lang = "fr";
  const v = view(CARD);
  assert.equal(v.title, "Fichier modifié et vérifié");
  assert.equal(v.file, "rapport_acme_2026-v2.docx");
  assert.equal(v.version, "version 2");
  assert.equal(v.kind, "Document Word");
  assert.deepEqual(v.counts, ["9 modification(s)", "1 ajout(s)"]);
  assert.equal(v.changes.length, 5);
  assert.deepEqual(v.refused, ["set_text on s9.2 — no such item in this file"]);
  assert.equal(v.kept, "Conservé : 1 tableau(x), 1 en-tête(s), 1 pied(s) de page");
  assert.equal(v.lost, "");
  assert.match(v.source, /Vérifié par Bird en rouvrant le fichier · Modifié sur place/);
  assert.deepEqual(v.back, [{ n: 1, label: "Revenir à l'original", ask: "Rétablis la version 1 de rapport_acme_2026.docx" }]);
});

test("the card: labelled, before struck and after inserted, each state said in words, one tap goes back", () => {
  state.prefs.lang = "fr";
  const el = oe.renderOfficeEdit(CARD);
  assert.ok(el.className.includes("mod-officeedit"));
  assert.equal(sp(el.getAttribute("aria-label")), "Fichier modifié et vérifié : rapport_acme_2026-v2.docx, version 2");
  const text = sp(el.textContent);
  for (const part of ["Rapport Acme 2026", "Rapport Orion 2026", "Avant :", "Après :", "Modification", "Ajout", "Suppression", "Non fait", "Conservé :"])
    assert.ok(text.includes(part), part);
  const find = (node, tag, out = []) => {
    for (const c of node.children || []) (c.tagName?.toLowerCase() === tag && out.push(c), find(c, tag, out));
    return out;
  };
  assert.equal(find(el, "del").length, 2);
  assert.equal(find(el, "ins").length, 2);
  const [chip] = find(el, "button");
  assert.equal(sp(chip.textContent), "Revenir à l'original");
  chip.dispatchEvent?.({ type: "click" }) ?? chip.onclick?.();
  if (!sent.length) chip.click?.();
  assert.equal(sent.at(-1)?.detail?.text, "Rétablis la version 1 de rapport_acme_2026.docx");
});

test("English parity, a script edit and a restored version", () => {
  state.prefs.lang = "en";
  const v = view({ ...CARD, lang: "en", how: "script", script: "ventes-v2.script.txt", kind: "xlsx", versions: [1, 2, 3], version: 3 });
  assert.equal(v.title, "File edited and verified");
  assert.equal(v.kind, "Excel workbook");
  assert.match(v.source, /Edited by a script run on Bird's remote computer, without network · script kept: ventes-v2.script.txt/);
  assert.deepEqual(v.back.map((b) => b.label), ["Go back to version 2", "Go back to the original"]);
  const r = view({ ...CARD, lang: "en", how: "restore", version: 3, from: 1, versions: [1, 2, 3], changes: [] });
  assert.equal(r.title, "Version restored");
  assert.equal(r.none, "Version 1 is restored as version 3.");
  assert.equal(r.kept, "");
  state.prefs.lang = "fr";
});

test("nothing found, something lost, and hostile text from the file stays text", () => {
  state.prefs.lang = "fr";
  const v = view({ ...CARD, changes: [], counts: {}, lost: "image(s) 1 → 0", kept: "" });
  assert.equal(v.none, "Aucun changement constaté dans le fichier.");
  assert.equal(v.lost, "Perdu ou modifié : image(s) 1 → 0");
  const evil = "<img src=x onerror=alert(1)>";
  const el = oe.renderOfficeEdit({ ...CARD, file: evil, changes: [{ what: "changed", lead: evil, before: evil, after: evil }], refused: [evil] });
  const tags = [];
  const walk = (n) => (n.children || []).forEach((c) => (tags.push(c.tagName?.toLowerCase()), walk(c)));
  walk(el);
  assert.ok(!tags.includes("img"));
  assert.ok(sp(el.textContent).includes(evil));
  assert.match(sp(oe.officeEditText(CARD)), /- paragraphe : « Rapport Acme 2026 » → « Rapport Orion 2026 »/);
  assert.equal(view({}).file, "");
});

test("a workbook version offers « Ouvrir dans le tableur », a deck or a first version does not", () => {
  state.prefs = { ...(state.prefs || {}), lang: "fr" };
  const x = { ...CARD, kind: "xlsx", file: "ventes-v3.xlsx", name: "ventes.xlsx", version: 3 };
  assert.equal(view(x).open, "Ouvrir dans le tableur");
  assert.equal(view(CARD).open, "");
  assert.equal(view({ ...x, version: 1 }).open, "");
});
