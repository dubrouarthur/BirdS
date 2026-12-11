// The editors' standard pass (docs/measures/editors-standard-2026-12-10.md): the shortcuts (one list for the « ? »
// sheet, the tooltips and the key handler), the outline, the Markdown / web page export, the strings in French and
// English, and the guards the page relies on (CSS, wiring).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { ariaKeys, isMac, keyLabel, outline, panelCommand, shortcutGroups, withKeys } from "../../birds/web/static/canvas-shortcuts.js";
import { docHtml, esc, inlineHtml } from "../../birds/web/static/canvas-export.js";
import { CANVAS_STRINGS } from "../../birds/web/static/canvas-i18n.js";

const STATIC = new URL("../../birds/web/static/", import.meta.url);
const read = (f) => readFileSync(new URL(f, STATIC), "utf8");

test("key labels: Ctrl and Maj in French, Shift in English, symbols on a Mac", () => {
  assert.equal(keyLabel("Mod+S"), "Ctrl+S");
  assert.equal(keyLabel("Mod+Alt+Shift+H"), "Ctrl+Alt+Maj+H");
  assert.equal(keyLabel("Mod+Alt+Shift+H", { lang: "en" }), "Ctrl+Alt+Shift+H");
  assert.equal(keyLabel("Mod+Alt+Shift+H", { mac: true }), "⌘⌥⇧H");
  assert.equal(keyLabel("Escape"), "Échap");
  assert.equal(keyLabel("Escape", { lang: "en" }), "Esc");
  assert.equal(keyLabel("Mod+Enter"), "Ctrl+Entrée");
  assert.equal(ariaKeys("Mod+F"), "Control+F");
  assert.equal(ariaKeys("Mod+F", true), "Meta+F");
  assert.equal(withKeys("Rechercher et remplacer", "Mod+F"), "Rechercher et remplacer (Ctrl+F)");
  assert.ok(isMac("MacIntel") && isMac("iPhone") && !isMac("Win32") && !isMac("Linux x86_64"));
});

test("panel commands: Ctrl or Cmd, « ? » only outside a text field, never the browser's inspector key", () => {
  const k = (key, mods = {}) => ({ key, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, code: "", ...mods });
  assert.equal(panelCommand(k("s", { ctrlKey: true })), "save");
  assert.equal(panelCommand(k("S", { metaKey: true })), "save");
  assert.equal(panelCommand(k("p", { ctrlKey: true })), "print");
  assert.equal(panelCommand(k("H", { ctrlKey: true, altKey: true, shiftKey: true })), "compare");
  assert.equal(panelCommand(k("˙", { metaKey: true, altKey: true, shiftKey: true, code: "KeyH" })), "compare"); // a Mac
  assert.equal(panelCommand(k("C", { ctrlKey: true, shiftKey: true })), null); // the inspector stays the browser's
  assert.equal(panelCommand(k("?")), "help");
  assert.equal(panelCommand(k("?"), { editing: true }), null);
  assert.equal(panelCommand(k("s")), null);
  assert.equal(panelCommand(k("s", { ctrlKey: true, altKey: true })), null);
});

test("the shortcut sheet: per kind of deliverable, every row a string in both languages", () => {
  const doc = shortcutGroups("doc");
  const sheet = shortcutGroups("sheet");
  const code = shortcutGroups("code");
  const combos = (g) => g.flatMap((x) => x.rows.map((r) => r.combo));
  assert.ok(combos(doc).includes("Mod+F") && combos(doc).includes("Mod+K") && combos(doc).includes("Mod+P"));
  assert.ok(!combos(sheet).includes("Mod+F") && combos(sheet).includes("Shift+ArrowDown"));
  assert.ok(!combos(code).includes("Mod+B") && combos(code).includes("Mod+S"));
  assert.ok(!combos(shortcutGroups("deck")).includes("Mod+K")); // a slide's text has no links
  for (const kind of ["doc", "deck", "sheet", "code"])
    for (const g of shortcutGroups(kind))
      for (const key of [g.key, ...g.rows.map((r) => r.key)]) {
        assert.ok(CANVAS_STRINGS.fr[key], `fr ${key}`);
        assert.ok(CANVAS_STRINGS.en[key], `en ${key}`);
      }
});

