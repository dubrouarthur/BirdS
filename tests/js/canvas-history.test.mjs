// The canvas UX pass (docs/measures/canvas-ux-2026-12-02.md): the version history (a run of the same gesture is one
// version, Bird's versions are never evicted, « Annuler »), the slide numbers of the toolbars (the same as the slide
// footer, the presenter and Bird's « diapo 3 »), the width « Agrandir » leaves to the chat, the « prête » toast
// skipped when the card is on screen, and the new strings in French and English.
import assert from "node:assert/strict";
import { test } from "node:test";

import { addVersion, canUndo, COALESCE_MS, evict, MAX_VERSIONS } from "../../birds/web/static/canvas-history.js";
import { cardInView, changedBlock, slideFoot, slideNo, wideWidth } from "../../birds/web/static/canvas.js";
import { CANVAS_STRINGS } from "../../birds/web/static/canvas-i18n.js";

const art = () => ({ versions: [], cur: 0, draft: null });
const bird = (a, label, now) => {
  const { v } = addVersion(a, { label }, label, { now });
  v.bird = true; // canvas.js madeBy
  return v;
};

test("three theme clicks in a row are one version, a delete stays its own step", () => {
  const a = art();
  bird(a, "Création", 0);
  addVersion(a, { t: "forest" }, "Thème Forêt", { kind: "theme", manual: true, now: 1000 });
  addVersion(a, { t: "warm" }, "Thème Terracotta", { kind: "theme", manual: true, now: 2000 });
  const { v, merged } = addVersion(a, { t: "corporate" }, "Thème Bleu Bird", { kind: "theme", manual: true, now: 3000 });
  assert.equal(merged, true);
  assert.equal(a.versions.length, 2);
  assert.equal(v.label, "Thème Bleu Bird");
  assert.deepEqual(v.doc, { t: "corporate" });
  assert.equal(v.prev, 1, "« Annuler » goes back to the version before the whole run");
  addVersion(a, { d: 1 }, "Suppression", { manual: true, now: 4000 });
  addVersion(a, { d: 2 }, "Suppression", { manual: true, now: 5000 });
  assert.equal(a.versions.length, 4, "deletes never merge");
  assert.equal(a.cur, 3);
});

test("a run stops merging after 30 s, on another gesture, on another block, and never into Bird's version", () => {
  const a = art();
  bird(a, "Création", 0);
  addVersion(a, {}, "Déplacement", { kind: "move", manual: true, now: 10 });
  addVersion(a, {}, "Déplacement", { kind: "move", manual: true, now: 10 + COALESCE_MS + 1 });
  assert.equal(a.versions.length, 3);
  addVersion(a, {}, "Texte", { kind: "text:b1", manual: true, now: COALESCE_MS + 20 });
  addVersion(a, {}, "Texte", { kind: "text:b2", manual: true, now: COALESCE_MS + 30 });
  addVersion(a, {}, "Texte", { kind: "text:b2", manual: true, now: COALESCE_MS + 40 });
  assert.equal(a.versions.length, 5);
  const b = art();
  const v1 = bird(b, "Création", 0);
  const v2 = bird(b, "Diapositive 7 ajoutée", 5);
  v2.kind = "theme"; // even with the same kind, Bird's work is never overwritten
  addVersion(b, {}, "Thème", { kind: "theme", manual: true, now: 6 });
  assert.equal(b.versions.length, 3);
  assert.ok(v1.bird && b.versions[1] === v2);
  // an older version shown: a new step starts from it, never merged into the newest
  const c = art();
  bird(c, "Création", 0);
  addVersion(c, {}, "Thème", { kind: "theme", manual: true, now: 1 });
  addVersion(c, {}, "Texte", { kind: "text:b1", manual: true, now: 2 });
  c.cur = 1;
  addVersion(c, {}, "Texte", { kind: "text:b1", manual: true, now: 3 });
  assert.equal(c.versions.length, 4);
});

