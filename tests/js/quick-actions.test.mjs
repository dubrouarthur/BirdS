// The one catalogue of quick actions (quick-actions.js) and the error sentences (errors.js), in FR and EN.
// Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { STRINGS, frenchSpaces, makeT } from "../../birds/web/static/i18n.js";
import {
  ACTIONS,
  PLACEHOLDERS,
  STARTERS,
  byKey,
  docActions,
  slashList,
  template,
} from "../../birds/web/static/quick-actions.js";
import { CONFIG_ERRORS, FRIENDLY_ERRORS, errorText, retryAfter } from "../../birds/web/static/errors.js";

const T = { fr: makeT(() => "fr"), en: makeT(() => "en") };
const has = (lang, key) => typeof STRINGS[lang][key] === "string" && STRINGS[lang][key].trim().length > 0;

test("the home screen and slash menu ship one set of templates in both languages", () => {
  for (const lang of ["fr", "en"]) {
    const old = Object.keys(STRINGS[lang]).filter(k => /^(?:ex\.(?!guard\.).*\.prompt|(?:slash|start)\..*\.tpl)$/.test(k));
    assert.deepEqual(old, []);
    for (const key of ["empty.p1", "start.aria", "ex.guard.title", "ex.guard.p", "ex.guard.prompt"])
      assert.ok(has(lang, key), `${lang}: missing ${key}`);
  }
});

test("every starter is in the « / » list, in FR and in EN; the site and the presentation lead", () => {
  // the two large cards are the site & mini-app (code first) and the presentation; the document follows
  // the owner's order: the presentation first, the site & mini-app beside it
  // the morning brief joins them as the third large card (owner, 2/12/2026: « mets Morning brief dans les boutons »)
  assert.deepEqual(STARTERS.slice(0, 3).map((a) => a.key), ["deck", "site", "brief"]);
  assert.deepEqual(ACTIONS.filter((a) => a.featured).map((a) => a.key), ["deck", "site", "brief"]);
  // a recipe sits among them in the document's place (owner, 09/12/2026); the document stays in « / »
  assert.ok(STARTERS.some((a) => a.key === "recipe") && !STARTERS.some((a) => a.key === "doc"));
  assert.ok(byKey("doc").doc && byKey("recipe").icon === "find_recipe");
  // a balanced grid: three large cards on one band, the quick actions four by four
  assert.equal(STARTERS.filter((a) => !a.featured).length % 4, 0);
  assert.ok(STARTERS.length >= 7);
  assert.equal(byKey("brief").icon, "get_brief");
  for (const lang of ["fr", "en"]) {
    const slash = slashList("", T[lang]).map((a) => a.key);
    for (const s of STARTERS) assert.ok(slash.includes(s.key), `${lang}: ${s.key} missing from « / »`);
    // the code entries the audit asked for: /site, /code, /doc
    for (const cmd of ["site", "code", "doc"])
      assert.ok(slashList(cmd, T[lang]).some((a) => a.cmd === cmd), `${lang}: /${cmd}`);
    // map and weather are one tap away (« / », « Plus »), not starters
    for (const k of ["map", "weather"]) assert.ok(slash.includes(k) && !STARTERS.some((a) => a.key === k));
  }
});

test("every action has its title, hint and template in both languages; the selection is inside the template", () => {
  for (const a of ACTIONS)
    for (const lang of ["fr", "en"]) {
      for (const k of [`qa.${a.key}`, `qa.${a.key}.p`]) assert.ok(has(lang, k), `${lang}: ${k}`);
      if (a.doc) assert.ok(has(lang, `qa.${a.key}.doc`), `${lang}: qa.${a.key}.doc`);
      if (a.docOnly) continue;
      assert.ok(has(lang, `qa.${a.key}.tpl`) && has(lang, `qa.${a.key}.sel`), `${lang}: ${a.key} template`);
      const tpl = template(a.key, T[lang]);
      assert.ok(tpl.to > tpl.from, `${lang}: ${a.key} selects the part to make one's own`);
      assert.equal(tpl.text.slice(tpl.from, tpl.to), STRINGS[lang][`qa.${a.key}.sel`]);
      // one request, never a form with blanks left to fill (HOME-09)
      assert.ok(!/:\s*$/m.test(tpl.text) && !tpl.text.includes("\n"), `${lang}: ${a.key} is one line`);
    }
});

