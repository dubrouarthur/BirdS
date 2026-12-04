// Unit tests of the « Carte comptes » (ledger.js): strings in both languages, money and days in the reader's locale,
// the sparkline's geometry, and the card itself under the tiny DOM, built from real engine output
// (tests/fixtures/js/ledger_cards.json, written from the FEC fixtures): figures, cascade, the imbalance first, the
// method and the source line, the next asks and the plain-text copy. Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
globalThis.CustomEvent = class {};

const { state } = await import("../../birds/web/static/core.js");
const { LEDGER_STRINGS, daysText, ledgerAsks, ledgerText, money, renderLedger, sparkPoints } = await import(
  "../../birds/web/static/ledger.js"
);
const CARDS = JSON.parse(readFileSync(new URL("../fixtures/js/ledger_cards.json", import.meta.url), "utf-8"));

state.prefs.lang = "fr";
const flat = (s) => String(s).replace(/[  ]/g, " ");

test("French first, English parity: the same keys, no empty string, the same placeholders", () => {
  const { fr, en } = LEDGER_STRINGS;
  assert.deepEqual(Object.keys(fr).sort(), Object.keys(en).sort());
  for (const k of Object.keys(fr)) {
    assert.ok(fr[k] && en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(fr[k]), vars(en[k]), k);
  }
});

test("money and days in the reader's locale, a real minus sign", () => {
  assert.equal(flat(money(46000, "fr")), "46 000 €");
  assert.equal(money(46000, "en"), "€46,000");
  assert.equal(flat(money(-1400, "fr")), "−1 400 €");
  assert.equal(flat(money(202900, "fr", true)), "202 900,00 €");
  assert.equal(money(null, "fr"), "—");
  assert.equal(daysText(63.5, "fr"), "64 jours");
  assert.equal(daysText(1, "en"), "1 day");
  assert.equal(daysText(0, "fr"), "0 jour");
});

test("sparkline: points span the box, the zero line is drawn inside when the bank goes overdrawn", () => {
  assert.equal(sparkPoints([5]), null);
  const sp = sparkPoints([100, -50, 200], 300, 64, 4);
  assert.equal(sp.pts.length, 3);
  assert.equal(sp.pts[0][0], 4);
  assert.equal(sp.pts[2][0], 296);
  assert.ok(sp.zero > 4 && sp.zero < 60);
  assert.equal(sp.lo, -50);
  assert.equal(sp.hi, 200);
  assert.equal(sparkPoints([10, 20]).zero, 60); // all positive: zero sits on the floor
});

test("the card: period, figures, a 7-row cascade, sparkline, tiers, method and source; never innerHTML", () => {
  const el = renderLedger(CARDS.atelier);
  const t = flat(el.textContent);
  for (const want of ["Exercice 2025", "46 000 €", "8 500 €", "5 900 €", "21 600 €", "Dupont SA", "Grossiste Nord",
                      "64 jours", "13 jours", "Votre FEC", "22 écritures, 55 lignes"]) // prettier-ignore
    assert.ok(t.includes(want), want);
  assert.equal(el.getAttribute("data-widget"), "ledger");
  assert.ok(el.getAttribute("aria-labelledby"));
  assert.equal(el.querySelector(".lg-cascade").children.length, 7);
  assert.ok(el.querySelector("svg")); // the bank's sparkline
  assert.equal(el.querySelector(".lg-alarm"), null); // a balanced FEC raises no alarm
  assert.ok(el.querySelector(".lg-method"));
  assert.ok(t.includes(CARDS.atelier.method.version));
});

test("an unbalanced FEC: the alarm is the card's first block, with the gap and the entry", () => {
  const el = renderLedger(CARDS.halles);
  const alarm = el.querySelector(".lg-alarm");
  assert.ok(alarm);
  assert.ok(flat(alarm.textContent).includes("100,00 €"));
  const kids = el.children.map((c) => c.className);
  assert.ok(kids.indexOf(alarm.className) < kids.findIndex((c) => String(c).includes("lg-kpis")));
  assert.equal(ledgerAsks(CARDS.halles).length, 3); // at most three next steps
});

