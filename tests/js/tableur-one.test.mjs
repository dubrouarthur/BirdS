// One spreadsheet system (owner 12/12/2026, docs/measures/tableur-2026-12-12.md): every table Bird makes is a real
// Excel workbook shown by ONE card, the Classeur's (workbook.js): its title, « Valeurs d'exemple » when the figures
// are Bird's own, what its check still finds missing, « Ouvrir dans le Classeur »; the download card is not drawn
// twice, its next steps reach the chip row, the grid shows each formula's computed value with the formula in the
// formula bar, and the canvas's old mini-sheet only shows conversations saved before, read-only.
// Under Node with the tiny DOM of tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
document.querySelector = () => ({}); // workbook.js's stylesheet: already there
const { state } = await import("../../birds/web/static/core.js");
const { mods } = await import("../../birds/web/static/lazy.js");
const widgets = await import("../../birds/web/static/widgets.js");
const { chipItems } = await import("../../birds/web/static/followups.js");
const K = await import("../../birds/web/static/workbook-core.js");
const WB = await import("../../birds/web/static/workbook.js");
const { CANVAS_STRINGS } = await import("../../birds/web/static/canvas-i18n.js");
mods.widgets = widgets;
state.prefs.lang = "fr";

const read = (f) => readFileSync(new URL(`../../birds/web/static/${f}`, import.meta.url), "utf8");

function made(over = {}) {
  return {
    type: "workbook", id: "wbm-1", name: "ventes-boutique.xlsx", lang: "fr", kind: "xlsx", version: 1,
    stats: { sheets: 3, tables: 2, formulas: 27, rows: 17 }, sheets: [{ name: "Ventes", rows: 18, cols: 5 }],
    regions: [], preservation: { lost: {}, macros: false, signed: false, pivots: 0, links: 0 }, unchecked: 0,
    made: { file: "ventes-boutique.xlsx", version: 1, tool: "make_excel", title: "Ventes de la boutique" },
    sample: true, missing: [], chips: [
      { label: "Fais-en un graphique", prompt: "Fais un graphique de la colonne « CA HT » du tableau." },
      { label: "Ajoute trois lignes", prompt: "Ajoute trois lignes du même type au tableau « Ventes »." },
    ],
    ...over,
  }; // prettier-ignore
}
const turnOf = (card) => ({ answer: { widgets: [card] }, files: [{ name: card.made?.file || card.name, data: "UEs=" }] });

