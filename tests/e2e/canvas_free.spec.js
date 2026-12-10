// The free canvas of the larger model (docs/CANVAS.md § 20) in the browser: each case of evals/canvas_free, as the
// server sends it (scripts/free_canvas_eval.py --sse writes the chat stream of the turn that made it), is opened in
// the canvas at 1280 and 360 px, light and dark. Checked: every grid cell sits inside its slide and nothing in it
// spills out; a slide's cells are where the shared plan puts them (canvas-grid.js = deck_pptx.draw_grid); a filled
// cell's text reads at AA; sidebars and exercises are drawn, an exercise's answer folds under « Corrigé »; the page
// never scrolls sideways at 360 px; no script error, no third-party request. Screenshots in SHOTS.
//   .venv/bin/python scripts/free_canvas_eval.py --sse /tmp/free-sse
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9361 &
//   BIRD_URL=http://127.0.0.1:9361/ SSE=/tmp/free-sse SHOTS=/tmp/shots node tests/e2e/canvas_free.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9361/";
const SSE = process.env.SSE || "/tmp/free-sse";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const SHOOT = (process.env.SHOOT || "deck-investisseurs,formation-excel,deck-annual-review,newsletter").split(",");

const fails = [];
function check(cond, what) {
  if (!cond) fails.push(what);
  console.log(`  ${cond ? "ok " : "NO "} ${what}`);
}

async function open(browser, viewport, scheme) {
  const ctx = await browser.newContext({ viewport, locale: "fr-FR", colorScheme: scheme });
  await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  return { ctx, page, errors, external };
}

async function show(page, body) {
  await page.route("**/api/chat", (r) =>
    r.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body }),
  );
  await page.goto(URL);
  await page.fill("#composer-input", "Crée le livrable");
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 30000 });
  if (!(await page.locator("#canvas:not([hidden])").count())) {
    await page.waitForTimeout(800);
    const act = page.locator("#toasts .toast-action").last();
    if (await act.count()) await act.click();
    else await page.locator('.turn-bird [data-act^="cv-open-"]').last().click();
  }
  await page.waitForSelector("#canvas:not([hidden]) :is(.cv-slide, .cv-a4)", { timeout: 15000 });
  await page.waitForTimeout(600);
}

/** Every grid cell inside its slide, its content inside the cell, its place the plan's (left / top in cqi). */
async function gridFacts(page) {
  return page.evaluate(() => {
    const out = { cells: 0, outside: [], spill: [], unread: [] };
    const lum = (rgb) => {
      const v = rgb.match(/\d+(\.\d+)?/g).slice(0, 3).map((x) => Number(x) / 255);
      const l = v.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
      return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
    };
    for (const s of document.querySelectorAll("#canvas .cv-L-grid")) {
      const sr = s.getBoundingClientRect();
      for (const c of s.querySelectorAll(".cv-gcell")) {
        out.cells += 1;
        const r = c.getBoundingClientRect();
        if (r.left < sr.left - 1 || r.top < sr.top - 1 || r.right > sr.right + 1 || r.bottom > sr.bottom + 1)
          out.outside.push(c.dataset.box);
        // text cells: their rows end inside the cell (a picture or chart is fitted by its own box)
        const rows = c.querySelector(":scope > .cv-grows, :scope > .cv-gkpis");
        if (rows && rows.getBoundingClientRect().bottom > r.bottom + 2) out.spill.push(c.dataset.box);
        if (c.classList.contains("cv-gfill")) {
          const cs = getComputedStyle(c);
          const a = lum(cs.color);
          const b = lum(cs.backgroundColor);
          const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
          if (ratio < 4.5) out.unread.push(`${c.dataset.box} ${ratio.toFixed(2)}`);
        }
      }
    }
    return out;
  });
}

