// Tables in the conversation (live 04/12/2026, « il ne fait plus de tableau dans la conversation »): a table of
// knowledge is a filled table in the answer (never an empty sheet), a sheet made with the user's rows opens with
// them, no « [….xlsx](//) » dead link, its chips are a sheet's, and « Ajoute trois lignes » makes version 2 with the
// rows shown. 360 and 1440 px, light and dark; no request to a third party.
//   .venv/bin/python tests/e2e/tables_server.py 9263 &   (a scripted model that fails the way the served one did)
//   BIRD_URL=http://127.0.0.1:9263/ SHOTS=/tmp/shots node tests/e2e/tables.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9263/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ARGS = ["--disable-dev-shm-usage", "--single-process", "--no-zygote"];

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function closeCanvas(page) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
}

async function say(page, text) {
  await closeCanvas(page);
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
}

const chips = (page) => page.$$eval(".chips-row:not(.chips-ghost) .mchip-text", (xs) => xs.map((x) => x.textContent));

async function run(width, scheme) {
  const tag = `${width}-${scheme}`;
  console.log(tag);
  const phone = width < 500;
  const browser = await chromium.launch({ args: ARGS });
  const ctx = await browser.newContext({ viewport: { width, height: phone ? 780 : 900 }, locale: "fr-FR",
    colorScheme: scheme, isMobile: phone, hasTouch: phone });
  const page = await ctx.newPage();
  const outward = [];
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url())) outward.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");
  fs.mkdirSync(SHOTS, { recursive: true });

  // turn 1: the live ask, word for word
  await say(page, "fait un tableau des metriques d'entrainement et de leur interet");
  const t1 = page.locator(".turn-bird").last();
  check((await t1.locator("table.md-table tbody tr").count()) === 4, "turn 1: a filled table in the answer (4 rows)");
  check(!(await t1.locator('[data-act^="cv-open-"]').count()), "turn 1: no empty sheet card");
  check(!/\(\/\/\)|0 ligne/.test(await t1.innerText()), "turn 1: no dead link, no « 0 ligne »");
  check(!(await t1.locator(".notice-warn").count()), "turn 1: no « Le fichier n'a pas été créé » (the sheet was set aside)");
  await t1.locator("table.md-table").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `tables-turn1-${tag}.png`) });

  // turn 2: the same table put in a sheet, with its rows
  await say(page, "Mets ce tableau dans un tableur");
  const t2 = page.locator(".turn-bird").last();
  const said2 = await t2.innerText();
  check(!/\(\/\/\)|\.xlsx\]/.test(said2), "turn 2: no « [….xlsx](//) » in the answer");
  const labels = await chips(page);
  check(labels.includes("Ajoute trois lignes") && !labels.some((x) => /section|couleur/i.test(x)),
    `turn 2: a sheet's chips (${labels.join(" · ")})`);
  if (phone) await openReady(page);
  await page.waitForSelector("#canvas .cv-sheetbody", { timeout: 15000 });
  const rows1 = await page.locator("#canvas .cv-sheetbody tbody tr").count();
  check(rows1 >= 4, `turn 2: the sheet shows its rows (${rows1})`);
  await page.screenshot({ path: path.join(SHOTS, `tables-turn2-${tag}.png`) });

  // turn 3: the chip, clicked: version 2 with three rows more, named
  await closeCanvas(page);
  await page.locator(".chips-row:not(.chips-ghost) .mchip", { hasText: "Ajoute trois lignes" }).click();
  await page.waitForTimeout(150);
  await idle(page);
  const t3 = page.locator(".turn-bird").last();
  const said3 = await t3.innerText();
  check(/3 lignes ajoutées \(7 lignes, 2 colonnes\)/.test(said3), "turn 3: « 3 lignes ajoutées (7 lignes, 2 colonnes) »");
  check(!/\(code\)/.test(said3), "turn 3: no « (code) »");
  if (phone) await openReady(page);
  await page.waitForSelector("#canvas .cv-sheetbody", { timeout: 15000 });
  await page.waitForFunction(() => document.querySelectorAll("#canvas .cv-sheetbody tbody tr").length >= 7, null,
    { timeout: 10000 });
  check(/Norme du gradient/.test(await page.locator("#canvas .cv-sheetbody").innerText()), "turn 3: the new rows shown");
  await page.screenshot({ path: path.join(SHOTS, `tables-turn3-${tag}.png`) });
  check(outward.length === 0, `no request to a third party (${outward.slice(0, 2).join(", ")})`);
  check(errors.length === 0, `no page error (${errors.slice(0, 2).join(" | ")})`);
  await browser.close();
}

(async () => {
  const only = (process.env.ONLY || "").split(",").filter(Boolean);
  for (const [w, s] of [[1440, "light"], [1440, "dark"], [360, "light"], [360, "dark"]]) {
    if (!only.length || only.includes(`${w}-${s}`)) await run(w, s);
  }
  console.log("all ok");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
