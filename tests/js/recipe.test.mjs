// Unit tests of the « Fiche recette » card (recipe.js): strings in both languages, ISO durations as text, the leading
// quantity of an ingredient line (fractions, ½, ranges, decimal comma, thousands), its rescaling (a line with no
// quantity stays as it is), the servings control, the checkable list, the copy text; nothing from a hostile string
// is interpreted. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const {
  RECIPE_STRINGS,
  baseServings,
  fmtDuration,
  formatNumber,
  ingredientsText,
  parseNumber,
  parseQuantity,
  ratingLine,
  recipeText,
  renderRecipe,
  scaleLine,
  scaledIngredients,
  startServings,
  timesLine,
  unitLabel,
} = await import("../../birds/web/static/recipe.js");

state.prefs.lang = "fr";

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = RECIPE_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("durations: minutes as the card writes them, in both languages", () => {
  assert.equal(fmtDuration(45, "fr"), "45 min");
  assert.equal(fmtDuration(60, "fr"), "1 h");
  assert.equal(fmtDuration(90, "fr"), "1 h 30");
  assert.equal(fmtDuration(65, "fr"), "1 h 05");
  assert.equal(fmtDuration(90, "en"), "1 h 30 min");
  assert.equal(fmtDuration(1560, "fr"), "1 j 2 h");
  assert.equal(fmtDuration(1440, "en"), "1 d");
  for (const bad of [0, -5, null, undefined, "abc", NaN]) assert.equal(fmtDuration(bad), "");
});

test("one number: whole, decimal comma or point, fraction, mixed, vulgar fraction, thousands", () => {
  assert.deepEqual(parseNumber("250"), { value: 250, style: "int" });
  assert.deepEqual(parseNumber("1,5"), { value: 1.5, style: "comma" });
  assert.deepEqual(parseNumber("1.5"), { value: 1.5, style: "dot" });
  assert.deepEqual(parseNumber("1/2"), { value: 0.5, style: "slash" });
  assert.deepEqual(parseNumber("1 1/2"), { value: 1.5, style: "slash" });
  assert.deepEqual(parseNumber("½"), { value: 0.5, style: "vulgar" });
  assert.deepEqual(parseNumber("1½"), { value: 1.5, style: "vulgar" });
  assert.deepEqual(parseNumber("1 500"), { value: 1500, style: "group" });
  assert.equal(parseNumber("1/0"), null);
  assert.equal(parseNumber("abc"), null);
});

test("the leading quantity of a line; a line with none, a rate or an ordinal is not a quantity", () => {
  assert.equal(parseQuantity("250 g de farine").a.value, 250);
  assert.equal(parseQuantity("250g de farine").rest, "g de farine");
  assert.equal(parseQuantity("1/2 l de lait").a.value, 0.5);
  assert.equal(parseQuantity("½ c. à café de sel").a.value, 0.5);
  assert.equal(parseQuantity("1 1/2 cups flour").a.value, 1.5);
  assert.equal(parseQuantity("1,5 kg de pommes").a.value, 1.5);
  const range = parseQuantity("2 à 3 pommes");
  assert.deepEqual([range.a.value, range.b.value, range.sep, range.rest], [2, 3, " à ", " pommes"]);
  assert.deepEqual([parseQuantity("2-3 gousses d'ail").a.value, parseQuantity("2-3 gousses d'ail").b.value], [2, 3]);
  assert.equal(parseQuantity("environ 200 g de sucre").a.value, 200);
  for (const none of ["sel, poivre", "Huile pour la poêle", "une pincée de sel", "100 % cacao", "0 sucre", "1er choix", "", null])
    assert.equal(parseQuantity(none), null, String(none));
});

