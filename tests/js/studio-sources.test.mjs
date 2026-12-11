// Bird AI Studio, an agent's « Sources » and « Améliorer avec Bird » (studio-data.js): the references an agent keeps,
// what a turn carries (the agent's passages joined to the « # » bases within the chat's caps, search_knowledge offered
// only with documents), the before/after of « Améliorer » and the requests offered when it changed nothing.
// Run: node --test tests/js/studio-sources.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/studio-data.js";
import * as K from "../../birds/web/static/knowledge-data.js";
import { STUDIO_STRINGS } from "../../birds/web/static/studio-i18n.js";

const agent = (over = {}) => D.cleanAgent({ id: "agent-abcdef", name: "Veille", instructions: "Résume.", tools: ["web_search"], ...over });
const base = (id, n = 2) => ({ id, name: `Base ${id}`, docs: Array.from({ length: n }, (_, i) => ({ id: `${id}d${i}`, name: `doc${i}.pdf`, passages: 3 })) });
const kb = (ids, per = 3, { size = 100, explicit = false } = {}) => ({
  bases: ids.map((id) => ({ id, name: id, docs: [{ id: `${id}d`, name: "a.pdf", kind: "pdf", parts: 1 }] })),
  passages: ids.flatMap((id) => Array.from({ length: per }, (_, i) => ({ base: id, doc: `${id}d`, id: `1.${i}`, text: "x".repeat(size) }))),
  explicit,
  totals: { docs: ids.length, passages: ids.length * per },
});

test("an agent keeps its sources as references: 3 at most, valid ids, named, no duplicate", () => {
  assert.deepEqual(D.emptyAgent().knowledge, []);
  const a = agent({ knowledge: [{ id: "kb1", name: "  Rapport   2025 " }, { id: "kb1", name: "dup" }, { id: "bad id!", name: "x" }, { id: "kb2", name: "" }, { id: "kb3", name: "B" }, { id: "kb4", name: "C" }, { id: "kb5", name: "D" }] });
  assert.deepEqual(a.knowledge, [{ id: "kb1", name: "Rapport 2025" }, { id: "kb3", name: "B" }, { id: "kb4", name: "C" }]);
  assert.equal(D.LIMITS.sources, 3);
  // never the documents' text: only id and name survive
  assert.deepEqual(Object.keys(agent({ knowledge: [{ id: "kb1", name: "R", text: "secret", passages: [1] }] }).knowledge[0]), ["id", "name"]);
});

test("sources count as a change, in the history and in a draft; an export leaves them out", () => {
  const a = agent();
  const b = { ...a, knowledge: [{ id: "kb1", name: "R" }] };
  assert.deepEqual(D.changedFields(b, a), ["knowledge"]);
  assert.deepEqual(D.versionSummary(a, b), [{ code: "knowledge", n: 1 }]);
  for (const l of ["fr", "en"]) for (const k of ["studio.ch.knowledge", "studio.ch.knowledge.one"]) assert.ok(STUDIO_STRINGS[l][k], k);
  const map = D.putDraft({}, b, 1, 1000);
  assert.deepEqual(D.readDraft(map, b.id, 1000).agent.knowledge, [{ id: "kb1", name: "R" }]);
  const out = D.exportAgent(D.emptyLibrary(), b);
  assert.equal(out.agent.knowledge, undefined);
  assert.deepEqual(D.chatPayload(D.emptyLibrary(), b).agent.knowledge, [{ id: "kb1", name: "R" }]);
});

test("the section's rows: a base of this device with its documents, or one that is not here", () => {
  const rows = D.sourceRows([{ id: "kb1", name: "old name" }, { id: "kb9", name: "Ailleurs" }], [base("kb1", 2)]);
  assert.equal(rows[0].present, true);
  assert.equal(rows[0].name, "Base kb1"); // the device's own name wins
  assert.equal(rows[0].docs.length, 2);
  assert.equal(rows[0].passages, 6);
  assert.deepEqual(rows[1], { id: "kb9", name: "Ailleurs", present: false, docs: [], passages: 0 });
  assert.equal(D.sourcesBaseName("  Veille   solaire "), "Sources · Veille solaire");
  assert.equal(D.sourcesBaseName(""), "Sources · agent");
  assert.ok(D.sourcesBaseName("x".repeat(200)).length <= 60);
});

test("the turn's caps are the chat's (knowledge-data.js LIMITS)", () => {
  assert.deepEqual(D.KB_TURN, { bases: K.LIMITS.turnBases, passages: K.LIMITS.turnPassages, chars: K.LIMITS.turnChars });
});

