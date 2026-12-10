// The browser's grid slide (canvas-grid.js) decides, places and sizes exactly as the Python one (birds/canvas/grid.py)
// on the shared fixture (scripts/grid_fixture.py): the preview and the exported .pptx draw the same composition.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { check, plan, rect, ok } from "../../birds/web/static/canvas-grid.js";
import { pick } from "../../birds/web/static/canvas-layouts.js";

const cases = JSON.parse(readFileSync(new URL("../fixtures/canvas_grid.json", import.meta.url), "utf8"));

test("same verdict as Python on every grid slide", () => {
  for (const c of cases) assert.deepEqual(check(c.block, c.palette), c.check, c.note);
});

test("same rectangles, fills, text colours and sizes", () => {
  for (const c of cases.filter((x) => !x.check.length)) {
    const got = plan(c.block, c.palette);
    assert.equal(got.length, c.plan.length, c.note);
    got.forEach((g, i) => {
      const w = c.plan[i];
      assert.deepEqual(g.box, w.box, c.note);
      assert.equal(g.fill, w.fill, c.note);
      assert.equal(g.ink, w.ink, c.note);
      g.rect.forEach((v, k) => assert.ok(Math.abs(v - w.rect[k]) < 1e-3, `${c.note} rect`));
      assert.equal(g.size, w.size, `${c.note} size`);
      assert.deepEqual(g.sizes, w.sizes, `${c.note} sizes`);
    });
  }
});

test("a grid slide that passes is drawn as « grid », else a fixed layout", () => {
  for (const c of cases) {
    // the layout choice reads no palette (a theme picked later): the fill's contrast is checked when the deck is made
    const name = pick(c.block, 1, 3);
    if (!check(c.block).length) assert.equal(name, "grid", c.note);
    else assert.notEqual(name, "grid", c.note);
    assert.equal(ok(c.block), check(c.block).length === 0, c.note);
  }
});

test("the grid fills the slide body: 12 columns, 6 rows, 0.2 in apart", () => {
  assert.deepEqual(rect([1, 1, 12, 6]), [0.75, 2, 11.8333, 4.6]);
});
