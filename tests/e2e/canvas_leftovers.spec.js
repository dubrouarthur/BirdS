// Contre-revue du canevas du 03/12/2026 (restes), end to end in the demo, the deck open:
//  1. « Déplace le rendez-vous de la 2 à la 4 », "Move the meeting from the 3 to the 5": the slides stay in place;
//  2. « Déplace la 2 en position 1 »: slide 1 is the cover, slide 2 already follows it, said with 2-3 chips;
//  3. « Change l'image de la diapo 1 en noir et blanc »: never the accent colour (no filter: said, with chips);
//  4. « Remplace l'image de la diapo 1 par celle de la diapo N »: the cover shows that picture (no search);
//  5. "Replace the picture on slide N with a photo of a tram": the picture searched is "tram", no article.
//   BIRD_RATE_LIMIT=0 .venv/bin/python -I scripts/serve.py --demo --port 9461
//   BIRD_URL=http://127.0.0.1:9461/ SHOTS=/tmp/shots node tests/e2e/canvas_leftovers.spec.js
// At 1280 px and 360 px, light and dark. No page error, no third party, no horizontal scroll. Look at the shots.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9461/";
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

async function say(page, text, open = true) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  if (open) await openDeck(page);
  await page.waitForTimeout(400);
}

/** A phone: the sheet is opened again to look at the deck, from the answer's card or, after an answer with no card
 *  (a question, an ordinary turn), from the last card of the conversation. */
