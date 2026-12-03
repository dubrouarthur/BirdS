// Pictures of a code page and of a document (birds/canvas/codemedia.py, owner's report 02/12/2026): « ajoute des
// images » runs one « Images sous licence libre » step per subject, the preview shows the pictures as files of the
// page (no network, no third party), a credit footer (author, licence, source) is in the page, an address the model
// made up never reaches the preview, the answer holds no empty code block, the chips never offer pictures again; a
// document's picture written inside a sentence becomes a credited figure. 360 and 1440 px, light and dark.
//   .venv/bin/python tests/e2e/canvas_pictures_server.py 9262 &   (a scripted model, the recorded free-licence pictures)
//   BIRD_URL=http://127.0.0.1:9262/ SHOTS=/tmp/shots node tests/e2e/canvas_code_pictures.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9262/";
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
  await page.waitForSelector("#canvas .cv-frame:not(.cv-loading)", { timeout: 15000 });
  const handles = await page.$$("#canvas .cv-frame:not(.cv-loading)");
  return handles.at(-1).contentFrame();
}

async function run(width, scheme) {
  const tag = `${width}-${scheme}`;
  console.log(tag);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width, height: width < 500 ? 780 : 900 }, locale: "fr-FR",
    colorScheme: scheme, isMobile: width < 500, hasTouch: width < 500 });
  const page = await ctx.newPage();
  const outward = [];
  page.on("request", (r) => {
    if (!r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url())) outward.push(r.url());
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");
  await say(page, "Crée une page web sur le Mont-Saint-Michel");
  await say(page, "ajoute des images");
  const last = page.locator(".turn-bird").last();
  const head = await last.locator("summary").first().innerText();
  check(/2 étapes/.test(head) && /Images sous licence libre/.test(head), "two « Images sous licence libre » steps");
  const answer = await last.innerText();
  check(!(await last.locator("pre, .code-block").count()), "no code block in the answer (the files are in the canvas)");
  check(/2 images sous licence libre dans la page/.test(answer), "the answer names the pictures");
  check(/Bold Frontiers/.test(answer), "with their credit");
  check(/1 adresse d.image écrite sans source vérifiable/.test(answer), "the invented address is said");
  const chips = await page.$$eval(".turn-bird:last-of-type .chip, .chips button", (xs) => xs.map((x) => x.textContent));
  check(!chips.some((c) => /image/i.test(c)), "no chip offers pictures again");
  const frame = await shownFrame(page);
  await frame.waitForFunction(() => document.images.length >= 2 && [...document.images].every((i) => i.complete));
  const pics = await frame.$$eval("img", (xs) => xs.map((i) => ({ src: i.src.slice(0, 22), w: i.naturalWidth, alt: i.alt,
    ph: !!i.dataset.birdPh })));
  check(pics.length === 2 && pics.every((p) => p.src.startsWith("data:image/jpeg") && p.w > 100 && !p.ph && p.alt),
    "both pictures shown from the page's own files, with alt text");
  const credits = await frame.$eval('[data-bird="credits"]', (f) => f.innerText);
  check(/Bold Frontiers/.test(credits) && /CC BY 2.0/.test(credits) && /Domaine public|tomas/.test(credits),
    "the credit footer: author and licence");
  const html = await frame.content();
  check(!/unsplash/i.test(html), "the invented address never reaches the preview");
  check(outward.length === 0, `no request to a third party (${outward.slice(0, 2).join(", ")})`);
  fs.mkdirSync(SHOTS, { recursive: true });
  // the version before fades out under the new one: the shot waits for the new one alone
  await page.waitForFunction(() => document.querySelectorAll("#canvas iframe").length === 1, null, { timeout: 5000 });
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `code-pictures-${tag}.png`) });
  await frame.evaluate(() => document.querySelector('[data-bird="credits"]').scrollIntoView());
  await page.screenshot({ path: path.join(SHOTS, `code-pictures-credits-${tag}.png`) });
  // a document: the picture written inside a sentence is a credited figure
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");
  await say(page, "Rédige un document sur le Mont-Saint-Michel");
  await page.waitForSelector("#canvas figure img, #canvas .cv-figure img", { timeout: 20000 });
  const doc = await page.locator("#canvas").innerText();
  check(!/unsplash/i.test(await page.locator("#canvas").innerHTML()), "no invented address in the document");
  check(/Bold Frontiers|tomas\.defranceschi|A Guy Taking Pictures/.test(doc), "the document's figures carry their credit");
  await page.screenshot({ path: path.join(SHOTS, `doc-pictures-${tag}.png`) });
  await browser.close();
}

(async () => {
  for (const [w, s] of [[1440, "light"], [1440, "dark"], [360, "light"], [360, "dark"]]) await run(w, s);
  console.log("all ok");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
