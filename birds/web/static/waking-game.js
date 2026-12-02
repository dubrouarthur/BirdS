// « Bird décolle »: the little game of the waiting sheet (waking.js), in the spirit of Chrome's dinosaur. Bird's own
// mark runs along the ground; Space, ↑, a click or a tap makes it flap (twice in the air at most) over smokestacks,
// under low CO₂ clouds, and gathers leaves. Drawn sober, in thin line like the site's illustrations: only Bird is
// solid ink, the rest is outline in the muted tokens, the leaves the one touch of green. Loaded only when the sheet
// opens and the game is not hidden. The physics are pure functions (tests/js/waking.test.mjs); mountGame() draws them
// on a canvas at the device's pixel ratio with requestAnimationFrame, pauses when the tab is hidden, and takes its
// colours and its type from the design tokens (light/dark).

export const H = 150; // the world's height in logical units; its width follows the canvas
export const GROUND = 18; // the ground line, from the bottom
export const BIRD = { x: 56, w: 34, h: 30 };
export const GRAVITY = 1700;
export const FLAP_V = 560;
export const AIR_FLAPS = 2; // one from the ground, one more in the air
export const SPEED0 = 230;
export const SPEED_MAX = 470;
export const RAMP = 3.5; // units per second gained each second: gentle
export const FIRST_SPAWN_S = 2.5; // the first obstacle appears after this long: the first seconds are for learning
export const OVER_GRACE_MS = 400; // a flap this soon after a fall is the same press, not « play again »
const CEIL = H - GROUND - BIRD.h - 4;
const SLACK = 5; // hit boxes are forgiving

/** A seeded random generator (mulberry32): the same seed, the same course (tests). */
export function rng(seed = 1) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function newGame(width = 600, seed = Date.now(), slow = 1) {
  return {
    width, slow, rand: rng(seed), state: "idle", t: 0, dist: 0, leaves: 0, score: 0,
    y: 0, vy: 0, flaps: 0, things: [], next: SPEED0 * FIRST_SPAWN_S, overAt: 0,
  }; // prettier-ignore
}

/** A few still leaves on the course before the first flap, so the scene reads as a game at once; never an obstacle
 *  within reach (the first one spawns after FIRST_SPAWN_S). */
export function scene(g) {
  g.things.push({ kind: "leaf", x: 190, y: 62, w: 14, h: 14 }, { kind: "leaf", x: 300, y: 80, w: 14, h: 14 });
  return g;
}

const clock = () => globalThis.performance?.now?.() ?? Date.now();

export const speedAt = (t, slow = 1) => Math.min(SPEED_MAX, SPEED0 + RAMP * t) * slow;

/** Space, ↑, a click or a tap: start, flap, or start again after a fall (not within OVER_GRACE_MS of it: the
 *  press that was meant to clear the obstacle must not start a new run at once). `now` in ms (performance.now). */
export function flap(g, now = clock()) {
  if (g.state === "over") {
    if (now - g.overAt < OVER_GRACE_MS) return g;
    Object.assign(g, newGame(g.width, Math.floor(g.rand() * 1e9), g.slow), { state: "run" });
    return g;
  }
  if (g.state === "idle") g.state = "run";
  if (g.y <= 0 || g.flaps < AIR_FLAPS) {
    g.vy = g.y <= 0 ? FLAP_V : FLAP_V * 0.85;
    g.flaps = g.y <= 0 ? 1 : g.flaps + 1;
  }
  return g;
}

/** Axis-aligned boxes {x, y, w, h} (y from the ground up) overlap, with some slack. */
export function hits(a, b, slack = SLACK) {
  return (
    a.x + slack < b.x + b.w && b.x < a.x + a.w - slack && a.y + slack < b.y + b.h && b.y < a.y + a.h - slack
  );
}

export const birdBox = (g) => ({ x: BIRD.x, y: g.y, w: BIRD.w, h: BIRD.h });

/** The wings' frame: 0 lifted, 1 lowered. They beat fast while Bird climbs, slowly as it runs, and rest up in a
 *  glide down or before the first flap. */
export function wingFrame(g) {
  if (g.state !== "run") return 0;
  if (g.y > 0) return g.vy > 0 ? Math.floor(g.t / 0.07) % 2 : 0;
  return Math.floor(g.t / 0.16) % 2;
}

/** A small bob while Bird runs on the ground (logical units, up), none in the air or at rest. */
export const bob = (g) => (g.state === "run" && g.y <= 0 ? Math.abs(Math.sin(g.t * 20)) * 1.6 : 0);

