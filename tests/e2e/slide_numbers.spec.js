// One numbering a person sees (audit 03/12/2026), end to end in the demo: « Supprime la diapo 3 » removes the third
// slide the panel shows (the cover is slide 1, as the slide footer « 3 / 8 » says), and the answer names that slide
// and the count the card shows; « Supprime la diapo 1 » says the cover stays, with the chips that help; a slide added
// is named with the number of its footer. Also: « en 3 diapos » keeps the count asked, and « Mets-le en violet fluo à
// paillettes » after a chart is the chart's refusal (the chart kept), never the generic introduction.
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/serve.py --demo --port 9377
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/slide_numbers.spec.js
// At 1280 px and 360 px, light and dark. No page error, no third party, no horizontal scroll. Look at the shots.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text, open = true) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  if (open && (await page.evaluate(() => matchMedia("(max-width: 1000px)").matches)) &&
      !(await page.locator("#canvas:not([hidden])").count())) await openReady(page); // prettier-ignore
  await page.waitForTimeout(400);
}

// the answer as text, its typographic spaces (« Contexte » is drawn with narrow no-break spaces) made plain
const lastAnswer = async (page) => (await page.locator(".turn-bird .md").last().innerText()).replace(/[\u00a0\u202f]/g, " ");
const slideTitles = (page) =>
  page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide")].map((s) => s.querySelector("h1, h2, h3")?.innerText.trim() || ""));
const footers = (page) =>
  page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide-foot span:last-child")].map((s) => s.innerText.trim()));
const cardMeta = (page) => page.locator(".turn-bird .cv-card-meta").last().innerText();
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

async function chips(page) {
  await page
    .waitForFunction(() => {
      const row = [...document.querySelectorAll(".chips-row")].at(-1);
      const c = row ? [...row.querySelectorAll(".mchip")] : [];
      return c.length > 0 && c.every((x) => x.innerText.trim());
    }, null, { timeout: 8000 })
    .catch(() => {});
  return (await page.locator(".chips-row").last().locator(".mchip").allInnerTexts()).map((x) => x.trim());
}

async function shot(page, file) {
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(SHOTS, file) });
}

async function fresh(browser, options, scheme) {
  const ctx = await browser.newContext({ ...options, locale: "fr-FR", colorScheme: scheme });
  await ctx.addInitScript(() => {
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true }));
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.external = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && page.errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) page.external.push(u);
  });
  await page.goto(URL);
  return { ctx, page };
}

