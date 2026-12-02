// « Bird décolle »: the little game of the waiting sheet (waking.js), in the spirit of Chrome's dinosaur. Bird's own
// mark runs along the ground; Space, ↑, a click or a tap makes it flap (twice in the air at most) over smokestacks,
// under low CO₂ clouds, and gathers leaves. Loaded only when the sheet opens. The physics are pure functions
// (tests/js/waking.test.mjs); mountGame() draws them on a canvas at the device's pixel ratio with
// requestAnimationFrame, pauses when the tab is hidden, and takes its colours from the design tokens (light/dark).

export const H = 150; // the world's height in logical units; its width follows the canvas
export const GROUND = 18; // the ground line, from the bottom
export const BIRD = { x: 56, w: 34, h: 30 };
export const GRAVITY = 1700;
export const FLAP_V = 560;
export const AIR_FLAPS = 2; // one from the ground, one more in the air
export const SPEED0 = 230;
export const SPEED_MAX = 470;
export const RAMP = 3.5; // units per second gained each second: gentle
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
    y: 0, vy: 0, flaps: 0, things: [], next: 320,
  }; // prettier-ignore
}

export const speedAt = (t, slow = 1) => Math.min(SPEED_MAX, SPEED0 + RAMP * t) * slow;

/** Space, ↑, a click or a tap: start, flap, or start again after a fall. */
export function flap(g) {
  if (g.state === "over") {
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

/** One step of dt seconds. Returns the game (mutated): its state turns « over » on a hit. */
export function step(g, dt) {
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
    } else g.state = "over";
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
    smoke: v("--wg-smoke", "#e4e4e7"),
    leaf: v("--wg-leaf", "#2c6a4f"),
    sun: v("--wg-sun", "#e29a00"),
  };
}

function draw(ctx, g, c, scale, dpr) {
  const W = g.width;
  ctx.setTransform(dpr * scale, 0, 0, dpr * scale, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const gy = H - GROUND; // the ground line, in canvas coordinates
  // a low sun, far away: it does not move
  ctx.fillStyle = c.sun;
  ctx.globalAlpha = 0.5;
  ctx.beginPath();
  ctx.arc(W - 46, 34, 12, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalAlpha = 1;
  // the ground and its dashes, which scroll
  ctx.strokeStyle = c.line;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(0, gy + 0.5);
  ctx.lineTo(W, gy + 0.5);
  ctx.stroke();
  ctx.fillStyle = c.line;
  const off = g.dist % 46;
  for (let x = -off; x < W; x += 46) ctx.fillRect(x, gy + 6, 10, 1.5);
  for (const thing of g.things) {
    if (thing.kind === "stack") {
      const top = gy - thing.h;
      ctx.fillStyle = c.muted;
      ctx.fillRect(thing.x, top, thing.w, thing.h);
      ctx.fillRect(thing.x - 2, top, thing.w + 4, 4); // the rim
      ctx.fillStyle = c.smoke;
      const drift = (g.t * 18) % 12;
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        ctx.arc(thing.x + thing.w / 2 + i * 7 - drift * 0.3, top - 8 - i * 9 - drift * 0.5, 5 + i * 2, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (thing.kind === "cloud") {
      const y = gy - thing.y - thing.h;
      ctx.fillStyle = c.smoke;
      ctx.beginPath();
      ctx.arc(thing.x + 12, y + 11, 9, 0, Math.PI * 2);
      ctx.arc(thing.x + 24, y + 8, 11, 0, Math.PI * 2);
      ctx.arc(thing.x + 35, y + 11, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = c.muted;
      ctx.font = "600 9px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("CO₂", thing.x + 23, y + 14);
    } else {
      const x = thing.x + 7;
      const y = gy - thing.y - 7;
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(-0.6 + Math.sin(g.t * 4 + thing.x * 0.05) * 0.15);
      ctx.fillStyle = c.leaf;
      ctx.beginPath();
      ctx.ellipse(0, 0, 7, 4, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }
  // Bird: tilted by its climb, wings lifted while it flaps
  ctx.save();
  const bx = BIRD.x;
  const by = gy - g.y - BIRD.h;
  ctx.translate(bx + BIRD.w / 2, by + BIRD.h / 2);
  ctx.rotate(Math.max(-0.35, Math.min(0.3, -g.vy / 1800)));
  ctx.scale(BIRD.w / 64, BIRD.h / 56);
  ctx.translate(-32, -28);
  ctx.fillStyle = c.ink;
  for (const d of MARK) ctx.fill(new Path2D(d));
  ctx.restore();
}

/**
 * The game on `canvas`. opts: { reduced (no motion until asked; then a slow pace), onScore(score, leaves),
 * onOver(score, best) }. Returns { flap(), play(), pause(), destroy(), game }.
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

  const fit = () => {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    const scale = (rect.height || 140) / H;
    canvas.width = Math.round((rect.width || 600) * dpr);
    canvas.height = Math.round((rect.height || 140) * dpr);
    g.width = Math.max(240, (rect.width || 600) / scale);
    dims = { scale, dpr };
    draw(ctx, g, colors, scale, dpr);
  };
  const loop = (now) => {
    frame = 0;
    if (paused || document.hidden || g.state !== "run") return;
    const dt = last ? (now - last) / 1000 : 0;
    last = now;
    step(g, dt);
    draw(ctx, g, colors, dims.scale, dims.dpr);
    if (g.score !== shown) opts.onScore?.((shown = g.score), g.leaves);
    if (g.state === "over") return opts.onOver?.(g.score);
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
    draw(ctx, g, colors, dims.scale, dims.dpr);
  };
  const resize = typeof ResizeObserver === "function" ? new ResizeObserver(fit) : null;
  resize?.observe(canvas);
  document.addEventListener("visibilitychange", onVisible);
  theme?.addEventListener?.("change", recolor);
  // a few still things on the course before the first flap: the scene reads as a game at once
  g.things.push({ kind: "stack", x: 300, y: 0, w: 18, h: 40 }, { kind: "leaf", x: 420, y: 70, w: 14, h: 14 });
  g.next = 420;
  fit();
  return {
    get game() {
      return g;
    },
    flap() {
      paused = false;
      const before = g.state;
      flap(g);
      if (before !== "run") {
        shown = -1;
        g.things = before === "idle" ? g.things : [];
      }
      run();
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
      frame = 0;
      resize?.disconnect();
      document.removeEventListener("visibilitychange", onVisible);
      theme?.removeEventListener?.("change", recolor);
    },
  };
}
