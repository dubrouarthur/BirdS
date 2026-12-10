// Mode Réflexion, pure part (reflexion-data.js) and its strings (reflexion-i18n.js). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as R from "../../birds/web/static/reflexion-data.js";
import { REFLEXION_STRINGS } from "../../birds/web/static/reflexion-i18n.js";

test("five birds and Auto, each with its own drawing", () => {
  assert.deepEqual(R.LEVELS, ["colibri", "hirondelle", "faucon", "chouette", "albatros"]);
  assert.deepEqual(R.CHOICES, ["auto", ...R.LEVELS]);
  const drawn = new Set();
  for (const k of R.CHOICES) {
    assert.ok(/<path/.test(R.BIRDS[k]), k);
    assert.ok(!/<script|on\w+=|href/i.test(R.BIRDS[k]), k); // constants, no script or link
    drawn.add(R.BIRDS[k]);
  }
  assert.equal(drawn.size, 6);
});

test("choices are normalised and only the hummingbird skips reasoning", () => {
  assert.equal(R.normalizeChoice("faucon"), "faucon");
  assert.equal(R.normalizeChoice("x"), "auto");
  assert.equal(R.normalizeChoice(undefined), "auto");
  assert.equal(R.thinks("colibri"), false);
  for (const k of ["auto", "hirondelle", "faucon", "chouette", "albatros"]) assert.equal(R.thinks(k), true, k);
});

test("facts say only what the server checked", () => {
  assert.deepEqual(R.flightFacts(null), []);
  assert.deepEqual(R.flightFacts({ level: "nope" }), []);
  assert.deepEqual(R.flightFacts({ level: "colibri", checks: {} }).map((f) => f.key), ["rf.fact.instant"]);
  const ok = R.flightFacts({ level: "faucon", checks: { calcs: 3, calc_wrong: 0, points: 2, missing: 0 } });
  assert.deepEqual(ok.map((f) => f.key), ["rf.fact.calc.ok.n", "rf.fact.points.ok"]);
  const fixed = R.flightFacts({ level: "faucon", corrected: true, calc_fixed: true, checks: { calcs: 2, calc_wrong: 0 } });
  assert.equal(fixed[0].key, "rf.fact.calc.fixed");
  // only a missing point was sent back: the calculations were right all along, the point is the fix
  const point = R.flightFacts({ level: "faucon", corrected: true, calc_fixed: false, points_fixed: true,
    checks: { calcs: 2, calc_wrong: 0, points: 2, missing: 0 } });
  assert.deepEqual(point.map((f) => f.key), ["rf.fact.calc.ok.n", "rf.fact.points.fixed"]);
  const legacy = R.flightFacts({ level: "faucon", corrected: true, checks: { calcs: 1, calc_wrong: 0 } });
  assert.equal(legacy[0].key, "rf.fact.calc.ok.1");  // no flag: never claims a fix
  const warn = R.flightFacts({ level: "chouette", checks: { calcs: 2, calc_wrong: 1, points: 3, missing: 1 }, reviewed: true, cut: "repetition" });
  // a calculation is recomputed (a real error); a « missing » point is word overlap only: no warning about it
  assert.deepEqual(warn.map((f) => f.key), ["rf.fact.calc.wrong", "rf.fact.review.ok", "rf.fact.cut.loop"]);
  assert.equal(R.flightFacts({ level: "hirondelle", checks: {}, cut: "think_budget" })[0].key, "rf.fact.cut.budget");
});

test("meta names the level and who chose it", () => {
  assert.deepEqual(R.flightMetaKeys({ level: "faucon", auto: true }), ["rf.level.faucon.label", "rf.by.bird"]);
  assert.deepEqual(R.flightMetaKeys({ level: "faucon", auto: false }), ["rf.level.faucon.label", "rf.by.you"]);
  assert.deepEqual(R.flightMetaKeys({ level: "albatros", source: "crew" }), ["rf.level.albatros.label", "rf.by.crew"]);
  assert.deepEqual(R.flightMetaKeys({ level: "faucon", auto: true, source: "demo" }), ["rf.level.faucon.label"]); // the demo is said once (TURN-15)
});

