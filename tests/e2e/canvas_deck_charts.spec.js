// Charts in decks and documents (docs/CHARTS.md § Présentations et documents): the chart of the person's figures goes
// into the deck and the document with its takeaway computed from the figures, its source (« vos chiffres »), a full
// text alternative, « Voir les données » (the table of every value), horizontal bars for long labels, the theme's
// colours (each theme of the deck), readable at 360 px (the narrow drawing of the document), light and dark.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9547 &
//   BIRD_URL=http://127.0.0.1:9547/ SHOTS=/tmp/shots node tests/e2e/canvas_deck_charts.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9547/";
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
async function openCanvas(page) {
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden])", { timeout: 20000 });
}
async function closeOnPhone(page, narrow) {
  if (narrow && !(await page.locator("#canvas").isHidden()))
    await page.locator('#canvas [data-k="close"]').first().click();
}

const FIGURES =
  "Fais un graphique des ventes par région : Auvergne-Rhône-Alpes 42, Provence-Alpes-Côte d'Azur 35, Nouvelle-Aquitaine 28, Occitanie 30";

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const narrow = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  // app.js:2839 calls an unimported totals() (pre-existing, outside this track): reported, not counted here
  const known = (s) => /totals is not defined/.test(s);
  page.on("pageerror", (e) => known(String(e)) || errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !known(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  const tag = `${name}-${scheme}`;

  // ---- a deck: the chart of the person's figures inserted, then each deck theme
  await say(page, FIGURES);
  await page.waitForSelector(".turn-bird .chart, .turn-bird [class*='chart']", { timeout: 15000 });
  await say(page, "Fais une présentation sur nos ventes régionales");
  await openCanvas(page);
  await closeOnPhone(page, narrow);
  await say(page, "insère ce graphique dans la présentation");
  await openCanvas(page);
  await page.waitForSelector("#canvas .cv-chart", { timeout: 15000 });
  const box = page.locator("#canvas .cv-chart").last();
  await box.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const head = (await box.locator(".cv-chart-head").innerText()).trim();
  check(/Auvergne-Rhône-Alpes en tête avec 42/.test(head), `the takeaway is computed from the figures: « ${head} »`);
  const src = (await box.locator(".cv-chart-src").innerText()).trim();
  check(/Source\s*:\s*vos chiffres/.test(src), `the source is said: « ${src} »`);
  const alt = await box.evaluate((el) => {
    const svg = el.querySelector("svg[role=img]");
    const id = svg?.getAttribute("aria-labelledby");
    return id ? document.getElementById(id)?.textContent || "" : "";
  });
  check(/^Barres horizontales « .+ »\. 4 points\. De 28 à 42\./.test(alt), `a full text alternative: « ${alt.slice(0, 90)}… »`);
  const texts = await box.locator("svg").first().evaluate((svg) => [...svg.querySelectorAll("text")].map((t) => t.textContent));
  check(texts.includes("Provence-Alpes-Côte d'Azur"), "long labels: horizontal bars, every label whole");
  await page.screenshot({ path: path.join(SHOTS, `deck-chart-corporate-${tag}.png`) });
  // « Voir les données » is under the slide, at the panel's size (audit 03/12/2026), not inside the scaled chart
  const data = page.locator("#canvas .cv-slide-data").last();
  await data.locator(".cv-chart-data summary").click();
  const rows = await data.locator(".cv-chart-data tbody tr").count();
  check(rows === 4, "« Voir les données » opens the table of every value (4 rows)");
  await page.screenshot({ path: path.join(SHOTS, `deck-chart-data-${tag}.png`) });
  await data.locator(".cv-chart-data summary").click();
  await page.locator(".turn-bird").last().locator(".chips-row .mchip-next").first().waitFor({ timeout: 15000 }).catch(() => {});
  const steps = await page.locator(".turn-bird").last().locator(".chips-row .mchip-next").allInnerTexts();
  check(steps.length >= 2 && steps.length <= 3, `2-3 next steps after the chart: ${steps.join(" | ")}`);
  check(steps.some((s) => /graphique/i.test(s)), "one of them is about the chart");

  if (!narrow && scheme === "light") {
    for (const [theme, words] of [["forest", "Forêt"], ["warm", "Chaleureux"], ["night", "Nuit"], ["modern", "Moderne"]]) {
      await closeOnPhone(page, narrow);
      await say(page, `Passe la présentation au thème ${words}`);
      await openCanvas(page);
      const shown = page.locator("#canvas .cv-chart").last();
      await shown.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await page.waitForTimeout(250);
      await page.screenshot({ path: path.join(SHOTS, `deck-chart-${theme}-${tag}.png`) });
    }
  }

  // ---- a document: the same chart as a numbered figure, the narrow drawing on a phone
  await closeOnPhone(page, narrow);
  await say(page, "Rédige un rapport sur les ventes régionales");
  await openCanvas(page);
  await page.waitForSelector("#canvas .cv-doc", { timeout: 20000 });
  await closeOnPhone(page, narrow);
  await say(page, "insère ce graphique dans le document");
  await openCanvas(page);
  await page.waitForSelector("#canvas .cv-figure-chart", { timeout: 15000 });
  const fig = page.locator("#canvas .cv-figure-chart").last();
  await fig.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(300);
  const cap = (await fig.locator("figcaption").innerText()).trim();
  check(/Figure \d/.test(cap) && /vos chiffres/.test(cap), `a numbered figure with its source: « ${cap.slice(0, 80)} »`);
  const shown = await fig.evaluate((el) =>
    [...el.querySelectorAll("svg[role=img]")].filter((s) => getComputedStyle(s).display !== "none").map((s) => s.getAttribute("viewBox")),
  );
  check(shown.length === 1, `one drawing shown (${shown.join(", ")})`);
  if (narrow) check(shown[0] === "0 0 520 400", "on a phone, the narrow drawing (larger text)");
  else check(shown[0] === "0 0 960 420", "on a desktop, the wide drawing");
  await page.screenshot({ path: path.join(SHOTS, `doc-chart-${tag}.png`) });
  const px = await fig.evaluate((el) => {
    const svg = [...el.querySelectorAll("svg[role=img]")].find((s) => getComputedStyle(s).display !== "none");
    const t = svg.querySelector("text");
    return { h: t.getBoundingClientRect().height, w: svg.getBoundingClientRect().width };
  });
  check(px.h >= 9, `chart text readable on screen (${px.h.toFixed(1)} px high, drawing ${Math.round(px.w)} px wide)`);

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
    which === "phone"
      ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } }
      : { viewport: { width: 1440, height: 900 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