test("typing after « / » filters, accents and case aside; a document filters the same list", () => {
  const fr = T.fr;
  assert.deepEqual(slashList("si", fr).map((a) => a.key), ["site"]);
  assert.ok(slashList("METEO", fr).some((a) => a.key === "weather"));
  assert.ok(slashList("graph", fr).some((a) => a.key === "chart"));
  assert.deepEqual(slashList("zzz", fr), []);
  // the command typed comes first: « /co » then Enter fills /code (home_quick.spec), whatever a hint's words hold
  for (const lang of ["fr", "en"]) {
    assert.equal(slashList("co", T[lang])[0].key, "code", lang);
    assert.equal(slashList("map", T[lang])[0].cmd.startsWith("map") || slashList("map", T[lang])[0].aliases.some((w) => w.startsWith("map")), true, lang);
  }
  // « Recherche » opens the encyclopedia card (Wikipedia, Wikidata) since 02/12/2026: its icon and words say so
  assert.equal(byKey("search").icon, "lookup_entity");
  assert.ok(!byKey("search").aliases.includes("web"));
  assert.ok(slashList("wiki", fr).some((a) => a.key === "search"));
  const doc = slashList("", fr, { withDoc: true });
  assert.ok(doc.length >= 3 && doc.every((a) => a.doc) && doc.some((a) => a.key === "summary"));
  assert.ok(!slashList("", fr).some((a) => a.key === "summary"), "summary needs a document");
  // with a document too, a « / » action fills the box and waits for Enter (UX audit 03/12/2026): never sent at once
  const sum = template("summary", fr, { withDoc: true });
  assert.ok(!sum.send && /document/.test(sum.text));
  assert.equal(sum.text.slice(sum.from, sum.to), "5 points clés");
  for (const lang of ["fr", "en"]) {
    const deck = template("deck", T[lang], { withDoc: true });
    assert.equal(deck.text.slice(deck.from, deck.to), STRINGS[lang]["qa.deck.doc.sel"], lang);
    assert.ok(deck.to > deck.from, `${lang}: « 5 diapositives » selected`);
  }
  // « Tableur » only for a spreadsheet, in the « / » menu as on the cards
  assert.ok(!slashList("", fr, { withDoc: true, sheet: false }).some((a) => a.key === "sheet"));
  assert.ok(slashList("", fr, { withDoc: true, sheet: true }).some((a) => a.key === "sheet"));
  assert.equal(byKey("site").featured, true);
  assert.ok(!byKey("doc").featured);
});

test("the demo's starters offer a request its recording holds (qa.<key>.tpl.demo), in FR and in EN", () => {
  for (const lang of ["fr", "en"]) {
    const live = template("search", T[lang]);
    const demo = template("search", T[lang], { demo: true });
    assert.notEqual(demo.text, live.text, `${lang}: the demo's own research request`);
    assert.ok(demo.to > demo.from, `${lang}: its subject is selected`);
    assert.equal(demo.text.slice(demo.from, demo.to), STRINGS[lang]["qa.search.sel.demo"]);
    // an action without a demo variant keeps its own request in the demo
    assert.equal(template("deck", T[lang], { demo: true }).text, template("deck", T[lang]).text);
  }
});

test("no two actions of « + Outils » share an icon (Code and Site, Compte rendu and Document looked alike)", () => {
  const seen = new Map();
  for (const a of ACTIONS) {
    assert.ok(!seen.has(a.icon), `${a.key} and ${seen.get(a.icon)} share the icon ${a.icon}`);
    seen.set(a.icon, a.key);
  }
});

test("the placeholders exist in both languages, one of them a site", () => {
  for (const lang of ["fr", "en"]) for (const k of PLACEHOLDERS) assert.ok(has(lang, k), `${lang}: ${k}`);
  assert.ok(PLACEHOLDERS.includes("composer.ph.site"));
});

test("every friendly error code has its sentence in FR and EN (never the server's English text)", () => {
  for (const code of FRIENDLY_ERRORS)
    for (const lang of ["fr", "en"]) assert.ok(has(lang, `error.${code}`), `${lang}: error.${code}`);
  for (const code of CONFIG_ERRORS) assert.ok(FRIENDLY_ERRORS.has(code), code);
  assert.equal(errorText("image_too_small", T.fr), frenchSpaces(STRINGS.fr["error.image_too_small"]));
  assert.equal(errorText("no_such_code", T.fr), frenchSpaces(STRINGS.fr["error.generic"]));
  assert.match(errorText("internal", T.fr), /conservé/);
  assert.match(errorText("internal", T.en), /kept/);
});

