// The page plan of a Word-like document (canvas-doc.js), the same as birds/canvas/docx_out.outline: heading and
// figure numbers per template, footnotes numbered by first call. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { readFileSync } from "node:fs";

import { docWords, footnotes, look, numbering, orphanNotes, pastedRefs, refKeys, refRuns, sourceOf } from "../../birds/web/static/canvas-doc.js";

const DOC = {
  kind: "doc",
  template: "cadrage",
  blocks: [
    { id: "b1", title: "Contexte", parts: [{ t: "text", text: "Trois outils[^b]." }, { t: "heading", level: 2, text: "Situation" }] },
    { id: "b2", title: "Objectifs", parts: [{ t: "image", media: "w1" }, { t: "image" }, { t: "chart", rows: [] }] },
    { id: "b3", title: "Risques", parts: [{ t: "list", items: ["Coût[^a]", "Délai[^b]"] }] },
  ],
  footnotes: [{ n: "a", text: "Note A" }, { n: "b", text: "Note B" }, { n: "z", text: "Jamais appelée" }],
};

test("look: the template's flags, a default for an unknown one", () => {
  assert.deepEqual(
    { ...look(DOC), name: undefined },
    // three short sections: no table of contents (owner's report 11/12/2026, TOC_SECTIONS / TOC_WORDS)
    { template: "cadrage", name: undefined, cover: true, toc: false, numbered: true, letter: false },
  );
  assert.equal(look({ template: "x", blocks: [] }).template, "rapport");
  assert.equal(look({ template: "lettre", blocks: [{}, {}, {}] }).toc, false);
  assert.equal(look({ template: "compte-rendu", blocks: [] }).numbered, false);
});

test("numbering: « 1. », « 1.1 », figures only for placed pictures and charts", () => {
  const n = numbering(DOC);
  assert.deepEqual(n.heads, { b1: "1.", b2: "2.", b3: "3." });
  assert.equal(n.subs.get(DOC.blocks[0].parts[1]), "1.1");
  const [img, pending, chart] = DOC.blocks[1].parts;
  assert.equal(n.figs.get(img), 1);
  assert.equal(n.figs.get(pending), undefined);
  assert.equal(n.figs.get(chart), 2);
  assert.deepEqual(numbering({ ...DOC, template: "compte-rendu" }).heads, { b1: "", b2: "", b3: "" });
});

test("footnotes: numbered by first call, then the ones never called", () => {
  assert.deepEqual(
    footnotes(DOC).map((x) => [x.key, x.n]),
    [["b", 1], ["a", 2], ["z", 3]],
  );
});

// Editing a field keeps its footnote calls (owner bug 04/12/2026: « [^1] » left in the text after an edit). The
// editor draws refRuns as text and superscripts (data-fn), and sourceOf writes them back as « [^key] ».
const MARKS = new Map([["b", 1], ["a", 2]]);
const txt = (s) => ({ nodeType: 3, nodeValue: s });
const el = (tag, kids = [], attrs = {}) => ({
  nodeType: 1,
  tagName: tag,
  childNodes: kids,
  getAttribute: (k) => attrs[k] ?? null,
});
const sup = (key, n) => el("SUP", [txt(String(n))], { "data-fn": key });

test("refRuns: text and calls, an unknown call kept as text in the editor, dropped on the page", () => {
  assert.deepEqual(refRuns("Coût[^a] et délai[^b].", MARKS), [
    ["text", "Coût"],
    ["fn", "a", 2],
    ["text", " et délai"],
    ["fn", "b", 1],
    ["text", "."],
  ]);
  assert.deepEqual(refRuns("Paul[^9] ici", MARKS), [["text", "Paul[^9] ici"]]);
  assert.deepEqual(refRuns("Paul[^9] ici", MARKS, { keepUnknown: false }), [["text", "Paul ici"]]);
  assert.deepEqual(refRuns("", MARKS), []);
  assert.deepEqual(refRuns("[^b]", MARKS), [["fn", "b", 1]]);
});

