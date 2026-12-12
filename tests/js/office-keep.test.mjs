// Large native revisions have a local key, even when their filename is shared.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as K from "../../birds/web/static/keep.js";
import { KEEP_FILE_B64, slimForSync } from "../../birds/web/static/sync-data.js";

const conv = { id: "c1" };
const turn = { id: "t1", role: "assistant" };
const data = "A".repeat(KEEP_FILE_B64 + 4);

test("large Office revisions get unique keys synchronously even if IndexedDB is blocked", async () => {
  for (const name of ["Présentation.pptx", "Rapport.DOCX"]) {
    const original = { name, data }, revision = { name, data };
    const pending = K.keepGenerated(conv, turn, original);
    const key = K.generatedKey(turn, original);
    assert.ok(key);
    assert.equal(await pending, false); // Node has no IndexedDB
    assert.equal(await K.keepGenerated(conv, turn, revision), false);
    assert.notEqual(key, K.generatedKey(turn, revision));
    assert.notEqual(key, K.generatedKey({ ...turn, id: "t2" }, original));
    assert.equal(K.generatedKey(turn, JSON.parse(JSON.stringify({ ...original, data: null }))), key);
    assert.equal(K.generatedKey(turn, { name }), "");
    assert.equal(K.generatedKey(turn, { name, localRevision: "../" }), "");
    assert.equal(K.generatedKey({ ...turn, shared: true }, original), "");
  }
});

test("temporary and shared files stay out of the store, old image keys remain valid", async () => {
  const file = { name: "Budget.docx", data };
  assert.equal(await K.keepGenerated({ ...conv, temp: true }, turn, file), false);
  assert.equal(await K.keepGenerated(conv, { ...turn, shared: true }, file), false);
  assert.equal(await K.keepGenerated(conv, {}, file), false);
  assert.equal(file.localRevision, undefined);
  for (const name of ["source.xlsx", "rapport.docx.pdf"]) {
    const other = { name, data };
    assert.equal(await K.keepGenerated(conv, turn, other), false);
    assert.equal(K.generatedKey(turn, other), "");
  }
  assert.equal(K.generatedKey(turn, { name: "bird-image-a7dd1234-v3.jpg" }), "t1:bird-image-a7dd1234-v3.jpg");
});

test("smaller revisions stay inline, device-only references never go to the account", async () => {
  assert.equal(K.KEEP_FILE_B64, KEEP_FILE_B64);
  const inline = { name: "Budget.docx", data: data.slice(0, KEEP_FILE_B64) };
  assert.equal(await K.keepGenerated(conv, turn, inline), true);
  assert.equal(inline.localRevision, undefined);
  const large = { name: inline.name, data };
  await K.keepGenerated(conv, turn, large);
  const t = { ...turn, files: [{ ...large, data: null }, inline] };
  const synced = slimForSync({ turns: [{ ...t, alts: { list: [[t]] } }] });
  assert.deepEqual(synced.turns[0].files, [inline]);
  assert.deepEqual(synced.turns[0].alts.list[0][0].files, [inline]);
  assert.equal(t.files.length, 2);
});
