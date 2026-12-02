// The canvas menus' keyboard model and popover placement (birds/web/static/canvas-keys.js). Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import { popShift, roveIndex } from "../../birds/web/static/canvas-keys.js";

test("a menu: Up and Down wrap, Home and End go to the ends, Left and Right are not its keys", () => {
  assert.equal(roveIndex(3, 0, "ArrowDown"), 1);
  assert.equal(roveIndex(3, 2, "ArrowDown"), 0);
  assert.equal(roveIndex(3, 0, "ArrowUp"), 2);
  assert.equal(roveIndex(3, 1, "Home"), 0);
  assert.equal(roveIndex(3, 0, "End"), 2);
  assert.equal(roveIndex(3, 0, "ArrowRight"), -1);
  assert.equal(roveIndex(3, 0, "Tab"), -1);
  assert.equal(roveIndex(0, 0, "ArrowDown"), -1);
});

test("a radiogroup: the four arrows move and wrap", () => {
  assert.equal(roveIndex(4, 0, "ArrowRight", "both"), 1);
  assert.equal(roveIndex(4, 0, "ArrowLeft", "both"), 3);
  assert.equal(roveIndex(4, 3, "ArrowDown", "both"), 0);
});

test("a popover is shifted inside the panel and the viewport", () => {
  assert.equal(popShift(-180, 60, 8, 352), 188); // the phone sheet's download menu, off-screen to the left
  assert.equal(popShift(1132, 1548, 600, 1432), -116); // « Demander à Bird » past the right edge at 1440 px
  assert.equal(popShift(100, 300, 8, 352), 0);
  assert.equal(popShift(0, 500, 8, 352), 8); // wider than the room: its start stays readable
});
