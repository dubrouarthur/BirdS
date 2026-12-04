// The retry ladder in the real page (birds/harness/persist.py): one demo turn per ask, « Ce que Bird a fait » opened,
// each new try tagged; light / dark, 360 px and desktop; no third-party request.
//
//   .venv/bin/python scripts/persist_demo.py --port 9271 &
//   BIRD_URL=http://127.0.0.1:9271/ SHOTS=docs/screenshots node scripts/persist_ui_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9271/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "persist-shots");
const ASKS = [
  ["star", "audiences de la Star Academy 2025"],
  ["maradona", "qui était maradonna"],
];
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function run(browser, size, theme, [slug, ask]) {
  const tag = `${slug}-${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: "fr-FR", colorScheme: theme, ...size[1] });
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 5000 }).catch(() => {});
  await page.fill("#composer-input", ask);
  await page.locator("#btn-send").click(); // a phone's Enter is a new line
  await page.waitForSelector(".turn-bird .steps-count", { timeout: 90000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 90000 });
  await page.waitForTimeout(600);
  // open « Ce que Bird a fait »
  await page.locator(".turn-bird").last().locator(".steps-count").first().click();
  await page.waitForTimeout(400);
  const badges = await page.locator(".turn-bird").last().locator(".badge-ladder").allTextContents();
  check(badges.length > 0, `${tag}: new tries shown (${badges.join(" | ")})`);
  const answer = await page.locator(".turn-bird").last().innerText();
  check(!/n'ai (pas|rien) trouvé/i.test(answer.split("\n").slice(-6).join(" ")) || slug === "none", `${tag}: no bare « rien trouvé »`);
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(scrollW <= 1, `${tag}: no horizontal scroll (${scrollW})`);
  check(!errors.length, `${tag}: no page error ${errors.join(" ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  fs.mkdirSync(SHOTS, { recursive: true });
  const file = path.join(SHOTS, `persist-${tag}.png`);
  const turn = page.locator(".turn-bird").last();
  await turn.scrollIntoViewIfNeeded().catch(() => {});
  await page.screenshot({ path: file, fullPage: false });
  console.log(`  shot ${file}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  const sizes = [
    ["1440", { viewport: { width: 1440, height: 1000 } }],
    ["360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ];
  for (const ask of ASKS)
    for (const size of sizes) for (const theme of ["light", "dark"]) await run(browser, size, theme, ask);
  await browser.close();
  console.log(failures.length ? `FAILED ${failures.length}` : "all ok");
  process.exit(failures.length ? 1 : 0);
})();
