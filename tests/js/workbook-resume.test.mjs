import assert from "node:assert/strict";
import { test } from "node:test";
import { acceptFile, replayFiles, finishReplay } from "../../birds/web/static/keep.js";
import { workbookDocs, workbookRecord, appendPatch, undoPatch, logOf } from "../../birds/web/static/workbook-core.js";

const source = { name:"Budget.xlsx", data:"YWJj" };
function edit() {
  const file = {...source};
  appendPatch(workbookRecord(file), {id:"manual",ops:[{op:"set_values",range:"2026!B4",values:[["179"]]}]}, 2);
  return file;
}

test("replay of an identical workbook preserves the actual edited object and undo state", () => {
  const book = edit();
  for (const undone of [false,true]) {
    if (undone) undoPatch(workbookRecord(book));
    const files = replayFiles([book], 0);
    for (let i=0; i<2; i++) assert.equal(acceptFile(files, {...source}, true), false);
    assert.deepEqual(files,[book]);
    assert.equal(files[0],book);
    assert.equal(logOf(workbookRecord(book)).length, undone ? 0 : 1);
    if (undone) assert.deepEqual(book.wb.undone, ["manual"]);
  }
});

test("a genuinely different workbook with the same name stays separate, never inherits local patches", () => {
  const book = edit(), next = {...source,data:"ZGVm"};
  const files = replayFiles([book], 0);
  assert.equal(acceptFile(files,next,true),true);
  assert.equal(acceptFile(files,{...next},true),false);
  assert.equal(acceptFile(files,{...source},true),false);
  finishReplay(files);
  assert.deepEqual(files,[next,book]);
  assert.equal(next.wb,undefined);
  assert.equal(book.wb.patches.length,1);
  assert.deepEqual(workbookDocs({turns:[{role:"assistant",files}]}, [], {}),[]);
});

test("the newest workbook version shadows the old log, but an older delivery cannot hide a new edit", () => {
  const book = edit(), next = {...source,name:"Budget-v2.xlsx"};
  const files = replayFiles([book]);
  assert.ok(acceptFile(files,next,true));
  finishReplay(files);
  assert.deepEqual(files,[next,book]);
  const conv = {turns:[{role:"assistant",files}]};
  assert.deepEqual(workbookDocs(conv, [], {}),[]);
  assert.equal(workbookDocs(conv, [], {scope:{kind:"workbook",name:book.name}})[0].wb,book.wb);
  const edited = {...book,name:next.name};
  const newer = replayFiles([edited]);
  assert.ok(acceptFile(newer,source,true));
  finishReplay(newer);
  assert.deepEqual(newer,[edited,source]);
});

test("a confirmation base counts only server files and does not duplicate local copies", () => {
  const book = edit(), manual = {name:"Notes-v2.docx",nativeEdit:true};
  const retry = {name:"Recovered.pdf", recoveredByRetry:true};
  const old = [{name:"Notes.docx"},manual,book,{name:"Replayed.pdf"},retry];
  assert.deepEqual(replayFiles(old,2),[old[0],manual,book,retry]);
  assert.deepEqual(replayFiles(old,0),[manual,book,retry]);
  assert.deepEqual(replayFiles(old),[manual,book,retry]);
});

test("a recovered PDF and local edit survive the matching replay without hiding an actual variant", () => {
  const retry = {name:"Recovered.pdf",data:"YWJj",recoveredByRetry:true};
  const local = {name:"Notes-v2.docx",data:"YWJj",nativeEdit:true};
  const files = replayFiles([local,retry]);
  assert.equal(acceptFile(files,{name:retry.name,data:retry.data},true),false);
  const variant = {name:retry.name,data:"ZGVm"};
  assert.equal(acceptFile(files,variant,true),true);
  assert.deepEqual(files,[local,retry,variant]);
});

test("two reloads after confirmation preserve all base files before a verified finish", () => {
  for (const name of ["Budget.xlsx","Budget-v2.xlsx"]) {
    const book = edit(), report = {name:"Report.docx",data:"YWJj"};
    const original = [book,report], next = {name,data:"ZGVm"};
    let files = original;
    for (let reload=0; reload<2; reload++) {
      files = replayFiles(structuredClone(files),2);
      assert.deepEqual(files,original);
      assert.ok(acceptFile(files,next,true));
      assert.equal(acceptFile(files,{...next},true),false);
    }
    assert.deepEqual(files,[book,report,next]);
    finishReplay(files);
    assert.deepEqual(files,[next,report,book]);
    assert.deepEqual(workbookDocs({turns:[{role:"assistant",files}]}, [], {}),[]);
  }
});
