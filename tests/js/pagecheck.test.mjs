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
const work = await import("../../birds/web/static/work-data.js");
// French typography puts a non-breaking space before « : »: the tests read it as a plain space
const sp = (x) => (typeof x === "string" ? x.replace(/[\u00a0\u202f]/g, " ") : x);
const deep = (x) => JSON.parse(sp(JSON.stringify(x)));
const pageCheckView = (w) => deep(pc.pageCheckView(w));
const pageCheckText = (w) => sp(pc.pageCheckText(w));
const renderPageCheck = pc.renderPageCheck;

// the cards as birds/canvas/pagecheck.py PageCheck.card() builds them
const VERIFIED = {
  type: "pagecheck", v: 1, lang: "fr", status: "verified", rendered: true, errors: 0, fits_360: true, overflow_360: 0,
  csp: 0, clicks: 5, clicked: 3, click_errors: 0, timed_out: false, widths: [360, 1280], rounds: 1, fixed: 2, seconds: 3.4, items: [],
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

test("an incomplete file never earns a green badge, even after a clean render", () => {
  const receipt = { ...VERIFIED, source_incomplete: true };
  const step = { tool: "check_page", status: "done", info: { pagecheck: receipt } };
  assert.equal(work.endState({ steps: [step] }).check, "incomplete");
  assert.equal(work.browserVerdict({ ...ISSUES, source_incomplete: true }), "issues");
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    const view = pageCheckView(receipt);
    assert.equal(view.status, "issues");
    assert.equal(view.title, lang === "fr" ? "Code incomplet" : "Incomplete code");
    assert.ok(view.rows.every(r => r.ok));
    assert.ok(!renderPageCheck(receipt).className.includes("pc-verified"));
  }
  state.prefs.lang = "fr";
});

test("measured contrast is a bounded ratio with viewport and coordinates, independent of vision", () => {
  const issue = { kind: "contrast", width: 360, tag: "h2", ratio: 2.37, x: -7, y: 120 };
  const measure = change => ({ ...VERIFIED, review_state: "skipped", layout: [{ ...issue, ...change }] });
  for (const [lang, text] of [["fr", "Contraste insuffisant · 360 px · h2 · 2,37:1"], ["en", "Low contrast · 360 px · h2 · 2.37:1"]]) {
    state.prefs.lang = lang;
    assert.equal(work.browserVerdict(measure()), "issues");
    assert.equal(pageCheckView(measure()).status, "issues");
    assert.deepEqual(pageCheckView(measure()).rows.at(-1), { ok: false, text: text + " (x -7, y 120)" });
    assert.ok(pageCheckText(measure()).includes(text));
    for (const ratio of [1, 4.49]) assert.equal(pageCheckView(measure({ ratio })).rows.at(-1).ok, false);
    for (const change of [{ ratio: "2" }, { ratio: 0 }, { ratio: 4.5 }, { ratio: Infinity }, { ratio: NaN },
      { ratio: undefined, px: 4 }, { x: 1.5 }, { y: 100001 }, { width: 800 }, { tag: "<img>" }, { tag: ["p"] }])
      assert.ok(pageCheckView(measure(change)).rows.every(r => r.ok));
  }
  state.prefs.lang = "fr";
});

