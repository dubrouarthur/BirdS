// The files Bird delivered earlier travel back with the next message (made-data.js, docs/HARNESS.md § 32): the newest
// first, one per name, within the request's budget; a file the canvas has moved on from is left out. Pure rules.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { MADE_MAX, madeFiles, mediaWithin, namesFormat } from "../../birds/web/static/made-data.js";

const file = (name, data = "QUJD") => ({ name, data, mime: "application/octet-stream" });
const bird = (...files) => ({ role: "assistant", content: "", files });
const me = (content) => ({ role: "user", content });

test("the newest file of each name is sent, with the turn it came from", () => {
  const turns = [me("a"), bird(file("rapport.docx", "AAAA")), me("b"), bird(file("figure-1.png"), file("rapport.docx", "BBBB"))];
  const out = madeFiles(turns, { budget: 1000 });
  assert.deepEqual(out, [
    { name: "figure-1.png", content: "QUJD", turn: 3 },
    { name: "rapport.docx", content: "BBBB", turn: 3 },
  ]);
});

test("only what Bird delivers, never a user turn's file, a hidden turn or a file whose bytes are gone", () => {
  const turns = [
    { role: "user", content: "x", files: [file("mine.pdf")] },
    bird(file("run.sh"), file("page.svg"), file("old.pdf", null), file("vide.pdf", ""), file("bad.pdf", "not base64 !")),
    { ...bird(file("cache.pdf")), hidden: true },
    bird(file("ok.pdf")),
  ];
  assert.deepEqual(madeFiles(turns, { budget: 1000 }).map((f) => f.name), ["ok.pdf"]);
  assert.deepEqual(madeFiles(null, { budget: 1000 }), []);
  assert.deepEqual(madeFiles([null, {}, bird(null, {})], { budget: 1000 }), []);
});

test("the budget is never exceeded and an older smaller file may still go", () => {
  const turns = [bird(file("petit.pdf", "A".repeat(40))), bird(file("gros.docx", "A".repeat(400)))];
  assert.deepEqual(madeFiles(turns, { budget: 100 }).map((f) => f.name), ["petit.pdf"]);
  assert.deepEqual(madeFiles(turns, { budget: 0 }), []);
  assert.deepEqual(madeFiles(turns), []); // no budget given: nothing travels
  // a file too large never lets its older namesake through in its place
  const twice = [bird(file("rapport.docx", "A".repeat(40))), bird(file("rapport.docx", "A".repeat(400)))];
  assert.deepEqual(madeFiles(twice, { budget: 100 }), []);
});

test("at most eight files, the newest ones", () => {
  const turns = Array.from({ length: 12 }, (_, i) => bird(file(`f${i}.png`)));
  const out = madeFiles(turns, { budget: 10_000 });
  assert.equal(out.length, MADE_MAX);
  assert.equal(out[0].name, "f11.png");
  assert.equal(out.at(-1).name, "f4.png");
});

test("a file the canvas has moved on from is left out: the open version stands for it", () => {
  const turns = [bird(file("rapport.docx")), bird(file("figure-1.png"))];
  const out = madeFiles(turns, { budget: 1000, stale: (turn, f) => f.name === "rapport.docx" });
  assert.deepEqual(out.map((f) => f.name), ["figure-1.png"]);
});

test("a long name is cut; the server checks it again anyway", () => {
  const name = `${"a".repeat(300)}.pdf`;
  const [f] = madeFiles([bird(file(name))], { budget: 1000 });
  assert.equal(f.name.length, 160);
});

test("a message that names a file format takes the document's pictures with it", () => {
  for (const t of ["exporte en PDF", "Export as pdf", "mets tout dans un zip", "en JPG stp"]) assert.equal(namesFormat(t), true, t);
  for (const t of ["ajoute une section", "rapide", "", null, "zippé"]) assert.equal(namesFormat(t), false, String(t));
});

test("the pictures of the open document fit the budget, the smallest first", () => {
  const entries = [
    { id: "u1", data: "A".repeat(300) },
    { id: "m2", data: "A".repeat(50) },
    { id: "../x", data: "AAAA" },
    { id: "c3", data: "not base64 !" },
    { id: "u4" },
    null,
  ];
  assert.deepEqual(Object.keys(mediaWithin(entries, 1000)), ["m2", "u1"]);
  assert.deepEqual(Object.keys(mediaWithin(entries, 100)), ["m2"]);
  assert.deepEqual(mediaWithin(entries, 0), {});
  assert.deepEqual(mediaWithin(null, 1000), {});
  assert.deepEqual(mediaWithin([{ id: "u1", data: "A".repeat(700_001) }], 5_000_000), {}); // one picture too heavy
});

test("the person's own pictures of earlier messages travel with the next one (held in memory by the page)", () => {
  const u1 = { role: "user", content: "Reconnais le texte de cette image (OCR)." };
  const turns = [u1, { role: "assistant", content: "Voici le texte.", files: [] }];
  const held = new Map([[u1, [{ name: "affiche.jpg", url: "data:image/jpeg;base64,QUJD" }, { name: "x.svg", url: "data:image/svg+xml;base64,QUJD" }]]]);
  const sent = (t) => held.get(t) || [];
  assert.deepEqual(madeFiles(turns, { budget: 1000, sent }), [{ name: "affiche.jpg", content: "QUJD", turn: 0 }]);
  assert.deepEqual(madeFiles(turns, { budget: 2, sent }), []); // over the budget: left out
  assert.deepEqual(madeFiles(turns, { budget: 1000 }), []); // after a reload the page no longer holds it
});