test("a hostile name stays text", () => {
  const w = structuredClone(CARDS.atelier);
  w.customers[0].label = '<img src=x onerror="alert(1)">';
  const el = renderLedger(w);
  assert.ok(el.textContent.includes("<img src=x"));
  assert.equal(el.querySelectorAll("img").length, 0);
});

test("asks, English card, plain text, errors", () => {
  assert.deepEqual(ledgerAsks(CARDS.atelier).map((a) => a.label), ["Comparer à N-1", "3 diapos pour le CA", "Exporter en .xlsx avec formules"]);
  assert.deepEqual(ledgerAsks({ asks: [{ label: 1 }, null] }), []);
  const en = flat(renderLedger(CARDS.atelier_en).textContent);
  assert.ok(en.includes("€46,000") && en.includes("Financial year 2025"));
  const txt = flat(ledgerText(CARDS.atelier));
  assert.ok(txt.includes("46 000 €") && txt.includes("DSO") && txt.includes("Votre FEC"));
  assert.ok(ledgerText(CARDS.atelier, true).startsWith("**"));
  assert.equal(renderLedger({ type: "water" }), null);
  assert.ok(renderLedger({ type: "ledger", error: "Ce fichier n'est pas un FEC.", name: "x.txt" }).textContent.includes("pas un FEC"));
});

test("skipped lines and closing entries are banners up front, never only in « Méthode » (review findings 5, 7)", () => {
  const w = structuredClone(CARDS.atelier);
  w.counts = { ...w.counts, skipped: 3, skipped_lines: [7, 9, 12] };
  w.closing = { count: 1, entries: [{ journal: "OD", num: "CL1", line: 50, accounts: 9 }] };
  const el = renderLedger(w);
  const byAlarm = (root, k) => root.querySelectorAll("[data-alarm]").find((x) => x.getAttribute("data-alarm") === k);
  const warn = byAlarm(el, "skipped");
  assert.ok(warn && flat(warn.textContent).includes("3 lignes du FEC illisibles") && warn.textContent.includes("ligne 7"));
  assert.equal(warn.getAttribute("role"), "status");
  assert.ok(flat(byAlarm(el, "closing").textContent).includes("1 écriture de clôture"));
  // before the figures: the banner comes ahead of the headline numbers
  const kids = el.children;
  assert.ok(kids.indexOf(warn) >= 0 && kids.indexOf(warn) < kids.findIndex((c) => String(c.className).includes("lg-kpis")));
  assert.ok(flat(ledgerText(w)).includes("3 lignes du FEC illisibles"));
  w.counts.skipped = 1;
  assert.ok(flat(byAlarm(renderLedger(w), "skipped").textContent).includes("1 ligne du FEC illisible"));
});

test("an earlier year that is not N-1 is labelled as such (review finding 10)", () => {
  const w = structuredClone(CARDS.atelier);
  w.intent = "compare";
  w.compare = { name: "fec_2022.txt", label: "exercice 2022", adjacent: false, rows: [{ key: "chiffre_affaires", label: "Chiffre d'affaires", n: 46000, n1: 30000, delta: 16000, pct: 53.3 }] };
  assert.ok(flat(renderLedger(w).textContent).includes("exercice antérieur, pas l'exercice juste avant"));
  w.compare.adjacent = true;
  assert.ok(flat(renderLedger(w).textContent).includes("Comparé à exercice 2022"));
});

test("text attachments: UTF-8 with one stray byte keeps its accents; Windows-1252 is read as such (finding 13)", async () => {
  const { decodeBytes } = await import("../../birds/web/static/attach.js");
  const utf8 = new TextEncoder().encode("Société Générale d'Études — écriture équilibrée\n".repeat(50));
  const stray = new Uint8Array(utf8.length + 1);
  stray.set(utf8);
  stray[utf8.length] = 0xff;
  const loose = decodeBytes(stray.buffer);
  assert.ok(loose.startsWith("Société Générale d'Études") && !loose.includes("Ã©"));
  const cp = Uint8Array.from([0x53, 0x6f, 0x63, 0x69, 0xe9, 0x74, 0xe9, 0x20, 0xc9, 0x74, 0x75, 0x64, 0x65, 0x73]); // « Société Études »
  assert.equal(decodeBytes(cp.buffer), "Société Études");
  assert.equal(decodeBytes(utf8.buffer).slice(0, 7), "Société");
});
