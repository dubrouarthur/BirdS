// A new web page with pictures (live report 04/12/2026: « Crée un mini-site sur biarritz avec des images » came back
// with an emoji, « à compléter » and two mail chips; « toujours pas d'images »). Bird decides the page wants pictures
// and what it is about (codekit, structured), researches the subject before writing, finds free-licence pictures
// server side: the first one takes the top of the page, the others a gallery, with alt text, lazy loading, a credit
// footer and the sources; the unsourced figure is gone; the chips are about the page (never a mail). Then « change
// l'image du haut » (a new file, its credit) and « sans images » (pictures and credits gone). The .zip holds images/
// and CREDITS.md. 360 and 1440 px, light and dark; no request to a third party.
//   .venv/bin/python tests/e2e/canvas_create_pictures_server.py 9263 &
//   BIRD_URL=http://127.0.0.1:9263/ SHOTS=/tmp/shots node tests/e2e/canvas_code_create_pictures.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");
const { chooseDownload, openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9263/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
  if (await page.evaluate(() => matchMedia("(max-width: 1000px)").matches)) await openReady(page);
}

async function shownFrame(page) {
  await page.waitForFunction(() => {
    const frames = document.querySelectorAll("#canvas .cv-frame");
    return frames.length === 1 && !frames[0].classList.contains("cv-loading");
  }, null, { timeout: 15000 });
  return (await page.$("#canvas .cv-frame")).contentFrame();
}

async function more(page) {
  const m = page.locator('#canvas [data-k="more"]');
  if ((await m.isVisible()) && !(await page.locator("#canvas .cv-head.is-more").count())) await m.click();
}

async function chips(page) {
  await page.waitForSelector(".turn-bird:last-of-type .chips-row .mchip", { timeout: 5000 }).catch(() => {});
  return page.$$eval(".turn-bird:last-of-type .chips-row .mchip", (xs) => xs.map((x) => x.textContent.trim()));
}

