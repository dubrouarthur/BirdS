// « Afficher les modifications » (docs/measures/editors-standard-2026-12-10.md): the word diff of a document or a
// deck, the line diff of code, and the reading of a whole version against the one before it.
import assert from "node:assert/strict";
import { test } from "node:test";

import { compareDocs, compareFiles, diffCounts, diffSeq, lineDiff, tokens, wordDiff } from "../../birds/web/static/canvas-compare.js";
import { blockText } from "../../birds/web/static/canvas-docdiff.js";

const side = (d, op) => d.filter(([o]) => o === "=" || o === op).map(([, x]) => x).join("");

test("tokens keep every character: joined back they give the text", () => {
  for (const s of ["L'école date de 1962.", "  deux  espaces\net une ligne", "100 000 € — « ok » !", ""]) assert.equal(tokens(s).join(""), s);
  assert.deepEqual(tokens("l’été 2027"), ["l’été", " ", "2027"]);
});

test("a word diff reads as a sentence: the removed and the added words, the rest kept", () => {
  const d = wordDiff("Le budget est de 100 k€.", "Le budget évoluera de 100 à 120 k€.");
  assert.deepEqual(d, [
    ["=", "Le budget "],
    ["-", "est"],
    ["+", "évoluera"],
    ["=", " de 100"],
    ["+", " à 120"],
    ["=", " k€."],
  ]);
  // two neighbouring changes are one change (« le chat » → « un chien »), each side still reads as written
  assert.deepEqual(wordDiff("Le chat dort.", "Un chien dort."), [["-", "Le chat"], ["+", "Un chien"], ["=", " dort."]]);
});

test("each side of a word diff gives its text back (before: kept + removed; after: kept + added)", () => {
  const pairs = [
    ["Le chat dort sur le tapis.", "Un chien dort sur le canapé rouge."],
    ["a b c d e", "a x c y e"],
    ["", "Tout est nouveau."],
    ["Tout disparaît.", ""],
    ["Même texte.", "Même texte."],
  ];
  for (const [a, b] of pairs) {
    const d = wordDiff(a, b);
    assert.equal(side(d, "-"), a);
    assert.equal(side(d, "+"), b);
  }
  assert.deepEqual(wordDiff("Même texte.", "Même texte."), [["=", "Même texte."]]);
});

test("a very long rewrite is shown replaced whole, never a frozen page", () => {
  const a = Array.from({ length: 900 }, (_, i) => `a${i}`);
  const b = Array.from({ length: 900 }, (_, i) => `b${i}`);
  const t0 = Date.now();
  const d = diffSeq(a, b);
  assert.ok(Date.now() - t0 < 500);
  assert.equal(d.filter(([o]) => o === "-").length, 900);
  assert.equal(d.filter(([o]) => o === "+").length, 900);
});

test("diffCounts counts words, not spaces or punctuation", () => {
  assert.deepEqual(diffCounts(wordDiff("Le budget est de 100 k€.", "Le budget évoluera de 100 à 120 k€.")), { plus: 3, minus: 1 });
});

test("a document's comparison: changed, added and removed sections, and its title", () => {
  const sec = (id, title, text) => ({ id, title, parts: [{ t: "text", text }] });
  const a = { kind: "doc", title: "Note", blocks: [sec("b1", "Contexte", "Un deux trois."), sec("b2", "Annexe", "Quatre.")] };
  const b = { kind: "doc", title: "Note 2027", blocks: [sec("b1", "Contexte", "Un deux quatre."), sec("b3", "Calendrier", "Été.")] };
  const out = compareDocs(a, b);
  assert.deepEqual(out.map((c) => [c.id, c.status]), [["title", "changed"], ["b1", "changed"], ["b3", "added"], ["b2", "removed"]]);
  assert.deepEqual(out[0].title, [["=", "Note"], ["+", " 2027"]]);
  assert.deepEqual(out[1].body, [["=", "Un deux "], ["-", "trois"], ["+", "quatre"], ["=", "."]]);
  assert.deepEqual(out[2].body, [["+", "Été."]]);
  assert.deepEqual(out[3].body, [["-", "Quatre."]]);
  assert.deepEqual(compareDocs(a, structuredClone(a)), []);
});

test("blockText: one line per paragraph, item, row; a picture's words once; a slide's notes last", () => {
  const b = {
    title: "Budget",
    parts: [
      { t: "text", text: "Trois postes." },
      { t: "list", items: ["Isolation", "  Fenêtres"] },
      { t: "table", rows: [["Poste", "Montant"], ["Toiture", "15 000"]] },
      { t: "image", caption: "Le toit", alt: "Le toit" },
    ],
    notes: "Insister sur la toiture.",
  };
  assert.equal(blockText(b), "Trois postes.\nIsolation\nFenêtres\nPoste · Montant\nToiture · 15 000\nLe toit\nInsister sur la toiture.");
});

test("a line diff: numbers on both sides, far kept lines folded", () => {
  const before = ["a", "b", "c", "d", "e", "f", "g", "h", "i"].join("\n");
  const after = ["a", "B", "c", "d", "e", "f", "g", "h", "i", "j"].join("\n");
  const d = lineDiff(before, after, 1);
  assert.deepEqual(d, [
    { op: "=", text: "a", a: 1, b: 1 },
    { op: "-", text: "b", a: 2, b: null },
    { op: "+", text: "B", a: null, b: 2 },
    { op: "=", text: "c", a: 3, b: 3 },
    { op: "…", n: 5 },
    { op: "=", text: "i", a: 9, b: 9 },
    { op: "+", text: "j", a: null, b: 10 },
  ]);
  // empty lines are lines too (never merged away)
  assert.deepEqual(lineDiff("x\n\ny", "x\n\n\ny").filter((r) => r.op === "+"), [{ op: "+", text: "", a: null, b: 3 }]);
});

test("compareFiles: changed, added and removed files, unchanged ones left out", () => {
  const out = compareFiles(
    [{ name: "index.html", text: "<h1>A</h1>" }, { name: "style.css", text: "a{}" }, { name: "old.js", text: "1" }],
    [{ name: "index.html", text: "<h1>B</h1>" }, { name: "style.css", text: "a{}" }, { name: "app.js", text: "2" }],
  );
  assert.deepEqual(out.map((f) => [f.name, f.status]), [["index.html", "changed"], ["app.js", "added"], ["old.js", "removed"]]);
  assert.deepEqual(out[0].lines.map((r) => r.op), ["-", "+"]);
});
