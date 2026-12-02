// Keyboard and placement helpers of the canvas's menus (pure: tested in tests/js/canvas-keys.test.mjs).
// role="menu" and role="radiogroup" promise the WAI-ARIA keyboard model: arrows move within the group, Home and End
// go to its ends, the group is one Tab stop. A popover is kept inside the panel and the viewport.

const NEXT = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };

/** The index focus moves to in a group of ``n`` items from ``cur`` for ``key`` (wrapping), or -1 when the key is
 * not one the group handles. ``axis``: "vertical" (a menu: Up/Down), "both" (a radiogroup: the four arrows). */
export function roveIndex(n, cur, key, axis = "vertical") {
  if (n <= 0) return -1;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  if (axis === "vertical" && (key === "ArrowLeft" || key === "ArrowRight")) return -1;
  const step = NEXT[key];
  if (!step) return -1;
  const at = cur < 0 ? (step > 0 ? -1 : 0) : cur;
  return (at + step + n) % n;
}

/** The horizontal shift (px) that brings a box [left, right] inside [lo, hi]; 0 when it already fits. A box wider
 * than the room is aligned on ``lo`` (its start stays readable). */
export function popShift(left, right, lo, hi) {
  if (right - left >= hi - lo) return lo - left;
  if (right > hi) return hi - right;
  if (left < lo) return lo - left;
  return 0;
}