test("French typography: no line starts with « : » or « ? » (non-breaking spaces), English untouched", () => {
  assert.equal(T.fr("empty.p1").includes(" ?"), false);
  assert.ok(T.fr("empty.p1").endsWith("\u00a0?"));
  assert.equal(frenchSpaces("« Bonjour » ; oui !"), "« Bonjour » ; oui !");
  assert.equal(T.en("empty.p1"), STRINGS.en["empty.p1"]);
  // UX audit 03/12/2026: one short question; the cards right under it say what Bird makes (no list repeating them)
  assert.equal(T.fr("empty.p1").replace(/\s/g, " "), "Par quoi commençons-nous ?");
  assert.equal(T.en("empty.p1"), "Where shall we start?");
});

test("Retry-After: seconds or an HTTP date, bounded; a fallback otherwise", () => {
  assert.equal(retryAfter("12"), 12);
  assert.equal(retryAfter(""), 30);
  assert.equal(retryAfter(null, 45), 45);
  assert.equal(retryAfter("99999"), 600);
  const now = Date.parse("2026-11-28T10:00:00Z");
  assert.equal(retryAfter("Sat, 28 Nov 2026 10:00:20 GMT", 30, now), 20);
  assert.equal(retryAfter("soon"), 30);
});

test("« Avec votre document »: the actions that fit the file, four at most (a 2 × 2 grid)", () => {
  const txt = docActions(["note.txt"]).map((a) => a.key);
  assert.ok(!txt.includes("sheet"), "no « mon fichier Excel » for a .txt");
  assert.ok(txt.includes("summary") && txt.length === 4, txt.join());
  for (const name of ["ventes.xlsx", "data.CSV", "export.tsv"]) {
    const keys = docActions(["note.txt", name]).map((a) => a.key);
    assert.equal(keys[0], "sheet", name);
    assert.ok(keys.length <= 4, name);
  }
  assert.equal(docActions([]).some((a) => a.key === "sheet"), false);
  // « Résumer » and « Document » no longer share an icon
  assert.notEqual(byKey("summary").icon, byKey("doc").icon);
  for (const lang of ["fr", "en"]) {
    assert.ok(has(lang, "composer.ph.doc") && has(lang, "qa.sends"), lang);
  }
});

test("the actions follow what the files are: a photo, a PDF, an archive… (fileActions)", async () => {
  const { COMPUTER_FILE, fileActions, filesWord, kindOf } = await import("../../birds/web/static/quick-actions.js");
  const keys = (names, runner = true) => docActions(names, { runner }).map((a) => a.key);
  // files only Bird's computer opens: never « Résumer »
  assert.deepEqual(keys(["photos.zip"]), ["unpack", "inspect"]);
  assert.deepEqual(keys(["clients.sqlite"]), ["tables", "inspect"]);
  assert.deepEqual(keys(["lettre.DOC"], false), ["topdf", "inspect"]); // attached only where the computer is
  // a photo: described, read, made lighter, put in a PDF; without the computer, the reading alone
  assert.deepEqual(keys(["IMG_2041.jpeg"]), ["describe", "ocr", "shrink", "imgpdf"]);
  assert.deepEqual(keys(["IMG_2041.jpeg"], false), ["describe"]);
  // a PDF; two of them: « Fusionner » leads; a Word file; a CSV
  assert.deepEqual(keys(["cv.pdf"]), ["summary", "translate", "pdfimg", "pdfsmall"]);
  assert.deepEqual(keys(["cv.pdf"], false), ["summary", "translate", "mail"]);
  assert.equal(keys(["a.pdf", "b.pdf"])[0], "merge");
  assert.deepEqual(keys(["note.docx"]), ["summary", "translate", "topdf", "deck"]);
  assert.deepEqual(keys(["ventes.csv"]), ["sheet", "toxlsx", "summary", "deck"]);
  assert.deepEqual(keys(["ventes.xlsx"], false), ["sheet", "summary", "deck"]);
  // several kinds: each kind's first action, then « Zipper »; four at most
  assert.deepEqual(keys(["photo.png", "cv.pdf"]), ["describe", "summary", "ocr", "zip"]);
  assert.deepEqual(keys(["a.zip", "note.txt"]), ["unpack", "summary", "inspect", "zip"]);
  for (const names of [["a.zip", "b.db", "c.odt", "d.png", "e.pdf"], ["a.png", "b.png", "c.png"]])
    assert.ok(keys(names).length <= 4, names.join());
  // plain text alone: the ordinary document actions
  assert.equal(fileActions(["note.txt"], { runner: true }), null);
  assert.ok(keys(["note.txt"]).includes("summary"));
  assert.equal(kindOf("x.HEIC"), "image");
  assert.ok(COMPUTER_FILE.test("x.tgz") && !COMPUTER_FILE.test("x.pdf") && !COMPUTER_FILE.test("x.docx"));
  assert.deepEqual(
    [["a.png"], ["a.png", "b.jpg"], ["a.pdf"], ["a.zip"], ["a.pdf", "b.png"]].map(filesWord),
    ["image", "images", "doc", "file", "files"],
  );
  for (const lang of ["fr", "en"]) {
    for (const w of ["image", "images", "files", "file"])
      assert.ok(has(lang, `qa.with.${w}`) && has(lang, `composer.ph.${w}`), `${lang} ${w}`);
    for (const key of ["unpack", "tables", "topdf", "inspect", "describe", "ocr", "shrink", "imgpdf", "pdfimg",
      "pdfsmall", "toxlsx", "tocsv", "merge", "zip"])
      assert.ok(has(lang, `qa.${key}`) && has(lang, `qa.${key}.doc`), `${lang} ${key}`);
  }
});

