// Unit tests of the « Vérifiée » card of the code canvas (pagecheck.js): strings in both languages, the three states
// (verified, issues, unverified with its reason said plainly), the rows in words with a screen-reader label, the
// errors with file and line, the fix rounds, the source, and a hostile message from the page shown as text only.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { STRINGS } = await import("../../birds/web/static/i18n.js");
const pc = await import("../../birds/web/static/pagecheck.js");
// French typography puts a non-breaking space before « : »: the tests read it as a plain space
const sp = (x) => (typeof x === "string" ? x.replace(/[\u00a0\u202f]/g, " ") : x);
const deep = (x) => JSON.parse(sp(JSON.stringify(x)));
const pageCheckView = (w) => deep(pc.pageCheckView(w));
const pageCheckText = (w) => sp(pc.pageCheckText(w));
const renderPageCheck = pc.renderPageCheck;

// the cards as birds/canvas/pagecheck.py PageCheck.card() builds them
const VERIFIED = {
  type: "pagecheck", v: 1, lang: "fr", status: "verified", rendered: true, errors: 0, fits_360: true, overflow_360: 0,
  csp: 0, clicks: 3, click_errors: 0, timed_out: false, widths: [360, 1280], rounds: 1, fixed: 2, seconds: 3.4, items: [],
};
const ISSUES = {
  ...VERIFIED, status: "issues", errors: 2, fits_360: false, overflow_360: 548, csp: 1, rounds: 2, fixed: 0,
  items: [
    { text: "ReferenceError: boom is not defined", file: "app.js", line: 2 },
    { text: "<img src=x onerror=alert(1)>", file: "click.js", line: 1 },
  ],
};

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const keys = (lang) => Object.keys(STRINGS[lang]).filter((k) => k.startsWith("pc."));
  assert.deepEqual(keys("fr").sort(), keys("en").sort());
  assert.ok(keys("fr").length >= 25);
  for (const k of keys("fr")) {
    assert.ok(STRINGS.fr[k] && STRINGS.en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(STRINGS.fr[k]), vars(STRINGS.en[k]), k);
  }
  assert.ok(STRINGS.fr["tool.check_page"] && STRINGS.en["tool.check_page"]);
});

test("a verified page: every row passed, the fix rounds told, the source measured", () => {
  state.prefs.lang = "fr";
  const v = pageCheckView(VERIFIED);
  assert.equal(v.title, "Page vérifiée");
  assert.deepEqual(v.rows.map((r) => r.ok), [true, true, true]);
  assert.equal(v.rows[0].text, "S'affiche à 360 et 1280 px");
  assert.equal(v.rows[1].text, "0 erreur JavaScript, au chargement et après 3 clic(s)");
  assert.equal(v.rows[2].text, "Tient sur un écran de 360 px");
  assert.deepEqual(v.notes, ["Corrigée automatiquement : 2 problème(s) réglé(s) en 1 passage(s)"]);
  assert.match(v.source, /Chromium.*sans réseau · 3,4 s/);
  const el = renderPageCheck(VERIFIED);
  assert.ok(el.className.includes("mod-pagecheck") && el.className.includes("pc-verified"));
  assert.equal(sp(el.getAttribute("aria-label")), "Page vérifiée");
  assert.equal(el.querySelectorAll(".pc-row").filter((r) => r.className.includes("is-ok")).length, 3);
  assert.equal(sp(el.querySelectorAll(".sr-only")[0].textContent), "Réussi : "); // not said by colour alone
  assert.equal(el.querySelector(".pc-errors"), null);
});

