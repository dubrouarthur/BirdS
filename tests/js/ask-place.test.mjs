// « Où chercher ? » (tooldown.js renderAskPlace): a kind of place asked with no place (owner's report, 02/12/2026:
// « il me faut une pizza » searched the world). The card asks for a town or the position on a tap; the position is
// rounded to ≈ 1 km and sent with the next message only (brief-place.js); every word is ours or the server's.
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

const { ASK_PLACE_STRINGS, askPlacePrompt, renderAskPlace } = await import("../../birds/web/static/tooldown.js");
const { placePayload } = await import("../../birds/web/static/brief-place.js");

// Node has its own read-only navigator (no geolocation): a test swaps it, then puts it back
const NAV = globalThis.navigator;
const setNav = (value) => Object.defineProperty(globalThis, "navigator", { value, configurable: true, writable: true });

const PIZZA = { type: "ask_place", kind: "pizza", kinds: "Pizzerias", lang: "fr", ask: "il me faut une pizza" };

test("French first, English parity: the same keys, no empty string", () => {
  const { fr, en } = ASK_PLACE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) assert.ok(fr[k] && en[k], k);
});

test("the asks it writes: the kind and the town, or the person's own words when the kind has no plural", () => {
  assert.equal(askPlacePrompt(PIZZA, "Lyon"), "Pizzerias à Lyon");
  assert.equal(askPlacePrompt(PIZZA, ""), "Pizzerias autour de ma position");
  const en = { ...PIZZA, lang: "en", ask: "I need a pizza" };
  assert.equal(askPlacePrompt(en, "Lyon"), "Pizzerias in Lyon");
  assert.equal(askPlacePrompt(en, ""), "Pizzerias near my location");
  const bare = { type: "ask_place", kind: "coworking", kinds: "", lang: "fr", ask: "un coworking" };
  assert.equal(askPlacePrompt(bare, "Nantes"), "un coworking (Nantes)");
  assert.equal(askPlacePrompt(bare, ""), "un coworking");
});

test("the card: a question, a labelled field, a submit, and no position button without geolocation", () => {
  const el = renderAskPlace(PIZZA);
  assert.equal(el.getAttribute("data-widget"), "ask_place");
  assert.equal(el.getAttribute("role"), "group");
  assert.match(el.textContent, /Où chercher des pizzerias \?/);
  const input = el.querySelector("input");
  const label = el.querySelector("label");
  assert.ok(input && label && label.getAttribute("for") === input.getAttribute("id"));
  assert.match(el.textContent, /Ce navigateur ne donne pas de position/);
  assert.equal(renderAskPlace({ ...PIZZA, lang: "en" }).textContent.includes("Where should I look for pizzerias?"), true);
});

test("« Utiliser ma position »: the position is rounded and sent once, then the ask goes", () => {
  setNav({
    geolocation: { getCurrentPosition: (ok) => ok({ coords: { latitude: 45.764043, longitude: 4.835659 } }) },
  });
  sent.length = 0;
  const el = renderAskPlace(PIZZA);
  assert.match(el.textContent, /Position arrondie à environ 1 km/);
  const btn = el.querySelector(".askp-pos");
  assert.ok(btn);
  assert.match(btn.textContent, /Utiliser ma position/);
  btn.click();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].detail, "Pizzerias autour de ma position");
  assert.deepEqual(placePayload(), { home: { lat: 45.76, lon: 4.84 } });
  assert.deepEqual(placePayload(), {}); // sent with that one message only
  setNav(NAV);
});

test("a refused position says so calmly and sends nothing", () => {
  setNav({ geolocation: { getCurrentPosition: (_ok, no) => no(new Error("denied")) } });
  sent.length = 0;
  const el = renderAskPlace(PIZZA);
  el.querySelector(".askp-pos").click();
  assert.equal(sent.length, 0);
  assert.match(el.textContent, /Position non partagée/);
  setNav(NAV);
});
