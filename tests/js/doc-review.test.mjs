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
