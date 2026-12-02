// Export / import of the conversations (backup.js, SYS-11): a round trip gives back what saveConv wrote.
import test from "node:test";
import assert from "node:assert/strict";
import { exportData, exportName, importData, FORMAT } from "../../birds/web/static/backup.js";

function memStore(init = {}) {
  const m = new Map(Object.entries(init));
  return {
    get: (k) => (m.has(k) ? m.get(k) : null),
    set(k, v) {
      if (v === null || v === undefined) m.delete(k);
      else m.set(k, String(v));
      return true;
    },
    json(k, fallback) {
      try {
        return JSON.parse(m.get(k) ?? "null") ?? fallback;
      } catch {
        return fallback;
      }
    },
    keys: (p) => [...m.keys()].filter((k) => k.startsWith(p)),
    map: m,
  };
}

const conv = (id, updated, text = "Bonjour") => ({
  id,
  title: `Conversation ${id}`,
  created: 1,
  updated,
  turns: [
    { role: "user", id: "u1", content: text },
    { role: "assistant", id: "a1", status: "done", answer: { content: "Réponse" } },
  ],
});

function seeded(list) {
  const s = memStore();
  s.set("bird.convs", JSON.stringify(list.map((c) => ({ id: c.id, title: c.title, created: c.created, updated: c.updated, n: 2, att: "" }))));
  for (const c of list) s.set(`bird.conv.${c.id}`, JSON.stringify(c));
  return s;
}

test("round trip: an export imported into an empty browser gives the same conversations", () => {
  const src = seeded([conv("c1", 20), conv("c2", 10)]);
  const file = JSON.parse(JSON.stringify(exportData(src, new Date("2026-11-28T10:00:00Z"))));
  assert.equal(file.format, FORMAT);
  assert.equal(file.index.length, 2);
  const dst = memStore();
  assert.deepEqual(importData(dst, file), { added: 2, updated: 0 });
  assert.deepEqual(dst.json("bird.conv.c1"), src.json("bird.conv.c1"));
  assert.deepEqual(dst.json("bird.convs").map((c) => c.id), ["c1", "c2"]);
  assert.equal(exportName(new Date("2026-11-28T10:00:00Z")), "bird-conversations-2026-11-28.json");
});

test("import keeps the newer copy and adds the missing ones", () => {
  const dst = seeded([conv("c1", 50, "mine, newer")]);
  const file = exportData(seeded([conv("c1", 20, "old"), conv("c3", 30)]));
  assert.deepEqual(importData(dst, file), { added: 1, updated: 0 });
  assert.equal(dst.json("bird.conv.c1").turns[0].content, "mine, newer");
  const newer = exportData(seeded([conv("c1", 90, "from the file")]));
  assert.deepEqual(importData(dst, newer), { added: 0, updated: 1 });
  assert.equal(dst.json("bird.conv.c1").turns[0].content, "from the file");
});

test("a foreign or broken file is refused, nothing is written", () => {
  const dst = memStore();
  for (const bad of [null, {}, { format: "x" }, { format: FORMAT, version: 99, index: [], conversations: {} }, { format: FORMAT, version: 1 }])
    assert.throws(() => importData(dst, bad), /format/);
  assert.equal(dst.map.size, 0);
  // an id that is not one of ours is skipped
  assert.deepEqual(importData(dst, { format: FORMAT, version: 1, index: [{ id: "../x" }], conversations: { "../x": conv("x", 1) } }), { added: 0, updated: 0 });
});

test("an account's export (« Exporter toutes mes données ») imports through its conversations section", () => {
  const one = conv("c1", 1);
  const data = {
    format: "bird.account-export",
    version: 1,
    account: { email: "a@example.org" },
    conversations: { format: FORMAT, version: 1, index: [{ id: "c1", title: one.title, updated: 1 }], conversations: { c1: one } },
    memory: [],
  };
  const dst = memStore();
  assert.equal(importData(dst, data).added, 1);
  assert.ok(dst.json("bird.conv.c1", null));
});