test("the outline: a deck's cover is slide 1, a document numbers its titled sections", () => {
  const deck = { kind: "deck", title: "Le vélo", blocks: [{ id: "b1", title: "Contexte" }, { id: "b2", title: "" }] };
  assert.deepEqual(outline(deck), [
    { id: "cover", n: "1", label: "Le vélo" },
    { id: "b1", n: "2", label: "Contexte" },
    { id: "b2", n: "3", label: "" },
  ]);
  const doc = { kind: "doc", blocks: [{ id: "b1", title: "Contexte" }, { id: "b0", title: "" }, { id: "b2", title: "Budget" }] };
  assert.deepEqual(outline(doc, { b1: "1.", b2: "2." }), [
    { id: "b1", n: "1", label: "Contexte" },
    { id: "b2", n: "2", label: "Budget" },
  ]);
});

test("the web page: escaped text, safe links only, no script, a CSP, notes and sources", () => {
  const doc = {
    kind: "doc",
    title: "Budget <2027> & co",
    subtitle: "Note",
    sources: [{ n: 2, title: "INSEE", url: "https://www.insee.fr/x", site: "insee.fr" }, { n: 3, title: "Bad", url: "javascript:alert(1)" }],
    blocks: [
      {
        id: "b1",
        title: "Contexte",
        parts: [
          { t: "text", text: "Le **budget** est *serré*[^a] et [lien](https://ex.fr) <img src=x onerror=alert(1)>." },
          { t: "list", ordered: true, items: ["Un", "  Deux"] },
          { t: "table", rows: [["Poste", "Montant"], ["Toiture", "15 000"]] },
          { t: "image", media: "m1", caption: "Le toit" },
          { t: "image", media: "m2", caption: "Ailleurs" },
        ],
      },
    ],
  };
  const html = docHtml(doc, {
    lang: "fr",
    notes: [{ key: "a", n: 1, text: "Rapport 2025", url: "https://ex.fr/r" }],
    image: (id) => (id === "m1" ? { src: "data:image/jpeg;base64,AAAA", credit: "Wikimedia, CC BY" } : { src: "https://evil.example/x.png" }),
    words: { made: "Réalisé avec Bird, conçu en France." },
  });
  assert.match(html, /^<!doctype html>\n<html lang="fr">/);
  assert.match(html, /<title>Budget &lt;2027&gt; &amp; co<\/title>/);
  assert.match(html, /Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'"/);
  assert.ok(!/<script/i.test(html) && !/onerror=/.test(html.replace(/&lt;img src=x onerror=alert\(1\)&gt;/, "")));
  assert.match(html, /Le <strong>budget<\/strong> est <em>serré<\/em><sup><a href="#fn-1" id="ref-1">1<\/a><\/sup>/);
  assert.match(html, /<a href="https:\/\/ex.fr">lien<\/a>/);
  assert.match(html, /<ol><li>Un<\/li><li class="sub">Deux<\/li><\/ol>/);
  assert.match(html, /<th scope="col">Poste<\/th>/);
  assert.match(html, /<img src="data:image\/jpeg;base64,AAAA" alt="Le toit"><figcaption>Le toit · Crédit : Wikimedia, CC BY<\/figcaption>/);
  assert.ok(!html.includes("evil.example"), "a picture that is not embedded bytes is left out");
  assert.match(html, /<li id="fn-1">Rapport 2025 <a href="https:\/\/ex.fr\/r">/);
  assert.match(html, /<li value="2"><a href="https:\/\/www.insee.fr\/x">INSEE<\/a> · insee.fr<\/li>/);
  assert.match(html, /<li value="3">Bad<\/li>/); // the javascript: address is dropped, its title kept
  assert.match(html, /<footer class="made">Réalisé avec Bird, conçu en France.<\/footer>/);
  assert.equal(esc(`<a href="x">'`), "&lt;a href=&quot;x&quot;&gt;&#39;");
  assert.equal(inlineHtml("[x](javascript:alert(1))"), "[x](javascript:alert(1))");
});

test("a deck as a page: one section per slide, its speaker notes, the sources slide not written twice", () => {
  const deck = {
    kind: "deck",
    title: "Le vélo",
    sources: [{ n: 1, title: "Ademe", url: "https://ademe.fr" }],
    blocks: [
      { id: "b1", title: "Contexte", parts: [{ t: "kpi", items: [{ value: "+12 %", label: "trajets" }] }], notes: "Parler lentement." },
      { id: "b9", title: "Sources", role: "sources", parts: [{ t: "list", items: ["Ademe"] }] },
    ],
  };
  const html = docHtml(deck, { lang: "en", words: { speaker: "Speaker notes:" } });
  assert.match(html, /<html lang="en">/);
  assert.equal((html.match(/<h2>Sources<\/h2>/g) || []).length, 1);
  assert.match(html, /<ul class="kpi"><li><strong>\+12 %<\/strong> trajets<\/li><\/ul>/);
  assert.match(html, /<p class="notes"><strong>Speaker notes:<\/strong> Parler lentement.<\/p>/);
});

test("strings: French and English have the same keys; the new ones are there", () => {
  const fr = Object.keys(CANVAS_STRINGS.fr).sort();
  const en = Object.keys(CANVAS_STRINGS.en).sort();
  assert.deepEqual(fr, en);
  for (const k of ["cv.rename", "cv.outline", "cv.saved", "cv.keys.title", "cv.cmp.show", "cv.cmp.restore", "cv.download.md", "cv.download.html", "cv.sel.placeholder"]) {
    assert.ok(CANVAS_STRINGS.fr[k] && CANVAS_STRINGS.en[k], k);
    assert.notEqual(CANVAS_STRINGS.fr[k], CANVAS_STRINGS.en[k] === "Markdown (.md)" ? "" : CANVAS_STRINGS.en[k], k);
  }
  assert.match(CANVAS_STRINGS.fr["cv.html.made"], /conçu en France/);
});

test("guards: the page wiring and the styles the features rely on", () => {
  const js = read("canvas.js");
  const css = read("canvas.css");
  // the shortcuts sheet and the selection bar live in <body> (the panel is a size container), never above a modal
  assert.match(js, /document\.body\.append\(dlg\)/);
  assert.match(js, /document\.body\.append\(selBar\)/);
  // a drag selects words, a click edits (both the plain fields and the Markdown blocks)
  assert.equal((js.match(/dragged\((el|box)\)\) return/g) || []).length, 2);
  // an addition and a removal are never told by colour alone
  assert.match(css, /\.cv-compare ins \{[^}]*text-decoration: underline/);
  assert.match(css, /\.cv-compare del \{[^}]*text-decoration: line-through/);
  // a touch screen shows no keyboard shortcut in its menus; the chat's « ? » leaves the canvas its own
  assert.match(css, /@media \(hover: none\) \{\s*\.cv-menu-keys \{\s*display: none;/);
  assert.match(read("app.js"), /e\.key === "\?" && !a\?\.closest\?\.\("#canvas"\)/);
  // the section editor: Ctrl+K makes a link, its tooltips name their keys
  const ed = read("canvas-editor.js");
  assert.match(ed, /"Mod-k": \(s, d\) => linkCmd\(s, d\)/);
  assert.equal((ed.match(/keys: "Mod\+[A-Z]"/g) || []).length, 5);
});