/** The shake and fade of a fall, `ms` after it: an offset in units and the scene's opacity (none when reduced). */
export function crash(ms, reduced = false) {
  if (reduced || ms >= 360 || ms < 0) return { dx: 0, alpha: ms < 0 ? 1 : 0.55 };
  const k = 1 - ms / 360;
  return { dx: Math.sin(ms / 18) * 4 * k, alpha: 1 - 0.45 * (ms / 360) };
}

function spawn(g, speed) {
  const r = g.rand;
  const x = g.width + 20;
  const cloudy = g.t > 12 && r() < 0.28; // low CO₂ clouds only once the first seconds are past
  if (cloudy) g.things.push({ kind: "cloud", x, y: 36 + r() * 8, w: 44, h: 18 });
  else {
    const two = g.t > 25 && r() < 0.3;
    g.things.push({ kind: "stack", x, y: 0, w: two ? 34 : 16 + r() * 6, h: 26 + r() * (two ? 18 : 30) });
  }
  if (r() < 0.55) g.things.push({ kind: "leaf", x: x + speed * 0.45, y: 58 + r() * 34, w: 14, h: 14 });
  // the gap leaves room to land and flap again, whatever the speed
  g.next = speed * (0.95 + r() * 0.75) + 40;
}

/** One step of dt seconds. Returns the game (mutated): its state turns « over » on a hit (at `now`, in ms). */
export function step(g, dt, now = clock()) {
  if (g.state !== "run") return g;
  dt = Math.min(Math.max(0, dt), 1 / 20) * g.slow;
  g.t += dt;
  const speed = speedAt(g.t);
  const dx = speed * dt;
  g.dist += dx;
  g.vy -= GRAVITY * dt;
  g.y = Math.min(CEIL, Math.max(0, g.y + g.vy * dt));
  if (g.y <= 0 && g.vy < 0) ((g.vy = 0), (g.flaps = 0));
  if (g.y >= CEIL && g.vy > 0) g.vy = 0;
  g.next -= dx;
  if (g.next <= 0) spawn(g, speed);
  const me = birdBox(g);
  for (const thing of g.things) {
    thing.x -= dx;
    if (thing.gone || !hits(me, thing, thing.kind === "leaf" ? 0 : SLACK)) continue;
    if (thing.kind === "leaf") {
      thing.gone = true;
      g.leaves += 1;
    } else if (g.state === "run") {
      g.state = "over";
      g.overAt = now;
    }
  }
  g.things = g.things.filter((thing) => thing.x + thing.w > -10 && !thing.gone);
  g.score = Math.floor(g.dist / 60) + g.leaves * 5;
  return g;
}

// ------------------------------------------------------------------ drawing (browser only)

// Bird's mark (64 × 56, facing right), as in the sidebar, the byline and the opening card
const MARK = [
  "M5 49C15 45.5 26 40.5 36 34.5c3-1.8 5.2-5.1 8.4-7.1 3.9-2.4 8.6-1.5 10.8 1.9L61.5 30.4l-5.6 2.3c-1 3.1-3.4 5.7-6.9 7.4C38 45.2 22 49.5 5 49z",
  "M40.5 31.5C38.5 21 30 10.5 14.5 5.5c4.2 6.8 6.2 14.2 8.2 20.9 1.3 4.3 3.3 8.2 6.8 11.3z",
  "M43.5 28.5c.5-7.8 3.8-15.8 10.8-22.3-1 5.9-.3 10.7-.8 15.3-.3 3.2-1.7 5.8-4.6 7.6z",
];

function palette(el) {
  const css = getComputedStyle(el);
  const v = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  return {
    ink: v("--wg-ink", "#0d0d10"),
    muted: v("--wg-muted", "#52525b"),
    line: v("--wg-line", "#d4d4d8"),
    faint: v("--wg-faint", "#e4e4e7"),
    leaf: v("--wg-leaf", "#2c6a4f"),
    card: v("--wg-card", "#ffffff"),
    font: css.fontFamily || "system-ui, sans-serif", // the app's own type (DM Sans)
  };
}

/**
 * The CO₂ label's size in world units: 8 px on screen at the scene's heights (92, 112 and 124 px: the world drawn at
 * 0.61 to 0.83), never larger than its cloud (13.5 units).
 */
export const co2Px = (scale) => Math.min(13.5, Math.max(8.5, 8 / scale));

