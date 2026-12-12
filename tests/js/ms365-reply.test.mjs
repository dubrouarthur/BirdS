import assert from "node:assert/strict";
import test from "node:test";
import { install } from "../fixtures/fakedom.mjs";
import { renderReply } from "../../microsoft365/chat-reply.js";

const dom = install();
dom.createDocumentFragment = () => {
  const fragment = dom.createElement("fragment");
  fragment.nodeType = 11;
  return fragment;
};
const texts = (el, selector) => el.querySelectorAll(selector).map(n => n.textContent);

test("paragraphs preserve soft line breaks, and grouped bullets and bold use semantic nodes", () => {
  const reply = renderReply("Résumé **des ventes**\r\nSur deux lignes\r\n\r\n- En hausse\r\n* **Stable**\r\n• Zéro\r\n+ 12 €\nFin.", "word");
  assert.equal(reply.nodeType, 11);
  assert.deepEqual(reply.children.map(n => n.tagName), ["P", "UL", "P"]);
  assert.deepEqual(texts(reply, "p"), ["Résumé des ventes\nSur deux lignes", "Fin."]);
  assert.deepEqual(texts(reply, "strong"), ["des ventes", "Stable"]);
  assert.deepEqual(texts(reply, "li"), ["En hausse", "Stable", "Zéro", "12 €"]);
  assert.equal(renderReply("", "word").children.length, 0);
});

test("Excel highlights only standalone, in-bounds references, including ranges and absolute markers", () => {
  const text = "Voir A1, **A1:B2** et 'Mes ventes'!$AD$12:B$90. Dernière XFD1048576.";
  const reply = renderReply(text, "excel");
  assert.equal(reply.textContent, text.replaceAll("**", ""));
  assert.deepEqual(texts(reply, ".ec-cell"), ["A1", "A1:B2", "$AD$12:B$90", "XFD1048576"]);
  assert.deepEqual(texts(reply.querySelector("strong"), "code"), ["A1:B2"]);
  for (const host of ["word", "powerpoint", "Excel", undefined]) {
    assert.deepEqual(texts(renderReply(text, host), "code"), []);
  }
});

test("dates, years, periods, identifiers and invalid Excel bounds stay literal", () => {
  const text = "2024 2025-12-03 15/01/2026 2022–2026 FY2025 MAR2025 Q1 2026 2025-T2 H2/2024 " +
    "S2.2023 A0 A01 XFE1 B1048577 XFE1:B1 A1:XFE2 R1C1 _C3 D2fin étéA2.";
  const reply = renderReply(text, "excel");
  assert.deepEqual(texts(reply, "code"), []);
  assert.equal(reply.textContent, text);
});

test("small pipe tables have a focusable scroll wrapper, column headings, empty cells and inline formatting", () => {
  const text = "Bilan\n| Poste | Cellule | Total |\n| :--- | :----: | ---: |\n" +
    "| Recherche \\| design | **B2:B4** | 170 € |\n| Support | | 0 € |\nFin";
  const reply = renderReply(text, "excel");
  assert.deepEqual(reply.children.map(n => n.tagName), ["P", "DIV", "P"]);
  const wrap = reply.querySelector(".ec-table");
  assert.equal(wrap.getAttribute("tabindex"), "0");
  assert.deepEqual(wrap.querySelector("table").children.map(n => n.tagName), ["THEAD", "TBODY"]);
  assert.deepEqual(texts(wrap, "th"), ["Poste", "Cellule", "Total"]);
  assert.ok(wrap.querySelectorAll("th").every(th => th.getAttribute("scope") === "col"));
  assert.deepEqual(texts(wrap, "td"), ["Recherche | design", "B2:B4", "170 €", "Support", "", "0 €"]);
  assert.deepEqual(texts(wrap.querySelector("strong"), "code"), ["B2:B4"]);
  assert.deepEqual(texts(renderReply("Mois|Prix\n---|---\nMai|10", "powerpoint"), "td"), ["Mai", "10"]);
});

test("unsupported, incomplete and oversized tables fall back without dropping rows", () => {
  for (const text of [
    "x | y", "A | B\n:--- | ---", "| C | D |\n| --- | --- |\n| only one |",
    "A|B\n---|---\n" + Array.from({ length: 21 }, (_, i) => "Line " + i + "|20").join("\n"),
    "**Unfinished\n| not | a table\n-1 €",
  ]) {
    const reply = renderReply(text, "excel");
    assert.equal(reply.querySelector("table"), null);
    assert.equal(reply.textContent, text);
  }
});

test("HTML, link syntax, URLs and event handlers in all blocks stay inert text", () => {
  const attack = '<img src=x onerror="alert(1)"><script>danger()</script>';
  const link = "[click](javascript:alert(1))";
  const reply = renderReply(attack + "\n\n- **" + attack + "**\n" +
    "| A | B |\n| --- | --- |\n| " + attack + " | " + link + " |", "excel");
  for (const tag of ["img", "script", "iframe", "a", "svg", "style", "input", "[onclick]", "[onerror]"]) {
    assert.equal(reply.querySelector(tag), null);
  }
  assert.deepEqual(texts(reply, "p"), [attack]);
  assert.deepEqual(texts(reply, "li"), [attack]);
  assert.deepEqual(texts(reply, "td"), [attack, link]);
});
