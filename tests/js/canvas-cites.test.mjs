// A deck's citations (canvas-inline.js): « [1] » after words is the source's mark, never printed raw (askbird.io
// screenshots, 04/12/2026). A card carries no badge at all (canvas.js, deck_pptx.draw_cards: an accent edge).
import assert from "node:assert/strict";
import { test } from "node:test";

import { citeSplit, inlineSpans } from "../../birds/web/static/canvas-inline.js";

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
