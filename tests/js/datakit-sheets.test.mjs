// The data card, spreadsheet pass (09/12/2026): the « Méthode » line under a result, the question Bird asks instead
// of guessing a column (its choices send the precise request), and the result table of a top by group.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { askBlock, methodLine, resultTable } = await import("../../birds/web/static/datakit.js");
state.prefs.lang = "fr";

const texts = (el, out = []) => {
  if (el && typeof el.textContent === "string" && !(el.children || []).length) out.push(el.textContent);
  for (const c of (el && el.children) || []) texts(c, out);
  return out;
};

test("the method line shows the harness's own sentence, or nothing", () => {
  const el = methodLine({ method: "Moyenne de « Marge » par « Magasin ». 36 lignes utilisées sur 144." }, "fr");
  const all = texts(el).join(" ");
  assert.ok(all.includes("Méthode") && all.includes("36 lignes utilisées sur 144"));
  assert.ok(texts(methodLine({ method: "Sum of “CA”." }, "en")).join(" ").includes("Method"));
  assert.equal(methodLine({}, "fr"), null);
  assert.equal(methodLine({ method: 12 }, "fr"), null);
});

test("Bird's question lists its choices; a click sends the precise request", () => {
  const ask = {
    kind: "ambiguous",
    question: "« CA » peut désigner plusieurs colonnes : « CA HT », « CA TTC ». Laquelle voulez-vous ?",
    options: [{ label: "CA HT", ask: "CA par magasin (CA HT)" }, { label: "CA TTC", ask: "CA par magasin (CA TTC)" }],
  };
  const el = askBlock(ask, "fr");
  const all = texts(el).join(" ");
  assert.ok(all.includes("Une précision avant de calculer") && all.includes("Laquelle voulez-vous"));
  const buttons = [];
  (function walk(n) {
    if (n.tagName === "BUTTON") buttons.push(n);
    for (const c of n.children || []) walk(c);
  })(el);
  assert.equal(buttons.length, 2);
  let sent = null;
  globalThis.CustomEvent = class {
    constructor(type, init) {
      Object.assign(this, { type }, init);
    }
  };
  window.dispatchEvent = (e) => {
    sent = e.type === "bird:send" ? e.detail.text : sent;
    return false; // handled: the composer is left alone
  };
  buttons[1].click();
  assert.equal(sent, "CA par magasin (CA TTC)");
  assert.equal(askBlock(null, "fr"), null);
  assert.equal(askBlock({ options: [] }, "fr"), null); // no question: nothing drawn
});

test("a top by group is a table whose label column is text", () => {
  const res = {
    kind: "grouped", title: "Top 2 Produit par Région", unit: "€", columns: ["Région", "Produit", "CA (€)"],
    rows: Array.from({ length: 10 }, (_, i) => [`R${i >> 1}`, i % 2 ? "Alpha" : "Delta", 1000 + i]),
  };
  const el = resultTable(res, "fr");
  const cells = texts(el);
  assert.ok(cells.includes("Delta") && cells.some((t) => /1\s?009\s?€/.test(t)));
  assert.ok(!cells.some((t) => t.startsWith("+ "))); // ten rows fit: no « + n lignes »
});
