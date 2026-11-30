// The pictures of the canvas (canvas-media.js): each deliverable keeps its own (two decks both number theirs w1,
// w2…), and a picture of any size is still there after a reload or when the conversation is opened again.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as cm from "../../birds/web/static/canvas-media.js";

globalThis.URL.createObjectURL = (b) => `blob:${b.tag}`;
globalThis.URL.revokeObjectURL = () => {};
globalThis.Blob = class {
  constructor(parts) {
    this.tag = new TextDecoder().decode(parts[0]).slice(0, 12);
  }
};

/** keep.js's contract, in memory: what IndexedDB holds across a reload. */
function fakeStore({ fails = false } = {}) {
  const rows = new Map();
  return {
    rows,
    keep: async (conv, kind, name, value) => {
      if (fails) return false;
      rows.set(`${conv}/${kind}/${name}`, { conv, kind, name, value });
      return true;
    },
    load: async (conv) =>
      new Map([...rows.values()].filter((r) => r.conv === conv).map((r) => [`${r.kind}/${r.name}`, r.value])),
  };
}
const b64 = (tag, n) => btoa(tag.padEnd(12, ".") + "x".repeat(n));
const photo = (id, tag, n = 200_000) => ({ id, data: b64(tag, n), fmt: "jpeg", credit: tag, licence: "CC BY 4.0", source: `https://example.org/${tag}` });

test("two decks number their pictures w1: each keeps its own", async () => {
  cm.reset(fakeStore());
  const c = { id: "c1" };
  await cm.keepMedia(c, "a1", [photo("w1", "deckA")]);
  await cm.keepMedia(c, "a2", [photo("w1", "deckB")]);
  assert.equal(cm.mediaUrl(c, "a1", "w1"), "blob:deckA.......");
  assert.equal(cm.mediaUrl(c, "a2", "w1"), "blob:deckB.......");
  assert.equal(cm.entryOf(c, "a1", "w1").credit, "deckA");
  assert.equal(cm.entryOf(c, "a2", "w1").credit, "deckB");
});

test("two conversations never share a picture either", async () => {
  cm.reset(fakeStore());
  const c1 = { id: "c1" };
  const c2 = { id: "c2" };
  await cm.keepMedia(c1, "a1", [photo("w1", "first")]);
  assert.equal(cm.mediaUrl(c2, "a1", "w1"), null);
  await cm.keepMedia(c2, "a1", [photo("w1", "second")]);
  assert.equal(cm.mediaUrl(c1, "a1", "w1"), "blob:first.......");
});

test("a large photo survives a reload (IndexedDB), with its credit and licence", async () => {
  const store = fakeStore();
  cm.reset(store);
  let c = { id: "c1" };
  await cm.keepMedia(c, "a1", [photo("w1", "deckA", 270_000)]);
  await cm.keepMedia(c, "a2", [photo("w1", "deckB", 270_000)]);
  assert.ok(photo("w1", "deckA", 270_000).data.length > cm.KEEP_INLINE_B64);
  assert.equal(c.canvasMedia["a1:w1"].data, null, "localStorage never takes a large picture");
  assert.equal(c.canvasMedia["a1:w1"].licence, "CC BY 4.0");

  c = JSON.parse(JSON.stringify(c)); // the saved conversation, read again
  cm.reset(store); // a reload: nothing in memory
  assert.equal(cm.mediaUrl(c, "a1", "w1"), null);
  assert.equal(await cm.restore(c), 2);
  assert.equal(cm.mediaUrl(c, "a1", "w1"), "blob:deckA.......");
  assert.equal(cm.mediaUrl(c, "a2", "w1"), "blob:deckB.......");
  assert.equal(cm.entryOf(c, "a2", "w1").source, "https://example.org/deckB");
  assert.equal(await cm.restore(c), 0, "nothing new the second time");
});

test("a small picture is shown at once after a reload, before IndexedDB answers", async () => {
  cm.reset(fakeStore());
  let c = { id: "c1" };
  await cm.keepMedia(c, "a1", [photo("g1", "small", 2_000)]);
  c = JSON.parse(JSON.stringify(c));
  cm.reset(fakeStore());
  assert.equal(cm.mediaUrl(c, "a1", "g1"), "blob:small.......");
});

test("no IndexedDB (private window): a lighter copy is kept with the conversation", async () => {
  cm.reset(fakeStore({ fails: true }), async (m) => ({ ...m, data: b64("lite", 1_000) }));
  let c = { id: "c1" };
  const kept = await cm.keepMedia(c, "a1", [photo("w1", "big", 270_000)]);
  assert.equal(kept, true, "the conversation changed: it has to be saved again");
  assert.equal(cm.mediaUrl(c, "a1", "w1"), "blob:big.........", "the full picture while the page lives");
  c = JSON.parse(JSON.stringify(c));
  cm.reset(fakeStore({ fails: true }));
  assert.equal(cm.mediaUrl(c, "a1", "w1"), "blob:lite........");
});

test("conversations saved before (pictures by bare id) still show them", () => {
  cm.reset(fakeStore());
  const c = { id: "c1", canvasMedia: { g1: photo("g1", "legacy", 2_000) } };
  assert.equal(cm.mediaUrl(c, "a1", "g1"), "blob:legacy......");
  assert.equal(cm.entryOf(c, "a1", "g1").credit, "legacy");
});

test("a deliverable made from another one (document → slides) finds the pictures it carries", async () => {
  cm.reset(fakeStore());
  const c = { id: "c1" };
  await cm.keepMedia(c, "a1", [photo("w1", "docphoto")]);
  const meta = { w1: { source: "https://example.org/docphoto" } };
  assert.equal(cm.mediaUrl(c, "a9", "w1", meta), "blob:docphoto....");
  assert.equal(cm.mediaUrl(c, "a9", "w1", { w1: { source: "https://example.org/other" } }), null);
});

test("ids taken by a deliverable are known (a new picture never reuses one)", async () => {
  cm.reset(fakeStore());
  const c = { id: "c1" };
  await cm.keepMedia(c, "a1", [photo("w1", "x", 10), photo("w2", "y", 10)]);
  await cm.keepMedia(c, "a2", [photo("w7", "z", 10)]);
  assert.deepEqual(cm.idsOf(c, "a1").sort(), ["w1", "w2"]);
});
