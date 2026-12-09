// Find and replace across a canvas document, its word count, and the bold / code marks typed with a shortcut
// (birds/web/static/canvas-find.js). Run: node --test tests/js/canvas-find.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { countMatches, docStats, eachText, matcher, replaceAll, toggleMark } from "../../birds/web/static/canvas-find.js";

const DOC = () => ({
  kind: "doc",
  title: "Le télétravail en 2026",
  subtitle: "Note de cadrage",
  theme: "corporate",
  blocks: [
    {
      id: "b1",
      title: "Contexte",
      notes: "Dire que le télétravail progresse.",
      parts: [
        { type: "text", text: "Le **télétravail** concerne 3 salariés sur 10[^1]. Voir [le rapport](https://exemple.fr/teletravail)." },
        { type: "list", items: ["Moins de trajets", "  Télétravail choisi, pas subi"] },
        { type: "table", rows: [["Année", "Part"], ["2026", "30 % en télétravail"]] },
        { type: "callout", tone: "key", text: "À retenir : le télétravail s'installe." },
        { type: "image", query: "télétravail bureau maison", src: "/api/img?u=teletravail", caption: "Un poste de télétravail" },
        { type: "code", lang: "python", text: "teletravail = True  # télétravail" },
        { type: "cards", items: [{ title: "Télétravail", text: "Deux jours par semaine" }] },
      ],
    },
  ],
  footnotes: [{ n: "1", key: "1", url: "https://exemple.fr/teletravail", text: "Insee, télétravail" }],
});

test("find counts what a person can edit, never a program, an address or an image's query", () => {
  assert.equal(countMatches(DOC(), "télétravail"), 8);
  assert.equal(countMatches(DOC(), "Télétravail", { caseSensitive: true }), 2);
  assert.equal(countMatches(DOC(), "travail", { word: true }), 0);
  assert.equal(countMatches(DOC(), "trajets", { word: true }), 1);
  assert.equal(countMatches(DOC(), "  "), 0);
  assert.equal(countMatches(DOC(), "exemple.fr"), 1); // the link written in the paragraph, not the note's address
  assert.equal(matcher(""), null);
  assert.equal(countMatches(DOC(), "3 salariés (sur"), 0); // text, never a pattern
  assert.equal(countMatches({ kind: "doc", title: "a.b", blocks: [] }, "."), 1);
});

test("replace all changes every editable text in one go and leaves the rest as it was", () => {
  const d = DOC();
  assert.equal(replaceAll(d, "télétravail", "travail à distance"), 8);
  assert.equal(d.title, "Le travail à distance en 2026");
  assert.equal(d.blocks[0].parts[0].text.includes("**travail à distance**"), true);
  assert.equal(d.blocks[0].parts[0].text.includes("[^1]"), true);
  assert.equal(d.blocks[0].parts[1].items[1], "  travail à distance choisi, pas subi"); // the sub-item keeps its indent
  assert.equal(d.blocks[0].parts[2].rows[1][1], "30 % en travail à distance");
  assert.equal(d.blocks[0].parts[4].query, "télétravail bureau maison");
  assert.equal(d.blocks[0].parts[4].src, "/api/img?u=teletravail");
  assert.equal(d.blocks[0].parts[4].caption, "Un poste de travail à distance");
  assert.equal(d.blocks[0].parts[5].text, "teletravail = True  # télétravail");
  assert.equal(d.blocks[0].parts[6].items[0].title, "travail à distance");
  assert.equal(d.footnotes[0].text, "Insee, télétravail"); // a source is quoted as it is
  assert.equal(d.theme, "corporate");
  // the replacement is text
  const e = { kind: "doc", title: "prix", blocks: [] };
  assert.equal(replaceAll(e, "prix", "$& $1"), 1);
  assert.equal(e.title, "$& $1");
  assert.equal(replaceAll(e, "absent", "x"), 0);
});

test("a document's size: words read, markers and note calls left out", () => {
  const s = docStats({ kind: "doc", title: "Deux mots", blocks: [{ id: "b1", title: "Un", parts: [{ type: "text", text: "L'**arbre** est grand[^1], aujourd'hui." }] }] });
  assert.equal(s.words, 7); // Deux mots · Un · L'arbre · est · grand · aujourd'hui
  assert.equal(s.minutes, 1);
  assert.deepEqual(docStats({ kind: "doc", blocks: [] }), { words: 0, minutes: 0 });
  const long = { kind: "doc", blocks: [{ id: "b1", parts: [{ type: "text", text: "mot ".repeat(1150) }] }] };
  assert.deepEqual(docStats(long), { words: 1150, minutes: 5 });
  let seen = 0;
  eachText(DOC(), () => (seen += 1));
  assert.equal(seen, 15);
});

test("bold and code with a shortcut: the selection is wrapped, wrapped again it is unwrapped", () => {
  assert.deepEqual(toggleMark("un mot ici", 3, 6, "**"), { text: "un **mot** ici", start: 5, end: 8 });
  assert.deepEqual(toggleMark("un **mot** ici", 5, 8, "**"), { text: "un mot ici", start: 3, end: 6 });
  assert.deepEqual(toggleMark("un **mot** ici", 3, 10, "**"), { text: "un mot ici", start: 3, end: 6 });
  assert.deepEqual(toggleMark("un mot ici", 2, 7, "**"), { text: "un **mot** ici", start: 5, end: 8 }); // spaces stay out
  assert.deepEqual(toggleMark("abc", 1, 1, "`"), { text: "a``bc", start: 2, end: 2 });
  assert.deepEqual(toggleMark("a  b", 1, 3, "**"), { text: "a  b", start: 1, end: 3 }); // only spaces: nothing
  assert.deepEqual(toggleMark("x", 5, 9, "**"), { text: "x****", start: 3, end: 3 });
});
