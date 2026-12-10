// « Voir Bird agir » (bird-cursor.js): the pace of a batch (250 ms a step, 3 s at most, 0 with reduced motion), the
// live line and what a screen reader hears, the order locate → select → reveal of each step, Stop (the rest appears at
// once, nothing lost), the summary card and « Annuler ce tour ». The wiring of the grid, the stream and the documents.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const M = await import("../../birds/web/static/bird-cursor.js");

const STEPS = [
  { n: 1, of: 3, label: "met en gras A1:F1", sheet: "Ventes", ref: "A1:F1" },
  { n: 2, of: 3, label: "écrit une formule dans F2:F14", sheet: "Ventes", ref: "F2:F14" },
  { n: 3, of: 3, label: "modifie B2:B14", sheet: "Ventes", ref: "B2:B14" },
];

function surface() {
  const layer = document.createElement("div");
  const bar = document.createElement("div");
  document.body.append(layer, bar);
  return { layer, bar };
}

test("a step takes 250 ms, a batch 3 s at most, nothing with reduced motion", () => {
  assert.equal(M.pace(1), 250);
  assert.equal(M.pace(12), 250);
  assert.equal(M.pace(24), 125); // 24 steps × 125 ms = 3 s
  assert.ok(M.pace(24) * 24 <= M.BATCH_MS);
  assert.equal(M.pace(500), 60); // never a blur
  assert.equal(M.pace(5, true), 0);
  assert.equal(M.pace(0), 0);
});

test("the live line and the spoken step come from the step's label, in French and in English", () => {
  assert.equal(M.lineOf(STEPS[2], "fr"), "Bird modifie B2:B14…");
  assert.equal(M.sayOf(STEPS[0], "fr"), "Bird : étape 1 sur 3, met en gras A1:F1");
  assert.equal(M.sayOf({ n: 2, of: 4, label: "bolds A1:F1" }, "en"), "Bird: step 2 of 4, bolds A1:F1");
  const s = M.summaryOf([...STEPS, ...STEPS], "fr");
  assert.equal(s.title, "Bird a fait 6 modifications");
  assert.equal(s.items.length, M.SUMMARY_ITEMS);
  assert.equal(s.more, "et 2 autre(s)");
  assert.equal(M.summaryOf(STEPS.slice(0, 1), "en").title, "Bird made 1 change");
  assert.equal(M.summaryOf([], "en").more, "");
  // FR/EN parity: the same keys
  assert.deepEqual(Object.keys(M.words("fr")).sort(), Object.keys(M.words("en")).sort());
});

test("only steps with a label are replayed, 24 at most", () => {
  assert.deepEqual(M.usable(null), []);
  assert.equal(M.usable([{ label: "" }, null, { label: "x" }]).length, 1);
  assert.equal(M.usable(Array.from({ length: 40 }, (_, i) => ({ label: `s${i}` }))).length, 24);
});

test("each step: the cursor goes to the target, selects it, the change appears, then the next one", async () => {
  const { layer, bar } = surface();
  const log = [];
  const waits = [];
  const a = new M.Actor({ layer, bar, lang: "fr", still: false, wait: async (ms) => waits.push(ms) });
  const done = await a.play(STEPS, {
    locate: (s) => (log.push(`locate ${s.ref}`), { x: 10, y: 20 * s.n, w: 80, h: 28 }),
    reveal: (s) => log.push(`reveal ${s.ref}`),
  });
  assert.deepEqual(log, ["locate A1:F1", "reveal A1:F1", "locate F2:F14", "reveal F2:F14", "locate B2:B14", "reveal B2:B14"]);
  assert.equal(done.stopped, false);
  // the glide then the pause: 250 ms a step in all
  assert.deepEqual(waits.slice(0, 2), [138, 113]);
  // the cursor and the selection are decoration: hidden from screen readers
  assert.equal(a.cursor.getAttribute("aria-hidden"), "true");
  assert.equal(a.box.getAttribute("role"), "region");
  assert.equal(a.line.getAttribute("aria-live"), "polite");
  // the summary: its title said once by the live line, the steps listed, « Annuler ce tour » absent without an undo
  assert.equal(a.box.getAttribute("data-state"), "done");
  assert.equal(a.line.textContent, "Bird a fait 3 modifications.");
  assert.deepEqual(a.box.querySelector(".bird-act-list").children.map((li) => li.textContent), STEPS.map((s) => s.label));
  assert.equal(a.box.querySelector(".bird-act-undo"), null);
  assert.ok(!a.cursor.classList.contains("is-on"));
});

