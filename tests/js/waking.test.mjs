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

test("a start is estimated at ten minutes: clock, minutes left and the reminder's states", () => {
  assert.equal(D.WAKE_TYPICAL_S, 600);
  assert.equal(D.wakeClock(42.9), "42 s");
  assert.equal(D.wakeClock(185), "3 min 05 s");
  assert.equal(D.wakeLeftMin(0), 10);
  assert.equal(D.wakeLeftMin(61), 9);
  assert.equal(D.wakeLeftMin(599), 1);
  assert.equal(D.wakeLeftMin(600), 0);
  assert.equal(D.wakeLeftMin(4000), 0);
  assert.equal(D.wakeBar(601).over, true);
  assert.equal(D.remindState(undefined, false), "off"); // a browser without notifications
  assert.equal(D.remindState("default", false), "ask");
  assert.equal(D.remindState("granted", false), "ask");
  assert.equal(D.remindState("granted", true), "on");
  assert.equal(D.remindState("denied", true), "denied");
  for (const lang of ["fr", "en"])
    for (const k of ["wake.usual", "wake.left", "wake.remind", "wake.remind.on", "wake.remind.note", "wake.remind.denied", "wake.remind.title", "wake.remind.body", "wake.remind.body.idle"])
      assert.ok(WAKING_STRINGS[lang][k], `${lang} ${k}`);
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
  G.step(g, 1 / 60, 10_000);
  assert.equal(g.state, "over");
  assert.equal(g.overAt, 10_000);
  const t = g.t;
  G.step(g, 1 / 60, 10_016);
  assert.equal(g.t, t, "a fallen Bird waits");
  G.flap(g, 10_000 + G.OVER_GRACE_MS); // play again: a fresh run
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

test("the first seconds are for learning: no obstacle within reach, a single first flap survives 2 s", () => {
  for (const width of [240, 430, 600, 1000])
    for (const seed of [1, 2, 3, 7, 42, 99, 1234]) {
      const g = G.scene(G.newGame(width, seed));
      assert.ok(g.things.every((x) => x.kind === "leaf"), "only leaves before the first flap");
      G.flap(g, 0);
      let firstObstacle = null;
      for (let i = 0; i < 60 * 3; i++) {
        G.step(g, 1 / 60, i * 16);
        if (firstObstacle == null && g.things.some((x) => x.kind !== "leaf")) firstObstacle = g.t;
        if (g.t <= 2) assert.equal(g.state, "run", `alive at ${g.t.toFixed(2)} s (width ${width}, seed ${seed})`);
      }
      assert.ok(firstObstacle == null || firstObstacle >= G.FIRST_SPAWN_S - 0.05, `first obstacle at ${firstObstacle}`);
    }
});

test("a flap right after a fall is ignored (the same press), a later one starts again", () => {
  const g = G.newGame(600, 5);
  G.flap(g, 0);
  g.y = 0;
  g.vy = 0;
  g.things = [{ kind: "stack", x: G.BIRD.x + 4, y: 0, w: 18, h: 40 }];
  G.step(g, 1 / 60, 5000);
  assert.equal(g.state, "over");
  G.flap(g, 5000 + 120);
  assert.equal(g.state, "over", "120 ms later: still the fall");
  G.flap(g, 5000 + G.OVER_GRACE_MS - 1);
  assert.equal(g.state, "over");
  G.flap(g, 5000 + G.OVER_GRACE_MS);
  assert.equal(g.state, "run");
  assert.equal(G.OVER_GRACE_MS, 400);
});

test("the wings beat in two frames, Bird bobs as it runs, the fall shakes then fades (still with reduced motion)", () => {
  const g = G.newGame(600, 1);
  assert.equal(G.wingFrame(g), 0, "at rest: wings up");
  assert.equal(G.bob(g), 0);
  G.flap(g, 0);
  const frames = new Set();
  for (let i = 0; i < 12; i++) {
    G.step(g, 1 / 60, i * 16);
    if (g.vy > 0) frames.add(G.wingFrame(g));
  }
  assert.deepEqual([...frames].sort(), [0, 1], "both frames while climbing");
  g.y = 0;
  g.vy = 0;
  const bobs = [0.01, 0.05, 0.09, 0.13].map((t) => G.bob({ ...g, t }));
  assert.ok(bobs.some((b) => b > 0.5) && bobs.every((b) => b >= 0 && b <= 1.6), "a small bob on the ground");
  const a = G.crash(40);
  assert.ok(a.dx !== 0 && a.alpha < 1 && a.alpha > 0.55, "a shake while it fades");
  assert.deepEqual(G.crash(400), { dx: 0, alpha: 0.55 }, "then a still, faded scene");
  assert.deepEqual(G.crash(40, true), { dx: 0, alpha: 0.55 }, "reduced motion: no shake");
});

test("the record is kept the moment a run beats it, so a sheet closed mid-run never loses it", () => {
  let stored = 12;
  const writes = [];
  const k = D.bestKeeper(() => stored, (n) => writes.push((stored = n)));
  k.start();
  for (const n of [3, 8, 12]) k.score(n);
  assert.deepEqual(writes, [], "not beaten yet");
  k.score(13); // mid-run: written now, before any fall (« Prêt », « Fermer » or Échap may close the sheet next)
  assert.equal(stored, 13);
  k.score(20);
  assert.equal(stored, 20);
  assert.equal(k.over(20), true, "a new record over the earlier 12");
  k.start();
  assert.equal(k.over(5), false);
  assert.equal(stored, 20);
  // the very first score is a score, not « a new record »
  let none = 0;
  const first = D.bestKeeper(() => none, (n) => (none = n));
  first.start();
  assert.equal(first.over(4), false);
  assert.equal(none, 4);
  // a private window: storage that throws is the caller's business (waking.js catches), the keeper still counts
  const broken = D.bestKeeper(() => "x", () => {});
  assert.equal(broken.best, 0);
  assert.equal(broken.score(3), 3);
});

test("health while the sheet is open: ready says « Prêt », down closes it for the paused card, the rest waits", () => {
  assert.equal(D.wakeHealth({ model_state: "ready" }), "ready");
  assert.equal(D.wakeHealth({ model_state: "down" }), "close");
  for (const ms of ["waking", "probing", undefined]) assert.equal(D.wakeHealth({ model_state: ms }), "wait");
  assert.equal(D.wakeHealth(null), "wait");
  assert.equal(D.WAKE_FIRST_POLL_MS, 1000);
  // the server's first sighting of the start: the bar counts from it, within sane bounds
  const now = 1_800_000_000_000;
  assert.equal(D.wakeSince({ waking_since: now / 1000 - 40 }, now), now - 40_000);
  assert.equal(D.wakeSince({ waking_since: now / 1000 + 30 }, now), now, "never in the future");
  assert.equal(D.wakeSince({ waking_since: now / 1000 - 7200 }, now), 0, "stale: ignored");
  assert.equal(D.wakeSince({ waking_since: null }, now), 0);
  assert.equal(D.wakeSince({}, now), 0);
});

test("the sheet never claims the composer can be reached behind it; touch has its own hint", () => {
  assert.doesNotMatch(WAKING_STRINGS.fr["wake.write"], /déjà écrire/);
  assert.doesNotMatch(WAKING_STRINGS.en["wake.write"], /already write/);
  assert.match(WAKING_STRINGS.fr["wake.game.hint.touch"], /^Touchez pour battre des ailes/);
  assert.match(WAKING_STRINGS.en["wake.game.hint.touch"], /^Tap/);
});

test("« Masquer le jeu »: shown by default, hidden for good once chosen, « Jouer en attendant » brings it back", () => {
  assert.equal(D.gameShown(undefined), true);
  assert.equal(D.gameShown({ lang: "fr" }), true);
  const prefs = { lang: "en", welcomed: true };
  const off = D.withGame(prefs, false);
  assert.equal(off.wakeGame, "off");
  assert.equal(D.gameShown(off), false);
  assert.equal(off.lang, "en", "the other prefs are kept");
  assert.equal(prefs.wakeGame, undefined, "never mutates the prefs it is given");
  const on = D.withGame(off, true);
  assert.equal(D.gameShown(on), true);
  assert.ok(!("wakeGame" in on), "shown again: nothing left behind");
  assert.deepEqual(D.withGame(null, false), { wakeGame: "off" });
  for (const lang of ["fr", "en"])
    for (const k of ["wake.game.hide", "wake.game.hide.aria", "wake.game.show", "wake.game.hidden", "wake.game.shown"])
      assert.ok(WAKING_STRINGS[lang][k], `${lang} ${k}`);
  assert.equal(WAKING_STRINGS.fr["wake.game.hide"], "Masquer le jeu");
  assert.equal(WAKING_STRINGS.en["wake.game.hide"], "Hide the game");
  assert.equal(WAKING_STRINGS.fr["wake.game.show"], "Jouer en attendant");
});

test("the CO₂ label stays readable (8 px on screen) at every scene height, and inside its cloud", () => {
  for (const h of [92, 112, 124]) {
    const scale = h / G.H;
    assert.ok(G.co2Px(scale) * scale >= 7.99, `${h} px: ${(G.co2Px(scale) * scale).toFixed(2)} px on screen`);
    assert.ok(G.co2Px(scale) <= 13.5, `${h} px: fits its cloud`);
  }
});

test("one close lasts the whole start: the key is the machine's start, never a turn", () => {
  const health = { model_state: "waking", waking_since: 1764680000.7 };
  const key = D.wakeEpisode(health);
  assert.equal(key, "start:1764680000");
  assert.equal(D.wakeEpisode({ model_state: "waking" }), "start:page");
  assert.equal(D.wakeEpisode(null), "start:page");
  // the person closes the sheet; a message sent later in the same start does not bring it back
  let s = D.wakeReduce(D.CLOSED, { type: "open", key, since: 1 });
  s = D.wakeReduce(s, { type: "close", user: true });
  const after = D.wakeReduce(s, { type: "open", key: D.wakeEpisode(health), queued: true });
  assert.equal(after.phase, "closed");
  // a new start (another waking_since) may show it again
  assert.equal(D.wakeReduce(s, { type: "open", key: D.wakeEpisode({ waking_since: 1764690000 }) }).phase, "open");
});

test("one wording for « you can write now »: the card and the sheet say the message goes once Bird is ready", () => {
  assert.equal(WAKING_STRINGS.fr["wake.write"], "Votre message partira dès que Bird est prêt.");
  assert.equal(WAKING_STRINGS.en["wake.write"], "Your message will go as soon as Bird is ready.");
  for (const lang of ["fr", "en"]) assert.ok(!/ferm|close/i.test(WAKING_STRINGS[lang]["wake.write"]), lang);
});