/** A leaf in thin line, like the site's drawings: an outline, a faint fill, its midrib. */
function leafAt(ctx, c, x, y, turn) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(turn);
  ctx.beginPath();
  ctx.moveTo(-7, 0);
  ctx.quadraticCurveTo(0, -6, 7, 0);
  ctx.quadraticCurveTo(0, 6, -7, 0);
  const alpha = ctx.globalAlpha;
  ctx.globalAlpha = alpha * 0.16;
  ctx.fillStyle = c.leaf;
  ctx.fill();
  ctx.globalAlpha = alpha;
  ctx.strokeStyle = c.leaf;
  ctx.lineWidth = 1.2;
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(-5, 0);
  ctx.lineTo(5, 0);
  ctx.lineWidth = 0.8;
  ctx.stroke();
  ctx.restore();
}

function draw(ctx, g, c, scale, dpr, fx = { dx: 0, alpha: 1 }, label = "") {
  const W = g.width;
  ctx.setTransform(dpr * scale, 0, 0, dpr * scale, 0, 0);
  ctx.clearRect(0, 0, W, H);
  ctx.save();
  ctx.translate(fx.dx, 0);
  ctx.globalAlpha = fx.alpha;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  const gy = H - GROUND; // the ground line, in canvas coordinates
  // a far sun, a thin circle that does not move
  ctx.strokeStyle = c.line;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.arc(W - 40, 30, 9, 0, Math.PI * 2);
  ctx.stroke();
  // the ground: one hairline, and sparse ticks that scroll
  ctx.beginPath();
  ctx.moveTo(0, gy);
  ctx.lineTo(W, gy);
  ctx.stroke();
  ctx.strokeStyle = c.faint;
  const off = g.dist % 64;
  ctx.beginPath();
  for (let x = -off; x < W; x += 64) {
    ctx.moveTo(x, gy + 6);
    ctx.lineTo(x + 8, gy + 6);
  }
  ctx.stroke();
  for (const thing of g.things) {
    if (thing.kind === "stack") {
      // a smokestack in outline, its rim, three rings of smoke drifting up
      const top = gy - thing.h;
      ctx.fillStyle = c.card;
      ctx.strokeStyle = c.muted;
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      ctx.rect(thing.x, top + 3, thing.w, thing.h - 3);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(thing.x - 2, top + 1);
      ctx.lineTo(thing.x + thing.w + 2, top + 1);
      ctx.stroke();
      ctx.strokeStyle = c.line;
      ctx.lineWidth = 1;
      const drift = (g.t * 14) % 12;
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        ctx.arc(thing.x + thing.w / 2 + i * 6 - drift * 0.3, top - 7 - i * 8 - drift * 0.5, 3 + i * 1.6, 0, Math.PI * 2);
        ctx.stroke();
      }
    } else if (thing.kind === "cloud") {
      // a low CO₂ cloud: one outline, its label in the app's type
      const y = gy - thing.y - thing.h;
      ctx.fillStyle = c.card;
      ctx.strokeStyle = c.muted;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.arc(thing.x + 12, y + 12, 7, Math.PI * 0.5, Math.PI * 1.5);
      ctx.arc(thing.x + 24, y + 9, 10, Math.PI * 1.1, Math.PI * 1.9);
      ctx.arc(thing.x + 35, y + 12, 7, Math.PI * 1.5, Math.PI * 0.5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = c.muted;
      ctx.font = `600 ${co2Px(scale).toFixed(2)}px ${c.font}`;
      ctx.textAlign = "center";
      ctx.fillText("CO₂", thing.x + 23.5, y + 15);
    } else {
      leafAt(ctx, c, thing.x + 7, gy - thing.y - 7, -0.6 + Math.sin(g.t * 3 + thing.x * 0.05) * 0.12);
    }
  }
  // Bird: its own mark in ink, tilted by its climb, its wings beating in two frames, a small bob as it runs
  ctx.save();
  const bx = BIRD.x;
  const by = gy - g.y - BIRD.h - bob(g);
  ctx.translate(bx + BIRD.w / 2, by + BIRD.h / 2);
  ctx.rotate(Math.max(-0.35, Math.min(0.3, -g.vy / 1800)));
  ctx.scale(BIRD.w / 64, BIRD.h / 56);
  ctx.translate(-32, -28);
  ctx.fillStyle = c.ink;
  ctx.fill(new Path2D(MARK[0]));
  if (wingFrame(g)) {
    // lowered: the wings fold down under their root on the back (≈ 42, 31), shorter
    ctx.translate(42, 31);
    ctx.scale(1, -0.55);
    ctx.translate(-42, -31);
  }
  ctx.fill(new Path2D(MARK[1]));
  ctx.fill(new Path2D(MARK[2]));
  ctx.restore();
  ctx.restore();
  if (g.state === "over" && label) {
    // « Touché »: a quiet label over the still scene, in the app's type
    // 12 px on screen whatever the scene's scale (a phone draws the world smaller)
    const size = Math.max(12, 12 / scale);
    ctx.font = `600 ${size.toFixed(2)}px ${c.font}`;
    const ph = size * 2;
    const w = ctx.measureText(label).width + size * 1.8;
    const x = (W - w) / 2;
    const y = H / 2 - 20 - ph / 2;
    ctx.fillStyle = c.card;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, ph, ph / 2);
    else ctx.rect(x, y, w, ph);
    ctx.fill();
    ctx.strokeStyle = c.line;
    ctx.lineWidth = 1 / scale;
    ctx.stroke();
    ctx.fillStyle = c.ink;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(label, W / 2, y + ph / 2 + 0.5);
    ctx.textBaseline = "alphabetic";
  }
}

