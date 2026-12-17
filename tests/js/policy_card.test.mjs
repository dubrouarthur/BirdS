// Unit tests of the card of a declined request (policy-card.js, birds/web/policy_turn.py): the shape check, the card
// in both languages under the tiny DOM, « L'équipe Bird a été prévenue » only when the server confirmed it, the grave
// and help lines, the usage-policy link (same-origin only), and the strings in both languages.
// Run: node --test tests/js/policy_card.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { h, icon, state, t } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const { CATEGORIES, cleanPolicy, policyCard, usageAnchor } = await import("../../birds/web/static/policy-card.js");

const TERMS = { fr: "/a-propos/conditions", en: "/a-propos/en/terms" };
const draw = (p, lang = "fr", terms = TERMS[lang]) => {
  state.prefs.lang = lang;
  return policyCard(p, { h, icon, t, terms, lang });
};
const lines = (el) => el.querySelectorAll("p").map((p) => p.textContent);
const KEYS = ["policy.title", "policy.body", "policy.reported", "policy.severe", "policy.help.minors", "policy.link"];

test("only the server's categories are drawn; reported only when it is exactly true", () => {
  for (const bad of [null, undefined, "attack", 3, [], {}, { category: "none" }, { category: "<img src=x>" }])
    assert.equal(cleanPolicy(bad), null);
  assert.deepEqual(cleanPolicy({ category: "attack", reported: "yes" }), { category: "attack", severity: "notice", reported: false });
  assert.deepEqual(cleanPolicy({ category: "attack", reported: true, severity: "grave" }), {
    category: "attack", severity: "notice", reported: true,
  });
  assert.deepEqual(cleanPolicy({ category: "severe_weapons", reported: 1 }), { category: "severe_weapons", severity: "grave", reported: false });
  assert.deepEqual(CATEGORIES, ["attack", "child_exploitation", "severe_weapons"]);
  assert.equal(draw({ category: "none", reported: true }), null);
});

test("an attack, recorded: what happened, « prévenue », the policy link; no grave line", () => {
  const card = draw({ category: "attack", severity: "notice", reported: true });
  assert.equal(card.getAttribute("role"), "status");
  assert.equal(card.getAttribute("data-policy"), "attack");
  assert.match(card.className, /\bnotice-policy\b/);
  assert.doesNotMatch(card.className, /is-grave/);
  assert.equal(card.querySelector("strong").textContent, "Demande refusée");
  const said = lines(card);
  assert.ok(said.includes("Cette demande va contre la politique d'utilisation de Bird."), said);
  assert.ok(said.includes("L'équipe Bird a été prévenue de cette tentative."), said);
  assert.equal(card.querySelectorAll(".policy-severe").length, 0);
  assert.equal(card.querySelectorAll(".policy-help").length, 0);
  const a = card.querySelector("a");
  assert.equal(a.getAttribute("href"), "/a-propos/conditions#usage");
  assert.equal(a.getAttribute("target"), "_blank");
  assert.equal(a.getAttribute("rel"), "noopener");
  assert.equal(a.textContent, "Politique d'utilisation");
});

test("not recorded (store and mail down, Bird local): never « prévenue »", () => {
  for (const reported of [false, undefined, "true", 1]) {
    const card = draw({ category: "attack", reported });
    assert.ok(!card.textContent.includes("prévenue"), card.textContent);
    assert.equal(card.querySelectorAll(".policy-reported").length, 0);
  }
});

test("the child-safety category: the no-exception line and the help line", () => {
  const card = draw({ category: "child_exploitation", reported: true });
  assert.match(card.className, /\bis-grave\b/);
  assert.equal(card.querySelectorAll(".policy-severe").length, 1);
  // French typography: t() puts a narrow no-break space before the colon
  assert.equal(card.querySelector(".policy-help").textContent.replace(/[\u00a0\u202f]/g, " "), "Enfance en danger : 119.");
  assert.ok(lines(card).includes("Ce type de contenu est interdit sans exception et peut être signalé aux autorités."));
  const weapons = draw({ category: "severe_weapons", reported: false });
  assert.equal(weapons.querySelectorAll(".policy-severe").length, 1);
  assert.equal(weapons.querySelectorAll(".policy-help").length, 0, "the help line is for the child-safety case only");
});

test("in English: the same card, the English terms page and its anchor", () => {
  const card = draw({ category: "child_exploitation", reported: true }, "en");
  assert.equal(card.querySelector("strong").textContent, "Request declined");
  const said = lines(card);
  assert.ok(said.includes("This request goes against Bird's usage policy."), said);
  assert.ok(said.includes("The Bird team has been notified of this attempt."), said);
  assert.ok(said.includes("Children in danger, in France: call 119."), said);
  assert.equal(card.querySelector("a").getAttribute("href"), "/a-propos/en/terms#use");
  state.prefs.lang = "fr";
});

test("the link is same-origin only; without the site, no link", () => {
  assert.equal(usageAnchor("/a-propos/conditions", "fr"), "/a-propos/conditions#usage");
  assert.equal(usageAnchor("/a-propos/en/terms", "en"), "/a-propos/en/terms#use");
  for (const bad of [null, "", "//evil.example/terms", "https://evil.example/terms", "javascript:alert(1)"])
    assert.equal(usageAnchor(bad, "fr"), null);
  const card = draw({ category: "attack", reported: true }, "fr", null);
  assert.equal(card.querySelectorAll("a").length, 0);
});

test("the card's strings exist in both languages, and nothing else is drawn from the server's object", () => {
  for (const key of KEYS) {
    assert.ok(STRINGS.fr[key], `fr ${key}`);
    assert.ok(STRINGS.en[key], `en ${key}`);
    assert.notEqual(STRINGS.fr[key], STRINGS.en[key], key);
  }
  const card = draw({ category: "attack", reported: true, message: "<b>injected</b>", why: "x" });
  assert.ok(!card.textContent.includes("injected"));
});

test("the terms' change is said once, before it applies, and dated like the terms pages", async () => {
  const { TERMS_AT, termsNews, usageHash } = await import("../../birds/web/static/account-data.js");
  const { readFileSync } = await import("node:fs");
  // a returning visitor hears it once; a first visit accepts the terms as they are with « Démarrer »
  assert.equal(termsNews(null, true), "say");
  assert.equal(termsNews("2026-12-15", true), "say");
  assert.equal(termsNews(null, false), "mark");
  assert.equal(termsNews(TERMS_AT, true), null);
  assert.equal(termsNews(TERMS_AT, false), null);
  assert.equal(usageHash("fr"), "#usage");
  assert.equal(usageHash("en"), "#use");
  assert.equal(usageHash("de"), "#usage");
  // the date the app announces is the one the two terms pages are in force from, and their anchors exist
  for (const [page, anchor] of [["site/conditions.html", "usage"], ["site/en/terms.html", "use"]]) {
    const html = readFileSync(new URL(`../../${page}`, import.meta.url), "utf8");
    assert.ok(html.includes(`<p class="dated">`) && html.match(/<p class="dated">[^<]*<time datetime="([\d-]+)">/)[1] === TERMS_AT, page);
    assert.ok(html.includes(`id="${anchor}"`), page);
  }
  const [y, m, d] = TERMS_AT.split("-").map(Number);
  assert.ok(STRINGS.fr["terms.news"].includes(`${d} décembre ${y}`) && m === 12);
  assert.ok(STRINGS.en["terms.news"].includes(`${d} December ${y}`));
  assert.ok(STRINGS.fr["terms.news.read"] && STRINGS.en["terms.news.read"]);
});