async function deckFlow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  await say(page, "Fais une présentation sur le vélo en ville");
  await page.waitForSelector("#canvas:not([hidden]) .cv-deck .cv-slide", { timeout: 15000 });
  const before = await slideTitles(page);
  const feet = await footers(page);
  check(feet[0] === `2 / ${before.length}`, `${tag}: the first slide after the cover says « 2 / ${before.length} » (${feet[0]})`);
  const third = before[2];
  await say(page, "Supprime la diapo 3");
  const after = await slideTitles(page);
  const said = await lastAnswer(page);
  check(!after.includes(third) && after.length === before.length - 1, `${tag}: slide 3 on screen (« ${third} ») is the one removed`);
  check(said.startsWith(`Diapositive 3 (« ${third} ») supprimée : la présentation compte maintenant ${after.length} diapositives.`),
    `${tag}: the answer names it and counts as the panel (${after.length}: ${said.slice(0, 110)})`); // prettier-ignore
  const meta = await cardMeta(page).catch(() => "");
  check(!meta || meta.includes(`${after.length} diapositives`), `${tag}: the card says the same count (${meta})`);
  await shot(page, `slides-${tag}-1-deleted-3.png`);

  // (a phone: right after a turn that drew the card, so the panel is open and the edit carries the deck)
  await say(page, "Ajoute une diapo sur le financement");
  const added = await lastAnswer(page);
  const titles = await slideTitles(page);
  const at = titles.findIndex((x) => /financement/i.test(x)); // the cover is at 0: slide number at + 1
  const foot = (await footers(page))[at - 1]; // the cover has no footer
  check(at > 0 && new RegExp(`^Diapositive ${at + 1} `).test(added), `${tag}: the slide added is named with its footer's number (${foot}: ${added.slice(0, 70)})`);
  check(foot === `${at + 1} / ${titles.length}`, `${tag}: its footer says ${foot}`);
  await shot(page, `slides-${tag}-3-added.png`);

  // « l'avant-dernière » (review of 03/12/2026): the one before the last the panel shows, named with its number
  // (right after a turn that drew the card, as above)
  const now = await slideTitles(page);
  const penult = now[now.length - 2];
  await say(page, "Supprime l'avant-dernière diapo");
  const gone = await lastAnswer(page);
  check(!(await slideTitles(page)).includes(penult) && gone.startsWith(`Diapositive ${now.length - 1} (« ${penult} »)`),
    `${tag}: « l'avant-dernière » is slide ${now.length - 1} (« ${penult} »: ${gone.slice(0, 80)})`); // prettier-ignore
  await shot(page, `slides-${tag}-6-penultimate.png`);

  const kept = (await slideTitles(page)).length;
  await say(page, "Supprime la diapo 1");
  const cover = await lastAnswer(page);
  const c1 = await chips(page);
  check(/couverture/.test(cover) && (await slideTitles(page)).length === kept, `${tag}: slide 1 is the cover, said, nothing removed`);
  check(c1.some((c) => /^Supprimer la diapo 2/.test(c)), `${tag}: the slide after it one click away (${c1.join(" | ")})`);
  await shot(page, `slides-${tag}-2-cover.png`);

  check(await noScroll(page), `${tag}: no horizontal scroll`);
  check(!page.errors.length, `${tag}: no page error (${page.errors.join(" | ")})`);
  check(!page.external.length, `${tag}: no third party (${page.external.join(" ")})`);
  await ctx.close();
}

async function smallFlows(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  await say(page, "Fais une présentation sur le compost en 3 diapos");
  await page.waitForSelector("#canvas:not([hidden]) .cv-deck .cv-slide", { timeout: 15000 });
  const n = (await slideTitles(page)).length;
  const said = await lastAnswer(page);
  check(n === 4 && /une couverture et 3 diapositives de contenu/.test(said), `${tag}: « 3 diapos » keeps three content slides and a cover (${n})`);
  await shot(page, `slides-${tag}-4-three.png`);
  await ctx.close();

  const c2 = await fresh(browser, options, scheme);
  await say(c2.page, "Fais un graphique des ventes : Nord 120, Sud 135, Est 160, Ouest 150", false);
  await say(c2.page, "Mets-le en violet fluo à paillettes", false);
  const refused = await lastAnswer(c2.page);
  check(/je lis les changements simples du graphique/.test(refused) && !/Je suis \*?\*?Bird/.test(refused), `${tag}: the chart's own refusal (${refused.slice(0, 70)})`);
  check((await c2.page.locator(".turn-bird").last().locator("canvas, svg, .chart").count()) > 0, `${tag}: the chart stays shown`);
  await shot(c2.page, `slides-${tag}-5-chart-refusal.png`);
  await say(c2.page, "Fais-le en Excel", false); // the pronoun taken elsewhere: a file, never the chart's refusal
  check(!/je lis les changements simples du graphique/.test(await lastAnswer(c2.page)), `${tag}: « Fais-le en Excel » is not the chart's refusal`);
  check(!c2.page.errors.length, `${tag}: no page error (${c2.page.errors.join(" | ")})`);
  await c2.ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const configs = [
    ["desk-light", { viewport: { width: 1280, height: 900 } }, "light"],
    ["desk-dark", { viewport: { width: 1280, height: 900 } }, "dark"],
    ["phone-light", { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }, "light"],
    ["phone-dark", { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }, "dark"],
  ].filter(([n]) => !ONLY || n === ONLY);
  let failed = 0;
  for (const [tag, options, scheme] of configs) {
    console.log(`\n[${tag}]`);
    try {
      await deckFlow(browser, options, scheme, tag);
      await smallFlows(browser, options, scheme, tag);
    } catch (e) {
      failed += 1;
      console.error(String(e));
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