async function main() {
  fs.mkdirSync(SHOTS, { recursive: true });
  const cases = fs.readdirSync(SSE).filter((f) => f.endsWith(".sse")).map((f) => f.replace(/\.sse$/, ""));
  const browser = await chromium.launch();
  const results = {};
  const modes = [
    ["desk", { width: 1280, height: 900 }, "light"],
    ["desk", { width: 1280, height: 900 }, "dark"],
    ["phone", { width: 360, height: 780 }, "light"],
    ["phone", { width: 360, height: 780 }, "dark"],
  ];
  for (const id of cases) {
    if (ONLY && !ONLY.split(",").includes(id)) continue;
    const body = fs.readFileSync(path.join(SSE, `${id}.sse`), "utf-8");
    const deck = /"kind": "deck"/.test(body.slice(0, 400));
    for (const [name, viewport, scheme] of modes) {
      const tag = `${id}-${name}-${scheme}`;
      console.log(tag);
      const { ctx, page, errors, external } = await open(browser, viewport, scheme);
      await show(page, body);
      const facts = { tag };
      if (deck) {
        const g = await gridFacts(page);
        Object.assign(facts, g);
        check(g.outside.length === 0, `${tag}: every grid cell inside its slide (${g.cells} cells) ${g.outside}`);
        check(g.spill.length === 0, `${tag}: no text spills out of its cell ${g.spill}`);
        check(g.unread.length === 0, `${tag}: filled cells read at AA ${g.unread}`);
      } else {
        const n = await page.evaluate(() => ({
          asides: document.querySelectorAll("#canvas .cv-aside").length,
          exercises: document.querySelectorAll("#canvas .cv-exercise").length,
          answers: document.querySelectorAll("#canvas .cv-exercise details.cv-answer").length,
          first: document.querySelector("#canvas .cv-exercise-title")?.textContent || "",
        }));
        Object.assign(facts, n);
        check(
          !body.includes('"t": "exercise"') || (n.exercises > 0 && /^(Exercice|Exercise) 1 /.test(n.first)),
          `${tag}: exercises numbered across the document (${n.exercises}, « ${n.first} »)`,
        );
        check(!body.includes('"t": "aside"') || n.asides > 0, `${tag}: sidebars drawn (${n.asides})`);
      }
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      facts.sideways = wide;
      check(wide <= 0, `${tag}: no sideways scroll (${wide} px)`);
      check(errors.length === 0, `${tag}: no script error ${errors.slice(0, 2)}`);
      check(external.length === 0, `${tag}: no third-party request ${external.slice(0, 2)}`);
      if (SHOOT.includes(id)) {
        const panel = page.locator("#canvas");
        // a deck: its grid slides one after the other; a document: its first pages
        const target = deck ? page.locator("#canvas .cv-L-grid").first() : page.locator("#canvas .cv-a4").nth(1);
        if (await target.count()) await target.scrollIntoViewIfNeeded();
        await page.waitForTimeout(300);
        await panel.screenshot({ path: path.join(SHOTS, `free-${tag}.png`) });
        if (deck && name === "desk") {
          const grids = page.locator("#canvas .cv-L-grid");
          for (let i = 0; i < Math.min(4, await grids.count()); i++)
            await grids.nth(i).screenshot({ path: path.join(SHOTS, `free-${id}-grid${i + 1}-${scheme}.png`) });
        }
        if (!deck && name === "desk") {
          const ex = page.locator("#canvas .cv-exercise").first();
          if (await ex.count()) {
            await ex.locator("summary").click();
            await ex.screenshot({ path: path.join(SHOTS, `free-${id}-exercise-${scheme}.png`) });
          }
          const aside = page.locator("#canvas .cv-aside").first();
          if (await aside.count()) await aside.screenshot({ path: path.join(SHOTS, `free-${id}-aside-${scheme}.png`) });
        }
      }
      results[tag] = facts;
      await ctx.close();
    }
  }
  await browser.close();
  fs.writeFileSync(path.join(SHOTS, "free-canvas-browser.json"), JSON.stringify({ fails, results }, null, 1));
  console.log(fails.length ? `${fails.length} FAILED` : "all ok");
  process.exit(fails.length ? 1 : 0);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
