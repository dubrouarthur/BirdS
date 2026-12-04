// « Zéro chiffre inventé », the pure part (figures-data.js): the report cleaned, each figure placed in the painted
// answer, the card's counts and groups, the next steps, and the FR/EN strings. Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { ANSWER_STRINGS } from "../../birds/web/static/answers-i18n.js";
import { state, t } from "../../birds/web/static/core.js";
import {
  GREEN,
  ariaOf,
  cleanFigures,
  figureChips,
  figureCounts,
  figureGroups,
  flat,
  locate,
  omittedOf,
  underlined,
  whereOf,
} from "../../birds/web/static/figures-data.js";

state.prefs.lang = "fr";

const REPORT = {
  v: 1,
  total: 5,
  items: [
    { raw: "357,60 €", start: 10, end: 18, kind: "amount", status: "found", origin: "calc", label: "Calculatrice Bird",
      tool: "calc", line: "Total : 357,60" },
    { raw: "12,5 %", start: 30, end: 36, kind: "percent", status: "computed", origin: "table", label: "ventes.xlsx",
      formula: "(1 125 − 1 000) / 1 000 = 12,5 %" },
    { raw: "45 €", start: 50, end: 54, kind: "amount", status: "unverified" },
    { raw: "14 juillet 1789", start: 60, end: 75, kind: "date", status: "known" },
    { raw: "3 412 €", start: 80, end: 87, kind: "amount", status: "found", origin: "file", label: "devis.pdf", page: 2,
      source: { label: "DVF — DGFiP", url: "https://www.data.gouv.fr/" }, license: { label: "Licence Ouverte 2.0" } },
  ],
};

test("the report is cleaned field by field: bad statuses, empty figures and stray fields are dropped", () => {
  const fig = cleanFigures({
    items: [
      ...REPORT.items,
      { raw: "9", status: "verified" },
      { raw: " ", status: "found" },
      { raw: "<b>1</b>", status: "found", origin: "evil", source: { label: "" }, page: -3, onclick: "x" },
    ],
  });
  assert.equal(fig.items.length, 6);
  const last = fig.items.at(-1);
  assert.equal(last.origin, "");
  assert.equal(last.source, null);
  assert.equal(last.page, null);
  assert.equal("onclick" in last, false);
  assert.equal(fig.items[4].page, 2);
  assert.deepEqual(fig.items[4].source, { label: "DVF — DGFiP", url: "https://www.data.gouv.fr/" });
  assert.equal(cleanFigures(null), null);
  assert.equal(cleanFigures({ items: "x" }), null);
  // only known dates: nothing checked, no card
  assert.equal(cleanFigures({ items: [{ raw: "1789", status: "known" }] }), null);
});

test("green only for a figure Bird found or computed; never for a figure not verified or a known date", () => {
  assert.deepEqual([...GREEN].sort(), ["computed", "found"]);
  assert.equal(GREEN.has("unverified"), false);
  assert.equal(GREEN.has("known"), false);
});

test("the badge counts found and computed figures among those checked (a known date is not counted)", () => {
  const c = figureCounts(cleanFigures(REPORT));
  assert.deepEqual(c, { found: 2, computed: 1, known: 1, unverified: 1, ok: 3, n: 4 });
  assert.equal(t("fig.badge", { n: 4 }), "chiffres retrouvés");
  assert.equal(t("fig.badge", { n: 1 }), "chiffre retrouvé");
  assert.equal(t("fig.count.unverified", { n: 2 }), "non vérifiés");
});

test("the card shows the figures to look at first: not verified, computed, found, known", () => {
  const groups = figureGroups(cleanFigures(REPORT)).map(([s, l]) => [s, l.length]);
  assert.deepEqual(groups, [["unverified", 1], ["computed", 1], ["found", 2], ["known", 1]]);
});