async function run(width, scheme, withZip) {
  const tag = `${width}-${scheme}`;
  console.log(tag);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width, height: width < 500 ? 780 : 900 }, locale: "fr-FR",
    colorScheme: scheme, isMobile: width < 500, hasTouch: width < 500, acceptDownloads: true });
  const page = await ctx.newPage();
  const outward = [];
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url())) outward.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");

  // 1. the new page, with pictures and research
  await say(page, "Crée un mini-site sur le Mont-Saint-Michel avec des images");
  const last = page.locator(".turn-bird").last();
  const head = await last.locator("summary").first().innerText();
  check(/Images sous licence libre/.test(head), `the picture search is a step shown (${head.replace(/\s+/g, " ")})`);
  const answer = await last.innerText();
  check(!(await last.locator("pre, .code-block").count()), "no code block in the answer");
  check(/Sources\s*:\s*1/.test(answer), "the answer says the page is sourced");
  const c1 = await chips(page);
  check(!c1.some((c) => /mail/i.test(c)), `no mail chip under a web page (${c1.join(" | ")})`);
  check(c1.some((c) => /Changer l.image du haut/.test(c)), "a chip to change the top picture");
  let frame = await shownFrame(page);
  await frame.waitForFunction(() => document.images.length >= 2, null, { timeout: 10000 });
  // the gallery's pictures load lazily: each one is brought into view, then the page goes back to its top
  await frame.$$eval("img", async (xs) => {
    for (const i of xs) {
      i.scrollIntoView();
      await new Promise((ok) => (i.complete && i.naturalWidth ? ok() : i.addEventListener("load", ok, { once: true })));
    }
    scrollTo(0, 0);
  });
  const pics = await frame.$$eval("img", (xs) => xs.map((i) => ({ src: i.src.slice(0, 22), w: i.naturalWidth,
    alt: i.alt, hero: i.classList.contains("hero-media"), lazy: i.loading, ph: !!i.dataset.birdPh })));
  check(pics.length === 2 && pics.every((p) => p.src.startsWith("data:image/jpeg") && p.w > 100 && p.alt && !p.ph),
    "two pictures shown from the page's own files, each with alt text");
  check(pics[0].hero && pics.slice(1).every((p) => p.lazy === "lazy"), "the first at the top, the other lazy");
  check(await frame.$('[data-section="gallery"], .gallery'), "the other in a gallery");
  check(await frame.$(".gallery.one"), "a gallery of one photo shows it wide, not as a lone tile");
  check(!(await frame.$(".art")), "the drawn illustration gave its place to the photograph");
  const text = await frame.$eval("body", (b) => b.innerText);
  check(!/3 456 789/.test(text), "the unsourced figure is gone");
  check(/UNESCO/.test(text) && !/à compléter/.test(text), "the sourced facts kept, no « à compléter » where a source speaks");
  const credits = await frame.$eval('[data-bird="credits"]', (f) => f.innerText);
  check(/tomas\.defranceschi/.test(credits) && /Bold Frontiers/.test(credits) && /CC BY 2.0/.test(credits),
    "the credit footer: authors and licences");
  check(await frame.$('[data-bird="credits"] a[rel~="license"][href^="https://creativecommons.org/licenses/by/2.0/"]'),
    "the licence links to its deed");
  check(!/à citer/.test(text), "the template's « Sources : à citer » line is gone");
  const sources = await frame.$eval('[data-bird="sources"]', (f) => f.innerText);
  check(/Wikipédia|wikipedia/i.test(sources), "the sources footer");
  check(!/unsplash|https?:\/\/(?!www\.flickr|fr\.wikipedia)/i.test(await frame.$$eval("img", (xs) => xs.map((i) => i.getAttribute("src")).join(" "))),
    "no address in an image tag");
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `create-${tag}.png`) });
  await frame.evaluate(() => document.querySelector('[data-section="gallery"], .gallery').scrollIntoView());
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS, `create-gallery-${tag}.png`) });
  await frame.evaluate(() => document.querySelector('[data-bird="credits"]').scrollIntoView());
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS, `create-credits-${tag}.png`) });

  // 2. the .zip: images/ and CREDITS.md
  if (withZip) {
    await more(page);
    const dl = page.waitForEvent("download");
    await chooseDownload(page, "zip");
    const zipPath = await (await dl).path();
    const listing = execFileSync("unzip", ["-l", zipPath]).toString();
    fs.writeFileSync(path.join(SHOTS, "create-zip-listing.txt"), listing);
    const credMd = execFileSync("unzip", ["-p", zipPath, "CREDITS.md"]).toString();
    fs.writeFileSync(path.join(SHOTS, "create-zip-CREDITS.md"), credMd);
    check(/images\/[\w-]+\.jpg/.test(listing) && /CREDITS\.md/.test(listing) && /index\.html/.test(listing),
      "the .zip holds index.html, images/ and CREDITS.md");
    check(/Bold Frontiers/.test(credMd) && /CC BY 2.0/.test(credMd), "CREDITS.md names authors and licences");
    await page.keyboard.press("Escape").catch(() => {});
  }

  // 3. « change l'image du haut »
  const before = await frame.$eval("img.hero-media", (i) => i.getAttribute("src"));
  await say(page, "change l'image du haut");
  const a3 = await page.locator(".turn-bird").last().innerText();
  check(/Image du haut remplacée/.test(a3), "the answer says the top picture changed");
  frame = await shownFrame(page);
  await frame.waitForFunction(() => document.images.length >= 1 && [...document.images].every((i) => i.complete));
  const after = await frame.$eval("img.hero-media", (i) => i.getAttribute("src"));
  check(after && after !== before, `a new picture at the top (${before.length} → ${after.length} bytes of data)`);
  const heroAlt = await frame.$eval("img.hero-media", (i) => i.alt);
  check(/autre vue|vu depuis/i.test(heroAlt), `the new picture's alt text says what it shows (${heroAlt})`);
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `change-top-${tag}.png`) });

  // 4. « sans images »
  await say(page, "sans images");
  frame = await shownFrame(page);
  const left = await frame.$$eval("img", (xs) => xs.length);
  check(left === 0, "no picture left");
  check(!(await frame.$('[data-bird="credits"]')), "their credits gone with them");
  check(await frame.$(".hero .art"), "the top gets its drawn illustration back (no empty column)");
  check((await chips(page)).some((c) => /Remettre des images/.test(c)), "a chip to put pictures back");
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `no-pictures-${tag}.png`) });
  check(outward.length === 0, `no request to a third party (${outward.slice(0, 2).join(", ")})`);
  await browser.close();
}

(async () => {
  const runs = [[1440, "light", true], [1440, "dark", false], [360, "light", false], [360, "dark", false]];
  for (const [w, s, z] of runs) await run(w, s, z);
  console.log("all ok");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
