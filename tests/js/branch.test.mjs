// Editing a sent question makes a branch « ‹ 2/3 › » (conversation-data.js), kept in this browser and in the synced
// workspace (sync-data.js), never losing an answer. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as C from "../../birds/web/static/conversation-data.js";
import { slimForSync } from "../../birds/web/static/sync-data.js";

const u = (content) => ({ role: "user", id: `u-${content}`, content });
const a = (content) => ({ role: "assistant", id: `a-${content}`, status: "done", answer: { content } });
const failed = (id) => ({ role: "assistant", id, status: "error", answer: null });

test("editing the first question twice: three branches, each with its own answers, switched back and forth", () => {
  const turns = [u("q1"), a("r1"), u("q2"), a("r2")];
  C.fork(turns, 0, [u("q1 bis"), a("r1 bis")]);
  C.fork(turns, 0, [u("q1 ter"), a("r1 ter")]);
  assert.deepEqual(C.versionInfo(turns, 0), { n: 3, at: 3 });
  assert.ok(C.switchVersion(turns, 0, 0));
  assert.deepEqual(turns.map((x) => x.content || x.answer.content), ["q1", "r1", "q2", "r2"], "the first branch whole");
  assert.deepEqual(C.versionInfo(turns, 0), { n: 3, at: 1 });
  assert.ok(C.switchVersion(turns, 0, 1));
  assert.deepEqual(turns.map((x) => x.content || x.answer.content), ["q1 bis", "r1 bis"]);
  assert.equal(C.switchVersion(turns, 0, 1), false, "the version on screen: nothing to switch");
  assert.equal(C.switchVersion(turns, 0, 7), false);
});

test("an edit deeper in a branch keeps its own versions inside that branch", () => {
  const turns = [u("q1"), a("r1"), u("q2"), a("r2")];
  C.fork(turns, 2, [u("q2 bis"), a("r2 bis")]); // the second question edited
  C.fork(turns, 0, [u("q1 bis"), a("r1 bis")]); // then the first one
  assert.ok(C.switchVersion(turns, 0, 0));
  assert.deepEqual(C.versionInfo(turns, 2), { n: 2, at: 2 }, "back in the first branch, its own « 2/2 »");
  assert.ok(C.switchVersion(turns, 2, 0));
  assert.equal(turns[3].answer.content, "r2");
});

test("over the cap, a version with no answer goes first: an answer is never lost while one is there", () => {
  const turns = [u("q"), a("r0")];
  C.fork(turns, 0, [u("q e1"), failed("f1")]); // a failed edit: no answer
  for (let i = 2; i < C.MAX_VERSIONS; i++) C.fork(turns, 0, [u(`q e${i}`), a(`r${i}`)]);
  const g = turns[0].alts;
  assert.equal(g.list.length, C.MAX_VERSIONS);
  C.fork(turns, 0, [u("q last"), a("r last")]);
  assert.equal(g.list.length, C.MAX_VERSIONS);
  const kept = g.list.filter(Array.isArray).map((tail) => tail[1].id);
  assert.ok(!kept.includes("f1"), "the empty version went");
  assert.ok(kept.includes("a-r0") && kept.includes("a-r2"), "every answer stayed");
  assert.equal(C.holdsAnswer([u("x"), failed("y")]), false);
  assert.equal(C.holdsAnswer([u("x"), { role: "assistant", status: "stopped", text: "partial words" }]), true);
});

test("the branches travel to the synced workspace with the conversation", () => {
  const turns = [u("q1"), a("r1")];
  C.fork(turns, 0, [u("q1 bis"), a("r1 bis")]);
  const out = slimForSync({ id: "c", attachments: [], turns: C.mapTree(turns, (t) => ({ ...t })) });
  assert.equal(out.turns[0].alts.list.length, 2);
  assert.equal(out.turns[0].alts.list[0][1].answer.content, "r1");
  assert.ok(C.validGroup(out.turns[0].alts, "user"));
});
