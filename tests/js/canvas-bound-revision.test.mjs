// Final canvas events, with real history/account logic and a simulated Git API.
import assert from "node:assert/strict";
import { test } from "node:test";

import { onEvent, restoreVersion, setup } from "../../birds/web/static/canvas.js";
import { accountCopy } from "../../birds/web/static/sync-data.js";

const aid = "a0123456789ab";
const id = "cp_" + "1".repeat(32);
const one = "a".repeat(40), two = "b".repeat(40), three = "c".repeat(40);

function final(head, title, base = null) {
  const files = [{ name: "index.html", text: "<h1>" + title + "</h1>", lang: "html" }];
  if (base) files.push({ name: "next.js", text: "run()", lang: "js" });
  return { type: "canvas", phase: "final", aid, base, project: { id, head, branch: "main" },
    doc: { kind: "code", title, code: { files } } };
}

test("a saved Bird version reopens its own tree on restore, including removals", async t => {
  const globals = { window: globalThis.window, document: globalThis.document };
  t.after(() => {
    for (const [k,v] of Object.entries(globals)) {
      if (v === undefined) delete globalThis[k];
      else globalThis[k] = v;
    }
  });
  globalThis.window = { addEventListener() {}, setTimeout };
  globalThis.document = { addEventListener() {}, getElementById: () => ({}) };
  const requests = [];
  t.mock.method(globalThis, "fetch", async (path, opts) => {
    const {project, rev} = JSON.parse(opts.body);
    requests.push([path, project, rev]);
    return Response.json({state:{project, head:three, branch:"main", log:[]}});
  });
  let release;
  const saved = new Promise(resolve => { release = resolve; });
  setup({save(c) { if (c.canvas.list[aid].versions.at(-1).sha === three) release(); }});
  const c = {id:"c", turns:[]};
  const v1 = final(one, "First"), v2 = final(two, "Next", 1);
  const first = {}, next = {};
  onEvent(c, first, v1);
  onEvent(c, next, {...v2, phase:"stream", project:{id, head:"d".repeat(40)}});
  onEvent(c, next, v2);
  onEvent(c, next, structuredClone(v2));
  const resumed = structuredClone(accountCopy(c).conv), art = resumed.canvas.list[aid];
  assert.deepEqual(art.versions.map(v => v.sha), [one, two]);
  assert.deepEqual(requests, []);
  assert.ok(restoreVersion(art, 1, resumed));
  await saved;
  assert.deepEqual(requests, [["/api/code/project/restore", id, one]]);
  assert.deepEqual(art.versions.map(v => v.sha), [one,two,three]);
  assert.deepEqual(art.versions.at(-1).doc, v1.doc);
  assert.equal(art.project.head, three);
});

test("never pin a conflicting revision or a foreign project to a saved version", () => {
  for (const project of [{id, head: "abcd123"}, {id, head: one}, {id:"cp_"+"2".repeat(32), head:two}]) {
    const c = {turns:[]};
    onEvent(c, {}, final(one, "Original"));
    const art = c.canvas.list[aid];
    onEvent(c, {}, {...final(two, "Different", 1), project});
    assert.equal(art.project.id, id);
    assert.equal(art.versions[0].sha, one);
    assert.ok(art.versions.slice(1).every(v => !v.sha));
  }
});

test("a turn marker alone must not prevent recovery of a missing canvas", () => {
  const c = {turns:[]}, turn = {canvasMade:{aid, n:1, base:null}};
  assert.equal(onEvent(c, turn, final(one, "First")), true);
  assert.deepEqual(c.canvas.list[aid].versions.map(v => v.sha), [one]);
});

test("a queued restore cannot act on a different repository", async t => {
  const c = {turns:[]};
  const calls = [];
  t.mock.method(globalThis, "fetch", async path => { calls.push(path); });
  onEvent(c, {}, final(one, "First"));
  onEvent(c, {}, final(two, "Second", 1));
  const art = c.canvas.list[aid];
  assert.ok(restoreVersion(art, 1, c));
  art.project = {id:"cp_"+"2".repeat(32), head:three};
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(calls, []);
  assert.equal(art.versions.at(-1).sha, undefined);
});
