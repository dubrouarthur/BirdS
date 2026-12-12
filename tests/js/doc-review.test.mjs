import { test } from "node:test";
import assert from "node:assert/strict";
import {install} from "../fixtures/fakedom.mjs";
install();
const {reviewText} = await import("../../birds/web/static/doc-review.js");
test("review keeps the exact version, combines notes in page order and skips empty pages",()=>{
  const text = reviewText("Plan-v2.docx", new Map([[3,"Fin"],[1,"Début"],[2," "]]),false,false);
  assert.match(text,/Plan-v2.docx.*Page 1 — Début.*Page 3 — Fin/s);
  assert.doesNotMatch(text,/Page 2/);
  assert.equal(reviewText("Plan.docx",new Map(),false,false),"");
});
test("slides have slide numbers in the selected language",()=>{
  const notes = new Map([[2,"Title"]]);
  assert.match(reviewText("Plan.pptx",notes,true,true),/Slide 2 — Title/);
  assert.match(reviewText("Plan.pptx",notes,true,false),/Diapositive 2 — Title/);
});

test("two files may reuse a preview key without displaying the previous file", async () => {
  const {mediaUrl} = await import("../../birds/web/static/previews.js");
  const v1 = {sheet0: btoa("first")};
  const v2 = {sheet0: btoa("next")};
  const url = mediaUrl(v1, "sheet0");
  assert.equal(mediaUrl(v1, "sheet0"), url);
  const next = mediaUrl(v2, "sheet0");
  assert.notEqual(next, url);
  assert.equal(await (await fetch(next)).text(), "next");
  assert.equal(mediaUrl(v1, "sheet0"), url);
  assert.equal(mediaUrl({sheet0: "%%%"}, "sheet0"), null);
  URL.revokeObjectURL(url);
  URL.revokeObjectURL(next);
});
