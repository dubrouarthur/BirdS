import assert from "node:assert/strict";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";

install();
Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });
const { saveRevision } = await import("../../birds/web/static/native-save.js");

// Model another tab writing before the storage event reaches this one.
function editor() {
  const file = { name: "Notes.docx", data: "QQ==" };
  const turn = { id: "answer", role: "assistant", files: [file, {name:"Pitch.pptx",data:"Qg=="}] };
  const conv = { id: "demo", turns: [turn] };
  let saved = JSON.stringify(conv);
  localStorage.getItem = key => key === "bird.conv.demo" ? saved : null;
  const draft = { name: "Notes-v2.docx", data: "Qw==", nativeEdit: true };
  const state = {
    dirty: true,
    turn, conv,
    persist: () => saveRevision({
      conv, turn, file, next: {...draft}, L: (fr,en) => en, valid: () => true,
      commit() { state.dirty = false; saved = JSON.stringify(conv); },
    }),
    replace(value) { saved = value === null ? null : JSON.stringify(value); },
    current: () => JSON.parse(saved),
  };
  return state;
}

test("a concurrent edit to another document survives the save and retry", async () => {
  const s = editor(), other = s.current();
  const slides = { name:"Pitch-v2.pptx", data:"RA==", nativeEdit:true };
  other.turns[0].files.unshift(slides);
  const saving = s.persist();
  s.replace(other);
  await assert.rejects(saving, /changed/);
  assert.equal(s.dirty, true);
  assert.equal(s.turn.files.length, 2);
  assert.deepEqual(s.current(), other);
  await s.persist();
  assert.equal(s.dirty, false);
  assert.deepEqual(s.current().turns[0].files, [
    {name:"Notes-v2.docx",data:"Qw==",nativeEdit:true}, ...other.turns[0].files,
  ]);
});

test("a pending revision cannot restore a conversation removed in another tab", async () => {
  const s = editor();
  const saving = s.persist();
  s.replace(null);
  await assert.rejects(saving, /changed/);
  assert.equal(s.dirty, true);
  assert.equal(s.current(), null);
});

test("a conflict already present at save time still requires consent and receives a new name", async () => {
  const s = editor(), other = s.current();
  other.turns[0].files.unshift({name:"Notes-v2.docx",data:"RQ==",nativeEdit:true});
  s.replace(other);
  window.confirm = () => false;
  await s.persist();
  assert.equal(s.dirty, true);
  assert.deepEqual(s.current(), other);
  window.confirm = message => message.includes("Notes-v3.docx");
  await s.persist();
  assert.deepEqual(s.current().turns[0].files, [
    {name:"Notes-v3.docx",data:"Qw==",nativeEdit:true}, ...other.turns[0].files,
  ]);
});

test("a confirmed name collision does not authorize overwriting a later edit under that name", async () => {
  const s = editor(), other = s.current();
  other.turns[0].files.unshift({name:"Notes-v2.docx",data:"RQ==",nativeEdit:true});
  s.replace(other);
  window.confirm = () => true;
  const saving = s.persist();
  other.turns[0].files[0].data = "Rg==";
  s.replace(other);
  await assert.rejects(saving, /changed/);
  assert.equal(s.dirty, true);
  assert.deepEqual(s.current(), other);
  await s.persist();
  assert.deepEqual(s.current().turns[0].files.slice(1), other.turns[0].files);
});

test("a temporary conversation never reads the persisted snapshot", async () => {
  const s = editor();
  s.conv.temp = true;
  let reads = 0;
  localStorage.getItem = () => { reads++; return null; };
  await s.persist();
  assert.equal(reads, 0);
  assert.equal(s.dirty, false);
  assert.equal(s.turn.files[0].name, "Notes-v2.docx");
});