test("problems: what is wrong, where, and the page's own message as text only", () => {
  state.prefs.lang = "fr";
  const el = renderPageCheck(ISSUES);
  assert.ok(el.className.includes("pc-issues"));
  assert.equal(sp(el.querySelector("h3").textContent), "Page vérifiée : points à revoir");
  const ko = el.querySelectorAll(".pc-row").filter((r) => r.className.includes("is-ko")).map((r) => sp(r.textContent));
  assert.deepEqual(ko, ["À revoir : 2 erreur(s) JavaScript", "À revoir : Dépasse de 548 px sur un écran de 360 px"]);
  const items = el.querySelector(".pc-errors").children;
  assert.equal(items.length, 2);
  assert.equal(sp(items[0].querySelector(".pc-where").textContent), "app.js, ligne 2");
  assert.equal(items[1].querySelector(".pc-msg").textContent, "<img src=x onerror=alert(1)>");
  assert.equal(el.querySelectorAll("img").length, 0); // never parsed as markup
  const notes = el.querySelectorAll(".pc-note").map((n) => sp(n.textContent));
  assert.deepEqual(notes, [
    "1 ressource(s) en ligne non chargée(s) : l'aperçu n'a pas de réseau",
    "2 correction(s) automatique(s) tentée(s)",
  ]);
  for (const n of el._all()) assert.equal(n.getAttribute?.("style") ?? null, null); // strict CSP: no style attribute
});

test("not verified: said plainly, with the reason, never a green tick", () => {
  state.prefs.lang = "fr";
  for (const reason of ["runner_off", "runner_down", "no_browser", "busy", "quota", "time", "failed"]) {
    const el = renderPageCheck({ type: "pagecheck", v: 1, status: "unverified", reason });
    assert.equal(sp(el.querySelector("h3").textContent), "Page non vérifiée");
    assert.equal(el.querySelectorAll(".pc-row").length, 0);
    const notes = el.querySelectorAll(".pc-note").map((n) => sp(n.textContent));
    assert.equal(notes.length, 2, reason);
    assert.match(notes[1], /console/);
    assert.equal(el.querySelector(".widget-source"), null); // nothing was measured
  }
  const odd = pageCheckView({ status: "made-up", reason: "<b>x</b>" });
  assert.equal(odd.status, "unverified");
  assert.match(odd.notes[0], /n'a pas répondu/);
});

test("English and plain text", () => {
  state.prefs.lang = "en";
  const text = pageCheckText(ISSUES);
  assert.match(text, /^Page verified: points to review/);
  assert.match(text, /✗ 2 JavaScript error\(s\)/);
  assert.match(text, /- app\.js, line 2 : ReferenceError/);
  assert.match(text, /without network · 3\.4 s$/);
  assert.match(pageCheckText({ status: "unverified", reason: "no_browser" }), /has no browser yet/);
  state.prefs.lang = "fr";
});

test("the card is a harness module", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../birds/web/static/modules.js", import.meta.url), "utf8"));
  assert.match(src, /pagecheck: renderPageCheck/);
});

test("a visual defect fixed after the look at the screenshot: one passed row, a count only, both languages", () => {
  state.prefs.lang = "fr";
  const w = { ...VERIFIED, look: { fixed: 1, widths: [360, 1280] } };
  const v = pageCheckView(w);
  assert.equal(v.rows.length, 4);
  assert.deepEqual(v.rows[3], {
    ok: true,
    text: "Aspect corrigé : 1 défaut(s) visuel(s) repéré(s) sur la capture du navigateur (360 et 1280 px), absent(s) de la dernière",
  });
  // the round fixed the look only: the row says it, no « tried » note beside it; with facts fixed too, both
  assert.deepEqual(pageCheckView({ ...w, fixed: 0 }).notes, []);
  assert.deepEqual(v.notes, ["Corrigée automatiquement : 2 problème(s) réglé(s) en 1 passage(s)"]);
  const el = renderPageCheck(w);
  assert.equal(el.querySelectorAll(".pc-row").filter((r) => r.className.includes("is-ok")).length, 4);
  state.prefs.lang = "en";
  assert.match(pageCheckText(w), /✓ Look fixed: 1 visual defect\(s\) spotted on the browser's screenshot \(360 and 1280 px\), gone from the last one/);
  state.prefs.lang = "fr";
  // no kept fix round, nothing fixed, or a malformed field: no row (the card never claims what no kept round did)
  for (const bad of [{ ...w, rounds: 0 }, { ...w, look: { fixed: 0 } }, { ...w, look: "<b>1</b>" }, { ...w, look: null }])
    assert.equal(pageCheckView(bad).rows.length, 3);
});