test("successful browser checks without visual review retain a neutral receipt", async () => {
  const { workEnd, rowParts } = await import("../../birds/web/static/work-view.js");
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    for (const review_state of ["unavailable", "skipped"]) {
      const card = { ...VERIFIED, review_state, scenarios: { total: 2, passed: 2, pending: 0 } };
      const turn = { steps: [{ tool: "check_page", status: "done", info: { pagecheck: card } }] };
      assert.equal(work.pageStatus(turn.steps[0]), "browser");
      assert.equal(work.endState(turn).check, "browser");
      assert.equal(work.workSummary(turn)[0].key, "wk.end.browser");
      assert.equal(rowParts(work.workRows(turn.steps)[0]).good, false);
      const end = workEnd(turn);
      assert.equal(end.querySelector(".is-good"), null);
      assert.match(end.textContent, lang === "fr" ? /Tests navigateur réussis.*Sans analyse visuelle/ : /Browser tests passed.*No visual review/);
      assert.equal(pageCheckView(card).status, "browser");
      assert.ok(!renderPageCheck(card).className.includes("pc-verified"));
      assert.match(pageCheckText(card), lang === "fr" ? /Tests navigateur réussis.*2\/2.*(indisponible|non analysées)/s :
        /Browser tests passed.*2\/2.*(unavailable|not reviewed)/s);
      assert.equal(work.browserVerdict({ ...card, errors: 1 }), "issues");
      assert.equal(work.browserVerdict({ ...card, source_incomplete: true }), "incomplete");
      assert.equal(work.browserVerdict({ ...card, timed_out: true }), "incomplete");
      assert.equal(work.browserVerdict({ ...card, scenarios: null, render_only: true }), "display");
      assert.equal(work.browserVerdict({ ...card, review_state: "complete" }), "verified");
    }
  }
  state.prefs.lang = "fr";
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

test("partial or stale receipts never invent widths, successful clicks or timeout causes", () => {
  state.prefs.lang = "fr";
  for (const widths of [undefined, [], [360], [1280], [360, 360, 800]]) {
    const card = { ...VERIFIED, widths };
    assert.equal(pageCheckView(card).status, "issues");
    assert.match(pageCheckText(card), /^Vérification incomplète\n✗ Mesure manquante/);
    assert.doesNotMatch(pageCheckText(card), /S'affiche|0 erreur|clic/);
  }
  assert.doesNotMatch(pageCheckText({ ...VERIFIED, clicked: undefined }), /clic/);
  assert.doesNotMatch(pageCheckText({ ...VERIFIED, clicked: 0 }), /clic/);
  const late = { ...VERIFIED, timed_out: true };
  assert.match(pageCheckText(late), /délai/);
  assert.doesNotMatch(pageCheckText(late), /boucle|chargement/);
  state.prefs.lang = "en";
  assert.match(pageCheckText(late), /^Incomplete check\n✗ The browser check timed out/);
  assert.match(pageCheckText({ ...VERIFIED, overflow_1280: 23 }), /✗ 23 px too wide on a 1280 px screen/);
  state.prefs.lang = "fr";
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

test("the screenshots the model looked at, as a note in words; anything else in « looked » is ignored", () => {
  state.prefs.lang = "fr";
  const w = { ...VERIFIED, rounds: 0, fixed: 0, looked: ["360", "360-dark", "1280", "<b>x</b>", "99999-dark"] };
  assert.deepEqual(pageCheckView(w).notes, ["Relue en image par Bird : 360 px, 360 px en mode sombre, 1280 px"]);
  assert.deepEqual(pageCheckView({ ...VERIFIED, rounds: 0, looked: [] }).notes, []);
  const seen = pageCheckView({ ...w, rounds: 1, seen_rounds: 1 }).notes;
  assert.equal(seen[0], "Retouchée après relecture en image : 1 passage(s)");
  assert.equal(pageCheckView({ ...w, rounds: 2, fixed: 1, seen_rounds: 1 }).notes[0],
    "Corrigée automatiquement : 1 problème(s) réglé(s) en 2 passage(s)");
  assert.deepEqual(pageCheckView({ ...VERIFIED, rounds: 0, looked: "360" }).notes, []);
  state.prefs.lang = "en";
  assert.match(pageCheckText(w), /Looked over in screenshots by Bird: 360 px, 360 px in dark mode, 1280 px/);
  assert.ok(STRINGS.fr["tool.look_page"] && STRINGS.en["tool.look_page"]);
  state.prefs.lang = "fr";
});

test("after action is one reviewed image, never evidence of a width, a click or an extra check", () => {
  const looked = ["1280-after", "1280-after", "360-after", "1280-dark-after", ["1280-after"], "1280-<private>"];
  const w = { ...VERIFIED, clicked: 0, widths: [360], looked, previews: [{ width: 1280, phase: "after", jpeg: "private" }] };
  for (const [lang, label] of [["fr", "Après action · 1 280 px"], ["en", "After action · 1,280 px"]]) {
    state.prefs.lang = lang;
    assert.equal(sp(pc.shotLabel("1280-after")), label);
    const v = pageCheckView(w);
    assert.deepEqual(v.looked, ["1280-after"]);
    assert.equal(v.status, "issues");
    assert.deepEqual(v.rows, pageCheckView({ ...w, looked: [], previews: [] }).rows);
    assert.match(v.rows[0].text, /1280 px/);
    const text = pageCheckText(w);
    assert.ok(text.includes(label));
    assert.doesNotMatch(text, /private|click|clic|1280-after/);
    assert.equal(pageCheckView({ ...w, review_state: "unavailable" }).seen, undefined);
  }
  state.prefs.lang = "fr";
});

test("the card is a harness module", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../birds/web/static/modules.js", import.meta.url), "utf8"));
  assert.match(src, /pagecheck: renderPageCheck/);
});

test("visual findings stay separate from Playwright measurements and never include arbitrary model text", () => {
  state.prefs.lang = "fr";
  const review = ["contrast", "overlap", "clipped", "<img>", "contrast"];
  const w = { ...VERIFIED, looked: ["360", "360", "1280-dark", "2000", ["360-dark"]], review, review_state: "complete" };
  const v = pageCheckView(w);
  assert.deepEqual(v.defects, ["Contraste insuffisant", "Chevauchement", "Contenu coupé"]);
  assert.deepEqual(v.looked, ["360", "1280-dark"]);
  assert.deepEqual(v.rows, pageCheckView(VERIFIED).rows);
  assert.ok(!pageCheckText(w).includes("<img>"));
  assert.equal(pageCheckView({ ...w, review: [] }).visual, "Aucun défaut visuel signalé");
  for (const review_state of ["skipped", "unavailable"]) {
    const report = pageCheckText({ ...w, review_state });
    assert.doesNotMatch(report, /Relue en image|Contraste|Aucun défaut/);
    assert.match(report, /indisponible|non analysées/);
  }
  state.prefs.lang = "en";
  assert.match(pageCheckText(w), /Low contrast · Overlap · Clipped content/);
  assert.doesNotMatch(pageCheckText({ ...w, looked: [] }), /Low contrast|No visual issues/);
  state.prefs.lang = "fr";
});

test("page previews accept only bounded local JPEG frames in known viewports, without duplicates", async () => {
  const { captures } = await import("../../birds/web/static/pagecheck-preview.js");
  // A 2 × 2 JPEG screenshot from Chromium.
  const jpeg = "/9j/4AAQSkZJRgABAQAAAQABAAD/4gHYSUNDX1BST0ZJTEUAAQEAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADb/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCAACAAIDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAj/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFAEBAAAAAAAAAAAAAAAAAAAAAP/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/AKpAB//Z";
  const p = { width: 360, scheme: "light", jpeg };
  const dark = { ...p, scheme: "dark" };
  const accepted = captures([p, p, dark, { ...p, width: 1280 }, { ...dark, width: 1280 }]);
  assert.deepEqual(accepted.map(s => s.key), ["360", "360-dark", "1280"]);
  assert.ok(accepted.every(s => s.blob.type === "image/jpeg"));
  const desktop = { ...p, width: 1280 }, after = { ...desktop, phase: "after" };
  assert.deepEqual(captures([p, desktop, after, dark]).map(s => s.key), ["360", "1280", "1280-after", "360-dark"]);
  assert.deepEqual(captures([after, after, desktop]).map(s => s.key), ["1280-after", "1280"]);
  for (const phase of ["before", "load", "after-dark", null, 0, "", ["after"], "<private>"])
    assert.deepEqual(captures([{ ...desktop, phase }]), []);
  assert.deepEqual(captures([{ ...after, width: 360 }, { ...after, scheme: "dark" },
    { ...after, jpeg: "https://example.org/a.jpg" }]), []);
  const wide = Buffer.from(jpeg, "base64");
  const frame = wide.indexOf(Buffer.from([255, 192]));
  assert.ok(frame > 0);
  wide.writeUInt16BE(65000, frame + 7);
  for (const invalid of ["https://example.org/a.jpg", "data:image/jpeg;base64," + jpeg, "/9j/" + "A".repeat(300000),
    Buffer.from("<svg/>").toString("base64"), wide.toString("base64"), jpeg.slice(0, -8), null])
    assert.deepEqual(captures([{ ...p, jpeg: invalid }]), []);
  assert.deepEqual(captures([null, { ...p, scheme: "auto" }, { ...p, width: 375 }]), []);
  assert.deepEqual(captures(p), []);
});

test("failed, pending and rewritten flows cannot masquerade as a verified page", () => {
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    const receipt = scenarios => pageCheckView({ ...VERIFIED, scenarios });
    const pass = { passed: 2, total: 2, pending: 0 };
    assert.equal(receipt(pass).status, "verified");
    assert.equal(receipt({ ...pass, rewritten: 1 }).status, "issues");
    assert.equal(receipt({ ...pass, pending: 1 }).status, "issues");
    const fail = receipt({ ...pass, passed: 1 });
    assert.equal(fail.status, "issues");
    assert.match(fail.rows.at(-1).text, /1\/2/);
    const pending = receipt({ ...pass, passed: 1, pending: 1 });
    assert.equal(pending.status, "issues");
    assert.equal(pending.title, lang === "fr" ? "Vérification incomplète" : "Incomplete check");
    assert.match(pageCheckText({ ...VERIFIED, render_only: true }), lang === "fr" ? /Aucun parcours/ : /No user flows/);
  }
  state.prefs.lang = "fr";
});

test("flow gaps stay separate from rendering and never echo raw tool text", async () => {
  const { pageStatus } = await import("../../birds/web/static/work-data.js");
  const info = { studio:{server:"Projet",project:true,tool:"check_page",view:{kind:"text",text:"Run check_page without arguments."}} };
  assert.equal(pageStatus({status:"done",info}),"unverified");
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    for (const reason of ["timeout","no_results"]) {
      const card = {...VERIFIED, scenarios:{passed:0,total:2,pending:2,reason,omitted:2}};
      const step = {status:"done",info:{...info,pagecheck:card}};
      assert.equal(pageStatus(step),"incomplete");
      assert.equal(pageCheckView(card).status,"issues");
      const text = pageCheckText(card);
      assert.match(text,lang==="fr" ? /2 parcours sans résultat.*sans résultat confirmé.*2 parcours en échec/s : /2 flows without results.*without a confirmed result.*2 previously failed flows/s);
      assert.equal(/Délai dépassé|timed out/.test(text),reason==="timeout");
      assert.doesNotMatch(text,/Run check_page/);
      assert.equal(pageStatus({...step,info:{...info,pagecheck:{...card,errors:1}}}),"issues");
    }
    assert.equal(pageCheckView({...VERIFIED,render_only:true}).status,"issues");
    for (const status of ["error","stopped"])
      assert.equal(pageStatus({status,info:{...info,pagecheck:VERIFIED}}),"unverified");
  }
  state.prefs.lang = "fr";
});

test("the current suite can pass while earlier flows still need an exact replay", () => {
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    const scenarios = { total: 5, passed: 5, pending: 0, rewritten: 2, omitted: 2,
      omitted_names: ["Start", "Pause", "Out of scope"] };
    const card = { ...VERIFIED, status: "issues", scenarios };
    const view = pageCheckView(card);
    assert.equal(work.browserVerdict(card), "incomplete");
    assert.equal(view.title, lang === "fr" ? "Parcours précédents à retester" : "Previous flows need retesting");
    assert.equal(view.status, "issues");
    assert.equal(view.rows.at(-1).ok, true);
    const text = pageCheckText(card);
    assert.match(text, lang === "fr" ? /✓ Ce passage .*5\/5/ : /✓ This run .*5\/5/);
    assert.match(text, lang === "fr" ? /2 parcours en échec.*Start.*Pause/s : /2 previously failed flows.*Start.*Pause/s);
    assert.doesNotMatch(text, /✗|Out of scope|Scénarios modifiés|Scenarios changed/);
    const node = renderPageCheck(card);
    assert.equal(node.querySelector(".is-ko"), null);
    assert.ok(!node.className.includes("pc-verified"));
    assert.equal(node.querySelectorAll(".pc-row").at(-1).querySelector(".sr-only").textContent, STRINGS[lang]["pc.ok"]+" ");
    for (const detail of [{ omitted:1 }, { rewritten:1 }, { rewritten:2 }]) {
      const old = { ...card, scenarios: { ...scenarios, omitted_names:undefined, omitted:0, rewritten:0, ...detail } };
      assert.equal(pageCheckView(old).title, view.title);
      assert.match(pageCheckText(old), /✓ .*5\/5/);
    }
    const failed = { ...card, scenarios: { ...scenarios, passed:4 } };
    assert.equal(work.browserVerdict(failed), "issues");
    assert.match(pageCheckText(failed), /✗ .*4\/5/);
    const broken = { ...card, errors:1 };
    assert.equal(work.browserVerdict(broken), "issues");
    assert.notEqual(pageCheckView(broken).title, view.title);
    assert.match(pageCheckText(broken), /✗ 1 .*JavaScript|✗ 1 JavaScript/);
    const recovered = { ...VERIFIED, scenarios: { total:2, passed:2, pending:0, replayed:true } };
    assert.equal(work.browserVerdict(recovered), "verified");
    assert.match(pageCheckText(recovered), lang === "fr" ? /tests d’origine/ : /original tests/);
    const pending = { ...card, scenarios: { ...scenarios, passed:4, pending:1 } };
    assert.match(pageCheckText(pending), /✓ .*4\/4/);
    assert.match(pageCheckText(pending), lang === "fr" ? /1 parcours sans résultat/ : /1 flow without a result/);
  }
  state.prefs.lang = "fr";
});

