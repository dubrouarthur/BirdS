// Compiled table UI spec on the demo server (owner report 04/12/2026, « fais pour tous les episodes »): a sourced
// answer on a fictional programme, then the follow-up runs the real Compile team on two fictional pages. Checks: the
// live board shows what Bird does, the answer holds a table with a Source column, « non trouvé » and the « N trouvés
// sur M au total » count (never « diffusés »: an announced total holds episodes not yet shown), the table card (mod-matrix) and the research card are under it, the next steps are things
// Bird does itself (never « donnez-moi les dates »), no third-party request, no horizontal scroll; light / dark,
// 360 px and desktop.
//
//   .venv/bin/python scripts/serve.py --demo --port 9263 &
//   BIRD_URL=http://127.0.0.1:9263/ SHOTS=/tmp/compile-shots node scripts/compile_ui_smoke.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9263/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "compile-shots");
const ASK = "Quelles sont les audiences de La Grande Académie ?";
const FOLLOW = "fais pour tous les episodes";
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function shot(page, name, sel) {
  fs.mkdirSync(SHOTS, { recursive: true });
  const file = path.join(SHOTS, `${name}.png`);
  const el = sel ? page.locator(sel).last() : null;
  if (el && (await el.count())) {
    await el.scrollIntoViewIfNeeded().catch(() => {});
    await el.screenshot({ path: file });
  } else await page.screenshot({ path: file, fullPage: false });
  return file;
}

async function send(page, words) {
  await page.fill("#composer-input", words);
  await page.locator("#btn-send").click(); // on a phone, Enter makes a new line
  await page.waitForTimeout(400);
}

async function run(browser, size, theme) {
  const tag = `${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: "fr-FR", colorScheme: theme, ...size[1] });
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 5000 }).catch(() => {});

  await send(page, ASK);
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(400);
  const first = await page.locator(".turn-bird").last().innerText().catch(() => "");
  check(/\[1\]|¹|1/.test(first) && /Grande Académie/.test(first), `${tag}: turn 1 is a sourced answer`);

  await send(page, FOLLOW);
  let boardShot = false;
  for (let i = 0; i < 100; i++) {
    await page.waitForTimeout(150);
    if (!boardShot && (await page.locator(".rsb").count())) {
      await page.waitForTimeout(600);
      await shot(page, `board-${tag}`, ".rsb").catch(() => {});
      boardShot = true;
    }
    if (i > 4 && (await page.locator("#btn-send:not([hidden])").count())) break;
  }
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(700);

  const body = await page.locator("main, body").first().innerText();
  check(/Source/.test(body) && /Prime 1/.test(body), `${tag}: a table with a Source column`);
  check(/non trouvé/.test(body), `${tag}: a missing cell says « non trouvé »`);
  check(/4 épisodes trouvés sur 12 au total/.test(body), `${tag}: the count found against the total a source writes`);
  check(/Ce que Bird a fait/.test(body), `${tag}: what Bird did`);
  check(!/Ce que je vous demande|donnez-moi les dates/i.test(body), `${tag}: never asks for the public data`);
  const kinds = await page.locator(".widget.mod").evaluateAll((els) => els.map((e) => e.className.split(" ").pop()));
  check(kinds.includes("mod-matrix"), `${tag}: the table card (${kinds.join(" ")})`);
  check(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    `${tag}: no horizontal scroll`,
  );
  check(outside.length === 0, `${tag}: no third-party request (${outside.slice(0, 2).join(", ")})`);
  check(errors.length === 0, `${tag}: no console error (${errors.slice(0, 2).join(" | ")})`);

  const answer = page.locator(".turn-bird").last();
  if (await answer.count()) {
    await answer.scrollIntoViewIfNeeded().catch(() => {});
    await answer.screenshot({ path: path.join(SHOTS, `answer-${tag}.png`) }).catch(() => {});
  }
  await shot(page, `card-table-${tag}`, ".mod-matrix");
  await shot(page, `page-${tag}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  const sizes = [
    ["desk", { viewport: { width: 1280, height: 900 } }],
    ["m360", { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }],
  ];
  for (const size of sizes) for (const theme of ["light", "dark"]) await run(browser, size, theme);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} failure(s)` : "\nall checks passed");
  process.exit(failures.length ? 1 : 0);
})();
