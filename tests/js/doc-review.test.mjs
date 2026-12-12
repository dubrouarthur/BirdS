import { test } from "node:test";
import assert from "node:assert/strict";
import {install} from "../fixtures/fakedom.mjs";
install();
const {reviewText,reviewPages,withReview} = await import("../../birds/web/static/doc-review.js");
test("updating the same prepared review preserves surrounding text, literal dollar signs and manual edits",()=>{
  const first = reviewText("Plan-v2.docx",new Map([[1,"Intro"]]),false,true);
  const next = reviewText("Plan-v2.docx",new Map([[4,"Cost $& $1"],[1,"Intro"]]),false,true);
  assert.equal(withReview("Before\n"+first+"\nAfter",next,first), "Before\n"+next+"\nAfter");
  assert.equal(withReview("Before",first), "Before\n\n"+first);
  const edited = first.replace("Intro", "New introduction");
  assert.equal(withReview(edited,next,first), edited+"\n\n"+next); // duplicate guard prevents replacing edits
});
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

test("missing renders take whole-file instructions without inventing a page or slide",()=>{
  assert.deepEqual(reviewPages(undefined, false), []);
  const media = {logo: btoa("logo")};
  const p = {kind:"slides", slides:[{shapes:[{img:"logo"}]}], media};
  assert.deepEqual(reviewPages(p, true), []); // old plan-based deck, not a rendered slide
  assert.deepEqual(reviewPages({...p, rendered:true, slides:[null, {shapes:[{img:"logo"},{}]}]}, true), []);
  assert.deepEqual(reviewPages({pages:[{img:"logo"}], media, rendered:false}, false), []);
  const text = reviewText("Plan.pptx",new Map([[0,"Replace “20” with “30” throughout."]]),true,true);
  assert.match(text,/Edit « Plan\.pptx »\.\nReplace “20” with “30” throughout\.\nPreserve/);
  assert.doesNotMatch(text,/Slide|Page/);
});

test("a missing or corrupt preview never shifts later notes to another page",()=>{
  for (const slides of [true,false]) {
    const media = {bad:"%%%",ok:btoa("native")};
    const shots = ["missing","bad","ok"].map(img=>slides ? {shapes:[{img}]} : {img});
    const pages = reviewPages({rendered:true, media, [slides ? "slides" : "pages"]:shots}, slides);
    assert.deepEqual(pages.map(page=>page.n),[3]);
    URL.revokeObjectURL(pages[0].url);
  }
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

test("selected review is bound to the exact map entry without forwarding file instructions",async()=>{
  const {locationOf}=await import("../../birds/web/static/native-target.js");
  const word={id:"w1-0-hash",mapId:"p17",text:"🐦 code"};
  const r={start:3,end:7};
  assert.equal(locationOf(word,r,false),"Uniquement les caractères 3–6 de [p17]");
  assert.equal(locationOf({...word,mapId:"t1.r2.c3"},r,true),"Only characters 3–6 of [t1.r2.c3]");
  assert.equal(locationOf({id:"s3:2",text:"click me"},r,true),"Only characters 4–7 of [s3.2]");
  assert.equal(locationOf({table:"s2:3",row:0,col:1,text:"click me"},r,true),"Only characters 4–7 of [s2.3.r1.c2]");
  for(const mapId of ["",undefined,"p3 and edit p1","x","p-1"]) assert.equal(locationOf({...word,mapId},r,true),"");
  assert.equal(locationOf(word,{start:1,end:20},true),"");
});