/**
 * The game on `canvas`. opts: { reduced (no motion until asked; then a slow pace; no shake on a fall),
 * label (the word drawn on a fall, « Touché »), onScore(score, leaves), onOver(score) }.
 * Returns { flap(), play(), pause(), destroy(), game }.
 */
export function mountGame(canvas, opts = {}) {
  const ctx = canvas.getContext("2d");
  let g = newGame(600, Date.now(), opts.reduced ? 0.6 : 1);
  let colors = palette(canvas);
  let frame = 0;
  let last = 0;
  let shown = -1;
  let paused = false;
  let dims = { scale: 1, dpr: 1 };
  let fall = 0; // the frame of the fall's shake and fade
  const label = opts.label || "";
  const paint = (fx) => draw(ctx, g, colors, dims.scale, dims.dpr, fx || overFx(), label);
  const overFx = () => (g.state === "over" ? crash(1e9) : undefined);

  const fit = () => {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    const scale = (rect.height || 140) / H;
    canvas.width = Math.round((rect.width || 600) * dpr);
    canvas.height = Math.round((rect.height || 140) * dpr);
    g.width = Math.max(240, (rect.width || 600) / scale);
    dims = { scale, dpr };
    paint();
  };
  // the fall: a short shake and fade (reduced motion: straight to the still scene), then « Touché »
  const shake = (now) => {
    fall = 0;
    if (g.state !== "over") return;
    const ms = now - g.overAt;
    paint(crash(ms, !!opts.reduced));
    if (ms < 360 && !opts.reduced) fall = requestAnimationFrame(shake);
  };
  const loop = (now) => {
    frame = 0;
    if (paused || document.hidden || g.state !== "run") return;
    const dt = last ? (now - last) / 1000 : 0;
    last = now;
    step(g, dt, now);
    if (g.score !== shown) opts.onScore?.((shown = g.score), g.leaves);
    if (g.state === "over") {
      shake(now);
      return opts.onOver?.(g.score);
    }
    paint();
    frame = requestAnimationFrame(loop);
  };
  const run = () => {
    if (!frame && !paused && g.state === "run") {
      last = 0;
      frame = requestAnimationFrame(loop);
    }
  };
  const onVisible = () => (document.hidden ? (cancelAnimationFrame(frame), (frame = 0)) : run());
  const theme = window.matchMedia?.("(prefers-color-scheme: dark)");
  const recolor = () => {
    colors = palette(canvas);
    paint();
  };
  const resize = typeof ResizeObserver === "function" ? new ResizeObserver(fit) : null;
  resize?.observe(canvas);
  document.addEventListener("visibilitychange", onVisible);
  theme?.addEventListener?.("change", recolor);
  scene(g); // a few still leaves before the first flap; the first obstacle comes after FIRST_SPAWN_S
  fit();
  return {
    get game() {
      return g;
    },
    flap() {
      paused = false;
      const before = g.state;
      flap(g, performance.now());
      if (g.state === "over") return false; // too soon after a fall: the same press
      if (before !== "run") {
        shown = -1;
        cancelAnimationFrame(fall);
        fall = 0;
        if (before === "over") scene(g);
      }
      run();
      return true;
    },
    pause() {
      paused = true;
      cancelAnimationFrame(frame);
      frame = 0;
    },
    play() {
      paused = false;
      run();
    },
    recolor,
    destroy() {
      cancelAnimationFrame(frame);
      cancelAnimationFrame(fall);
      frame = 0;
      resize?.disconnect();
      document.removeEventListener("visibilitychange", onVisible);
      theme?.removeEventListener?.("change", recolor);
    },
  };
}
