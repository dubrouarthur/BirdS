// The notepad's rules on the page (notes-data.js; owner, 11/12/2026): path-safe names, the server's limits, where
// the notes live (the conversation, or its project), what a turn sends, nothing in a temporary chat.
// Run: node --test tests/js/notes.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/notes-data.js";

const mem = () => {
  const m = new Map();
  return { get: (k) => (m.has(k) ? m.get(k) : null), set: (k, v) => (v === null ? m.delete(k) : m.set(k, v), true), m };
};

test("names are made path-safe, like the server's (birds/harness/tools/notes.py safe_name)", () => {
  for (const [raw, safe] of [["Décisions du 11/12", "decisions-du-11-12"], ["../../etc/passwd", "etc-passwd"], ["plan.md", "plan"], ["TODO", "todo"], ["a".repeat(80), "a".repeat(40)], ["..", ""], ["/", ""], ["con\\aux", "con-aux"]])
    assert.equal(D.safeName(raw), safe, raw);
});

test("notes are cleaned: caps, control characters, duplicates, at most 8", () => {
  assert.deepEqual(D.cleanNotes({ "../x": "ok", Plan: "a\u0000b\r\nc", "": "no", vide: "  ", plan: "dup" }), { x: "ok", plan: "ab\nc" });
  assert.deepEqual(D.cleanNotes(null), {});
  assert.deepEqual(D.cleanNotes(["a"]), {});
  assert.equal(Object.keys(D.cleanNotes(Object.fromEntries(Array.from({ length: 40 }, (_, i) => [`n${i}`, "t"])))).length, D.MAX_NOTES);
  assert.equal(D.cleanNotes({ a: "x".repeat(9000) }).a.length, D.MAX_NOTE_CHARS);
});

test("a conversation's notes ride on it; a project's are shared by its conversations", () => {
  const store = mem();
  const conv = { id: "c1" };
  D.writeNotes(conv, store, { plan: "1. lire" });
  assert.deepEqual(conv.notes, { plan: "1. lire" });
  assert.deepEqual(D.readNotes(conv, store), { plan: "1. lire" });
  assert.deepEqual(D.notesPayload(conv, store), { notes: { scope: "conversation", items: { plan: "1. lire" } } });
  D.writeNotes(conv, store, {});
  assert.equal("notes" in conv, false);
  const a = { id: "c2", project: "p1" };
  const b = { id: "c3", project: "p1" };
  D.writeNotes(a, store, { decisions: "bleu nuit" });
  assert.equal("notes" in a, false);
  assert.deepEqual(D.readNotes(b, store), { decisions: "bleu nuit" });
  assert.deepEqual(D.notesPayload(b, store).notes.scope, "project");
  D.writeNotes(b, store, {});
  assert.equal(store.get(D.projectKey("p1")), null);
});

test("a temporary chat sends no notepad; an empty one is still announced so the tool is offered", () => {
  const store = mem();
  assert.deepEqual(D.notesPayload({ id: "c" }, store, true), {});
  assert.deepEqual(D.notesPayload(null, store), {});
  assert.deepEqual(D.notesPayload({ id: "c" }, store), { notes: { scope: "conversation", items: {} } });
});

test("a notes event replaces the notepad; a malformed one changes nothing", () => {
  const store = mem();
  const conv = { id: "c", notes: { plan: "x" } };
  assert.equal(D.applyNotesEvent(conv, store, { type: "notes", notes: { plan: "x\ny", "Déc": "z" } }), true);
  assert.deepEqual(conv.notes, { plan: "x\ny", dec: "z" });
  assert.equal(D.applyNotesEvent(conv, store, { type: "notes" }), false);
  assert.equal(D.applyNotesEvent(conv, store, { type: "notes", notes: null }), false);
  assert.deepEqual(Object.keys(conv.notes), ["plan", "dec"]);
});

test("the panel says why a note cannot be kept", () => {
  const notes = { plan: "x" };
  assert.equal(D.noteProblem(notes, "..", "t"), "name");
  assert.equal(D.noteProblem(notes, "Plan", "t"), "taken");
  assert.equal(D.noteProblem(notes, "plan", "t", "plan"), "");
  assert.equal(D.noteProblem(notes, "todo", "  "), "empty");
  assert.equal(D.noteProblem(notes, "todo", "x".repeat(8001)), "long");
  assert.equal(D.noteProblem(Object.fromEntries(Array.from({ length: 8 }, (_, i) => [`n${i}`, "t"])), "more", "t"), "many");
  assert.equal(D.noteProblem({ a: "x".repeat(8000), b: "x".repeat(8000), c: "x".repeat(7000) }, "d", "x".repeat(2000)), "full");
});
