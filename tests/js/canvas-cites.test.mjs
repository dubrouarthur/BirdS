// A deck's citations and card badges (canvas-inline.js): « [1] » after words is the source's mark, never printed raw;
// a card's badge is the first letter of its title, never « < », « ? » or « [ » (askbird.io screenshots, 04/12/2026).
import assert from "node:assert/strict";
import { test } from "node:test";

import { citeSplit, initialOf, inlineSpans } from "../../birds/web/static/canvas-inline.js";

test("a citation after words becomes a mark, the words keep their text", () => {
  assert.deepEqual(citeSplit("Un rapport audité [1]"), [["", "Un rapport audité"], ["cite", "1"]]);
  assert.deepEqual(citeSplit("Avant[2] et après [3]."), [["", "Avant"], ["cite", "2"], ["", " et après"], ["cite", "3"], ["", "."]]);
  assert.deepEqual(citeSplit("Sans source"), [["", "Sans source"]]);
});

test("the Sources slide's « [1] Titre — url » is the list itself, left as written", () => {
  assert.deepEqual(citeSplit("[1] Directive CSRD — https://eur-lex.europa.eu"), [["", "[1] Directive CSRD — https://eur-lex.europa.eu"]]);
  assert.deepEqual(citeSplit("[1]"), [["", "[1]"]]);
});

test("a footnote call « [^1] » (a document) is not a deck citation", () => {
  assert.deepEqual(citeSplit("Un fait.[^1]"), [["", "Un fait.[^1]"]]);
});

test("a card's badge: the first letter or digit, never a chevron, a bracket or a question mark", () => {
  assert.equal(initialOf("Entreprises"), "E");
  assert.equal(initialOf("<Elles couvrent les entreprises cotées ou non>"), "E");
  assert.equal(initialOf("[1] énergie"), "É");
  assert.equal(initialOf("**Bilan** 2025"), "B");
  assert.equal(initialOf("2026 : PME"), "2");
  assert.equal(initialOf("[1]"), "");
  assert.equal(initialOf(""), "");
  assert.equal(initialOf(undefined), "");
  assert.equal(initialOf("? —"), "");
});

test("a citation inside bold stays a mark, the bold stays bold (review 04/12/2026)", () => {
  assert.deepEqual(inlineSpans("**Hausse de 52 % [1]**"), [["b", "Hausse de 52 %"], ["cite", "1"]]);
  assert.deepEqual(inlineSpans("**Gras** [3] fin"), [["b", "Gras"], ["cite", "3"], ["", " fin"]]);
});

test("code, a link's label and an index are never a citation", () => {
  assert.deepEqual(inlineSpans("Lire `arr[1]` puis"), [["", "Lire "], ["code", "arr[1]"], ["", " puis"]]);
  assert.deepEqual(inlineSpans("Voir [ici](https://example.com) [2]"), [["", "Voir "], ["", "ici"], ["cite", "2"]]);
  assert.deepEqual(inlineSpans("[1](https://example.com)"), [["", "1"]]);
  assert.deepEqual(citeSplit("Matrice M[2] [1]"), [["", "Matrice M[2]"], ["cite", "1"]]);
  assert.deepEqual(citeSplit("Il a dit [sic] que"), [["", "Il a dit [sic] que"]]);
  assert.deepEqual(inlineSpans("[1] Directive CSRD — https://eur-lex.europa.eu"), [["", "[1] Directive CSRD — https://eur-lex.europa.eu"]]);
});
