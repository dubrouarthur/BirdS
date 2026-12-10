// « Exporte-le en .docx » (the router's « deliver ») landing while another conversation is shown, or for a
// deliverable this browser no longer holds: the file waits on its own conversation, never lost and never made from
// the wrong page (review finding 11, 10/12/2026).
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { state } from "../../birds/web/static/core.js";
import { onEvent, pendingDeliver } from "../../birds/web/static/canvas.js";

state.prefs.lang = "fr";

const DOC = { kind: "doc", title: "Éolien en mer", blocks: [{ id: "b1", title: "Intro", parts: [] }] };

function other(withDoc = true) {
  // a conversation that is not the one shown (none is shown in this test: the module's own is null)
  return {
    turns: [],
    canvas: withDoc
      ? { active: "a1", list: { a1: { aid: "a1", kind: "doc", cur: 0, versions: [{ n: 2, doc: DOC }] } } }
      : { active: null, list: {} },
  };
}

test("a deliver for a conversation not shown waits on it, nothing made here", () => {
  const c = other();
  const ev = { type: "canvas", phase: "deliver", aid: "a1", kind: "doc", format: "docx" };
  assert.equal(onEvent(c, {}, ev), false);
  assert.deepEqual(c.canvas.deliver, { aid: "a1", format: "docx" });
  // still not shown: nothing is made, the request stays
  assert.equal(pendingDeliver(c), null);
  assert.deepEqual(c.canvas.deliver, { aid: "a1", format: "docx" });
});

test("a deliverable this browser lost is rebuilt from the version the server handed over", () => {
  const c = other(false);
  const ev = { type: "canvas", phase: "deliver", aid: "a9", kind: "doc", format: "pdf", doc: DOC };
  assert.equal(onEvent(c, {}, ev), false);
  assert.equal(c.canvas.list.a9.versions.length, 1);
  assert.equal(c.canvas.list.a9.versions[0].doc.title, "Éolien en mer");
  assert.deepEqual(c.canvas.deliver, { aid: "a9", format: "pdf" });
});

test("an unknown format or no document at all asks for nothing", () => {
  const c = other(false);
  assert.equal(onEvent(c, {}, { type: "canvas", phase: "deliver", aid: "a1", format: "exe", doc: DOC }), false);
  assert.equal(onEvent(c, {}, { type: "canvas", phase: "deliver", aid: "a1", format: "docx" }), false);
  assert.equal(c.canvas.deliver, undefined);
});
