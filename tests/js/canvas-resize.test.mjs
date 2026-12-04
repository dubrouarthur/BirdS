// The divider between the chat and the canvas (canvas.js): its width bounds (the chat keeps 420 px, the canvas
// 360 px), the snap to the default width, the arrow keys, Home / End, its ARIA value; and the spreadsheets beside the
// chat: the workbook viewer hosted in the canvas panel with « Plein écran » and back (workbook.js), the strings in
// French and English. The browser test is tests/e2e/canvas_resize.spec.js.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  clampWidth,
  CV_MIN,
  defaultWidth,
  keyWidth,
  sharePercent,
  snapWidth,
  wideWidth,
} from "../../birds/web/static/canvas.js";
import { CANVAS_STRINGS } from "../../birds/web/static/canvas-i18n.js";
import * as K from "../../birds/web/static/workbook-core.js";

const read = (name) => readFileSync(new URL(`../../birds/web/static/${name}`, import.meta.url), "utf8");

test("the canvas never goes under 360 px, the chat never under 420 px", () => {
  assert.equal(CV_MIN, 360);
  // 1440 px, sidebar folded: the room is the whole window
  assert.equal(clampWidth(100, 1440), 360);
  assert.equal(clampWidth(5000, 1440), 1440 - 420);
  assert.equal(clampWidth(700.4, 1440), 700);
  // a room too small for both: the canvas keeps its minimum (the chat gives way, never the reverse past 360)
  assert.equal(clampWidth(500, 700), 360);
  assert.equal(clampWidth(Infinity, 700), 360);
});

test("a drag that ends near the default width takes it, and follows the window again", () => {
  const vw = 1440;
  const normal = Math.round(defaultWidth(vw)); // 662 px
  assert.equal(normal, 662);
  assert.deepEqual(snapWidth(normal + 20, vw, vw), { width: normal, normal: true });
  assert.deepEqual(snapWidth(normal - 24, vw, vw), { width: normal, normal: true });
  assert.deepEqual(snapWidth(normal + 40, vw, vw), { width: normal + 40, normal: false });
  // clamped first: a drag past the chat's minimum stops there
  assert.deepEqual(snapWidth(1300, vw, vw), { width: 1020, normal: false });
  // a 1024 px laptop: the default is 471 px, its snap the same
  assert.equal(snapWidth(480, 1024, 1024).width, 471);
});

test("the keys: ← widens by 16 px (Shift: 64), → narrows, Home / End go to the bounds", () => {
  assert.equal(keyWidth("ArrowLeft", 600, 1440), 616);
  assert.equal(keyWidth("ArrowLeft", 600, 1440, true), 664);
  assert.equal(keyWidth("ArrowRight", 600, 1440), 584);
  assert.equal(keyWidth("ArrowRight", 370, 1440), 360);
  assert.equal(keyWidth("ArrowLeft", 1015, 1440), 1020);
  assert.equal(keyWidth("Home", 600, 1440), 360);
  assert.equal(keyWidth("End", 600, 1440), 1020);
  assert.equal(keyWidth("PageUp", 600, 1440), null);
  assert.equal(keyWidth("a", 600, 1440), null);
});

test("the divider's value is the canvas's share of the room, in percent", () => {
  assert.equal(sharePercent(662, 1440), 46);
  assert.equal(sharePercent(360, 1440), 25);
  assert.equal(sharePercent(1020, 1440), 71);
  assert.equal(sharePercent(100, 0), 0);
});

test("« Agrandir » keeps its contract (a preset of the same bounds)", () => {
  const w = wideWidth(1440, 1440);
  assert.equal(w.width, 1007); // 70 % of the window (floored)
  assert.ok(1440 - w.width >= 420 && w.useful);
  assert.ok(clampWidth(w.width, 1440) === w.width);
});

test("the divider's words, in French and English, with the same placeholders", () => {
  for (const k of ["cv.resize", "cv.resize.hint", "cv.resize.value", "cv.resize.reset", "cv.sheet.more"]) {
    assert.ok(CANVAS_STRINGS.fr[k] && CANVAS_STRINGS.en[k], k);
    const vars = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    assert.equal(vars(CANVAS_STRINGS.fr[k]), vars(CANVAS_STRINGS.en[k]), k);
  }
  assert.equal(CANVAS_STRINGS.fr["cv.resize"], "Redimensionner le canevas");
  assert.equal(CANVAS_STRINGS.en["cv.resize"], "Resize the canvas");
});

test("the divider: a separator for assistive tech, pointer capture, one write a frame, storage guarded", () => {
  const js = read("canvas.js");
  for (const s of ['role: "separator"', '"aria-orientation": "vertical"', '"aria-controls": "canvas"', 'tabindex: "0"',
    "setPointerCapture", "requestAnimationFrame(sizeFrame)", '"aria-valuenow"', '"aria-valuetext"', "lostpointercapture"])
    assert.ok(js.includes(s), s);
  // every localStorage use of the share sits in a try
  const block = js.slice(js.indexOf("let ratioMem"), js.indexOf("let resizer"));
  assert.equal((block.match(/localStorage\./g) || []).length, 3); // read, remove, write
  assert.equal((block.match(/try \{/g) || []).length, 2); // the read, and the remove-or-write
  assert.match(block, /\} catch \{\n\s+return ratioMem;/); // private mode: for this page only
  const css = read("canvas.css");
  assert.match(css, /inline-size: var\(--cv-w, clamp\(380px, 46vw, 860px\)\)/);
  assert.match(css, /html\.cv-resizing \.cv iframe \{\s*pointer-events: none;/);
  assert.match(css, /\.cv-resizer:focus-visible::after/);
  assert.match(css, /@media \(pointer: coarse\) \{\s*\.cv-resizer::before/);
  // the drawer's inert pass leaves the divider out (it is hidden on phones and tablets anyway)
  assert.ok(js.includes('".app > :not(#canvas, .cv-resizer), body > .skip"'));
});

test("the workbook opens beside the chat, « Plein écran » and back, words in French and English", () => {
  const js = read("workbook.js");
  assert.ok(!js.includes("this.dialog"), "every use of the dialog goes through this.root");
  assert.ok(js.includes('"wb-viewer is-docked"') && js.includes('"wb-viewer is-full"'));
  assert.ok(js.includes("this.cv.host({"), "hosted by the canvas panel (divider, Escape, focus back)");
  assert.ok(js.includes("new ResizeObserver"), "the virtual window follows the pane's size");
  assert.ok(js.includes('localStorage.getItem(FULL_KEY) === "1"'));
  assert.ok(js.includes("frozenCols()"), "the file's frozen columns stay at the left");
  for (const k of ["fullscreen", "dock", "tools"]) assert.ok(K.WORDS.fr[k] && K.WORDS.en[k], k);
  assert.equal(K.WORDS.fr.fullscreen, "Plein écran");
  assert.equal(K.WORDS.fr.dock, "Afficher à côté du chat");
  assert.equal(K.WORDS.en.dock, "Show beside the chat");
  const css = read("workbook.css");
  assert.match(css, /@container wbpane \(max-width: 560px\)/);
  assert.match(css, /\.wb-viewer\.is-docked \{/);
  assert.match(css, /block-size: var\(--wb-rowh, 28px\)/);
});
