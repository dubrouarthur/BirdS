// Unit tests of the newer-deployment check's pure parts (update-data.js) and of the step label a page older than its
// server gives a tool added since (core.js newTool): the version a page's URL carries, the comparison, the
// one-reload-per-version guard (sessionStorage, no loop), what a reload would lose, the cards a page cannot draw.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { newTool, state, toolLabel } from "../../birds/web/static/core.js";
import {
  UPDATE_STRINGS,
  bakedVersion,
  isStale,
  markReload,
  mayReload,
  safeToReload,
  unknownTypes,
} from "../../birds/web/static/update-data.js";

const A = "aaaaaaaaaaaa";
const B = "0123456789ab";

function memory() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), m };
}

test("the page's version comes from its own versioned URL only", () => {
  assert.equal(bakedVersion(`https://askbird.io/static/v/${A}/app.js`), A);
  assert.equal(bakedVersion("http://127.0.0.1:8000/static/app.js"), null); // unversioned: never checks
  assert.equal(bakedVersion(`/static/v/${A.toUpperCase()}/app.js`), null);
  assert.equal(bakedVersion(""), null);
});

test("stale only when both versions are well formed and differ", () => {
  assert.equal(isStale(A, B), true);
  assert.equal(isStale(A, A), false);
  assert.equal(isStale(null, B), false); // a page without a version
  assert.equal(isStale(A, undefined), false); // an older server without « version »
  assert.equal(isStale(A, "<script>"), false);
  assert.equal(isStale(A, "abc"), false);
});

test("one automatic reload per version: the guard stops a loop", () => {
  const s = memory();
  assert.equal(mayReload(s, B), true);
  assert.equal(markReload(s, B), true);
  assert.equal(mayReload(s, B), false); // reloaded, still stale (a cache, a CDN): the line, never a second reload
  assert.equal(mayReload(s, "fedcba987654"), true); // yet another deployment: once more
  const blocked = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); } };
  assert.equal(mayReload(blocked, B), false); // storage blocked: a loop could not be stopped, so never on our own
  assert.equal(markReload(blocked, B), false);
  const silent = { getItem: () => null, setItem: () => {} }; // writes that do not stick: no automatic reload
  assert.equal(markReload(silent, B), false);
});

test("a rollout answering old and new in turn never makes a tab reload back and forth", () => {
  const C = "fedcba987654";
  const s = memory();
  // page A sees B: reloads once, from A for B
  assert.equal(mayReload(s, B), true);
  assert.equal(markReload(s, B, A), true);
  // landed on an old instance (page A again), or on B seeing an old instance's A: neither reloads it again
  assert.equal(mayReload(s, B), false);
  assert.equal(mayReload(s, A), false);
  // a real later deployment still does, once
  assert.equal(mayReload(s, C), true);
  assert.equal(markReload(s, C, B), true);
  assert.equal(mayReload(s, C), false);
  // whatever happens, a bounded number of automatic reloads per tab
  for (const v of ["111111111111", "222222222222", "333333333333"]) markReload(s, v);
  assert.equal(mayReload(s, "444444444444"), false);
  // the guard an older page wrote (one version as text) still counts
  const old = memory();
  old.setItem("bird.reloadedFor", B);
  assert.equal(mayReload(old, B), false);
  assert.equal(mayReload(old, A), true);
  old.setItem("bird.reloadedFor", "not json [");
  assert.equal(mayReload(old, B), true);
});

test("a reload happens only when nothing is lost", () => {
  const idle = { busy: false, editing: false, dialog: false, temp: false, turns: 3, text: "", draftKept: true, files: 0 };
  assert.equal(safeToReload(idle), true);
  assert.equal(safeToReload({ ...idle, busy: true }), false); // never during a streaming answer
  assert.equal(safeToReload({ ...idle, editing: true }), false);
  assert.equal(safeToReload({ ...idle, dialog: true }), false);
  assert.equal(safeToReload({ ...idle, temp: true }), false); // a temporary chat is never written to the browser
  // even empty: the reload would open an ordinary chat, and the message sent next would be saved
  assert.equal(safeToReload({ ...idle, temp: true, turns: 0 }), false);
  assert.equal(safeToReload({ ...idle, view: "chat" }), true);
  assert.equal(safeToReload({ ...idle, view: "studio" }), false); // an agent being edited
  assert.equal(safeToReload({ ...idle, view: "settings" }), false);
  assert.equal(safeToReload({ ...idle, text: "Bonjour", draftKept: true }), true); // the saved draft comes back
  assert.equal(safeToReload({ ...idle, text: "Bonjour", draftKept: false }), false); // a new chat's text would go
  assert.equal(safeToReload({ ...idle, files: 1 }), false);
  assert.equal(safeToReload(null), false);
});

test("an open canvas survives tab focus and sending during a rollout, manual reload still works", async (t) => {
  const update = await import("../../birds/web/static/update.js");
  const storage = memory();
  const canvas = { hidden: false };
  let reloads = 0;
  const previous = state.stale;
  t.after(() => {
    state.stale = previous;
    delete globalThis.window;
    delete globalThis.document;
  });
  globalThis.document = { getElementById: (id) => id === "canvas" ? canvas : null };
  globalThis.window = { sessionStorage: storage, location: { reload: () => reloads++ } };
  update.setUpdateHooks({ snapshot: () => ({ view: "chat" }) });
  state.stale = B;
  assert.equal(update.moment(), false);
  assert.equal(update.beforeSend("Ajoute des images libres de droits à la page.", "conversation"), false);
  assert.equal(storage.m.has("bird.resend"), false);
  assert.equal(reloads, 0);
  update.reloadNow();
  assert.equal(reloads, 1);
  canvas.hidden = true;
  state.stale = A;
  assert.equal(update.moment(), true);
  assert.equal(reloads, 2);
});

test("the cards a page cannot draw are named once each", () => {
  const known = new Set(["weather", "places"]);
  assert.deepEqual(unknownTypes([{ type: "weather" }, { type: "draw" }, { type: "draw" }, null, { x: 1 }], known), [
    "draw",
  ]);
  assert.deepEqual(unknownTypes(undefined, known), []);
});

test("a tool added since the page loaded reads as words, only on a stale page", () => {
  assert.equal(newTool("draw_scene"), "Draw scene");
  assert.equal(newTool("plot__function"), "Plot function");
  assert.equal(newTool("<img src=x>"), "");
  assert.equal(newTool("Draw"), "");
  state.prefs.lang = "fr";
  state.stale = "";
  assert.equal(toolLabel("brand_new_tool"), "Outil"); // R10: a tool id never shows on an up-to-date page
  state.stale = B;
  assert.equal(toolLabel("brand_new_tool"), "Brand new tool");
  assert.equal(toolLabel("web_search") !== "Web search", true); // a known tool keeps its label
  state.stale = "";
});

test("French and English say the same things", () => {
  assert.deepEqual(Object.keys(UPDATE_STRINGS.fr).sort(), Object.keys(UPDATE_STRINGS.en).sort());
  assert.equal(UPDATE_STRINGS.fr.line, "Nouvelle version de Bird disponible");
  assert.equal(UPDATE_STRINGS.en.line, "A new version of Bird is available");
  assert.equal(UPDATE_STRINGS.fr.need, "Cet élément demande la nouvelle version de Bird");
});