test("every string in French and English, every key used exists", () => {
  const fr = Object.keys(REFLEXION_STRINGS.fr).sort();
  assert.deepEqual(Object.keys(REFLEXION_STRINGS.en).sort(), fr);
  for (const k of R.CHOICES) for (const s of ["", ".label", ".hint"]) assert.ok(fr.includes(`rf.level.${k}${s}`), k + s);
  const rf = { level: "chouette", corrected: true, calc_fixed: true, points_fixed: true, reviewed: true, review_changed: true, cut: "think_budget",
    checks: { calcs: 1, calc_wrong: 1, points: 2, missing: 1 } };
  for (const f of [...R.flightFacts(rf), ...R.flightFacts({ ...rf, checks: { calcs: 1 }, corrected: false })])
    assert.ok(fr.includes(f.key) || fr.includes(`${f.key}.other`), f.key); // a counted string: its plural forms
  for (const k of ["rf.by.bird", "rf.by.you", "rf.by.crew", "rf.flight", "rf.flying", "rf.fact.points.fixed"]) assert.ok(fr.includes(k), k);
  assert.equal(REFLEXION_STRINGS.fr["rf.flight"], "Bird a pris son vol en {bird}");
  // English takes the article with the name: « as an Owl », never « as a Owl »
  for (const k of R.LEVELS) {
    const as = REFLEXION_STRINGS.en[`rf.level.${k}.as`];
    assert.equal(as, `${/^[AEIOU]/.test(REFLEXION_STRINGS.en[`rf.level.${k}`]) ? "an" : "a"} ${REFLEXION_STRINGS.en[`rf.level.${k}`]}`, k);
    assert.equal(REFLEXION_STRINGS.fr[`rf.level.${k}.as`], REFLEXION_STRINGS.fr[`rf.level.${k}`], k);
  }
  assert.equal(REFLEXION_STRINGS.en["rf.flight"], "Bird took flight as {bird}");
});

test("the flight header only when it says something: a quick answer Bird chose keeps its level in the receipt", () => {
  // a haiku: quick, chosen by Bird, nothing checked -> no header
  assert.equal(R.flightShown({ level: "hirondelle", auto: true, checks: {} }), false);
  assert.equal(R.flightShown({ level: "hirondelle", auto: true, source: "demo", checks: {} }), false);
  assert.equal(R.flightShown({ level: "colibri", auto: false }), false);
  assert.equal(R.flightShown(null), false);
  // the person chose the level, the turn reasoned, the agent team ran, or Bird checked something -> the header
  assert.equal(R.flightShown({ level: "hirondelle", auto: false, checks: {} }), true);
  assert.equal(R.flightShown({ level: "faucon", auto: true, checks: {} }), true);
  assert.equal(R.flightShown({ level: "hirondelle", source: "crew", checks: {} }), true);
  assert.equal(R.flightShown({ level: "hirondelle", auto: true, checks: { calcs: 1 } }), true);
  for (const lang of ["fr", "en"]) assert.match(REFLEXION_STRINGS[lang]["rf.receipt.tip"], /\{bird\}.*\{hint\}/);
});

test("the receipt's level tag says who chose it, like the header (review of the onboarding pass)", () => {
  // a Colibri the person picked has no header: its tooltip must not say « choisi par Bird »
  assert.deepEqual(R.flightTagKeys({ level: "colibri", auto: false, source: "user" }), {
    label: "rf.level.colibri.label",
    bird: "rf.level.colibri",
    who: "rf.by.you",
    hint: "rf.level.colibri.hint",
  });
  assert.equal(R.flightTagKeys({ level: "hirondelle", auto: true, source: "model", checks: {} }).who, "rf.by.bird");
  assert.equal(R.flightTagKeys({ level: "hirondelle", auto: true, source: "demo", checks: {} }).who, null); // said once
  assert.equal(R.flightTagKeys({ level: "faucon", auto: true, checks: {} }), null); // its header says it
  assert.equal(R.flightTagKeys(null), null);
  for (const lang of ["fr", "en"]) {
    assert.match(REFLEXION_STRINGS[lang]["rf.receipt.tip"], /\{bird\}.*\{who\}.*\{hint\}/);
    assert.match(REFLEXION_STRINGS[lang]["rf.receipt.tip.plain"], /\{bird\}.*\{hint\}/);
    assert.doesNotMatch(REFLEXION_STRINGS[lang]["rf.receipt.tip.plain"], /Bird (chose|choisi)|choisi par/);
  }
});