async function openDeck(page) {
  if (!(await phone(page)) || (await page.locator("#canvas:not([hidden])").count())) return;
  if ((await openReady(page)) !== "none") return;
  await page.locator('.turn-bird [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide", { timeout: 8000 });
}

const lastAnswer = async (page) => (await page.locator(".turn-bird .md").last().innerText()).replace(/[  ]/g, " ");
const slideTitles = (page) =>
  page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide")].map((s) => s.querySelector("h1, h2, h3")?.innerText.trim() || ""));
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
const accent = (page) =>
  page.evaluate(() => {
    const d = document.querySelector("#canvas .cv-deck");
    return d ? getComputedStyle(d).getPropertyValue("--accent").trim() || getComputedStyle(d).color : "";
  });
// the picture shown on each slide (the cover first): its source, or ""
const pictures = (page) =>
  page.evaluate(() => [...document.querySelectorAll("#canvas .cv-slide")].map((s) => s.querySelector("img")?.getAttribute("src") || ""));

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
  await page.waitForTimeout(1200); // the pictures drawn by the demo
  const t0 = await slideTitles(page);
  const a0 = await accent(page);

  // 1. another object named: the slides stay in place
  for (const words of ["Déplace le rendez-vous de la 2 à la 4", "Move the meeting from the 3 to the 5"]) {
    await say(page, words, false);
    const said = await lastAnswer(page);
    await openDeck(page);
    const t = await slideTitles(page);
    check(t.join("|") === t0.join("|"), `${tag}: « ${words} » moves no slide`);
    check(!/déplacée|moved to/i.test(said), `${tag}: and says no move (${said.slice(0, 70)})`);
  }
  await shot(page, `leftovers-${tag}-1-meeting.png`);

  // 2. a move that changes nothing (the answer and its chips shot first: a phone shows them before the sheet)
  await say(page, "Déplace la 2 en position 1", false);
  const said2 = await lastAnswer(page);
  check(/couverture/.test(said2) && /rien à changer/.test(said2), `${tag}: 2. said (${said2.slice(0, 120)})`);
  check(!/C'est déplacé/.test(said2), `${tag}: never « C'est déplacé. »`);
  const c2 = await chips(page);
  check(c2.length >= 2 && c2.length <= 3, `${tag}: 2-3 next steps (${c2.join(" | ")})`);
  await shot(page, `leftovers-${tag}-2-noop.png`);
  await openDeck(page);
  check((await slideTitles(page)).join("|") === t0.join("|"), `${tag}: the deck is unchanged`);

  // 3. a picture in black and white: never the accent colour
  await say(page, "Change l'image de la diapo 1 en noir et blanc", false);
  const said3 = await lastAnswer(page);
  check(/aucun filtre/.test(said3) && !/Couleurs/.test(said3), `${tag}: 3. said (${said3.slice(0, 110)})`);
  const c3 = await chips(page);
  check(c3.length >= 2 && c3.length <= 3, `${tag}: 2-3 next steps (${c3.join(" | ")})`);
  await shot(page, `leftovers-${tag}-3-black-and-white.png`);
  await openDeck(page);
  check((await accent(page)) === a0, `${tag}: the accent colour is unchanged (${a0})`);

  const k0 = (await pictures(page)).findIndex((src, i) => i > 0 && src);
  // 6. a picture said to be blurred is replaced like any picture (« Remplace l'image de la diapo N »), never « aucun
  // filtre » (contre-revue des restes). (The demo has one picture per subject: its search again may find none.)
  await say(page, `La photo de la diapo ${k0 + 1} est floue, remplace-la`);
  const said6 = await lastAnswer(page);
  await shot(page, `leftovers-${tag}-6-blurred.png`);
  await say(page, `Remplace l'image de la diapo ${k0 + 1}`);
  const said6b = await lastAnswer(page);
  check(!/aucun filtre/.test(said6) && said6 === said6b, `${tag}: 6. replaced as any picture, slide ${k0 + 1} (${said6.slice(0, 80)})`);

  // 4. an English picture search keeps no article
  const p0 = await pictures(page);
  const k = p0.findIndex((src, i) => i > 0 && src);
  check(k > 0, `${tag}: a slide with a picture (${k + 1})`);
  await say(page, `Replace the picture on slide ${k + 1} with a photo of a tram`);
  await page.waitForTimeout(1200);
  const said4 = await lastAnswer(page);
  check(/Looking for|Je cherche/.test(said4), `${tag}: 4. searched (${said4.slice(0, 80)})`);
  const alt = await page.evaluate((i) => document.querySelectorAll("#canvas .cv-slide")[i]?.querySelector("img")?.getAttribute("alt") || "", k);
  check(!/^(an?|the) /i.test(alt) && /tram/i.test(alt), `${tag}: the picture is a "tram", no article (alt « ${alt} »)`);
  const p1 = await pictures(page);
  check(p1[k] && p1[k] !== p0[k] && p1[k] !== p1[0], `${tag}: slide ${k + 1} has its new picture`);
  await page.evaluate((i) => document.querySelectorAll("#canvas .cv-slide")[i]?.scrollIntoView({ block: "start" }), k);
  await shot(page, `leftovers-${tag}-4-tram.png`);

  // 5. the cover takes the picture of that slide, copied (never a search for « celle de la diapo … »)
  await say(page, `Remplace l'image de la diapo 1 par celle de la diapo ${k + 1}`);
  const said5 = await lastAnswer(page);
  check(said5.startsWith(`Image de la diapositive ${k + 1} reprise sur la couverture`), `${tag}: 5. said (${said5.slice(0, 80)})`);
  check(!/celle de la diapo/.test(said5), `${tag}: no search for « celle de la diapo »`);
  await page.waitForTimeout(900);
  const p2 = await pictures(page);
  const altCover = await page.evaluate(() => document.querySelector("#canvas .cv-cover img")?.getAttribute("alt") || "");
  check(p2[0] && (p2[0] === p2[k] || /tram/i.test(altCover)), `${tag}: the cover shows the picture of slide ${k + 1} (${altCover})`);
  const c5 = await chips(page);
  check(c5.length >= 2 && c5.length <= 3, `${tag}: 2-3 next steps (${c5.join(" | ")})`);
  await page.evaluate(() => document.querySelector("#canvas .cv-cover")?.scrollIntoView({ block: "start" }));
  await shot(page, `leftovers-${tag}-5-copied.png`);

  // 7. a remark about black and white changes nothing (never « aucun filtre »)
  const t6 = await slideTitles(page);
  await say(page, "Les photos en noir et blanc c'est plus classe non ?", false);
  const said7 = await lastAnswer(page);
  check(!/aucun filtre/.test(said7), `${tag}: a remark is no treatment (${said7.slice(0, 70)})`);
  await openDeck(page);
  check((await slideTitles(page)).join("|") === t6.join("|"), `${tag}: and the deck is unchanged`);
  check((await accent(page)) === a0, `${tag}: and the accent colour too`);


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