test("rescaling: only the leading quantity changes, written the way the line wrote it", () => {
  assert.equal(scaleLine("250 g de farine", 2, "fr"), "500 g de farine");
  assert.equal(scaleLine("250 g de farine", 1.25, "fr"), "313 g de farine");
  assert.equal(scaleLine("4 œufs", 1.5, "fr"), "6 œufs");
  assert.equal(scaleLine("1 œuf", 1.5, "fr"), "1,5 œuf");
  assert.equal(scaleLine("1 egg", 1.5, "en"), "1.5 egg");
  assert.equal(scaleLine("1/2 l de lait", 2, "fr"), "1 l de lait");
  assert.equal(scaleLine("1/2 l de lait", 3, "fr"), "1 1/2 l de lait");
  assert.equal(scaleLine("½ c. à café de sel", 0.5, "fr"), "¼ c. à café de sel");
  assert.equal(scaleLine("¼ tsp salt", 2, "en"), "½ tsp salt");
  assert.equal(scaleLine("1 1/2 cups flour", 2, "en"), "3 cups flour");
  assert.equal(scaleLine("1 1/4 cups milk", 2, "en"), "2 1/2 cups milk");
  assert.equal(scaleLine("1,5 kg de pommes", 2, "fr"), "3 kg de pommes");
  assert.equal(scaleLine("1.5 lb beef", 3, "en"), "4.5 lb beef");
  assert.equal(scaleLine("2 à 3 pommes", 2, "fr"), "4 à 6 pommes");
  assert.equal(scaleLine("2-3 gousses d'ail", 0.5, "fr"), "1-1,5 gousses d'ail");
  assert.equal(scaleLine("1 500 g de farine", 2, "fr"), "3 000 g de farine");
  assert.equal(scaleLine("200g de beurre", 0.5, "fr"), "100g de beurre");
  assert.equal(scaleLine("1 sachet de 7 g de levure", 2, "fr"), "2 sachet de 7 g de levure"); // only the leading one
  // a third of a fraction that falls on no usual fraction: a decimal, never a wrong fraction
  assert.equal(scaleLine("1/2 l de lait", 1.3, "fr"), "0,65 l de lait");
  // no quantity, an unreadable one, a factor of 1 or a bad factor: the line as the recipe wrote it
  for (const same of ["sel, poivre", "Huile pour la poêle", "100 % cacao en poudre", "quelques feuilles de basilic"])
    assert.equal(scaleLine(same, 3, "fr"), same);
  assert.equal(scaleLine("250 g de farine", 1, "fr"), "250 g de farine");
  for (const bad of [0, -1, NaN, Infinity]) assert.equal(scaleLine("250 g de farine", bad, "fr"), "250 g de farine");
});

test("formatNumber: big values lose their decimals, small ones keep two", () => {
  assert.equal(formatNumber(312.5, "int", "fr"), "313");
  assert.equal(formatNumber(31.25, "int", "fr"), "31,3");
  assert.equal(formatNumber(3.125, "int", "fr"), "3,13");
  assert.equal(formatNumber(3.125, "int", "en"), "3.13");
  assert.equal(formatNumber(0.004, "int", "fr"), "0,004");
  assert.equal(formatNumber(0, "int"), "");
  assert.equal(formatNumber(2.999, "slash"), "3");
});

// the shape the harness builds (birds/harness/recipes.py read() + tools/opendata/recipe.py card())
const W = {
  type: "recipe",
  title: "Crêpes",
  url: "https://www.example.org/recettes/crepes",
  site: "Cuisine d'exemple",
  host: "example.org",
  author: "Camille",
  image: "",
  yield: { n: 4, unit: "personnes", text: "4 personnes" },
  times: { prep: 10, cook: 20, total: 90 },
  ingredients: ["250 g de farine", "4 œufs", "50 cl de lait", "1/2 c. à café de vanille", "1 pincée de sel", "Huile pour la poêle"],
  sections: [
    { title: "La pâte", steps: ["Mélanger la farine et les œufs.", "Ajouter le lait."] },
    { title: "La cuisson", steps: ["Cuire 1 minute de chaque côté."] },
  ],
  rating: { value: 4.7, best: 5, count: 1312 },
  nutrition: { calories: "250 kcal", protein: "8 g", serving: "2 crêpes" },
  lang: "fr",
  source: { label: "Cuisine d'exemple", url: "https://www.example.org/recettes/crepes" },
  asks: [{ label: "Pour 8 personnes", prompt: "Recette de Crêpes pour 8 personnes" }],
};

test("servings: the recipe's own base, the number asked, the unit in the reader's language or the publisher's", () => {
  assert.equal(baseServings(W), 4);
  assert.equal(startServings(W), 4);
  assert.equal(startServings({ ...W, servings: 8 }), 8);
  assert.equal(startServings({ ...W, servings: 1000 }), 4);
  assert.equal(baseServings({ ...W, yield: { n: null, unit: "", text: "une tarte" } }), 0);
  assert.equal(startServings({ ...W, yield: null, servings: 8 }), 0); // no base: nothing to rescale from
  assert.equal(unitLabel(W, 4), "personnes");
  assert.equal(unitLabel(W, 1), "personne");
  assert.equal(unitLabel({ yield: { n: 24, unit: "cookies" } }, 24), "cookies");
  assert.deepEqual(scaledIngredients(W, 8).slice(0, 4), ["500 g de farine", "8 œufs", "100 cl de lait", "1 c. à café de vanille"]);
  assert.equal(scaledIngredients(W, 8)[5], "Huile pour la poêle");
  assert.deepEqual(scaledIngredients(W, 4), W.ingredients);
});