test("each figure is placed in the painted answer, whatever the spaces, in order, never inside a longer number", () => {
  const text = "Total : 357,60 €. Hausse de 12,5 % ; livraison 45 € ; 2 412 et 412 €.";
  const items = [{ raw: "357,60 €" }, { raw: "12,5 %" }, { raw: "45 €" }, { raw: "412 €" }];
  const spots = locate(text, items);
  assert.deepEqual(spots.map((s) => text.slice(s.start, s.end)), ["357,60 €", "12,5 %", "45 €", "412 €"]);
  // the last « 412 € » is the one after « et », not the end of « 2 412 »
  assert.equal(spots[3].start, text.lastIndexOf("412 €"));
  // a figure the typesetting removed is skipped; the next ones are still placed
  const two = locate("Le prix est de 10 € puis 20 €.", [{ raw: "15 €" }, { raw: "20 €" }]);
  assert.equal(two.length, 1);
  assert.equal(two[0].i, 1);
});

test("a figure is placed on the occurrence the server read, not on the same digits in a reference before it", () => {
  // review of 04/12/2026: « l'article 1500 » is skipped by the server, the « 1500 » of the rent is the claim
  const source = "Voir l'[article 1500](https://ex.fr/1500) du code, puis l'article 1500 bis. Le loyer est de 1500 et la caution 800 €.";
  // the painted text, as markFigures reads it: a link's words are never marked, so they are not in it
  const text = flat("Voir l'\n du code, puis l'article 1500 bis. Le loyer est de 1500 et la caution 800 €.");
  const at = source.lastIndexOf("1500");
  const spots = locate(text, [{ raw: "1500", start: at }, { raw: "800 €", start: source.indexOf("800") }], source);
  assert.equal(spots[0].start, text.lastIndexOf("1500"));
  assert.equal(text.slice(spots[1].start, spots[1].end), "800 €");
  // without the source (an older stored report), the first free occurrence, as before
  assert.equal(locate(text, [{ raw: "1500" }])[0].start, text.indexOf("1500"));
});

test("years Bird found are listed but not underlined; a cut list says how many figures it left out", () => {
  assert.equal(underlined({ kind: "year", status: "found" }), false);
  assert.equal(underlined({ kind: "year", status: "known" }), false);
  assert.equal(underlined({ kind: "year", status: "unverified" }), true);
  assert.equal(underlined({ kind: "amount", status: "found" }), true);
  const fig = cleanFigures({ ...REPORT, omitted: 40, items: [{ ...REPORT.items[2], note: "arith", end: 54 }] });
  assert.equal(omittedOf(fig), 40);
  assert.equal(fig.items[0].note, "arith");
  assert.equal(fig.items[0].end, 54);
  assert.equal(omittedOf(cleanFigures({ ...REPORT, omitted: "x" })), 0);
  assert.equal(t("fig.omitted", { n: 40 }), "+ 40 autres chiffres non listés (réponse longue).");
});

test("the origin in words and what a screen reader hears", () => {
  const fig = cleanFigures(REPORT);
  assert.equal(whereOf(fig.items[4], t), "devis.pdf · page 2");
  assert.equal(ariaOf(fig.items[0], t), "357,60 € : Retrouvé dans les résultats, Calculatrice Bird");
  assert.equal(ariaOf(fig.items[2], t), "45 € : Non vérifié, —");
});

test("figures not verified bring three next steps that name them; a fully backed answer brings none", () => {
  const chips = figureChips(cleanFigures(REPORT), t);
  assert.deepEqual(chips.map((c) => c.kind), ["source", "compute", "drop"]);
  assert.ok(chips.every((c) => c.prompt.includes("45 €")));
  const backed = cleanFigures({ items: REPORT.items.filter((i) => i.status !== "unverified") });
  assert.deepEqual(figureChips(backed, t), []);
});

test("FR/EN parity of the figure strings, and English reads as English", () => {
  const fr = Object.keys(ANSWER_STRINGS.fr).filter((k) => k.startsWith("fig."));
  const en = Object.keys(ANSWER_STRINGS.en).filter((k) => k.startsWith("fig."));
  assert.ok(fr.length >= 30);
  assert.deepEqual(fr.sort(), en.sort());
  state.prefs.lang = "en";
  try {
    assert.equal(t("fig.badge", { n: 12 }), "figures found");
    assert.equal(t("fig.title"), "Checks done");
  } finally {
    state.prefs.lang = "fr";
  }
});