test("sourceOf: superscripts back to « [^key] », line breaks, the browser's own line boxes", () => {
  const field = el("LI", [txt("Lancer le pilote en mars"), sup("b", 1), txt(" — responsable à préciser (avant avril)")]);
  assert.equal(sourceOf(field), "Lancer le pilote en mars[^b] — responsable à préciser (avant avril)");
  // the key is written back, never the number shown (« a » is note 2 on the page)
  assert.equal(sourceOf(el("P", [txt("Coût"), sup("a", 2)])), "Coût[^a]");
  assert.equal(sourceOf(el("P", [txt("un"), el("BR"), txt("deux")])), "un\ndeux");
  assert.equal(sourceOf(el("P", [txt("un"), el("DIV", [txt("deux"), sup("b", 1)])])), "un\ndeux[^b]");
  // a call deleted (Backspace): only the text is left
  assert.equal(sourceOf(el("LI", [txt("Gérer le planning — Paul")])), "Gérer le planning — Paul");
  // a round trip through the editor changes nothing
  const s = "Budget validé[^a], pilote[^b] et [^9] inconnue";
  const back = el("LI", refRuns(s, MARKS).map((r) => (r[0] === "fn" ? sup(r[1], r[2]) : txt(r[1]))));
  assert.equal(sourceOf(back), s);
});

test("pastedRefs: only the calls a copy from another document carried are dropped, other text kept as typed", () => {
  // review 04/12/2026: « filtre [^a-z] et [^0-9] » is text, never deleted on paste (typing keeps it too)
  assert.equal(pastedRefs("filtre [^a-z] et [^0-9] puis note[^1]", ["1"]), "filtre [^a-z] et [^0-9] puis note");
  assert.equal(pastedRefs("filtre [^a-z] et [^0-9]", []), "filtre [^a-z] et [^0-9]");
  assert.equal(pastedRefs(" ; budget[^b] voté[^9]", ["b"]), " ; budget voté[^9]");
  assert.equal(pastedRefs("sans appel", ["a"]), "sans appel");
  assert.equal(pastedRefs("x[^a]", null), "x[^a]");
});

test("refKeys and orphanNotes: a note whose last call is gone is found, one still called elsewhere is not", () => {
  assert.deepEqual(refKeys("a[^1] b[^x-2] [^1]"), ["1", "x-2", "1"]);
  assert.deepEqual(orphanNotes(DOC, ["a", "b"]), []);
  const d = structuredClone(DOC);
  d.blocks[2].parts[0].items = ["Coût", "Délai[^b]"];
  assert.deepEqual(orphanNotes(d, ["a"]), ["a"]);
  assert.deepEqual(orphanNotes(d, ["b"]), [], "b is still called (and in the text part)");
  assert.deepEqual(orphanNotes(d, ["nope"]), [], "a key with no note is not a note to drop");
  // a call in a quote or a timeline counts too (anywhere in the blocks)
  d.blocks[0].parts.push({ t: "timeline", items: [{ when: "T1", what: "Pilote[^a]" }] });
  assert.deepEqual(orphanNotes(d, ["a"]), []);
  // « [^1] » is not « [^10] »
  const e = { blocks: [{ parts: [{ t: "text", text: "x[^10]" }] }], footnotes: [{ n: 1 }, { n: 10 }] };
  assert.deepEqual(orphanNotes(e, ["1", "10"]), ["1"]);
});

test("table of contents: 5 sections and 900 words, the same cases as docx_out (tests/fixtures/doc_toc_cases.json)", () => {
  const cases = JSON.parse(readFileSync(new URL("../fixtures/doc_toc_cases.json", import.meta.url), "utf8"));
  for (const c of cases) {
    assert.equal(docWords(c.doc), c.words, c.name);
    assert.equal(look(c.doc).toc, c.toc, c.name);
  }
});