test("the agent's passages join the « # » bases: both kept, in turns, within the caps; explicit stays", () => {
  assert.equal(D.mergeKnowledge(null, null), null);
  const a = kb(["hash"], 3, { explicit: true });
  const b = kb(["own"], 3);
  assert.equal(D.mergeKnowledge(a, null), a);
  assert.equal(D.mergeKnowledge(null, b), b);
  const m = D.mergeKnowledge(a, b);
  assert.deepEqual(m.bases.map((x) => x.id), ["hash", "own"]);
  assert.deepEqual(m.passages.map((p) => p.base), ["hash", "own", "hash", "own", "hash", "own"]);
  assert.equal(m.explicit, true);
  assert.equal(m.totals.docs, 2);
  // the same base on both sides: once, its passages once
  const same = D.mergeKnowledge(kb(["x"], 2), kb(["x"], 2));
  assert.equal(same.bases.length, 1);
  assert.equal(same.passages.length, 2);
  // caps: 80 passages, 72 000 characters, 8 bases
  const big = D.mergeKnowledge(kb(["a", "b", "c", "d", "e"], 30, { size: 500 }), kb(["f", "g", "h", "i", "j"], 30, { size: 500 }));
  assert.equal(big.bases.length, 8);
  assert.ok(big.passages.length <= 80);
  assert.ok(big.passages.reduce((n, p) => n + p.text.length, 0) <= 72_000);
  assert.ok(big.passages.every((p) => big.bases.some((x) => x.id === p.base)), "no passage of a base left out");
});

test("search_knowledge is offered to the agent only when the turn carries documents", () => {
  const studio = D.chatPayload(D.emptyLibrary(), agent());
  assert.equal(D.withSearch(studio, null), studio);
  assert.equal(D.withSearch(studio, { bases: [], passages: [] }), studio);
  const on = D.withSearch(studio, kb(["own"]));
  assert.deepEqual(on.agent.tools, ["web_search", "search_knowledge"]);
  assert.deepEqual(studio.agent.tools, ["web_search"], "the agent itself is not changed");
  assert.deepEqual(D.withSearch(on, kb(["own"])).agent.tools, ["web_search", "search_knowledge"]);
  // the agent's saved tools never hold it (the person cannot switch it on by hand; it follows the documents)
  assert.deepEqual(D.cleanAgent({ ...agent(), tools: ["search_knowledge", "web_search"] }).tools, ["web_search"]);
});

test("« Améliorer »: what changed, before and after", () => {
  const prev = agent({ name: "Veille", instructions: "Résume.\nCite.", starters: ["Brief"], tools: ["web_search"] });
  const cur = { ...prev, instructions: "Résume.\nVouvoie la personne.", starters: ["Brief", "Météo du jour ?"], tools: ["web_search", "get_weather"], reflexion: "faucon" };
  const ch = D.aiChanges(prev, cur);
  const by = Object.fromEntries(ch.map((c) => [c.field, c]));
  assert.deepEqual(Object.keys(by).sort(), ["instructions", "reflexion", "starters", "tools"]);
  assert.deepEqual(by.instructions.diff.filter((x) => x.op !== "=").map((x) => x.op + x.text), ["-Cite.", "+Vouvoie la personne."]);
  assert.deepEqual(by.starters.added, ["Météo du jour ?"]);
  assert.deepEqual(by.tools.toolsAdded, ["get_weather"]);
  assert.deepEqual(by.tools.added, ["places"]);
  assert.deepEqual([by.reflexion.before, by.reflexion.after], ["auto", "faucon"]);
  assert.deepEqual(D.aiChanges(prev, { ...prev }), []);
});

test("« Améliorer » changed nothing: two or three requests, never one the agent already meets", () => {
  for (const lang of ["fr", "en"]) {
    const bare = D.refineSuggestions(agent({ instructions: "" }), lang);
    assert.ok(bare.length >= 2 && bare.length <= 3, bare.join(" | "));
    assert.equal(new Set(bare).size, bare.length);
  }
  const rich = agent({
    instructions: `${"Vous rédigez des comptes rendus. ".repeat(20)}Répondez avec des titres et des listes. Citez la source.`,
    starters: ["Un", "Deux"],
  });
  const got = D.refineSuggestions(rich, "fr");
  assert.ok(got.length >= 1);
  assert.ok(!got.some((x) => /Vouvoie|titres|trois questions|étape par étape|Cite toujours/.test(x)), got.join(" | "));
  // strings the banner needs
  for (const l of ["fr", "en"])
    for (const k of ["studio.ai.same.why", "studio.ai.diff", "studio.ai.diff.title", "studio.src.limits", "studio.src.missing", "studio.skill.form.when", "studio.skill.form.start"])
      assert.ok(STUDIO_STRINGS[l][k], `${l} ${k}`);
});

test("the limits said in the section are the knowledge bases' own", () => {
  assert.match(STUDIO_STRINGS.fr["studio.src.limits"], /2,5 Mo et 600 000 caractères/);
  assert.equal(K.LIMITS.docChars, 600_000);
  assert.equal(K.LIMITS.docs, 30);
  assert.ok(K.LIMITS.fileB64 * 0.75 >= 2_500_000 && K.LIMITS.fileB64 * 0.75 < 2_600_000);
});