test("a version already sent to Bird is never merged into (« reviens à la v2 » finds what Bird saw)", () => {
  const a = art();
  bird(a, "Création", 0);
  const { v } = addVersion(a, { order: [2, 1] }, "Déplacement", { kind: "move", manual: true, now: 10 });
  a.fresh = false; // canvas.js payload: the next message carried v2
  const next = addVersion(a, { order: [3, 2, 1] }, "Déplacement", { kind: "move", manual: true, now: 20 });
  assert.equal(next.merged, false);
  assert.equal(a.versions.length, 3);
  assert.deepEqual(v.doc, { order: [2, 1] }, "v2 stays what Bird was given");
  // a run after that merges again (the newest version is not sent yet)
  assert.equal(addVersion(a, { order: [1, 2, 3] }, "Déplacement", { kind: "move", manual: true, now: 30 }).merged, true);
});

test("twenty manual steps never push Bird's versions out of the history", () => {
  const a = art();
  bird(a, "Création", 0);
  const mine = bird(a, "Diapositive 7 « Les risques » ajoutée", 1);
  for (let i = 0; i < 40; i++) addVersion(a, { i }, "Suppression", { manual: true, now: 2 + i });
  assert.equal(a.versions.length, MAX_VERSIONS);
  assert.equal(a.versions[0].n, 1, "v1 is kept");
  assert.ok(a.versions.includes(mine), "Bird's v2 is kept");
  assert.equal(a.versions.at(-1).n, 42, "the newest is kept");
  const all = Array.from({ length: 30 }, (_, k) => ({ n: k + 1, bird: true }));
  evict(all);
  assert.equal(all.length, MAX_VERSIONS);
  assert.equal(all[0].n, 1);
  assert.equal(all.at(-1).n, 30);
});

test("« Annuler » only while the version it undoes is still the newest and untouched", () => {
  const a = art();
  bird(a, "Création", 0);
  const { v } = addVersion(a, { d: 1 }, "Suppression", { manual: true, now: 100 });
  assert.equal(canUndo(a, v, 100), true);
  addVersion(a, { x: 1 }, "Texte", { kind: "text:b1", manual: true, now: 200 });
  assert.equal(canUndo(a, v, 100), false);
  const b = art();
  bird(b, "Création", 0);
  const m = addVersion(b, {}, "Déplacement", { kind: "move", manual: true, now: 10 }).v;
  addVersion(b, {}, "Déplacement", { kind: "move", manual: true, now: 20 }); // merged: same version, new time
  assert.equal(canUndo(b, m, 10), false);
  assert.equal(canUndo(b, m, 20), true);
  assert.equal(canUndo(b, b.versions[0], 0), false, "Bird's version has nothing to undo to");
});

test("the toolbar of a slide shows the number of its footer (the cover is slide 1)", () => {
  // the server counts the same way: birds/canvas/patch.py refs() reads « diapo 2 » as the first block
  const total = 7;
  for (let i = 0; i < total; i++) {
    const [footN, footTotal] = slideFoot(i, total).split(" / ").map(Number);
    assert.equal(slideNo(i), footN, `block ${i}`);
    assert.equal(footTotal, total + 1);
  }
  assert.equal(slideNo(0), 2, "the Sommaire after the cover is slide 2, never « 1 »");
});

test("« Agrandir » leaves the chat 420 px and is offered only when it gains room", () => {
  // 1100 px, no sidebar: the room of chat + panel is the whole window
  const w1100 = wideWidth(1100, 1100);
  assert.equal(w1100.width, 680);
  assert.ok(w1100.useful);
  assert.ok(1100 - w1100.width >= 420);
  // 1440 px with the 280 px sidebar open
  const w1440 = wideWidth(1440, 1160);
  assert.ok(1160 - w1440.width >= 420 && w1440.useful);
  // 1024 px with the sidebar open: no gain over the normal 471 px, no button
  const w1024 = wideWidth(1024, 744);
  assert.equal(w1024.useful, false);
  assert.equal(w1024.width, Math.round(0.46 * 1024 * 100) / 100);
  // a large screen: 70 % of the width
  assert.equal(wideWidth(2000, 2000).width, 1400);
});

test("the « prête » toast is skipped while the card is whole on screen", () => {
  const card = (top, bottom) => ({ getBoundingClientRect: () => ({ top, bottom, height: bottom - top }) });
  const root = (c) => ({
    querySelectorAll: (sel) => (sel === '[data-act="cv-open-a1"]' && c ? [{ closest: () => c }] : []),
    getElementById: () => ({ getBoundingClientRect: () => ({ top: 56, bottom: 640 }) }),
  });
  assert.equal(cardInView("a1", root(card(300, 460))), true);
  assert.equal(cardInView("a1", root(card(560, 720))), false, "under the composer: the toast stays");
  assert.equal(cardInView("a1", root(card(-200, 40))), false, "scrolled away above");
  assert.equal(cardInView("a1", root(null)), false, "no card yet");
});