test("the card of a workbook Bird made: its title, « Valeurs d'exemple », the Classeur's button, no privacy line", () => {
  const card = made();
  const el = WB.renderWorkbookCard(card, turnOf(card));
  const text = el.textContent;
  assert.match(text, /^Ventes de la boutique/);
  assert.match(text, /Valeurs d'exemple, à remplacer par les vôtres/);
  assert.ok(el.querySelector(".wb-sample"), "the sample label has its own line");
  assert.match(text, /Ouvrir dans le Classeur/);
  assert.equal(el.querySelector(".wb-foot"), null); // « vos fichiers restent… » is for the person's own file
  assert.equal(el.querySelector(".wb-missing"), null); // nothing missing: no list
  // the person's own figures: no label
  const own = made({ sample: false });
  assert.doesNotMatch(WB.renderWorkbookCard(own, turnOf(own)).textContent, /Valeurs d'exemple/);
});

test("what Bird's check still finds missing is listed on the card, as a note, in French and English", () => {
  const card = made({ missing: ["Colonne D « Variation » vide (12 lignes)"] });
  const el = WB.renderWorkbookCard(card, turnOf(card));
  const box = el.querySelector(".wb-missing");
  assert.ok(box && box.getAttribute("role") === "note");
  assert.match(box.textContent, /À compléter, vu par la vérification de Bird :Colonne D « Variation » vide \(12 lignes\)/);
  const en = made({ lang: "en", missing: ["Column D “Change” is empty (12 rows)"] });
  const text = WB.renderWorkbookCard(en, turnOf(en)).textContent;
  assert.match(text, /Sample values/);
  assert.match(text, /Open in the Classeur/);
  assert.match(text, /Column D “Change” is empty \(12 rows\)/);
});

test("one card: the made workbook is found in the turn and its download card is not drawn twice", () => {
  const card = made();
  const turn = turnOf(card);
  assert.equal(K.madeCard(turn), card);
  assert.deepEqual(K.madeFiles(turn), ["ventes-boutique.xlsx"]);
  assert.equal(K.madeCard({ answer: { widgets: [{ type: "workbook", name: "mon-fichier.xlsx" }] } }), null); // the person's
  assert.deepEqual(K.madeFiles({ widgets: [{ widgets: [card] }] }), ["ventes-boutique.xlsx"]); // a replayed turn
  // turns.js renderFiles leaves out the files a made-workbook card stands for
  const TURNS = read("turns.js");
  assert.match(TURNS, /\.filter\(\(w\) => w\?\.type === "workbook" && typeof w\.made\?\.file === "string"\)/);
  assert.match(TURNS, /!inCanvas\.includes\(f\.name\) && !inClasseur\.includes\(f\.name\)/);
});

test("the next steps of a made workbook reach the chip row; the person's own workbook asks through its panel", () => {
  const card = made();
  assert.deepEqual(widgets.widgetAsks(card).map((a) => a.label), ["Fais-en un graphique", "Ajoute trois lignes"]);
  assert.deepEqual(widgets.widgetAsks({ ...card, made: undefined }), []);
  // with Bird's own next steps: the card's two first, Bird's fills the row, never twice the same step
  const items = chipItems({ widgets: [card], suggestions: [
    { label: "Fais-en un graphique", prompt: "Fais un graphique de la colonne « CA HT » du tableau." },
    { label: "Ajoute un onglet par produit", prompt: "Ajoute un onglet par produit au classeur." },
  ] }); // prettier-ignore
  assert.deepEqual(items.map((c) => c.label), ["Fais-en un graphique", "Ajoute trois lignes", "Ajoute un onglet par produit"]);
  // the demo's scripted chips stay its own: its card carries none
  assert.deepEqual(widgets.widgetAsks(made({ chips: [] })), []);
});

test("the grid shows a formula's computed value, the formula bar the formula itself (French or English names)", () => {
  const { Viewer } = WB.__test;
  // a cell as the server sends it (workbook_api.window): [col, display text computed by Bird's engine, flags, edit
  // text, English edit text]
  const cell = [4, "1 380,00 €", "nf", "=SOMME(D2:D13)", "=SUM(D2:D13)"];
  assert.equal(Viewer.prototype.editText.call({ english: false }, cell), "=SOMME(D2:D13)");
  assert.equal(Viewer.prototype.editText.call({ english: true }, cell), "=SUM(D2:D13)");
  assert.equal(Viewer.prototype.editText.call({ english: false }, [2, "Janvier", "s"]), "Janvier"); // a value: itself
  const src = read("workbook.js");
  assert.match(src, /h\("span", \{ class: "wb-t", text: cell \? cell\[1\] : "" \}\)/); // the grid: the display text
  assert.match(src, /this\.fbar\.value = this\.editText\(cell\);/);
});

test("the canvas's old mini-sheet is read-only, says so, and carries its table into the Classeur", () => {
  const CV = read("canvas.js");
  assert.match(CV, /if \(a\.kind === "sheet"\) return \{\};/); // never sent to be changed
  assert.match(CV, /new CustomEvent\("bird:table-workbook", \{ detail: \{ name: `\$\{base\}\.csv`/);
  assert.match(CV, /\{ class: "cv-sheet-legacy", role: "note" \}/);
  for (const lang of Object.keys(CANVAS_STRINGS)) {
    assert.ok(CANVAS_STRINGS[lang]["cv.sheet.legacy"], lang);
    assert.ok(CANVAS_STRINGS[lang]["cv.sheet.toClasseur"], lang);
  }
  assert.equal(CANVAS_STRINGS.fr["cv.sheet.toClasseur"], "Ouvrir dans le Classeur");
  assert.equal(CANVAS_STRINGS.en["cv.sheet.toClasseur"], "Open in the Classeur");
});
