import assert from "node:assert/strict";
import test from "node:test";

import { accountCopy, accountFile, deliveryKey, eligible, slimForSync, MAX_CONV_BYTES, KEEP_FILE_B64 } from "../../birds/web/static/sync-data.js";
import { MADE_SUFFIX } from "../../birds/web/static/made-data.js";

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

test("account: retain all supported generated formats above 300 kB, never client uploads", () => {
  for (const ext of ["ZIP", "xlsm", "csv", "tsv", "json", "txt", "md", "gif"]) {
    const file = { ...deck, name: "Compte rendu." + ext };
    assert.ok(MADE_SUFFIX.test(file.name));
    const input = chat([file]);
    input.attachments = [{ name: file.name, encoding: "base64", content: file.data }];
    const packed = accountCopy(input);
    assert.deepEqual(files(packed.conv), [file], ext);
    assert.deepEqual(packed.conv.attachments, []);
    assert.deepEqual(files(accountCopy(JSON.parse(JSON.stringify(packed.conv))).conv), [file]);
    assert.deepEqual(files(packed.smaller()), []);
    assert.equal(files(slimForSync(input))[0].data, null);
  }
  for (const name of ["../base.zip", "docs\\base.txt", "base.exe", "a.html", ".csv", "a\nfile.md"])
    assert.deepEqual(files(accountCopy(chat([{ ...deck, name }])).conv), []);
});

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
  assert.deepEqual(packed.omitted, [deliveryKey(input.turns[1], 1)]);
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

test("account: save generated PDFs, never the source PDF, and report only the displaced file", () => {
  const pdf = lang => ({ name: "brochure-" + lang + ".pdf", mime: "application/pdf", size: 765000,
    data: "JVBERi0x" + Buffer.from(lang + "!").toString("base64").repeat(254998) });
  const [en, fr, es] = ["en", "fr", "es"].map(pdf);
  const input = chat([{ ...en, localRevision: "tab-only" }]);
  input.attachments = [{ name: en.name, encoding: "base64", content: pdf("xx").data }];
  const first = accountCopy(input);
  assert.deepEqual(files(first.conv), [en]);
  assert.deepEqual(first.conv.attachments, []);
  assert.equal(files(slimForSync(input))[0].data, null);
  const second = { role: "assistant", id: "b", files: [fr, es] };
  input.turns.push({ role: "user", id: "u2", content: "Encore deux." }, second);
  const packed = accountCopy(input);
  assert.ok(packed.partial && size(packed.conv) <= MAX_CONV_BYTES);
  assert.deepEqual(packed.omitted, [deliveryKey(input.turns[1], 0)]);
  assert.deepEqual(files(packed.conv), []);
  assert.deepEqual(packed.conv.turns.at(-1).files, [fr, es]);
  assert.deepEqual(accountCopy(JSON.parse(JSON.stringify(packed.conv))).conv, packed.conv);
  assert.deepEqual(packed.smaller().turns.at(-1).files, []);
  assert.equal(files(input)[0].data, en.data);
  for (const flags of [{ shared: true }, { hidden: true }, { role: "user" }, { mode: "local" }, { mode: "user" }])
    assert.equal(accountFile({ ...second, ...flags }, fr), false);
  assert.equal(accountFile(second, { ...fr, name: "../brochure.pdf" }), false);
  assert.equal(accountFile(second, { ...fr, name: "brochure.PDF" }), true);
  assert.equal(accountFile(second, { ...fr, data: "A".repeat(MAX_CONV_BYTES + 4) }), false);
});
