// « Importer depuis ChatGPT ou Claude » (history-import-data.js): the two official export formats read on the device,
// their .zip opened without a library, the conversations written where Bird keeps its own, never twice.
import test from "node:test";
import assert from "node:assert/strict";
import { deflateRawSync } from "node:zlib";
import {
  birdId,
  clean,
  detect,
  importConvs,
  isZip,
  parseExport,
  readExport,
  readZipEntry,
  summary,
  toBird,
} from "../../birds/web/static/history-import-data.js";
import { HISTORY_IMPORT_STRINGS } from "../../birds/web/static/history-import-i18n.js";

function memStore(init = {}, cap = Infinity) {
  const m = new Map(Object.entries(init));
  const size = () => [...m.values()].reduce((s, v) => s + v.length, 0);
  return {
    get: (k) => (m.has(k) ? m.get(k) : null),
    set(k, v) {
      if (v === null || v === undefined) return m.delete(k), true;
      const before = m.get(k);
      m.set(k, String(v));
      if (size() > cap) {
        if (before === undefined) m.delete(k);
        else m.set(k, before);
        return false;
      }
      return true;
    },
    json(k, fallback) {
      try {
        return JSON.parse(m.get(k) ?? "null") ?? fallback;
      } catch {
        return fallback;
      }
    },
    map: m,
  };
}

// A ChatGPT export as the service writes it: a tree, an edited question (two children), hidden and tool messages.
const node = (id, parent, children, role, parts, extra = {}) => ({
  id,
  parent,
  children,
  message: role
    ? { id, author: { role }, create_time: 1_700_000_000 + children.length, content: { content_type: extra.type || "text", parts }, metadata: extra.meta || {} }
    : null,
});
const CHATGPT = [
  {
    title: "Capitale de l'Australie",
    create_time: 1_700_000_000.5,
    update_time: 1_700_000_900.25,
    conversation_id: "6a1b-22cd",
    current_node: "a2",
    mapping: {
      root: node("root", null, ["sys"]),
      sys: node("sys", "root", ["u1"], "system", [""], { meta: { is_visually_hidden_from_conversation: true } }),
      u1: node("u1", "sys", ["a1", "u1b"], "user", ["Quelle est la capitale de l'Australie ?"]),
      a1: node("a1", "u1", [], "assistant", ["Une première réponse, laissée de côté par la modification."]),
      u1b: node("u1b", "sys", ["t1"], "user", ["Capitale de l'Australie ?"]),
      t1: node("t1", "u1b", ["img"], "tool", ["résultat de recherche"]),
      img: node("img", "t1", ["a2"], "assistant", [{ content_type: "image_asset_pointer" }, "Canberra \uE200cite\uE202turn0search0\uE201, depuis 1913【4:0†source】."], { type: "multimodal_text" }),
      a2: node("a2", "img", [], "assistant", ["Elle a été choisie comme compromis entre Sydney et Melbourne."]),
    },
  },
  { title: "Vide", create_time: 1_600_000_000, update_time: 1_600_000_000, id: "empty", current_node: "x", mapping: { x: node("x", null, [], "system", ["…"]) } },
];
// u1b's parent is « sys », so the path is: sys (hidden) → u1b → t1 (tool) → img → a2
const CLAUDE = [
  {
    uuid: "0f9e-77aa",
    name: "Recette de crêpes",
    created_at: "2025-02-01T10:00:00.000Z",
    updated_at: "2025-02-01T10:05:00.000Z",
    chat_messages: [
      { sender: "human", text: "Une recette de crêpes ?", content: [{ type: "text", text: "Une recette de crêpes ?" }], created_at: "2025-02-01T10:00:00Z", attachments: [{ file_name: "photo.jpg" }] },
      { sender: "assistant", text: "", content: [{ type: "text", text: "250 g de farine, 4 œufs, 50 cl de lait." }, { type: "tool_use", name: "x" }], created_at: "2025-02-01T10:00:05Z" },
      { sender: "human", text: "Et sans œufs ?", content: [], created_at: "2025-02-01T10:04:00Z" },
      { sender: "assistant", text: "Remplacez les œufs par de la compote.", created_at: "2025-02-01T10:05:00Z" },
    ],
  },
];

test("the two formats are told apart, anything else is refused", () => {
  assert.equal(detect(CHATGPT), "chatgpt");
  assert.equal(detect(CLAUDE), "claude");
  assert.equal(detect({ format: "bird.conversations" }), null);
  assert.equal(detect([]), null);
  assert.throws(() => parseExport([{ hello: 1 }]), /format/);
});

test("ChatGPT: the branch last shown, words only, the service's citation marks gone", () => {
  const { source, convs } = parseExport(CHATGPT);
  assert.equal(source, "chatgpt");
  assert.equal(convs.length, 1, "a conversation with no question of the person is left out");
  const [c] = convs;
  assert.equal(c.key, "6a1b-22cd");
  assert.equal(c.title, "Capitale de l'Australie");
  assert.equal(c.created, 1_700_000_000_500);
  assert.deepEqual(
    c.messages.map((m) => [m.role, m.text]),
    [
      ["user", "Capitale de l'Australie ?"],
      ["assistant", "Canberra, depuis 1913."],
      ["assistant", "Elle a été choisie comme compromis entre Sydney et Melbourne."],
    ],
  );
  assert.equal(c.left, 2, "the tool message and the image are counted, not taken");
});

