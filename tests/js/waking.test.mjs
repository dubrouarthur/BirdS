// The waiting sheet while the hosted model's machine starts (waking-data.js, waking-game.js, waking-i18n.js): the
// honest progress curve, the sheet's states, the little game's physics, FR/EN parity. Run: node --test tests/js/
import assert from "node:assert/strict";
import { test } from "node:test";

import * as D from "../../birds/web/static/waking-data.js";
import * as G from "../../birds/web/static/waking-game.js";
import { WAKING_STRINGS } from "../../birds/web/static/waking-i18n.js";

test("the bar follows the elapsed time, eased, and is never full before the model answers", () => {
  assert.equal(D.wakeProgress(0), 0);
  let prev = -1;
  for (const s of [1, 5, 15, 30, 60, 90, 120, 180, 300, 600, 3600, 1e9]) {
    const p = D.wakeProgress(s);
    assert.ok(s > 3600 ? p >= prev : p > prev, `grows at ${s} s`);
    assert.ok(p < D.WAKE_CEIL + 1e-12 && p < 1, `never full at ${s} s`);
    prev = p;
  }
  // honest pace: about half way at a third of the typical start, ~85 % at the typical start
  assert.ok(Math.abs(D.wakeProgress(D.WAKE_TYPICAL_S / 3) - 0.47) < 0.05);
  assert.ok(Math.abs(D.wakeProgress(D.WAKE_TYPICAL_S) - 0.84) < 0.03);
  assert.equal(D.wakeProgress(-5), 0);
  assert.equal(D.wakeProgress("x"), 0);
  const b = D.wakeBar(D.WAKE_TYPICAL_S * 10);
  assert.ok(b.pct <= 97 && b.over && !b.ready);
  assert.deepEqual(D.wakeBar(42, 120, true), { pct: 100, over: false, ready: true });
  assert.equal(D.wakeBar(42.9).seconds, 42);
  assert.equal(D.wakeBar(60).over, false);
});

test("the sheet opens, says « Prêt », closes; closed by the person it does not come back for the same wait", () => {
  let s = D.wakeReduce(null, {});
  assert.equal(s.phase, "closed");
  s = D.wakeReduce(s, { type: "open", key: "t1", queued: true, since: 100 });
  assert.equal(s.phase, "open");
  assert.equal(s.queued, true);
  assert.equal(s.since, 100);
  // the person closes it: the message stays queued, and the same wait never reopens it
  s = D.wakeReduce(s, { type: "close", user: true });
  assert.equal(s.phase, "closed");
  assert.equal(s.dismissed, "t1");
  assert.equal(D.wakeReduce(s, { type: "open", key: "t1" }), s);
  // a new message opens it again
  s = D.wakeReduce(s, { type: "open", key: "t2", queued: true, since: 200 });
  assert.equal(s.phase, "open");
  assert.equal(s.key, "t2");
  // ready, then the automatic close does not count as the person's choice
  s = D.wakeReduce(s, { type: "ready", at: 300 });
  assert.equal(s.phase, "ready");
  s = D.wakeReduce(s, { type: "close", user: false });
  assert.equal(s.phase, "closed");
  assert.equal(s.dismissed, "t1");
  // « ready » on a closed sheet changes nothing; an open sheet takes the next key and keeps « queued »
  assert.equal(D.wakeReduce(s, { type: "ready" }), s);
  let v = D.wakeReduce(D.CLOSED, { type: "open", key: "visit" });
  assert.equal(v.queued, false);
  v = D.wakeReduce(v, { type: "open", key: "t3", queued: true });
  assert.equal(v.key, "t3");
  assert.equal(v.queued, true);
  assert.equal(v.phase, "open");
});

test("the game: a flap lifts Bird, gravity lands it, two flaps in the air at most", () => {
  const g = G.newGame(600, 7);
  assert.equal(g.state, "idle");
  G.step(g, 0.016);
  assert.equal(g.t, 0, "nothing moves before the first flap");
  G.flap(g);
  assert.equal(g.state, "run");
  assert.equal(g.vy, G.FLAP_V);
  g.things = [];
  g.next = 1e9;
  let top = 0;
  for (let i = 0; i < 20; i++) {
    G.step(g, 1 / 60);
    top = Math.max(top, g.y);
  }
  assert.ok(top > 60 && top < 100, `jump height ${top}`);
  G.flap(g); // a second flap in the air
  assert.equal(g.flaps, 2);
  const vy = g.vy;
  G.flap(g); // a third is ignored
  assert.equal(g.vy, vy);
  for (let i = 0; i < 120; i++) G.step(g, 1 / 60);
  assert.equal(g.y, 0);
  assert.equal(g.flaps, 0);
  assert.ok(g.y <= G.H - G.GROUND, "never above the sky");
});