test("times, rating and the copy texts", () => {
  assert.equal(timesLine(W), "Préparation 10 min · Cuisson 20 min · En tout 1 h 30");
  assert.equal(ratingLine(W), "4,7/5 · 1 312 avis");
  assert.equal(ratingLine({ rating: null }), "");
  assert.equal(ingredientsText(W, 8).split("\n")[0], "Crêpes — pour 8 personnes");
  assert.equal(ingredientsText(W, 8).split("\n")[1], "- 500 g de farine");
  const t = recipeText(W);
  assert.match(t, /^Recette — Crêpes\nPour 4 personnes · Préparation 10 min/);
  assert.match(t, /\n- 250 g de farine\n/);
  assert.match(t, /\n3\. Cuire 1 minute de chaque côté\.\n/);
  assert.match(t, /Source : Recette de Cuisine d'exemple — https:\/\/www\.example\.org\/recettes\/crepes\. Le texte de la recette appartient à son éditeur\.$/);
  assert.match(recipeText(W, true), /\[Recette de Cuisine d'exemple\]\(https:\/\/www\.example\.org\/recettes\/crepes\)/);
  assert.equal(recipeText({ type: "other" }), "");
  state.prefs.lang = "en";
  assert.equal(timesLine(W), "Prep 10 min · Cooking 20 min · In all 1 h 30 min");
  assert.equal(unitLabel(W, 4), "people");
  assert.equal(ratingLine(W), "4.7/5 · 1,312 reviews");
  state.prefs.lang = "fr";
});

const click = (el) => el.click();

test("the card: title, publisher link, facts, checkable ingredients, numbered steps, source and rights", () => {
  const el = renderRecipe(W);
  assert.equal(el.getAttribute("data-widget"), "recipe");
  assert.equal(el.querySelector(".rc-name").textContent, "Crêpes");
  assert.equal(el.querySelector(".rc-name").getAttribute("lang"), "fr");
  const site = el.querySelector(".rc-site");
  assert.equal(site.textContent, "Recette de Cuisine d'exemple");
  assert.equal(site.getAttribute("href"), "https://www.example.org/recettes/crepes");
  assert.equal(site.getAttribute("rel"), "noopener noreferrer");
  assert.match(el.querySelector(".rc-from").textContent, /par Camille/);
  assert.match(el.querySelector(".rc-facts").textContent, /Préparation10 minCuisson20 minEn tout1 h 30Note4,7\/5/);
  const boxes = el.querySelectorAll(".rc-check");
  assert.equal(boxes.length, 6);
  for (const b of boxes) assert.equal(b.getAttribute("type"), "checkbox");
  const labels = el.querySelectorAll(".rc-ing-label");
  assert.equal(labels[0].getAttribute("for"), boxes[0].getAttribute("id"));
  assert.deepEqual(el.querySelectorAll(".rc-num").map((n) => n.textContent), ["1", "2", "3"]);
  assert.deepEqual(el.querySelectorAll(".rc-section-title").map((n) => n.textContent), ["La pâte", "La cuisson"]);
  assert.equal(el.querySelectorAll(".rc-steps")[1].getAttribute("start"), "3");
  assert.match(el.querySelector(".rc-nutri").textContent, /pour 2 crêpes.*Énergie250 kcalProtéines8 g/);
  const foot = el.querySelector(".od-source");
  assert.match(foot.textContent, /^Source : Recette de Cuisine d'exemple · Le texte de la recette appartient à son éditeur\.$/);
  assert.equal(el.querySelectorAll(".rc-copy").length, 1);
  assert.equal(el.querySelector(".rc-open").getAttribute("href"), W.url);
  assert.equal(el.querySelector(".rc-img"), null); // no picture unless this server's signed proxy serves it
});

test("the servings control: − / + rescale the list, the note says so, « Revenir à » restores the recipe", () => {
  const el = renderRecipe(W);
  const first = () => el.querySelectorAll(".rc-ing-text")[0].textContent;
  const count = el.querySelector(".rc-count");
  const [less, more] = [el.querySelector(".rc-less"), el.querySelector(".rc-more")];
  assert.equal(el.querySelector(".rc-servings").getAttribute("role"), "group");
  assert.equal(el.querySelector(".rc-servings").getAttribute("aria-label"), "Nombre de personnes");
  assert.equal(less.getAttribute("aria-label"), "Une personne de moins");
  assert.equal(more.getAttribute("aria-label"), "Une personne de plus");
  assert.equal(count.getAttribute("aria-live"), "polite");
  assert.equal(count.textContent, "4 personnes");
  assert.equal(first(), "250 g de farine");
  assert.equal(el.querySelector(".rc-scaled").hidden, true);
  assert.equal(el.querySelector(".rc-reset").hidden, true);
  click(more);
  click(more);
  assert.equal(count.textContent, "6 personnes");
  assert.equal(first(), "375 g de farine");
  assert.equal(el.getAttribute("data-servings"), "6");
  assert.equal(el.querySelector(".rc-scaled").hidden, false);
  assert.match(el.querySelector(".rc-scaled").textContent, /recalculées par Bird pour 6 personnes, à partir de la recette écrite pour 4 personnes/);
  assert.equal(el.querySelectorAll(".rc-ing-text")[5].textContent, "Huile pour la poêle");
  assert.equal(el.querySelector(".rc-reset").textContent, "Revenir à 4 personnes");
  click(el.querySelector(".rc-reset"));
  assert.equal(count.textContent, "4 personnes");
  assert.equal(first(), "250 g de farine");
  for (let i = 0; i < 6; i += 1) click(less);
  assert.equal(count.textContent, "1 personne"); // never below one
  assert.equal(less.disabled, true);
  assert.equal(first(), "62,5 g de farine");
});

test("the servings asked open the card on that number; no base, no control", () => {
  const el = renderRecipe({ ...W, servings: 8 });
  assert.equal(el.querySelector(".rc-count").textContent, "8 personnes");
  assert.equal(el.querySelectorAll(".rc-ing-text")[0].textContent, "500 g de farine");
  assert.equal(el.querySelector(".rc-scaled").hidden, false);
  const none = renderRecipe({ ...W, yield: { n: null, unit: "", text: "une belle tarte" } });
  assert.equal(none.querySelector(".rc-servings"), null);
  assert.equal(none.querySelector(".rc-yield").textContent, "une belle tarte");
  assert.equal(none.querySelectorAll(".rc-ing-text")[0].textContent, "250 g de farine");
});

test("a picture only through this server's signed proxy; a third-party address is never an <img>", () => {
  const ok = renderRecipe({ ...W, image: "/api/img?u=https%3A%2F%2Fimg.example.org%2Fc.jpg&e=1&s=abc" });
  assert.equal(ok.querySelector(".rc-img").getAttribute("src").startsWith("/api/img?"), true);
  assert.match(ok.querySelector(".od-source").textContent, /Texte et photo appartiennent à leur éditeur\.$/);
  for (const src of ["https://img.example.org/c.jpg", "//evil.example/x.png", "javascript:alert(1)", "data:image/png;base64,AAAA"])
    assert.equal(renderRecipe({ ...W, image: src }).querySelector(".rc-img"), null, src);
});

test("hostile strings stay text: no element is created from a field, no script link is followed", () => {
  const evil = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
  const el = renderRecipe({
    ...W,
    title: evil,
    site: evil,
    author: evil,
    url: "javascript:alert(1)",
    source: { label: evil, url: "javascript:alert(1)" },
    ingredients: [evil, `2 ${evil}`],
    sections: [{ title: evil, steps: [evil] }],
    yield: { n: 4, unit: evil, text: evil },
    nutrition: { calories: evil },
  });
  assert.equal(el.querySelector(".rc-name").textContent, evil);
  assert.equal(el.querySelectorAll("img").length, 0);
  assert.equal(el.querySelectorAll("script").length, 0);
  assert.equal(el.querySelectorAll("a").length, 0); // javascript: is no link: the labels are plain text
  assert.equal(el.querySelectorAll(".rc-ing-text")[0].textContent, evil);
  assert.equal(renderRecipe({ type: "recipe", ingredients: [] }), null);
  assert.equal(renderRecipe(null), null);
});

test("a recipe written by Bird says so and names no source", () => {
  const w = {
    type: "recipe",
    written: true,
    title: "Pizza",
    url: "",
    site: "Bird",
    yield: { n: 4, unit: "personnes", text: "4 personnes" },
    times: { prep: 30, cook: 15, total: 45 },
    ingredients: ["500 g de farine", "32 cl d'eau"],
    sections: [{ title: "", steps: ["Pétrir.", "Cuire 15 min à 250 °C."] }],
  };
  const text = recipeText(w, true);
  assert.match(text, /Recette rédigée par Bird/);
  assert.match(text, /sans page source/);
  assert.doesNotMatch(text, /Source\s*:|\]\(/);
});
