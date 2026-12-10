// Bird AI Studio performance check (docs/STUDIO.md « Performance »): the Tester under a synthetic stream and typing
// in the instructions, against a running demo app. Fails (exit 1) when a threshold of the plan is passed.
//   node scripts/studio_perf.js                      (http://127.0.0.1:9481/, the e2e's port)
//   URL=http://127.0.0.1:9781/ TURNS=8 node scripts/studio_perf.js
// The stream: 241 deltas of ≈ 4 characters, 12 ms apart (≈ 2.9 s, like a real model), served by a fetch stub in the
// page for /api/chat (the server is not measured here: its endpoints answer in 2–30 ms). Per turn: layout + style
// time (CDP Performance), long tasks (> 50 ms), janky frames (> 34 ms between two frames), wall time; at turn 4 the
// log is scrolled up and a word of turn 1 selected mid-stream: both must stay. Typing: 2 800 characters of
// instructions at 360 px, 120 keystrokes: DOM mutations per key, input-handler time (p95, max).
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const { navTo } = require("../tests/e2e/nav-ui"); // the profile menu's entries (UI/UX batch B)

const URL = process.env.URL || "http://127.0.0.1:9481/";
const TURNS = Number(process.env.TURNS || 8);
const STRICT = process.env.STRICT !== "0";
const LIMITS = { layoutMs: 150, longTasks50: 0, jank: 3, ratio: 0.1, keyMutations: 1, keyP95: 0.3, keyMax: 4 };

