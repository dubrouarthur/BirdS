// Data cards, audit 4 (03/12/2026): map labels inside the frame, rotated axis labels that never touch, one form for
// one (« 1 ligne de titre ignorée »), « 1er » in French dates, « cuisine chinoise », the column tiles folded on a
// phone, the figures once under a chart. Under Node with the tiny DOM of tests/fixtures/fakedom.mjs.
// Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { install } from "../fixtures/fakedom.mjs";

install();
const { state } = await import("../../birds/web/static/core.js");
const { declutter, detailLabel } = await import("../../birds/web/static/widgets.js");
const { labelEvery } = await import("../../birds/web/static/charts2.js");
const { plural } = await import("../../birds/web/static/datakit.js");
const { fmtDay } = await import("../../birds/web/static/opendata.js");
state.prefs.lang = "fr";

const PIN = 26;
const TAIL = 7;

test("a pin's label never leaves the map frame, even for a point in its top band", () => {
  const frame = { w: 328, h: 185 };
  // the case of the audit: restaurants near the gare de Lyon at 360 px, three points crowded near the top edge
  const pts = [{ x: 160, y: 30 }, { x: 170, y: 28 }, { x: 150, y: 34 }, { x: 320, y: 60 }, { x: 8, y: 100 }];
  const moves = declutter(pts, PIN, 3, frame);
  moves.forEach(([dx, dy], i) => {
    const cx = pts[i].x + dx;
    const cy = pts[i].y - TAIL - PIN / 2 + dy;
    assert.ok(cx - PIN / 2 >= 0 && cx + PIN / 2 <= frame.w, `pin ${i + 1} cut on the side: ${cx}`);
    assert.ok(cy - PIN / 2 >= 0 && cy + PIN / 2 <= frame.h, `pin ${i + 1} cut at the top or bottom: ${cy}`);
  });
  // two labels never share a slot
  const boxes = moves.map(([dx, dy], i) => [pts[i].x + dx, pts[i].y - TAIL - PIN / 2 + dy]);
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++)
      assert.ok(Math.abs(boxes[i][0] - boxes[j][0]) >= PIN || Math.abs(boxes[i][1] - boxes[j][1]) >= PIN, `${i}/${j}`);
  // the frame's controls (zoom, full screen, top right) are never under a label
  const keep = [[272, 8, 320, 56]];
  const top = declutter([{ x: 290, y: 60 }, { x: 292, y: 62 }], PIN, 3, { ...frame, keep });
  top.forEach(([dx, dy], i) => {
    const cx = [290, 292][i] + dx;
    const cy = [60, 62][i] - TAIL - PIN / 2 + dy;
    assert.ok(cx + PIN / 2 <= 272 || cy - PIN / 2 >= 56, `pin ${i + 1} under the controls: ${cx}, ${cy}`);
  });
  // with no frame given (older callers), the first pin keeps its place as before
  assert.deepEqual(declutter([{ x: 160, y: 4 }])[0], [0, 0]);
});

test("rotated x labels are spaced by their perpendicular gap, not by the slot alone", () => {
  // 24 months at 360 px: a 9.6 px slot rotated 40° needs every 3rd label (every 2nd left 12 px for a 12 px line)
  assert.equal(labelEvery(9.6, 40), 3);
  for (const slot of [6, 9.6, 14, 20, 40]) {
    const k = labelEvery(slot, 40);
    assert.ok(k * slot * Math.sin((40 * Math.PI) / 180) >= 18, `slot ${slot}: every ${k}`);
  }
  assert.equal(labelEvery(40, 40), 1); // room enough: every label
});

test("one form for one, never « ligne(s) »", () => {
  const fr = { skipped: "{n} lignes de titre ignorées", skipped1: "1 ligne de titre ignorée" };
  assert.equal(plural(fr, "skipped", 1), "1 ligne de titre ignorée");
  assert.equal(plural(fr, "skipped", 3), "3 lignes de titre ignorées");
});

test("French dates say « 1er » for the first of a month, as the answer writes it", () => {
  state.prefs.lang = "fr";
  assert.equal(fmtDay("2027-01-01", { weekday: "short", day: "numeric", month: "short" }), "ven. 1er janv.");
  assert.equal(fmtDay("2027-05-01", { day: "numeric", month: "long" }), "1er mai");
  assert.equal(fmtDay("2027-05-08", { day: "numeric", month: "long" }), "8 mai");
  assert.equal(fmtDay("2027-11-11", { weekday: "short", day: "numeric", month: "short" }), "jeu. 11 nov.");
  state.prefs.lang = "en";
  assert.equal(fmtDay("2027-01-01", { day: "numeric", month: "long" }), "1 January");
  state.prefs.lang = "fr";
});

test("a cuisine said as an adjective keeps its noun in French: « cuisine chinoise »", () => {
  state.prefs.lang = "fr";
  assert.equal(detailLabel("chinese"), "cuisine chinoise");
  assert.equal(detailLabel("japanese;sushi"), "cuisine japonaise, sushis");
  assert.equal(detailLabel("pizza"), "pizza");
  assert.equal(detailLabel("cave a manger"), "");
  state.prefs.lang = "en";
  assert.equal(detailLabel("chinese"), "Chinese");
  state.prefs.lang = "fr";
});