test("only bounded, explicit labels for missing checks reach a receipt", () => {
  const scenarios = { total:1, passed:1, pending:0, omitted:7,
    omitted_names:["<svg>", "bad\n✓", "Hide\u202e", "x".repeat(61), "Pause", "Pause", "Seventh"] };
  const card = { ...VERIFIED, scenarios };
  const text = pageCheckText(card);
  assert.equal(text.match(/Pause/g).length, 1);
  assert.doesNotMatch(text, /<svg>|bad|Hide|xxxxx|Seventh/);
  for (const omitted of [0, -1, "7", null])
    assert.doesNotMatch(pageCheckText({ ...card, scenarios:{ ...scenarios, omitted } }), /Pause/);
  const malformed = { ...card, scenarios:{ ...scenarios, omitted_names: {label:"Pause"} } };
  assert.doesNotMatch(pageCheckText(malformed), /Pause/);
  assert.equal(work.browserVerdict(malformed), "incomplete");
});

test("a missing visual element has a distinct label from a missing viewport measurement", () => {
  for (const lang of ["fr", "en"]) {
    state.prefs.lang = lang;
    const card = pageCheckView({ ...VERIFIED, looked: ["360"], review: ["missing"], widths: [360] });
    assert.equal(card.visual, lang === "fr" ? "Élément manquant" : "Missing element");
    assert.ok(card.rows.some(row => row.text.includes("1280")));
  }
  state.prefs.lang = "fr";
});
