// Canvas audit of 03/12/2026 (audit4): where a page's new version added lines (the preview scrolls there, the Code
// tab opens on them), the row a sheet's new version changed, and the compact strings of the old-version bar.
import assert from "node:assert/strict";
import { test } from "node:test";

import { firstAdded } from "../../birds/web/static/canvas-code.js";
import { changedBlock } from "../../birds/web/static/canvas.js";
import { CANVAS_STRINGS } from "../../birds/web/static/canvas-i18n.js";

const page = (html, css = "body{}") => ({
  kind: "code",
  code: {
    files: [
      { name: "index.html", lang: "html", text: html },
      { name: "style.css", lang: "css", text: css },
    ],
  },
});

const V1 = ["<main>", '  <section id="offre"><h2>Offre</h2></section>', "</main>"].join("\n");

test("a section added: its first line and its anchor, the page first", () => {
  const v2 = V1.replace(
    "</main>",
    '  <section class="wrap section" id="tarifs" data-section="pricing">\n    <h2>Tarifs</h2>\n  </section>\n</main>',
  );
  const got = firstAdded(page(V1), page(v2, "body{}\n.x{}"));
  assert.equal(got.file, "index.html");
  assert.equal(got.line, 3);
  assert.deepEqual(got.anchor, { id: "tarifs", text: "Tarifs" });
});

test("only the CSS changed: its file and line, no anchor; nothing changed: null", () => {
  const got = firstAdded(page(V1), page(V1, "body{}\n.y{color:red}"));
  assert.deepEqual(got, { file: "style.css", line: 2, anchor: null });
  assert.equal(firstAdded(page(V1), page(V1)), null);
});

test("a heading without an id is found by its text", () => {
  const v2 = V1.replace("</main>", "  <section>\n    <h2>Nos <em>avis</em></h2>\n  </section>\n</main>");
  assert.deepEqual(firstAdded(page(V1), page(v2)).anchor, { id: "", text: "Nos avis" });
});

test("a sheet's new version points at the row it added or changed", () => {
  const sheet = (rows) => ({ kind: "sheet", sheet: { rows } });
  const a = [
    ["Poste", "Total"],
    ["A", 1],
  ];
  assert.equal(changedBlock(sheet(a), sheet([...a, ["Total", "=SUM(B2:B2)"]])), "row:2");
  assert.equal(changedBlock(sheet(a), sheet([a[0], ["A", 2]])), "row:1");
  assert.equal(changedBlock(sheet(a), sheet(a)), null);
});

test("the old-version bar is one short row, in both languages", () => {
  const fr = CANVAS_STRINGS.fr;
  const en = CANVAS_STRINGS.en;
  assert.equal(fr["cv.doc.viewing"], "Version {n} sur {of}");
  assert.equal(en["cv.doc.viewing"], "Version {n} of {of}");
  assert.equal(fr["cv.doc.restore.short"], "Restaurer");
  assert.equal(en["cv.doc.restore.short"], "Restore");
  assert.ok(!/\.\s*$/.test(fr["cv.doc.viewing"]), "no period: « v1. 5 sections » read as « v1.5 »");
});