test("« Traduire »: second for a PDF, a Word or a PowerPoint file; the request waits with the language selected", async () => {
  const { template } = await import("../../birds/web/static/quick-actions.js");
  const row = (names, runner = true) => docActions(names, { runner });
  for (const name of ["contrat.pdf", "Rapport.DOCX", "plan.pptx"]) {
    for (const runner of [true, false]) {
      const got = row([name], runner);
      assert.equal(got[1].key, "translate", `${name} ${runner}`);
      assert.equal(got[0].key, "summary", name);
      assert.ok(got.length <= 4, name);
      assert.ok(got[1].fill && !got[1].runner, "no remote computer needed, never sent at once");
    }
  }
  // not where Bird has no copy in the same format to give: pictures, archives, databases, tables, old formats, text
  for (const name of ["a.png", "a.zip", "a.db", "a.csv", "a.xlsx", "a.odt", "a.doc", "a.txt", "a.md"])
    assert.ok(!row([name]).some((a) => a.key === "translate"), name);
  // « ce document »: one file only
  for (const names of [["a.pdf", "b.pdf"], ["a.pdf", "b.docx"], ["a.docx", "note.txt"], ["a.pdf", "b.png"]])
    assert.ok(!row(names).some((a) => a.key === "translate"), names.join());
  const expected = { fr: ["Traduire", "Traduis ce document en anglais.", "anglais"], en: ["Translate", "Translate this document into French.", "French"] };
  for (const lang of ["fr", "en"]) {
    const [title, text, sel] = expected[lang];
    assert.equal(STRINGS[lang]["qa.translate"], title);
    const tpl = template("translate", T[lang], { withDoc: true });
    assert.equal(tpl.text, text);
    assert.equal(tpl.text.slice(tpl.from, tpl.to), sel, `${lang}: the language is selected`);
    assert.ok(!tpl.send);
    assert.ok(has(lang, "qa.fills"), lang);
  }
});

test("the home's small cards vary from one visit to the next; the large ones stay", async () => {
  const { startersFor } = await import("../../birds/web/static/quick-actions.js");
  assert.deepEqual(startersFor(0).map((a) => a.key), STARTERS.map((a) => a.key));
  const seen = new Set();
  for (let n = 0; n < 9; n++) {
    const got = startersFor(n).map((a) => a.key);
    assert.deepEqual(got.slice(0, 3), ["deck", "site", "brief"], `visit ${n}`);
    assert.equal(new Set(got).size, 7, `visit ${n}: no card twice`);
    got.slice(3).forEach((k) => seen.add(k));
    if (n) assert.notDeepEqual(got, startersFor(n - 1).map((a) => a.key));
    // every card fills the box with a request of its own (never a document-only action, never the file picker)
    for (const a of startersFor(n)) assert.ok(!a.docOnly && !a.pick && has("fr", `qa.${a.key}.tpl`), a.key);
  }
  for (const k of ["recipe", "search", "mail", "chart", "map", "weather", "doc", "code", "cr"]) assert.ok(seen.has(k), k);
  assert.deepEqual(startersFor(NaN).map((a) => a.key), startersFor(0).map((a) => a.key));
});