function stub() {
  // a stream like a model's: 241 deltas of ≈ 4 characters every 12 ms, Markdown blocks and a list
  const words = "Voici **le point** sur la réunion : décisions, actions et responsables, avec les dates. ".repeat(12);
  window.__sdStream = true;
  const real = window.fetch;
  window.fetch = function (url, opts) {
    if (!window.__sdStream || String(url) !== "/api/chat") return real.apply(this, arguments);
    const enc = new TextEncoder();
    let i = 0;
    const parts = [];
    for (let k = 0; k < 241; k += 1) parts.push(k % 40 === 39 ? "\n\n- " : words.slice((k * 4) % words.length, ((k * 4) % words.length) + 4));
    window.__sdStart = performance.now();
    const body = new ReadableStream({
      start(ctl) {
        ctl.enqueue(enc.encode(`data: ${JSON.stringify({ type: "studio", agent: { id: "x", name: "Perf", color: "teal" }, skills: [], tools: {} })}\n\n`));
        const tick = () => {
          if (opts?.signal?.aborted) return ctl.close();
          if (i >= parts.length) {
            ctl.enqueue(enc.encode(`data: ${JSON.stringify({ type: "answer", content: parts.join("") })}\n\ndata: {"type":"done"}`)); // last frame: no blank line
            window.__sdEnd = performance.now();
            return ctl.close();
          }
          ctl.enqueue(enc.encode(`data: ${JSON.stringify({ type: "delta", content: parts[i] })}\n\n`));
          i += 1;
          setTimeout(tick, 12);
        };
        setTimeout(tick, 12);
      },
    });
    return Promise.resolve(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
  };
  window.__sdFrames = [];
  window.__sdLong = [];
  new PerformanceObserver((list) => list.getEntries().forEach((e) => window.__sdLong.push(e.duration))).observe({ type: "longtask", buffered: false });
  let last = performance.now();
  const loop = (now) => {
    window.__sdFrames.push(now - last);
    last = now;
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

async function metrics(cdp) {
  const got = await cdp.send("Performance.getMetrics");
  const m = Object.fromEntries(got.metrics.map((x) => [x.name, x.value]));
  return (m.LayoutDuration + m.RecalcStyleDuration) * 1000;
}

async function openNew(page) {
  await navTo(page, "#nav-studio");
  await page.waitForSelector(".sd-tpl-btn, #sd-new");
  if (await page.locator('.sd-tpl-btn[data-template="blank"]').count()) await page.click('.sd-tpl-btn[data-template="blank"]');
  else await page.click("#sd-new");
  await page.waitForSelector("#sd-name");
  await page.fill("#sd-name", "Perf");
}

async function tester(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  const page = await ctx.newPage();
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  await page.addInitScript(stub);
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await openNew(page);
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Performance.enable");
  const rows = [];
  let kept = null;
  for (let turn = 1; turn <= TURNS; turn += 1) {
    await page.evaluate(() => ((window.__sdFrames = []), (window.__sdLong = [])));
    const before = await metrics(cdp);
    const t0 = Date.now();
    await page.fill("#sd-test-input", `Question ${turn}`);
    await page.click("#sd-test-send");
    if (turn === 4) {
      await page.waitForTimeout(900);
      kept = await page.evaluate(async () => {
        const log = document.getElementById("sd-test-log");
        log.scrollTop = 0;
        const first = log.querySelector(".sd-msg-body p, .sd-msg-body");
        const range = document.createRange();
        range.selectNodeContents(first);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        await new Promise((r) => setTimeout(r, 300));
        return { scrollTop: log.scrollTop, selection: String(getSelection()).length };
      });
    }
    await page.waitForFunction((n) => {
      const done = window.__sdEnd > window.__sdStart && document.querySelectorAll(".sd-msg-bot").length >= n && !document.querySelector("#sd-test-send.is-stop") && !document.querySelector("#sd-test-send[disabled]");
      if (done) window.__sdDone = performance.now();
      return done;
    }, turn, { timeout: 30000, polling: "raf" });
    const t = await page.evaluate(() => ({ wall: (window.__sdDone - window.__sdStart) / 1000, stream: (window.__sdEnd - window.__sdStart) / 1000 }));
    const wall = t.wall;
    void t0;
    const layout = (await metrics(cdp)) - before;
    const got = await page.evaluate(() => ({ frames: window.__sdFrames.filter((d) => d > 34).length, long: window.__sdLong.filter((d) => d > 50).length, maxLong: Math.max(0, ...window.__sdLong) }));
    rows.push({ turn, layoutMs: Math.round(layout), longTasks: got.long, maxLong: Math.round(got.maxLong), jank: got.frames, streamS: Number(t.stream.toFixed(2)), wallS: Number(wall.toFixed(2)) });
    await page.evaluate(() => getSelection().removeAllRanges());
  }
  await ctx.close();
  return { rows, kept };
}

async function typing(browser) {
  const ctx = await browser.newContext({ viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await page.click("#btn-menu");
  await openNew(page);
  await page.fill("#sd-instructions", "Réponds en puces courtes et cite la source. ".repeat(64).slice(0, 2800));
  await page.waitForTimeout(300);
  const got = await page.evaluate(async () => {
    const area = document.getElementById("sd-instructions");
    const root = document.getElementById("view-studio-body");
    const times = [];
    const muts = [];
    for (let i = 0; i < 120; i += 1) {
      let n = 0;
      const mo = new MutationObserver((list) => (n += list.length));
      mo.observe(root, { subtree: true, childList: true, attributes: true, characterData: true });
      area.value += i % 9 === 8 ? " " : "a";
      const t0 = performance.now();
      area.dispatchEvent(new Event("input", { bubbles: true }));
      times.push(performance.now() - t0);
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      mo.disconnect();
      muts.push(n);
    }
    times.sort((a, b) => a - b);
    return { p95: times[Math.floor(times.length * 0.95)], max: times.at(-1), mutations: muts.sort((a, b) => a - b)[Math.floor(muts.length / 2)], mutationsMax: Math.max(...muts) };
  });
  await ctx.close();
  return got;
}

(async () => {
  const browser = await chromium.launch();
  const t = await tester(browser);
  const k = await typing(browser);
  await browser.close();
  console.table(t.rows);
  console.log("scroll up and selection during a stream (turn 4):", JSON.stringify(t.kept));
  console.log("typing at 360 px, 2 800 characters:", JSON.stringify({ p95Ms: Number(k.p95.toFixed(3)), maxMs: Number(k.max.toFixed(2)), mutationsMedian: k.mutations, mutationsMax: k.mutationsMax }));
  const last = t.rows.at(-1);
  const first = t.rows[0];
  const fails = [];
  for (const r of t.rows) {
    if (r.layoutMs >= LIMITS.layoutMs) fails.push(`turn ${r.turn}: layout + style ${r.layoutMs} ms ≥ ${LIMITS.layoutMs}`);
    if (r.longTasks > LIMITS.longTasks50) fails.push(`turn ${r.turn}: ${r.longTasks} long task(s) > 50 ms`);
    if (r.jank > LIMITS.jank) fails.push(`turn ${r.turn}: ${r.jank} janky frames > ${LIMITS.jank}`);
    if (r.wallS > r.streamS + 0.15) fails.push(`turn ${r.turn}: ${r.wallS} s on screen for a ${r.streamS} s stream`);
  }
  if (Math.abs(last.wallS - first.wallS) / first.wallS > LIMITS.ratio) fails.push(`turn ${last.turn} vs turn 1: ${last.wallS} s vs ${first.wallS} s`);
  if (!t.kept || t.kept.scrollTop > 40 || t.kept.selection === 0) fails.push(`scroll or selection lost during a stream: ${JSON.stringify(t.kept)}`);
  if (k.mutations > LIMITS.keyMutations) fails.push(`typing: ${k.mutations} DOM mutations per key`);
  if (k.p95 >= LIMITS.keyP95) fails.push(`typing: p95 ${k.p95.toFixed(2)} ms`);
  if (k.max >= LIMITS.keyMax) fails.push(`typing: max ${k.max.toFixed(2)} ms`);
  console.log(fails.length ? `\n${fails.length} over the limits:\n  ${fails.join("\n  ")}` : "\nall within the limits");
  process.exit(fails.length && STRICT ? 1 : 0);
})().catch((e) => (console.error(e), process.exit(2)));
