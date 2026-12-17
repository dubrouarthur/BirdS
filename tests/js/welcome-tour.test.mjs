// The welcome's guided tour (welcome-tour.js): its strings in both languages, its steps, where the card goes.
// Run: node --test tests/js/welcome-tour.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { STRINGS } from "../../birds/web/static/i18n.js";
import { TOUR_STEPS, TOUR_STRINGS, placeCard } from "../../birds/web/static/welcome-tour.js";

const read = (p) => readFileSync(new URL(`../../birds/web/static/${p}`, import.meta.url), "utf8");

test("French and English say the same things, in the app's strings", () => {
  assert.deepEqual(Object.keys(TOUR_STRINGS.fr).sort(), Object.keys(TOUR_STRINGS.en).sort());
  for (const lang of ["fr", "en"])
    for (const [key, text] of Object.entries(TOUR_STRINGS[lang])) {
      assert.ok(text.trim(), key);
      assert.equal(STRINGS[lang][key], text, key);
    }
  assert.equal(TOUR_STRINGS.fr["tour.count"], "Étape {n} sur {total}");
  assert.equal(TOUR_STRINGS.en["tour.count"], "Step {n} of {total}");
});

test("every step has a title, a text for each target, and points at a control of the page", () => {
  const html = read("index.html");
  assert.deepEqual(TOUR_STEPS.map((s) => s.key), ["write", "attach", "tools", "convs"]);
  for (const step of TOUR_STEPS) {
    for (const lang of ["fr", "en"]) assert.ok(TOUR_STRINGS[lang][`tour.${step.key}`], step.key);
    for (const [selector, text] of step.targets) {
      assert.match(selector, /^#[\w-]+$/);
      assert.ok(html.includes(`id="${selector.slice(1)}"`), selector);
      for (const lang of ["fr", "en"]) assert.ok(TOUR_STRINGS[lang][text], text);
    }
  }
});

test("the welcome and the tour never speak of hardware, of a number of messages, or of where the model runs", () => {
  const welcome = (lang) => Object.entries(STRINGS[lang]).filter(([k]) => k.startsWith("welcome.")).map(([, v]) => v);
  for (const lang of ["fr", "en"])
    for (const text of [...welcome(lang), ...Object.values(TOUR_STRINGS[lang])])
      assert.doesNotMatch(text, /GPU|carte graphique|graphics card|\d+ (messages?|GPU)|data ?cent|centre de données|kWh/i, text);
  // about the chat (owner, 16/12/2026): a welcome, « Démarrer », the terms it accepts; no philosophy here
  assert.equal(STRINGS.fr["welcome.title"], "Bienvenue sur Bird");
  assert.equal(STRINGS.en["welcome.title"], "Welcome to Bird");
  assert.equal(STRINGS.fr["welcome.start"], "Démarrer");
  assert.equal(STRINGS.fr["welcome.terms"], "En cliquant sur Démarrer, vous acceptez les {terms}.");
  assert.equal(STRINGS.en["welcome.terms"], "By clicking Get started, you accept the {terms}.");
  const keys = (lang) => Object.keys(STRINGS[lang]).filter((k) => k.startsWith("welcome.")).sort();
  assert.deepEqual(keys("fr"), keys("en"));
  for (const lang of ["fr", "en"]) assert.doesNotMatch(welcome(lang).join(" "), /énergie|energy|France/i);
});

test("the card goes under the target, else above, beside, or over the bottom of the screen: always on screen", () => {
  const view = { width: 360, height: 740 };
  const card = { width: 336, height: 200 };
  const box = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });
  assert.deepEqual(placeCard(box(10, 300, 340, 100), card, view), { left: 12, top: 412, side: "below" });
  assert.equal(placeCard(box(10, 520, 340, 100), card, view).side, "above");
  assert.equal(placeCard(box(10, 520, 340, 100), card, view).top, 308);
  // a tall sidebar on a desk: beside it
  const desk = { width: 1280, height: 800 };
  const beside = placeCard(box(4, 144, 274, 470), { width: 336, height: 180 }, desk);
  assert.deepEqual([beside.side, beside.left], ["right", 290]);
  assert.equal(placeCard(box(900, 100, 370, 600), { width: 336, height: 180 }, desk).side, "left");
  // no room anywhere: over the target, at the bottom, inside the screen
  const over = placeCard(box(4, 100, 352, 560), card, view);
  assert.deepEqual(over, { left: 12, top: 528, side: "over" });
  for (const target of [box(0, 0, 44, 44), box(316, 0, 44, 44), box(0, 696, 44, 44), box(316, 696, 44, 44)]) {
    const at = placeCard(target, card, view);
    assert.ok(at.left >= 12 && at.left + card.width <= view.width - 12 && at.top >= 12 && at.top + card.height <= view.height - 12);
  }
});

test("positions go through the CSSOM (no inline style attribute, no markup from a string)", () => {
  const js = read("welcome-tour.js");
  assert.doesNotMatch(js, /innerHTML|setAttribute\("style"/);
  assert.match(js, /style\.setProperty/);
});
