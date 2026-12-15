import assert from "node:assert/strict";
import test from "node:test";

import { accountCopy, accountFile, eligible, MAX_CONV_BYTES, KEEP_FILE_B64 } from "../../birds/web/static/sync-data.js";

const chat = files => ({
  id: "c1", title: "Budget à réviser",
  turns: [{ role: "user", id: "u", content: "Prépare les diapositives." },
          { role: "assistant", id: "a", answer: { content: "Prêt !" }, files }],
});
const size = obj => Buffer.byteLength(JSON.stringify(obj));
const files = conv => conv.turns[1].files;
const deck = { name: "Budget.pptx", data: "UEsD" + "A".repeat(KEEP_FILE_B64) };
const picture = { name: "bird-image-a7dd1234-v3.jpg", data: "/9j/" + "B".repeat(800_000) };
const sheet = { name: "ratios.xlsx", data: "UEsD" };

test("account: keep complete originals, their revisions and file order across a second save", () => {
  const edit = { ...deck, nativeEdit: true, data: deck.data.replace(/A$/, "C") };
  const input = chat([{ ...deck, localRevision: "x", localPreview: "y" }, picture, sheet, edit]);
  const first = accountCopy(input);
  assert.deepEqual(files(first.conv), [deck, picture, sheet, edit]);
  assert.deepEqual(files(accountCopy(JSON.parse(JSON.stringify(first.conv))).conv), files(first.conv));
  assert.deepEqual(files(first.smaller()), [sheet]);
  assert.equal(files(input)[0].localRevision, "x");
  assert.equal(files(input)[0].localPreview, "y");
  assert.equal(files(input)[0].data, deck.data);
});

test("account: exact UTF-8 limit, then a smaller save keeps the complete message and small files", () => {
  const input = chat([deck, sheet]);
  const room = MAX_CONV_BYTES - size(accountCopy(input).conv);
  input.turns[0].content += "漢".repeat(Math.floor(room / 3)) + "a".repeat(room % 3);
  assert.equal(size(accountCopy(input).conv), MAX_CONV_BYTES);
  input.turns[0].content += "é";
  const packed = accountCopy(input);
  assert.ok(packed.partial && size(packed.conv) < MAX_CONV_BYTES);
  assert.deepEqual(files(packed.conv), [sheet]);
  assert.equal(packed.conv.turns[0].content, input.turns[0].content);
  assert.equal(files(input)[0].data, deck.data);
});

test("account: keep slides and image before the duplicate rendered Office preview", () => {
  const preview = { rendered: true, media: { slide: "A".repeat(2_000_000) }, title: "Budget", total: 14 };
  const input = chat([{ ...deck, preview }, picture]);
  const packed = accountCopy(input);
  assert.deepEqual(files(packed.conv), [{ ...deck, preview: { title: "Budget", total: 14 } }, picture]);
  assert.ok(!packed.partial && size(packed.conv) < MAX_CONV_BYTES);
  assert.equal(files(input)[0].preview.media.slide.length, 2_000_000);
  assert.deepEqual(files(accountCopy(chat([{ ...deck, preview }])).conv)[0].preview, preview);
});

test("account: a large version never displaces a smaller file, even on a quota fallback", () => {
  const first = { ...deck, data: "A".repeat(2_600_000) };
  const input = chat([first, sheet, deck, picture]);
  const packed = accountCopy(input);
  assert.ok(packed.partial);
  assert.deepEqual(files(packed.conv), [sheet, deck, picture]);
  assert.deepEqual(packed.smaller(), accountCopy(chat([sheet])).conv);
});

test("account: never recover local bytes by name, upload a user's binaries or expand ineligible turns", () => {
  const input = chat([{ ...deck, data: null, localRevision: "secret" }, { ...picture, data: picture.data + "!" }]);
  input.attachments = [{ name: deck.name, encoding: "base64", content: deck.data }];
  const packed = accountCopy(input);
  assert.deepEqual(files(packed.conv), []);
  assert.deepEqual(packed.conv.attachments, []);
  for (const flags of [{ shared: true }, { hidden: true }, { role: "user" }, { mode: "local" }, { mode: "user" }]) {
    const conv = chat([deck]);
    Object.assign(conv.turns[1], flags);
    assert.equal(accountFile(conv.turns[1], deck), false);
    assert.deepEqual(files(accountCopy(conv).conv), []);
  }
  for (const flags of [{ temp: true }, { device: true }]) {
    const conv = { ...chat([deck]), ...flags };
    assert.deepEqual(files(accountCopy(conv).conv), []);
    assert.equal(eligible(conv, {}, { on: true, owner: "ana" }), false);
  }
  assert.equal(eligible(chat([deck]), { own: "bea" }, { on: true, owner: "ana" }), false);
  assert.equal(eligible(chat([deck]), {}, { on: false, owner: "ana" }), false);
});

test("account: reopen the latest slide revision when not all three versions fit", () => {
  const full = { ...deck, data: "UEsD" + "A".repeat(1_600_000) };
  const last = { ...full, name: "Budget-v3.pptx", nativeEdit: true, data: full.data.replace(/A$/, "C") };
  const previous = { ...full, name: "Budget-v2.pptx", nativeEdit: true };
  const input = chat([last, previous, sheet, full]);
  const packed = accountCopy(input);
  assert.ok(packed.partial && size(packed.conv) <= MAX_CONV_BYTES);
  const reopened = JSON.parse(JSON.stringify(packed.conv));
  assert.deepEqual(files(reopened), [last, sheet]);
  assert.deepEqual(files(accountCopy(reopened).conv), [last, sheet]);
  assert.deepEqual(files(input), [last, previous, sheet, full]);
});