test("the new canvas strings exist in French and in English", () => {
  const keys = [
    "cv.undo",
    "cv.undo.done",
    "cv.undo.late",
    "cv.undo.moved.slide",
    "cv.undo.moved.section",
    "cv.undo.deleted.slide",
    "cv.undo.deleted.section",
    "cv.versions",
    "cv.versions.of",
    "cv.version.you",
    "cv.version.bird",
    "cv.copy.text",
    "cv.download.as",
    "cv.theme.now",
    "cv.sheet.row",
    "cv.sheet.col",
  ];
  for (const k of keys) {
    assert.ok(CANVAS_STRINGS.fr[k], `fr ${k}`);
    assert.ok(CANVAS_STRINGS.en[k], `en ${k}`);
  }
  // the visible words of « + Ligne » / « + Colonne » are inside their accessible names (WCAG 2.5.3)
  for (const lang of ["fr", "en"]) {
    const s = CANVAS_STRINGS[lang];
    assert.ok(s["cv.sheet.addrow"].toLowerCase().includes(s["cv.sheet.row"].toLowerCase()), lang);
    assert.ok(s["cv.sheet.addcol"].toLowerCase().includes(s["cv.sheet.col"].toLowerCase()), lang);
  }
});

test("canvas.css: the turned presenter slide is centred, the swatches are 24 px, tools wait for the mouse", async () => {
  const { readFileSync } = await import("node:fs");
  const css = readFileSync(new URL("../../birds/web/static/canvas.css", import.meta.url), "utf8");
  const portrait = css.slice(css.indexOf("@media (orientation: portrait) and (max-width: 640px)"));
  assert.match(portrait, /\.cv-present-slide \{[^}]*position: absolute;[^}]*translate\(-50%, -50%\) rotate\(90deg\)/);
  assert.match(css, /\.cv-swatch \{[^}]*inline-size: 24px;[^}]*block-size: 24px;/);
  assert.doesNotMatch(css, /inline-size: 22px;\s*block-size: 22px;/);
  const hover = css.slice(css.indexOf("@media (hover: hover) and (pointer: fine)"));
  assert.match(hover, /\.cv-slide-wrap > \.cv-block-tools > :not\(\.cv-grip\):not\(\.cv-block-n\) \{\s*opacity: 0;/);
  assert.match(hover, /\.cv-slide-wrap:focus-within > \.cv-block-tools > :not\(\.cv-grip\):not\(\.cv-block-n\)/);
  assert.match(css, /\.cv\.is-large \{\s*inline-size: var\(--cv-large/);
});

test("an added slide is the one shown and flashed, not the first slide renumbered after it (UX audit 03/12/2026)", () => {
  const prev = { blocks: [{ id: "a", n: 1 }, { id: "b", n: 2 }, { id: "c", n: 3 }] };
  const added = { blocks: [{ id: "a", n: 1 }, { id: "b", n: 2 }, { id: "x", n: 3 }, { id: "c", n: 4 }] };
  assert.equal(changedBlock(prev, added), "x");
  const edited = { blocks: [{ id: "a", n: 1 }, { id: "b", n: 9 }, { id: "c", n: 3 }] };
  assert.equal(changedBlock(prev, edited), "b");
  assert.equal(changedBlock(prev, prev), null);
  assert.equal(changedBlock(null, added), null);
});

test("a deck whose cover picture was searched again goes back to slide 1 (revue 03/12/2026)", () => {
  const prev = { kind: "deck", title: "T", cover: { query: "vélo", media: "w1" }, blocks: [{ id: "a" }] };
  assert.equal(changedBlock(prev, { ...prev, cover: { query: "vélo", media: "w2" } }), "cover");
  assert.equal(changedBlock(prev, { ...prev }), null);
  assert.equal(changedBlock({ ...prev, kind: "doc" }, { ...prev, kind: "doc", cover: { query: "x" } }), null);
});
