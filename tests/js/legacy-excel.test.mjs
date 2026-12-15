import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";
import * as C from "../../birds/web/static/conversation-data.js";
import { madePayload } from "../../birds/web/static/made-data.js";

install();
const cv = await import("../../birds/web/static/canvas.js");
const name = "budget-v2.xlsx";

function saved(group = false) {
  const aid = "sheet1";
  const made = {type:"workbook", name, made:{file:name,title:"Mon budget"}};
  const refused = {type:"workbook", name:"budget.xlsx", version:2, error:"historique incomplet"};
  const turn = {
    role:"assistant", id:"a1", status:"done", files:[{name, data:"UEs="}],
    answer:{canvas:{aid, version:1, files:[name]}, widgets:[refused]},
  };
  if (group) turn.widgets = [{widgets:[made]}];
  else turn.answer.widgets.push(made);
  const doc = {kind:"sheet", title:"Tableau", blocks:[]};
  const art = {aid, kind:"sheet", versions:[{n:1,doc,bird:true}], cur:0, draft:null, fresh:true};
  const conv = {turns:[turn], canvas:{active:aid,list:{[aid]:art}}};
  cv.setConversation(conv);
  return {turn,art,conv};
}

test("the refusal in the message is not a second downloadable revision", () => {
  const {turn,conv} = saved();
  const [refusal, card] = turn.answer.widgets;
  refusal.text_note = "refused";
  turn.answer.content = "Modification refusée pour **budget.xlsx**. Historique incomplet.";
  assert.deepEqual(C.turnCards(turn,conv), [refusal,card]);
  turn.answer.content = "Modification refusée pour **budget.xlsx**. " + refusal.error;
  assert.deepEqual(C.turnCards(turn,conv), [card]);
  refusal.patch = {applied:false};
  assert.deepEqual(C.turnCards(turn,conv), [refusal,card]);
});

for (const grouped of [false,true]) test("one workbook on reload, same file at next turn, grouped=" + grouped, () => {
  const {turn,conv} = saved(grouped);
  const before = structuredClone(conv);
  assert.equal(!!cv.canvasCard(turn), false);
  assert.deepEqual(C.turnCards(turn,conv).map(w => w.error || w.made.file), ["historique incomplet",name]);
  assert.deepEqual(C.outputsOf(conv).map(item => item.id), ["f:a1:0"]);
  assert.equal(C.outputsOf(conv,true), 1);
  assert.equal(C.autoCanvas(conv), null);
  const next = {role:"assistant",id:"a2"};
  conv.turns.push(next);
  assert.deepEqual(madePayload(conv,next,{canvas:cv,docs:[]}), {made:[{name,content:"UEs=",turn:0}]});
  conv.turns.pop();
  assert.deepEqual(conv,before);
});

test("a refusal or a similar title cannot suppress another file or a standalone sheet", () => {
  for (const change of [
    t => t.answer.widgets.pop(),
    t => t.answer.widgets[1].made.file = "budget.xlsx",
    t => t.answer.canvas.files = ["other.xlsx"],
    t => t.answer.canvas.files = [],
    t => t.answer.canvas.version = 2,
    t => t.answer.canvas.kind = "doc",
    t => t.answer.canvas.files.push("other.xlsx"),
    t => t.files[0].data = null,
    t => t.files[0].lost = true,
    t => t.files.push({name,data:"AQI="}),
  ]) {
    const {turn,conv,art} = saved();
    change(turn);
    assert.ok(cv.canvasCard(turn));
    assert.equal(C.autoCanvas(conv), art);
    assert.equal(cv.payload(conv).canvas.aid, art.aid);
  }
});

test("replaying a native workbook never auto-opens the legacy sheet or changes selection", () => {
  const {conv,turn,art} = saved();
  conv.canvas.active = null;
  cv.onAnswer(conv,turn,{...turn.answer.canvas,open:true,doc:art.versions[0].doc});
  assert.equal(conv.canvas.active,null);
  assert.equal(art.versions.length,1);
});

test("a refusal and an unrelated workbook and document remain alongside the native result", () => {
  const {conv,turn} = saved(true);
  turn.files.unshift({name:"expenses.xlsx",data:"AQI="},{name:"note.docx",data:"AwQ="});
  turn.answer.widgets.push({type:"workbook",name:"expenses.xlsx",made:{file:"expenses.xlsx"}});
  assert.deepEqual(C.turnCards(turn,conv).map(w => w.error || w.made.file),
    ["historique incomplet","expenses.xlsx",name]);
  assert.deepEqual(C.outputsOf(conv).map(item => item.name), ["expenses.xlsx","note.docx",name]);
  const file = turn.files.pop();
  conv.turns.push({id:"a2",role:"assistant",files:[file]});
  assert.ok(cv.canvasCard(turn), "bytes in another turn cannot prove the earlier sheet was delivered");
});

test("the legacy workbook and its revision share one switcher alongside a document", () => {
  const {conv,turn} = saved(true);
  turn.files.unshift({name:"budget.xlsx",data:"AQI="},{name:"note.docx",data:"AwQ="});
  turn.answer.widgets.push({type:"workbook",name:"budget.xlsx",made:{file:"budget.xlsx"}});
  assert.deepEqual(C.turnCards(turn,conv).map(w => w.error || w.made.file),
    ["historique incomplet","budget.xlsx",name]);
  const out = C.outputsOf(conv);
  assert.deepEqual(out.map(item => item.name), [name, "note.docx"]);
  assert.equal(C.outputsOf(conv,true), 2);
  assert.equal(out[0].version, 2);
  assert.equal(out[0].selected, 2);
  assert.equal(out[0].index, 2);
});

test("manual versions, drafts and explicit choices keep their canvas", () => {
  for (const change of [
    a => a.draft = {kind:"sheet",title:"Draft"},
    a => a.versions.push({n:2,doc:{kind:"sheet"},prev:1}),
    a => a.versions[0].you = true,
  ]) {
    const {turn,conv,art} = saved();
    change(art);
    assert.ok(cv.canvasCard(turn));
    assert.equal(C.outputsOf(conv)[0].aid,art.aid);
    assert.equal(C.autoCanvas(conv),art);
    assert.equal(cv.payload(conv).canvas.aid,art.aid);
  }
  const {conv,art} = saved();
  assert.equal(C.autoCanvas(conv,art.aid),art);
  assert.equal(C.autoCanvas(conv,"another"),null);
});