test("the game: hit boxes, a smokestack ends the run, a leaf adds five points, a CO₂ cloud is passed under", () => {
  assert.equal(G.hits({ x: 0, y: 0, w: 10, h: 10 }, { x: 20, y: 0, w: 10, h: 10 }), false);
  assert.equal(G.hits({ x: 0, y: 0, w: 30, h: 30 }, { x: 20, y: 0, w: 10, h: 10 }), true);
  assert.equal(G.hits({ x: 0, y: 0, w: 30, h: 30 }, { x: 27, y: 0, w: 10, h: 10 }), false, "forgiving edges");
  const g = G.newGame(600, 3);
  G.flap(g);
  g.vy = 0;
  g.y = 0;
  g.next = 1e9;
  g.things = [{ kind: "cloud", x: G.BIRD.x, y: 36, w: 44, h: 18 }];
  G.step(g, 1 / 60);
  assert.equal(g.state, "run", "a low cloud is passed under on the ground");
  g.things = [{ kind: "leaf", x: G.BIRD.x + 5, y: 5, w: 14, h: 14 }];
  G.step(g, 1 / 60);
  assert.equal(g.leaves, 1);
  assert.equal(g.things.length, 0);
  assert.ok(g.score >= 5);
  g.things = [{ kind: "stack", x: G.BIRD.x + 4, y: 0, w: 18, h: 40 }];
  G.step(g, 1 / 60);
  assert.equal(g.state, "over");
  const t = g.t;
  G.step(g, 1 / 60);
  assert.equal(g.t, t, "a fallen Bird waits");
  G.flap(g); // play again: a fresh run
  assert.equal(g.state, "run");
  assert.equal(g.score, 0);
  assert.deepEqual(g.things, []);
});

test("the game: a gentle ramp, a capped speed, slow motion, a long frame cut short", () => {
  assert.equal(G.speedAt(0), G.SPEED0);
  assert.ok(G.speedAt(30) > G.speedAt(10));
  assert.equal(G.speedAt(1e6), G.SPEED_MAX);
  assert.equal(G.speedAt(0, 0.6), G.SPEED0 * 0.6);
  const g = G.newGame(600, 1);
  G.flap(g);
  G.step(g, 5); // a tab back from the background: one frame of 1/20 s at most
  assert.ok(g.t <= 0.05 + 1e-9);
});

test("the course can always be played: obstacles leave room to land and flap again", () => {
  const g = G.newGame(800, 42);
  G.flap(g);
  const xs = [];
  for (let i = 0; i < 60 * 120 && g.state === "run"; i++) {
    const before = g.things.length;
    // a perfect player: ignore collisions, only look at the spawned course
    g.y = G.H;
    G.step(g, 1 / 60);
    g.state = "run";
    if (g.things.length > before) {
      const last = g.things[before];
      if (last && last.kind !== "leaf") xs.push({ speed: G.speedAt(g.t), at: g.dist, w: last.w });
    }
  }
  assert.ok(xs.length > 20);
  for (let i = 1; i < xs.length; i++) {
    // both spawned at the same x: the course run between the two spawns, less the first one's width
    const gap = xs[i].at - xs[i - 1].at - xs[i - 1].w;
    // the time between two obstacles is more than a jump (~0.66 s) at that speed
    assert.ok(gap / xs[i].speed > 0.7, `gap ${gap} at ${xs[i].speed}`);
  }
});

test("FR first, EN parity, honest words (energy, no traffic claimed), no apology", () => {
  const fr = Object.keys(WAKING_STRINGS.fr).sort();
  assert.deepEqual(Object.keys(WAKING_STRINGS.en).sort(), fr);
  for (const k of fr) assert.ok(k.startsWith("wake."), k);
  assert.match(WAKING_STRINGS.fr["wake.lead"], /énergie/);
  assert.match(WAKING_STRINGS.fr["wake.lead"], /s'éteignent quand elles ne servent pas/);
  for (const lang of ["fr", "en"])
    for (const v of Object.values(WAKING_STRINGS[lang])) {
      assert.doesNotMatch(v, /trafic|traffic|désolé|sorry|GPU|Hugging/i, v);
      assert.doesNotMatch(v, /endpoint/i, v);
    }
});
