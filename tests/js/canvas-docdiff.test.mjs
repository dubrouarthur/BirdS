// The document version strip (docs/measures/documents-2026-12-10.md): what a version changed, section by section,
// read the same way as the server's birds/canvas/docops.diff, and the strings of the strip in French and English.
import assert from "node:assert/strict";
import { test } from "node:test";

import { blockWords, diffBlocks } from "../../birds/web/static/canvas-docdiff.js";
import { CANVAS_STRINGS } from "../../birds/web/static/canvas-i18n.js";

const doc = (...blocks) => ({ kind: "doc", blocks });
const sec = (id, title, text) => ({ id, title, parts: [{ t: "text", text }] });

test("blockWords reads the title and the parts, lower-cased, with elisions kept whole", () => {
  assert.deepEqual(blockWords(sec("b1", "Contexte", "L'école date de 1962.")), ["contexte", "l'école", "date", "de", "1962"]);
  assert.deepEqual(
    blockWords({ id: "b2", title: "Budget", parts: [{ t: "table", rows: [["Poste", "Montant"], ["Toiture", "15 000"]] }] }),
    ["budget", "poste", "montant", "toiture", "15", "000"],
  );
});

test("an unchanged document has no change, a changed section counts its words in and out", () => {
  const a = doc(sec("b1", "Contexte", "Le budget est de 100 k€."), sec("b2", "Objectifs", "Réduire la facture."));
  assert.deepEqual(diffBlocks(a, structuredClone(a)), []);
  const b = doc(sec("b1", "Contexte", "Le budget évoluera de 100 à 120 k€."), a.blocks[1]);
  assert.deepEqual(diffBlocks(a, b), [{ id: "b1", name: "Contexte", status: "changed", plus: 3, minus: 1 }]);
});

test("added and removed sections are named with their word counts", () => {
  const a = doc(sec("b1", "Contexte", "Un deux trois."), sec("b2", "Annexe", "Quatre cinq."));
  const b = doc(a.blocks[0], sec("b3", "Calendrier", "Été 2027."));
  assert.deepEqual(diffBlocks(a, b), [
    { id: "b3", name: "Calendrier", status: "added", plus: 3, minus: 0 },
    { id: "b2", name: "Annexe", status: "removed", plus: 0, minus: 3 },
  ]);
});

test("the same content with its keys in another order is no change (a chart re-read by the server)", () => {
  const part = { t: "chart", type: "bar", rows: [["2022", 215]], look: { orient: "v", ymin: 0 } };
  const a = doc({ id: "b6", title: "Consommation", parts: [part], notes: "" });
  const b = doc({ notes: "", parts: [{ look: { ymin: 0, orient: "v" }, rows: [["2022", 215]], type: "bar", t: "chart" }], title: "Consommation", id: "b6" });
  assert.deepEqual(diffBlocks(a, b), []);
});

test("a move alone changes no section", () => {
  const a = doc(sec("b1", "A", "x"), sec("b2", "B", "y"));
  assert.deepEqual(diffBlocks(a, doc(a.blocks[1], a.blocks[0])), []);
});

test("the strip's strings exist in French and English", () => {
  for (const lang of ["fr", "en"])
    for (const k of ["label", "word", "words", "added", "removed", "changed", "moved", "none"])
      assert.ok(CANVAS_STRINGS[lang][`cv.changes.${k}`], `${lang} cv.changes.${k}`);
  assert.equal(CANVAS_STRINGS.fr["cv.changes.words"].replace("{n}", 3), "3 mots");
});
