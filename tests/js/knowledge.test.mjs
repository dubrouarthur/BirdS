// « Bases de connaissances » (docs/KNOWLEDGE.md): the pure part of the page (knowledge-data.js) and the strings' parity.
// The search's parity with the server is tests/test_knowledge.py (same words, same ranking on the fixed set).
import test from "node:test";
import assert from "node:assert/strict";
import * as D from "../../birds/web/static/knowledge-data.js";
import { KB_STRINGS } from "../../birds/web/static/knowledge-i18n.js";

const base = (id, name, extra = {}) => D.cleanBase({ id, name, docs: [], projects: [], ...extra });

test("the strings exist in French and English, the same keys, none empty", () => {
  const fr = Object.keys(KB_STRINGS.fr).sort();
  assert.deepEqual(fr, Object.keys(KB_STRINGS.en).sort());
  for (const lang of ["fr", "en"]) for (const [k, v] of Object.entries(KB_STRINGS[lang])) assert.ok(String(v).trim(), `${lang} ${k}`);
  // never the hardware, the base model or where the model runs (CLAUDE.md)
  const all = JSON.stringify(KB_STRINGS).toLowerCase();
  for (const word of ["gpu", "qwen", "h100", "a100", "modèle de base", "base model", "ovh"]) assert.ok(!all.includes(word), word);
});

test("the « # » being typed is found at the caret, never inside a word", () => {
  assert.deepEqual(D.hashQuery("quel préavis #rh", 16), { start: 13, end: 16, q: "rh" });
  assert.deepEqual(D.hashQuery("#", 1), { start: 0, end: 1, q: "" });
  assert.equal(D.hashQuery("en C# on écrit", 4), null);
  assert.equal(D.hashQuery("#rh puis du texte", 17), null);
});

test("bases match by folded name, the ones starting with the words first", () => {
  const list = [base("k1", "Documentation technique"), base("k2", "RH Lumen"), base("k3", "Contrats RH")];
  assert.deepEqual(D.matchBases(list, "rh").map((b) => b.id), ["k2", "k3"]);
  assert.deepEqual(D.matchBases(list, "TECH").map((b) => b.id), ["k1"]);
  assert.equal(D.matchBases(list, "").length, 3);
});

test("the list kept on this device is cleaned: bad ids, unknown kinds, caps", () => {
  const raw = JSON.stringify([
    { id: "k1", name: "  RH  ", docs: [{ id: "d1", name: "a.pdf", parts: 3, passages: 9, chars: 100 }, { id: "d2", name: "virus.exe" }, { id: "../x", name: "b.md" }] },
    { id: "bad id", name: "x" },
    { id: "k2", name: "" },
    "nope",
  ]);
  const got = D.readBases(raw);
  assert.equal(got.length, 1);
  assert.equal(got[0].name, "RH");
  assert.deepEqual(got[0].docs.map((d) => d.id), ["d1"]);
  assert.equal(got[0].docs[0].kind, "pdf");
  assert.deepEqual(D.readBases("{broken"), []);
});

test("a file is refused with a reason before it is sent", () => {
  const b = base("k1", "RH", { docs: [{ id: "d1", name: "a.pdf" }] });
  assert.equal(D.refuse(b, { name: "x.exe", size: 1 }), "type");
  assert.equal(D.refuse(b, { name: "a.pdf", size: 1 }), "same");
  assert.equal(D.refuse(b, { name: "big.pdf", size: 3_000_000 }), "size");
  assert.equal(D.refuse(b, { name: "ok.docx", size: 10 }), "");
  const full = base("k2", "x", { docs: Array.from({ length: 30 }, (_, i) => ({ id: `d${i}`, name: `f${i}.md` })) });
  assert.equal(D.refuse(full, { name: "g.md", size: 1 }), "docs");
});

test("a turn carries the conversation's bases and its project's", () => {
  const list = [base("k1", "A"), base("k2", "B", { projects: ["p1"] }), base("k3", "C")];
  assert.deepEqual(D.turnBases(list, { kb: ["k1"] }).map((b) => b.id), ["k1"]);
  assert.deepEqual(D.turnBases(list, { kb: ["k3"], project: "p1" }).map((b) => b.id), ["k2", "k3"]);
  assert.deepEqual(D.turnBases(list, {}), []);
});

test("the passages sent are the best for the words, within the turn's caps", () => {
  const ps = [];
  for (let i = 0; i < 300; i++)
    ps.push({ base: "k1", doc: "d1", id: `${i}.1`, part: i, label: `p. ${i}`, text: `${i % 3 === 0 ? "télétravail jours semaine" : "cantine menu"} ${"x".repeat(900)}` });
  const got = D.preselect(ps, "jours de télétravail");
  assert.ok(got.length <= D.LIMITS.turnPassages);
  assert.ok(got.reduce((n, p) => n + p.text.length, 0) <= D.LIMITS.turnChars);
  assert.ok(got.every((p) => p.text.startsWith("télétravail")));
  const payload = D.turnPayload([base("k1", "RH", { docs: [{ id: "d1", name: "r.pdf", parts: 300, passages: 300 }] })], ps, "télétravail", { explicit: true });
  assert.equal(payload.knowledge.explicit, true);
  assert.deepEqual(payload.knowledge.totals, { docs: 1, passages: 300 });
  assert.deepEqual(Object.keys(payload.knowledge.bases[0]), ["id", "name", "docs"]);
  assert.deepEqual(D.turnPayload([], ps, "x"), {});
});

test("only well-formed bird-kb addresses open the viewer", () => {
  assert.deepEqual(D.parseUrl("bird-kb://k1/d2/3.1"), { base: "k1", doc: "d2", passage: "3.1" });
  for (const bad of ["https://x/a/b/1.1", "bird-kb://k1/d2", "bird-kb://k1/../3.1", "javascript:alert(1)"]) assert.equal(D.parseUrl(bad), null);
});

test("readiness says where a set stands against what a fine-tune needs", () => {
  assert.deepEqual(D.readiness(0), { ready: 0, level: "few", next: 100 });
  assert.equal(D.readiness(150).level, "try");
  assert.equal(D.readiness(600).next, 2000);
  assert.equal(D.readiness(2500).next, null);
});

test("a new base never takes a name already used", () => {
  const list = [base("k1", "RH"), base("k2", "RH (2)")];
  assert.equal(D.uniqueName(list, "rh"), "rh (3)");
  assert.equal(D.uniqueName(list, "Juridique"), "Juridique");
});
