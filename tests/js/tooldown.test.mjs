// Unit tests of the « source unavailable » card (tooldown.js): strings in both languages, the harness's sentence shown
// as text (never markup), « Réessayer » sends the person's own words again, no button without them, and the copy.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

const doc = install();
const sent = [];
globalThis.CustomEvent = class {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};
doc.dispatchEvent = (ev) => sent.push(ev);

const { state } = await import("../../birds/web/static/core.js");
const { TOOLDOWN_STRINGS, renderUnavailable, unavailableText } = await import("../../birds/web/static/tooldown.js");

const W = {
  type: "unavailable",
  tool: "get_weather",
  code: "timeout",
  what: "La météo",
  summary: "La météo a mis trop de temps à répondre : réessayez dans un instant.",
  retry: true,
  ask: "météo à Lyon demain",
};

test("French first, English parity: the same keys, no empty string", () => {
  const { fr, en } = TOOLDOWN_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) assert.ok(fr[k] && en[k], k);
});

test("the card says what is down in the harness's words, calmly, and that nothing was made up", () => {
  state.prefs.lang = "fr";
  const el = renderUnavailable(W);
  assert.equal(el.getAttribute("role"), "status");
  assert.equal(el.getAttribute("data-code"), "timeout");
  assert.match(el.textContent, /Source momentanément indisponible/);
  assert.match(el.textContent, /La météo a mis trop de temps à répondre/);
  assert.match(el.textContent, /Rien n'a été inventé/);
  state.prefs.lang = "en";
  assert.match(renderUnavailable(W).textContent, /Source temporarily unavailable/);
  state.prefs.lang = "fr";
});

test("« Réessayer » sends the person's own words again", () => {
  sent.length = 0;
  const btn = renderUnavailable(W).querySelector("button");
  assert.ok(btn);
  assert.match(btn.textContent, /Réessayer/);
  btn.click();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].type, "bird:ask");
  assert.equal(sent[0].detail, "météo à Lyon demain");
});

test("no button when the failure is not worth a retry or the words are missing; nothing without a sentence", () => {
  assert.equal(renderUnavailable({ ...W, retry: false }).querySelector("button"), null);
  assert.equal(renderUnavailable({ ...W, ask: "" }).querySelector("button"), null);
  assert.equal(renderUnavailable({ ...W, summary: "" }), null);
});

test("a hostile sentence stays text", () => {
  const el = renderUnavailable({ ...W, summary: "<img src=x onerror=alert(1)>" });
  assert.equal(el.querySelectorAll("img").length, 0);
  assert.match(el.textContent, /<img src=x/);
});

test("the plain-text copy is the sentence", () => {
  assert.equal(unavailableText(W), W.summary);
  assert.equal(unavailableText({}), "");
});

test("other towns of the name: one ready ask each, sent as written by the server", async () => {
  const { renderPlaceAlts } = await import("../../birds/web/static/tooldown.js");
  sent.length = 0;
  const el = renderPlaceAlts({
    type: "place_alts",
    lead: "Vous pensiez à une autre commune ?",
    text: "Aucun lieu de ce type autour de Boulogne-Billancourt.",
    alternatives: [{ name: "Boulogne-sur-Mer", ask: "Pizzerias à Boulogne-sur-Mer" }],
  });
  assert.match(el.textContent, /Vous pensiez à une autre commune/);
  el.querySelector("button").click();
  assert.equal(sent[0].detail, "Pizzerias à Boulogne-sur-Mer");
  assert.equal(renderPlaceAlts({ alternatives: [] }), null);
});
