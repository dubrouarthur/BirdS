// « Mes demandes » (answer-menu-data.js): zones to fill, « / » words, the list kept, the merge of two copies, the Studio
// seed. Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import * as R from "../../birds/web/static/answer-menu-data.js";
import { exportData, importData } from "../../birds/web/static/backup.js";
import { settingsOut } from "../../birds/web/static/sync-data.js";

test("the zones are {braces} or [brackets], each once, in order", () => {
  const text = "Relance {client} pour la facture [numéro] du {date}, puis rappelle {Client}.";
  assert.deepEqual(R.fieldsOf(text).map((f) => f.name), ["client", "numéro", "date"]);
  assert.deepEqual(R.fieldsOf("Rien à remplir."), []);
  // a JSON or code block is not a form: long or multi-line brackets are left alone
  assert.deepEqual(R.fieldsOf('{"a": 1,\n"b": 2}'), []);
});

test("filling replaces every copy of a zone; an empty one stays visible and selectable", () => {
  const text = "Relance {client} ([numéro]) et salue {client}.";
  assert.equal(R.fill(text, { client: "Dupont SA", numéro: "F-12" }), "Relance Dupont SA (F-12) et salue Dupont SA.");
  const half = R.fill(text, { client: "Dupont" });
  assert.equal(half, "Relance Dupont ([numéro]) et salue Dupont.");
  const z = R.firstZone(half);
  assert.equal(half.slice(z.from, z.to), "[numéro]");
  assert.equal(R.firstZone("plus rien"), null);
});

test("a date zone starts with today's date, never anything invented for other zones", () => {
  const d = new Date(2026, 11, 4);
  assert.equal(R.defaultFor("date", "fr", d), "4 décembre 2026");
  assert.equal(R.defaultFor("Date", "en", d), "4 December 2026");
  assert.equal(R.defaultFor("client", "fr", d), "");
});

test("a « / » word is a lowercase slug, never taken twice nor hiding one of Bird's actions", () => {
  assert.equal(R.slugCmd("CR hebdo — équipe"), "cr-hebdo-equipe");
  const list = [R.cleanRequest({ id: "rabcdefgh1", name: "a", cmd: "relance", text: "x" })];
  assert.equal(R.freeCmd("relance", list), "relance-2");
  assert.equal(R.freeCmd("graphique", [], ["graphique", "chart"]), "graphique-2");
  assert.equal(R.freeCmd("relance", list, [], "rabcdefgh1"), "relance"); // its own word, when edited
});

test("upsert adds newest first, replaces by id, refuses an empty text and a 31st request", () => {
  let got = R.upsert([], { name: "CR hebdo", text: "Fais le CR de {réunion}" }, [], 10);
  assert.equal(got.list.length, 1);
  assert.equal(got.request.cmd, "cr-hebdo");
  const id = got.request.id;
  got = R.upsert(got.list, { id, name: "CR hebdo", text: "Fais le CR de {réunion} en 5 points" }, [], 20);
  assert.equal(got.list.length, 1);
  assert.match(got.list[0].text, /5 points/);
  assert.deepEqual(R.upsert(got.list, { name: "vide", text: "  " }), { error: "empty" });
  const full = Array.from({ length: 30 }, (_, i) => ({ id: `r${String(i).padStart(8, "0")}`, name: `n${i}`, text: "t" }));
  assert.deepEqual(R.upsert(full, { name: "trop", text: "x" }), { error: "full" });
  assert.equal(R.cleanList([...full, ...full]).length, 30);
});

test("« / » lists the command typed first, then the name, then a word of the text; most used first", () => {
  const list = R.cleanList([
    { id: "raaaaaaaa1", name: "Relance fournisseur", cmd: "relance", text: "Écris une relance polie", used: 1, at: 1 },
    { id: "raaaaaaaa2", name: "Synthèse hebdo", cmd: "synthese", text: "Résume la semaine, ton relance", used: 5, at: 2 },
  ]);
  assert.deepEqual(R.matchRequests(list, "rel").map((r) => r.cmd), ["relance", "synthese"]);
  assert.deepEqual(R.matchRequests(list, "").map((r) => r.cmd), ["synthese", "relance"]);
  assert.deepEqual(R.matchRequests(list, "hebdo").map((r) => r.cmd), ["synthese"]);
  assert.deepEqual(R.matchRequests(list, "zzz"), []);
  assert.equal(R.touched(list, "raaaaaaaa1")[0].used, 2);
});

test("two copies merge without a loss, the newer copy of one both have wins", () => {
  const a = [{ id: "rshared001", name: "A", cmd: "a", text: "old", at: 1 }, { id: "ronlyhere1", name: "L", cmd: "l", text: "l", at: 3 }];
  const b = [{ id: "rshared001", name: "A", cmd: "a", text: "new", at: 2 }, { id: "ronlythere", name: "R", cmd: "r", text: "r", at: 4 }];
  const m = R.merge(a, b);
  assert.deepEqual(m.map((r) => r.id), ["ronlythere", "ronlyhere1", "rshared001"]);
  assert.equal(m.find((r) => r.id === "rshared001").text, "new");
});

test("« Transformer en agent »: the name, the request as instructions, one starter, within Studio's limits", () => {
  const seed = R.agentSeed({ name: "Relance", text: "Écris une relance à {client} pour la facture [numéro]." }, "fr");
  assert.equal(seed.name, "Relance");
  assert.match(seed.instructions, /^Quand la personne vous écrit/);
  assert.match(seed.instructions, /\{client\}/);
  assert.equal(seed.starters.length, 1);
  assert.ok(!/[{}[\]]/.test(seed.starters[0]));
  assert.equal(R.agentSeed({ name: "x", text: "" }), null);
});

test("the .json export carries the kept requests and an import merges them", () => {
  const mem = new Map();
  const store = {
    json: (k, d) => (mem.has(k) ? JSON.parse(mem.get(k)) : d),
    set: (k, v) => (v === null ? mem.delete(k) : mem.set(k, v), true),
  };
  store.set("bird.convs", JSON.stringify([{ id: "c1", title: "t", updated: 1 }]));
  store.set("bird.conv.c1", JSON.stringify({ id: "c1", turns: [{ role: "user", content: "x" }] }));
  store.set("bird.requests", JSON.stringify([{ id: "rexport001", name: "E", cmd: "e", text: "e", at: 1 }]));
  const file = exportData(store);
  assert.equal(file.requests.length, 1);
  store.set("bird.requests", JSON.stringify([{ id: "rlocal0001", name: "L", cmd: "l", text: "l", at: 2 }]));
  importData(store, file);
  assert.deepEqual(store.json("bird.requests").map((r) => r.id).sort(), ["rexport001", "rlocal0001"]);
});

test("the synced settings carry the requests, typed fields only", () => {
  const out = settingsOut({ lang: "fr" }, { requests: [{ id: "rsync00001", name: "S", cmd: "s", text: "t", at: 1, used: 0, extra: "no" }] });
  assert.deepEqual(out.requests, [{ id: "rsync00001", name: "S", cmd: "s", text: "t", at: 1, used: 0 }]);
  assert.equal(settingsOut({ lang: "fr" }, { requests: [] }).requests, undefined);
});
