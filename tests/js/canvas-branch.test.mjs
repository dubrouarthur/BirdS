// The canvas follows the branch of the conversation shown (canvas-branch.js): a regenerate starts the edit again from
// the version it started from, another answer version or an edited question shows the version that branch ended on.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { branchMoves } from "../../birds/web/static/canvas-branch.js";
import { fork, switchVersion } from "../../birds/web/static/conversation-data.js";

const v = (n, bird = true) => ({ n, doc: { kind: "deck", blocks: [] }, label: `v${n}`, ...(bird ? { bird } : {}) });
const user = (content) => ({ role: "user", content });
const made = (aid, n, base) => ({ role: "assistant", canvasMade: { aid, n, base } });

/** Apply the moves as canvas.followBranch does. */
function follow(list, turns, dropped) {
  for (const m of branchMoves(list, turns, dropped)) if (!m.hide) list[m.aid].cur = m.cur;
}

test("regenerate after « ajoute une diapo de conclusion »: the new answer edits v1 again, not v2", () => {
  const deck = { aid: "d1", versions: [v(1), v(2)], cur: 1 };
  const list = { d1: deck };
  const turns = [user("fais un deck"), made("d1", 1, null), user("ajoute une diapo de conclusion"), made("d1", 2, 1)];
  const dropped = turns[3];
  fork(turns, 3, [{ role: "assistant" }]); // Regenerate
  follow(list, turns, dropped);
  assert.equal(deck.versions[deck.cur].n, 1); // payload() now sends v1: one conclusion, not two
  assert.equal(deck.versions.length, 2); // v2 stays in the history
});

test("the regenerated edit lands on top, and switching back shows each branch's own version", () => {
  const deck = { aid: "d1", versions: [v(1), v(2)], cur: 1 };
  const list = { d1: deck };
  const turns = [user("fais un deck"), made("d1", 1, null), user("ajoute une conclusion"), made("d1", 2, 1)];
  const dropped = turns[3];
  fork(turns, 3, [{ role: "assistant" }]);
  follow(list, turns, dropped);
  // the regenerated answer makes v3 from v1 (canvas.onEvent: pushVersion, then madeBy)
  deck.versions.push(v(3));
  deck.cur = 2;
  turns[3].canvasMade = { aid: "d1", n: 3, base: 1 };
  assert.ok(switchVersion(turns, 3, 0)); // « ‹ 1/2 »: the first answer again
  follow(list, turns);
  assert.equal(deck.versions[deck.cur].n, 2);
  assert.ok(switchVersion(turns, 3, 1));
  follow(list, turns);
  assert.equal(deck.versions[deck.cur].n, 3);
});

test("an edited question goes back to the version before it", () => {
  const doc = { aid: "x", versions: [v(1), v(2), v(3)], cur: 2 };
  const list = { x: doc };
  const turns = [
    user("rédige le compte rendu"), made("x", 1, null),
    user("plus court"), made("x", 2, 1),
    user("ajoute les actions"), made("x", 3, 2),
  ]; // prettier-ignore
  fork(turns, 2, [user("plus détaillé"), { role: "assistant" }]); // turn 3's question edited
  follow(list, turns);
  assert.equal(doc.versions[doc.cur].n, 1);
});

test("a version made by hand is never moved, nor one of the branch shown, nor an old conversation", () => {
  const hand = { aid: "h", versions: [v(1), v(2, false)], cur: 1 }; // the person edited the text inline
  const shown = { aid: "s", versions: [v(1), v(2)], cur: 1 };
  const old = { aid: "o", versions: [v(1, false), v(2, false)], cur: 1 }; // saved before turns recorded versions
  const turns = [user("a"), made("h", 1, null), user("b"), made("s", 2, 1), user("c"), { role: "assistant" }];
  assert.deepEqual(branchMoves({ h: hand, s: shown, o: old }, turns), []);
});

test("a deliverable made only in a hidden branch is put aside, not edited", () => {
  const deck = { aid: "d9", versions: [v(1)], cur: 0 };
  const turns = [user("fais un deck"), made("d9", 1, null)];
  const dropped = turns[1];
  fork(turns, 1, [{ role: "assistant" }]);
  assert.deepEqual(branchMoves({ d9: deck }, turns, dropped), [{ aid: "d9", hide: true }]);
});
