// The canvas follows the branch shown (tests/js/canvas-branch.test.mjs). A turn records the version it made
// (turn.canvasMade = {aid, n, base}); after a regenerate, an edited question or another answer version, a version
// Bird made in a now hidden branch gives way to the one this branch ended on (a regenerate: the one it started
// from). Every version stays in the history; one made by hand is never moved.

/** [{aid, cur}] (cur: the index in a.versions to show) or [{aid, hide: true}] (no version in this branch). */
export function branchMoves(list, turns, dropped = null) {
  const seen = new Map();
  const last = new Map();
  for (const tn of turns || []) {
    const m = tn?.canvasMade;
    if (!m || typeof m.aid !== "string" || !Number.isInteger(m.n)) continue;
    if (!seen.has(m.aid)) seen.set(m.aid, new Set());
    seen.get(m.aid).add(m.n);
    last.set(m.aid, m.n);
  }
  const gone = dropped?.canvasMade;
  const out = [];
  for (const a of Object.values(list || {})) {
    const v = a?.versions?.[a.cur];
    if (!v || !v.bird || seen.get(a.aid)?.has(v.n)) continue;
    let want = last.get(a.aid);
    if (gone && gone.aid === a.aid && gone.n === v.n && Number.isInteger(gone.base)) want = gone.base;
    if (!Number.isInteger(want)) {
      out.push({ aid: a.aid, hide: true });
      continue;
    }
    const i = a.versions.findIndex((x) => x.n === want);
    if (i >= 0 && i !== a.cur) out.push({ aid: a.aid, cur: i });
  }
  return out;
}
