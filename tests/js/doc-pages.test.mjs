// A document or workbook made by make_word / make_excel (birds/harness/doccode.py, docs/CANVAS.md § 27): the chat
// shows its pages as Bird rendered them (docrender.preview: ``pages`` of pictures, each with its text as alternative
// text and, in a workbook, its sheet's name), never an imitation drawn from blocks. Under Node with the tiny DOM of
// tests/fixtures/fakedom.mjs. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.URL.createObjectURL = () => "blob:page";

const { docPreview } = await import("../../birds/web/static/previews.js");

const all = (el) => [el, ...(el.childNodes || []).flatMap((c) => all(c))];
const byTag = (el, tag) => all(el).filter((e) => String(e.tagName || "").toLowerCase() === tag);
const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xd9]).toString("base64");

test("rendered pages: one picture per page, labelled, with the page's text as its alternative", () => {
  const p = { kind: "document", v: 2, title: "Budget", rendered: true, theme: "", blocks: [], total: 3, more: 1,
              media: { pa: jpeg, pb: jpeg },
              pages: [{ img: "pa", alt: "Synthèse CA 760 375 €", label: "Synthèse" }, { img: "pb", alt: "Ventes" }] }; // prettier-ignore
  const view = docPreview(p, { onDownload: () => {} });
  const imgs = byTag(view, "img");
  assert.equal(imgs.length, 2);
  assert.ok(imgs[0].getAttribute("alt").includes("Synthèse CA 760 375 €"));
  const caps = byTag(view, "figcaption").map((e) => e.textContent);
  assert.equal(caps.length, 2);
  assert.ok(caps[0].startsWith("Synthèse"));
  assert.equal(byTag(view, "h4").length, 0); // no A4 imitation around the true pages
  assert.ok(all(view).some((e) => String(e.className || "").includes("a4-cut"))); // the pages past the preview
});

test("a page whose picture is missing is left out; no page at all falls back to the blocks", () => {
  const p = { kind: "document", v: 2, title: "T", theme: "", media: {}, pages: [{ img: "zz", alt: "x" }],
              blocks: [{ k: "title", r: [["Titre"]] }, { k: "p", r: [["Un paragraphe."]] }] }; // prettier-ignore
  const view = docPreview(p, {});
  assert.equal(byTag(view, "img").length, 0);
  assert.equal(byTag(view, "h4")[0].textContent, "Titre");
});