test("Claude: human / assistant, text blocks or text, attachments counted", () => {
  const { source, convs } = parseExport(CLAUDE);
  assert.equal(source, "claude");
  const [c] = convs;
  assert.equal(c.key, "0f9e-77aa");
  assert.equal(c.updated, Date.parse("2025-02-01T10:05:00.000Z"));
  assert.deepEqual(c.messages.map((m) => m.role), ["user", "assistant", "user", "assistant"]);
  assert.equal(c.messages[2].text, "Et sans œufs ?");
  assert.equal(c.left, 2);
  assert.deepEqual(summary(convs), { convs: 1, messages: 4, left: 2, from: c.created, to: c.updated });
});

test("as Bird keeps it: questions and answers in turns, two answers in a row joined", () => {
  const { convs } = parseExport(CHATGPT);
  const conv = toBird("chatgpt", convs[0], 0, 42);
  assert.equal(conv.id, "gpt-6a1b-22cd");
  assert.deepEqual(conv.imported, { from: "chatgpt", at: 42 });
  assert.deepEqual(conv.turns.map((t) => t.role), ["user", "assistant"]);
  const a = conv.turns[1];
  assert.equal(a.status, "done");
  assert.equal(a.answer.content, "Canberra, depuis 1913.\n\nElle a été choisie comme compromis entre Sydney et Melbourne.");
  assert.equal(a.text, a.answer.content);
  assert.equal(birdId("claude", "a b/c"), "cld-abc");
  assert.equal(birdId("claude", "", 3), "cld-n3");
});

test("the import writes the ticked conversations, never twice, the newer copy kept", () => {
  const store = memStore({ "bird.convs": JSON.stringify([{ id: "c-own", title: "Mine", updated: 5 }]) });
  const { convs } = parseExport(CLAUDE);
  assert.deepEqual(importConvs(store, "claude", convs, 1), { added: 1, updated: 0, kept: 0, full: false });
  const index = store.json("bird.convs", []);
  assert.deepEqual(index.map((c) => c.id), ["cld-0f9e-77aa", "c-own"]);
  const kept = store.json("bird.conv.cld-0f9e-77aa", null);
  assert.equal(kept.turns.length, 4);
  // the same file again: nothing doubled; continued in Bird since (newer): ours stays
  assert.deepEqual(importConvs(store, "claude", convs, 2), { added: 0, updated: 0, kept: 1, full: false });
  assert.equal(store.json("bird.convs", []).length, 2);
});

test("storage full: what fits is written, the rest said", () => {
  const many = Array.from({ length: 6 }, (_, i) => ({
    key: `k${i}`, title: `T${i}`, created: 1, updated: 10 - i, left: 0,
    messages: [{ role: "user", text: "x".repeat(400) }, { role: "assistant", text: "y".repeat(400) }],
  })); // prettier-ignore
  const store = memStore({}, 3000);
  const got = importConvs(store, "chatgpt", many, 1);
  assert.equal(got.full, true);
  assert.ok(got.added >= 1 && got.added < 6);
  assert.equal(store.json("bird.convs", []).length, got.added);
});

/** A .zip as the services ship it: conversations.json deflated, beside other files. */
function zip(files) {
  const enc = new TextEncoder();
  const locals = [];
  const central = [];
  let offset = 0;
  for (const [name, text, stored] of files) {
    const raw = enc.encode(text);
    const data = stored ? raw : deflateRawSync(raw);
    const n = enc.encode(name);
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0);
    lh.writeUInt16LE(stored ? 0 : 8, 8);
    lh.writeUInt32LE(data.length, 18);
    lh.writeUInt32LE(raw.length, 22);
    lh.writeUInt16LE(n.length, 26);
    const ch = Buffer.alloc(46);
    ch.writeUInt32LE(0x02014b50, 0);
    ch.writeUInt16LE(stored ? 0 : 8, 10);
    ch.writeUInt32LE(data.length, 20);
    ch.writeUInt32LE(raw.length, 24);
    ch.writeUInt16LE(n.length, 28);
    ch.writeUInt32LE(offset, 42);
    locals.push(lh, n, data);
    central.push(ch, n);
    offset += 30 + n.length + data.length;
  }
  const cd = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(cd.length, 12);
  end.writeUInt32LE(offset, 16);
  return new Uint8Array(Buffer.concat([...locals, cd, end]));
}

test("the .zip is opened here: deflated or stored, the right file found", async () => {
  const bytes = zip([
    ["chat.html", "<html></html>", true],
    ["export/conversations.json", JSON.stringify(CLAUDE)],
    ["user.json", "{}", true],
  ]);
  assert.ok(isZip(bytes));
  assert.equal(JSON.parse(await readZipEntry(bytes))[0].uuid, "0f9e-77aa");
  const got = await readExport(bytes);
  assert.equal(got.source, "claude");
  await assert.rejects(readExport(zip([["notes.txt", "x", true]])), /missing/);
  await assert.rejects(readExport(new Uint8Array([0x50, 0x4b, 3, 4, 0, 0])), /zip/);
  // the bare conversations.json (a BOM in front) is read as well
  const bare = new TextEncoder().encode("﻿" + JSON.stringify(CHATGPT));
  assert.equal((await readExport(bare)).source, "chatgpt");
  await assert.rejects(readExport(new TextEncoder().encode("not json")), /format/);
});

test("clean: the service's marks go, the words stay", () => {
  assert.equal(clean("A \uE200cite\uE202turn1\uE201, B 【12:3†file.pdf】.\r\nC\uE203"), "A, B.\nC");
  assert.equal(clean("x".repeat(200_000)).length, 100_000);
});

test("strings: French and English say the same things", () => {
  const { fr, en } = HISTORY_IMPORT_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const [k, v] of Object.entries(fr)) {
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(v), vars(en[k]), k);
  }
});
