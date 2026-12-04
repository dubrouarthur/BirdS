// « Lien de partage », the pure logic (birds/web/static/share-data.js, docs/SHARE.md).
import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const STATIC = join(fileURLToPath(new URL(".", import.meta.url)), "..", "..", "birds", "web", "static");
const D = await import(join(STATIC, "share-data.js"));
const { SHARE_STRINGS, makeShareT } = await import(join(STATIC, "share-i18n.js"));

const conv = {
  id: "c1",
  title: "Plan",
  turns: [
    { role: "user", id: "u1", content: "Bonjour", sent: "LE CONTENU DU FICHIER", attachments: [{ name: "a.pdf", content: "SECRET" }], images: [{ name: "p.jpg", thumb: "data:..." }] },
    { role: "assistant", id: "a1", status: "done", answer: { content: "Salut", widgets: [{ type: "fx" }] }, ui: { open: 1 }, steps: [{ tool: "x", arguments: { q: "privé" } }], reasoning: "pensée", files: [{ name: "f.docx", data: "AAAA" }], alts: { at: 0, list: [] } },
  ],
};

test("what may be shared: an answer, never a temporary or secure chat, signed in", () => {
  assert.equal(D.blocked(conv, { available: true, signedIn: true }), "");
  assert.equal(D.blocked({ ...conv, temp: true }, { available: true, signedIn: true }), "temporary");
  assert.equal(D.blocked(conv, { available: true, signedIn: true, secure: true }), "secure");
  assert.equal(D.blocked(conv, { available: true, signedIn: false }), "signin");
  assert.equal(D.blocked(conv, { available: false, signedIn: true }), "off");
  assert.equal(D.blocked({ id: "x", turns: [{ role: "user", content: "a" }] }, { available: true, signedIn: true }), "empty");
  assert.equal(D.blocked(conv, { available: true, signedIn: true, busy: true }), "busy");
  assert.equal(D.buttonShown(conv, { available: true, view: "chat" }), true);
  assert.equal(D.buttonShown({ ...conv, temp: true }, { available: true, view: "chat" }), false);
  assert.equal(D.buttonShown(conv, { available: true, view: "settings" }), false);
  assert.equal(D.buttonShown(conv, { available: true, view: "chat", secure: true }), false);
});

test("the payload leaves the device-only parts out (the server filters again)", () => {
  const p = D.payloadOf(conv);
  const text = JSON.stringify(p);
  for (const never of ["LE CONTENU DU FICHIER", "SECRET", "data:", "privé", "pensée", "AAAA", "alts", '"ui"'])
    assert.ok(!text.includes(never), never);
  assert.deepEqual(p.turns[0], { role: "user", id: "u1", content: "Bonjour", attachments: [{ name: "a.pdf" }], images: [{}] });
  assert.deepEqual(p.turns[1].files, [{ name: "f.docx" }]);
  assert.equal(D.payloadOf({ ...conv, temp: true }).temp, true); // the server refuses it too
});

test("« Reprendre dans Bird »: the visitor's own conversation, never counted in their footprint", () => {
  const snap = { title: "Plan", lang: "fr", turns: [{ role: "user", id: "u1", content: "Q" }, { role: "assistant", id: "a1", answer: { content: "R" }, usage: { energy_wh: 0.1 } }] };
  const c = D.fromSnapshot(snap, "A".repeat(22), "cNEW", 5);
  assert.equal(c.id, "cNEW");
  assert.equal(c.from_share.id, "A".repeat(22));
  assert.equal(c.turns.length, 2);
  assert.equal(c.turns[1].status, "done");
  assert.equal(c.turns[1].counted, true);
  assert.equal(c.turns[1].answer.content, "R");
  assert.equal(D.resumeId("?partage=" + "A".repeat(22)), "A".repeat(22));
  assert.equal(D.resumeId("?partage=../etc"), "");
  assert.equal(D.resumeId("?x=1"), "");
});

test("the report's lines, the lifetime, the energy", () => {
  assert.deepEqual(D.excludedLines({ excluded: { files: 1, attachments: 2, zero: 0 } }), [["attachments", 2], ["files", 1]]);
  assert.deepEqual(D.foundLines({ found: { phone: 1, email: 2 } }), [["email", 2], ["phone", 1]]);
  const now = Date.UTC(2026, 11, 4);
  assert.deepEqual(D.expiryState(null, now), ["never", 0]);
  assert.deepEqual(D.expiryState(new Date(now - 1).toISOString(), now), ["gone", 0]);
  assert.deepEqual(D.expiryState(new Date(now + 3600e3).toISOString(), now), ["today", 1]);
  assert.deepEqual(D.expiryState(new Date(now + 7 * 86400e3).toISOString(), now), ["days", 7]);
  assert.deepEqual(D.totalEnergy([{ usage: { energy_wh: 0.1, energy_kind: "estimated" } }, { usage: { energy_wh: 0.2 } }, {}]), { wh: 0.30000000000000004, n: 2, kind: "estimated" });
  assert.equal(D.totalEnergy([{}]), null);
});

test("French first, English parity", () => {
  const fr = Object.keys(SHARE_STRINGS.fr).sort();
  assert.deepEqual(Object.keys(SHARE_STRINGS.en).sort(), fr);
  assert.equal(makeShareT("en")("sh.set.views", { n: 3 }), "3 view(s)");
  assert.equal(makeShareT("fr")("sh.btn"), "Partager");
});