test("the live line names the step being done while the replay runs", async () => {
  const { layer, bar } = surface();
  const seen = [];
  const a = new M.Actor({ layer, bar, lang: "en", still: false, wait: async () => seen.push(a.line.textContent) });
  await a.play([{ n: 1, of: 1, label: "bolds A1:F1" }], { locate: () => ({ x: 0, y: 0, w: 10, h: 10 }) });
  assert.equal(seen[0], "Bird bolds A1:F1…");
  assert.equal(a.line.getAttribute("data-say"), "Bird: step 1 of 1, bolds A1:F1");
});

test("Stop: the steps left appear at once, every change is revealed exactly once", async () => {
  const { layer, bar } = surface();
  const shown = [];
  let a;
  a = new M.Actor({ layer, bar, still: false, wait: async () => a.stop() });
  const res = await a.play(STEPS, { locate: () => ({ x: 0, y: 0, w: 1, h: 1 }), reveal: (s) => shown.push(s.ref) });
  assert.equal(res.stopped, true);
  assert.deepEqual(shown, ["A1:F1", "F2:F14", "B2:B14"]);
  assert.equal(a.box.getAttribute("data-state"), "done");
});

test("reduced motion: no glide, every target selected at once, every change shown", async () => {
  const { layer, bar } = surface();
  const shown = [];
  const waits = [];
  const a = new M.Actor({ layer, bar, still: true, wait: async (ms) => waits.push(ms) });
  await a.play(STEPS, { locate: (s) => ({ x: 0, y: s.n * 10, w: 5, h: 5 }), reveal: (s) => shown.push(s.ref) });
  assert.equal(shown.length, 3);
  assert.ok(a.cursor.classList.contains("is-still"));
  assert.deepEqual(waits, [1500]); // only the fading of the selections, after the summary
});

test("« Annuler ce tour » calls the undo, then says it was undone", async () => {
  const { layer, bar } = surface();
  let undone = 0;
  const a = new M.Actor({ layer, bar, still: true, wait: async () => {}, onUndo: async () => (++undone, true) });
  await a.play(STEPS.slice(0, 1), {});
  const btn = a.box.querySelector(".bird-act-undo");
  assert.equal(btn.textContent, "Annuler ce tour");
  btn.click();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(undone, 1);
  assert.equal(a.box.getAttribute("data-state"), "undone");
  assert.match(a.line.textContent, /^Tour annulé/);
  a.dispose();
  assert.equal(a.box.parentNode, null);
});

// ---- the wiring (read as source: the grid and the canvas need a browser, the e2e drives them)
const read = (f) => readFileSync(new URL(`../../birds/web/static/${f}`, import.meta.url), "utf8");
const WB = read("workbook.js");
const SA = read("sheet-assist.js");
const CV = read("canvas.js");
const APP = read("app.js");

test("the cursor module is loaded lazily, never on the first screen", () => {
  for (const src of [WB, CV]) {
    assert.match(src, /import\("\.\/bird-cursor\.js"\)/);
    assert.doesNotMatch(src, /^import .* from "\.\/bird-cursor\.js";/m);
  }
  assert.doesNotMatch(read("index.html"), /bird-cursor/);
  assert.doesNotMatch(APP, /bird-cursor/);
});

test("the stream's act event reaches the grid; the card's steps replay a change that came at once", () => {
  assert.match(APP, /case "act":\n[\s\S]{0,400}new CustomEvent\("bird:act", \{ detail: \{ turn, act: event \} \}\)/);
  assert.match(WB, /document\.addEventListener\("bird:act", \(e\) => \{/);
  assert.match(WB, /refreshViewer\(card\.name, card\.patch\.diff\?\.changed, turn, actOf\(card, att\)\);/);
  assert.match(SA, /async adopt\(turn, given = null\) \{/);
  assert.match(SA, /const act = steps \? \{ steps, onUndo: \(\) => this\.undoTurn\(card\) \} : null;/);
  // the cells not reached yet are drawn as before, until their step comes
  assert.match(WB, /this\.pending\?\.has\(`\$\{r\}:\$\{c\}`\) \? " is-bird-pending" : ""/);
});

test("a document's new version replays its steps on the pages, « Annuler ce tour » restores the version before", () => {
  assert.match(CV, /acting\.set\(a, \{ steps: ev\.steps\.slice\(0, 12\), n: a\.versions\.at\(-1\)\.n, prev: a\.versions\.at\(-2\)\.n \}\);/);
  assert.match(CV, /actor = M\.playOnDoc\(doc, body\.parentElement, job\.steps, \{/);
  assert.match(CV, /if \(a\.versions\.at\(-1\)\?\.n !== job\.n \|\| !restoreVersion\(a, job\.prev\)\) return false;/);
});

test("the styles: light and dark from the page's tokens, reduced motion honoured, no third party", () => {
  const css = read("bird-cursor.css");
  assert.match(css, /var\(--accent\)/);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)/);
  assert.doesNotMatch(css, /https?:\/\//);
  assert.doesNotMatch(read("bird-cursor.js"), /https?:\/\/(?!www\.w3\.org)/);
});
