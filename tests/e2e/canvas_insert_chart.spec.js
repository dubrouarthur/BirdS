// « Insère ce graphique dans le document »: the chart shown in the conversation goes into the open document as it
// is (birds/canvas/inserts.py): a new version, the same figures, one more section, no new file.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9461 &
//   BIRD_URL=http://127.0.0.1:9461/ SHOTS=/tmp/shots node tests/e2e/canvas_insert_chart.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9461/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}
async function say(page, text) {
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const narrow = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  const sent = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
    if (u.endsWith("/api/chat")) sent.push(JSON.parse(r.postData() || "{}"));
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  const tag = `${name}-${scheme}`;

  // a chart in the chat, then a document in the canvas
  await say(page, "Fais un graphique du chiffre d'affaires : T1 120, T2 135, T3 150, T4 170");
  await page.waitForSelector(".turn-bird .chart, .turn-bird [class*='chart']", { timeout: 15000 });
  await say(page, "Rédige un rapport sur le vélo en ville");
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
  const before = await page.locator("#canvas .cv-figure-chart").count();
  const sections = await page.locator("#canvas .cv-sec-head").count();
  if (narrow) await page.locator('#canvas [data-k="close"]').first().click(); // a phone types with its sheet closed

  await say(page, "insère ce graphique dans le document");
  const body = sent.at(-1);
  check(Array.isArray(body.canvas?.charts) && body.canvas.charts.length === 1, "the browser sent the chart shown in the conversation with the open document");
  const rows = body.canvas.charts[0].rows;
  check(rows.length >= 2 && rows.every((r) => typeof r[0] === "string" && typeof r[1] === "number"), `its data goes as it is (${rows.length} rows: ${JSON.stringify(rows).slice(0, 60)})`);
  const answer = await page.locator(".turn-bird").last().innerText();
  check(/J.ai inséré le graphique/.test(answer) && /à l.identique/.test(answer), "Bird says what it did: « J'ai inséré le graphique … à l'identique »");
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas .cv-figure-chart", { timeout: 10000 });
  check((await page.locator("#canvas .cv-figure-chart").count()) === before + 1, "the document shows one more chart");
  check((await page.locator("#canvas .cv-sec-head").count()) === sections + 1, "in a section of its own, the others untouched");
  const cap = await page.locator("#canvas .cv-figure-chart figcaption").last().innerText();
  check(/Figure \d/.test(cap), `the chart is a numbered figure: « ${cap.trim().slice(0, 60)} »`);
  check((await page.locator(".cv-card").count()) >= 2, "the chat shows the new version's card (the document, again)");
  await page.locator("#canvas .cv-figure-chart").last().evaluate((el) => el.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `insert-chart-${tag}.png`) });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 0, "no horizontal scroll");
  check(errors.length === 0, `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  check(external.length === 0, `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`);
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const opts =
    which === "phone" ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
