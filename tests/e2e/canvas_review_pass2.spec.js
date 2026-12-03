// Revue du canevas du 03/12/2026, 2e passe, end to end in the demo: « Déplace la 7 en 2 » moves slide 7 to the 2nd
// place, « Ajoute une diapo … à la fin » is the last slide (after the closing one), « Remplace l'image de la diapo 1 »
// searches the cover's picture again, « Ajoute une image à la diapositive 4 » on a slide with none says « Je cherche
// une image pour la diapositive 4 », and on a phone an edit after an answer with no card applies to the deck in hand
// (never « J'ai rouvert la présentation… redemandez »). Each change shows the new version and 2-3 chips.
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/serve.py --demo --port 9377
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/canvas_review_pass2.spec.js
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

const phone = (page) => page.evaluate(() => matchMedia("(max-width: 1000px)").matches);

/** Sends ``text``. On a phone the sheet is closed first (as a person does to type) and, with ``open``, opened again
 *  from the answer's card to look at the deck. */
async function say(page, text, open = true) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  if (open && (await phone(page)) && !(await page.locator("#canvas:not([hidden])").count())) await openReady(page);
  await page.waitForTimeout(400);
}

const lastAnswer = async (page) => (await page.locator(".turn-bird .md").last().innerText()).replace(/[  ]/g, " ");
const slideTitles = (page) =>
  page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide")].map((s) => s.querySelector("h1, h2, h3")?.innerText.trim() || ""));
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
const lastHasCard = (page) => page.locator(".turn-bird").last().locator(".cv-card").count();

async function chips(page) {
  await page
    .waitForFunction(() => {
      const row = [...document.querySelectorAll(".turn-bird")].at(-1)?.querySelector(".chips-row");
      const c = row ? [...row.querySelectorAll(".mchip")] : [];
      return c.length > 0 && c.every((x) => x.innerText.trim());
    }, null, { timeout: 8000 })
    .catch(() => {});
  return (await page.locator(".turn-bird").last().locator(".chips-row .mchip").allInnerTexts()).map((x) => x.trim());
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

async function flow(browser, options, scheme, tag) {
  const { ctx, page } = await fresh(browser, options, scheme);
  await say(page, "Fais une présentation sur le vélo en ville");
  await page.waitForSelector("#canvas:not([hidden]) .cv-deck .cv-slide", { timeout: 15000 });
  const t0 = await slideTitles(page);

  // 1. « Déplace la 7 en 2 »: no « la » before 2, no « position »
  const n = Math.min(7, t0.length);
  const moved = t0[n - 1];
  await say(page, `Déplace la ${n} en 2`);
  const t1 = await slideTitles(page);
  const said1 = await lastAnswer(page);
  check(t1[1] === moved, `${tag}: « Déplace la ${n} en 2 » puts « ${moved} » in 2nd place (${t1.slice(0, 3).join(" | ")})`);
  check(/en 2e position/.test(said1), `${tag}: the answer says where (${said1.slice(0, 90)})`);
  check((await lastHasCard(page)) > 0, `${tag}: the new version is shown in the chat`);
  const c1 = await chips(page);
  check(c1.length >= 2 && c1.length <= 3, `${tag}: 2-3 next steps (${c1.join(" | ")})`);
  await shot(page, `pass2-${tag}-1-moved.png`);

  // 2. « à la fin »: the last slide, after the closing one
  await say(page, "Ajoute une diapo sur les coûts à la fin");
  const t2 = await slideTitles(page);
  const said2 = await lastAnswer(page);
  check(/co[uû]ts?/i.test(t2.at(-1)), `${tag}: the slide « à la fin » is the last one (${t2.slice(-2).join(" | ")})`);
  check(new RegExp(`^Diapositive ${t2.length} `).test(said2), `${tag}: named with its number (${said2.slice(0, 80)})`);
  await shot(page, `pass2-${tag}-2-at-the-end.png`);

  // 5. an answer with no card (a question about the deck), then an edit: applied to the deck in hand
  await say(page, "Qu'y a-t-il sur la couverture ?", false);
  check((await lastHasCard(page)) === 0, `${tag}: the question about the cover draws no card`);
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click(); // a phone: the sheet closed, as after reading the answer
  await say(page, "Remplace l'image de la diapo 1", false);
  const said3 = await lastAnswer(page);
  check(!/rouvert|redemandez/i.test(said3), `${tag}: no « J'ai rouvert… redemandez » (${said3.slice(0, 80)})`);
  check(/photo de couverture/.test(said3), `${tag}: 3. the cover's picture is searched again (${said3.slice(0, 80)})`);
  check((await lastHasCard(page)) > 0, `${tag}: the new version is shown`);
  const c3 = await chips(page);
  check(c3.length >= 2 && c3.length <= 3, `${tag}: 2-3 next steps after the cover (${c3.join(" | ")})`);
  if (!(await phone(page))) {
    // the panel goes back to the cover, whose picture is a new one (contre-revue: the demo gave it the id of the old
    // one, nothing changed on screen and the panel stayed on the last slide)
    await page.waitForTimeout(900);
    const top = await page.evaluate(() => {
      const c = document.querySelector("#canvas .cv-cover")?.getBoundingClientRect();
      const b = document.querySelector("#canvas .cv-body")?.getBoundingClientRect();
      return c && b ? c.top - b.top : null;
    });
    check(top !== null && top > -40 && top < 200, `${tag}: the panel shows the cover again (${top})`);
  }
  await shot(page, `pass2-${tag}-3-cover.png`);
  if ((await phone(page)) && !(await page.locator("#canvas:not([hidden])").count())) await openReady(page);

  // 4. a picture for a slide without one: « une image », never « une autre image »
  const titles = await page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide")].map((s) =>
    !!s.querySelector("img, .cv-img, .cv-figure")));  // prettier-ignore
  const bare = titles.findIndex((has, i) => i > 0 && !has);
  if (bare > 0) {
    await say(page, `Ajoute une image à la diapositive ${bare + 1}`);
    const said4 = await lastAnswer(page);
    check(said4.startsWith(`Je cherche une image pour la diapositive ${bare + 1}`), `${tag}: 4. « ${said4.slice(0, 60)} »`);
    await shot(page, `pass2-${tag}-4-image.png`);
  }

  check(await noScroll(page), `${tag}: no horizontal scroll`);
  check(!page.errors.length, `${tag}: no page error (${page.errors.join(" | ")})`);
  check(!page.external.length, `${tag}: no third party (${page.external.join(" ")})`);
  await ctx.close();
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
      await flow(browser, options, scheme, tag);
    } catch (e) {
      failed += 1;
      console.error(String(e));
    }
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
