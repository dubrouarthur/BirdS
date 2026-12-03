// Canvas audit of 03/12/2026 (audit4, docs/measures/canvas-audit4-2026-12-03.md), on the demo server (no model):
// the minutes from the user's notes, a sheet edited as its v2 (one deliverable, the Total column in view), a page
// section brought into view and named, a phone card that opens on the block that changed, the PDF's heading sizes and
// table of contents, the chart data control at the panel's size, and the slides' accessible names in English.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9601 &
//   BIRD_URL=http://127.0.0.1:9601/ SHOTS=/tmp/shots node tests/e2e/canvas_audit4.spec.js [desktop|phone] [light|dark]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { chooseDownload, openReady, pickVersion, versionCount } = require("./canvas-ui.js");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9601/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.argv[2] || "";
const SCHEME = process.argv[3] || "light";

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
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await idle(page);
  await page.waitForTimeout(900);
}

async function fresh(browser, options, locale = "fr-FR") {
  const ctx = await browser.newContext({ ...options, locale, colorScheme: SCHEME, acceptDownloads: true });
  const page = await ctx.newPage();
  page.errors = [];
  page.on("pageerror", (e) => /\b(?:script\.js|index\.html@\d+):\d+/.test(e.stack || "") || page.errors.push(String(e)));
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");
  return page;
}

const inView = (page, sel) =>
  page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const box = el.closest(".cv-body, .cv-scroll, #canvas")?.getBoundingClientRect() || { top: 0, bottom: innerHeight };
    return r.top >= box.top - 2 && r.top < box.bottom - 20;
  }, sel);

async function run(name, options) {
  const phone = name === "phone";
  const tag = `${name}-${SCHEME}`;
  console.log(tag);
  const browser = await chromium.launch();

  // 1. the minutes are the user's notes, titled « Compte rendu de la réunion »
  let page = await fresh(browser, options);
  await say(page, "Fais le compte rendu de la réunion à partir de ces notes : budget validé, pilote lancé en mars, Paul gère le planning");
  await openReady(page);
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 15000 });
  const cr = (await page.locator("#canvas").innerText()) || "";
  check(/Compte rendu de la réunion/.test(cr) && !/partir de ces notes/.test(cr), "the minutes are titled by the deliverable");
  check(/Budget validé/.test(cr) && /Paul/.test(cr) && !/Lancer le pilote/.test(cr), "the minutes hold the user's notes, nothing scripted");
  await page.screenshot({ path: path.join(SHOTS, `a4-minutes-${tag}.png`) });
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();

  // 2. a sheet edited: its v2, one deliverable, the Total column in view
  page = await fresh(browser, options);
  await say(page, "Fais un tableur de budget");
  await openReady(page);
  await say(page, "Ajoute une ligne Total");
  await openReady(page);
  await page.waitForSelector("#canvas:not([hidden]) .cv-grid", { timeout: 15000 });
  const head = await page.locator("#canvas [data-k=versions]").innerText().catch(() => "");
  check(/v2/.test(head), `the sheet's header says v2: ${head.trim()}`);
  const livr = await page.evaluate(() => document.querySelector(".top-livrables, [data-k=livrables], #btn-livrables")?.innerText || document.body.innerText.match(/Livrables\s*\d+/)?.[0] || "");
  check(!/2/.test(livr), `one deliverable: ${livr.replace(/\s+/g, " ")}`);
  if (!phone) {
    const fit = await page.evaluate(() => { const g = document.querySelector("#canvas .cv-grid-wrap"); return g.scrollWidth <= g.clientWidth + 1; });
    check(fit, "the four columns fit the panel (Total visible)");
  }
  // every column header readable (a phone scrolls sideways rather than cut « Quant… »: review 03/12/2026)
  const cut = await page.evaluate(() => [...document.querySelectorAll("#canvas .cv-grid thead th")].filter((x) => x.scrollWidth > x.clientWidth + 1).map((x) => x.innerText.replace(/\s+/g, " ")));
  check(cut.length === 0, `no column header cut: ${cut.join(" | ")}`);
  await page.screenshot({ path: path.join(SHOTS, `a4-sheet-${tag}.png`) });
  // its v1 shown: « Version 1 sur 2 » whole, never « Version 1… »
  await pickVersion(page, 0);
  const vline = await page.evaluate(() => { const x = document.querySelector("#canvas .cv-old-n"); return x ? { text: x.innerText, whole: x.getBoundingClientRect().right <= x.parentElement.getBoundingClientRect().right + 1 } : null; });
  check(vline && vline.text === "Version 1 sur 2" && vline.whole, `the old-version line is whole: ${JSON.stringify(vline)}`);
  await page.screenshot({ path: path.join(SHOTS, `a4-sheet-old-${tag}.png`) });
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();

  // 3. a page section: named in the answer, brought into view in the preview, its link offered
  page = await fresh(browser, options);
  await say(page, "Crée un site vitrine pour un atelier de vélos");
  await openReady(page);
  await say(page, "Ajoute une section tarifs");
  const answer = (await page.locator(".turn-bird").last().innerText()) || "";
  check(/Section «\s*Tarifs\s*» ajoutée à la page/.test(answer), "the answer names the section added");
  const chips = await page.locator(".chips-row .mchip").allTextContents();
  check(chips.some((c) => /Lien «\s*Tarifs\s*» au menu/.test(c)), `a chip links it in the menu: ${chips.join(" | ")}`);
  await openReady(page);
  await page.waitForSelector("#canvas .cv-frame:not(.cv-loading)", { timeout: 15000 });
  await page.waitForTimeout(1200);
  const frame = await (await page.$$("#canvas .cv-frame:not(.cv-loading)")).at(-1).contentFrame();
  const seen = await frame.evaluate(() => {
    const s = document.getElementById("tarifs");
    const h = s?.querySelector("h2")?.getBoundingClientRect();
    const bar = document.querySelector("header")?.getBoundingClientRect();
    // its heading in view, below the page's sticky header (not hidden under it)
    return !!h && h.top < innerHeight && h.top >= (bar && bar.top <= 1 ? bar.bottom : 0) && scrollY > 0;
  });
  check(seen, "the preview scrolled to the new « Tarifs » section");
  await page.screenshot({ path: path.join(SHOTS, `a4-site-${tag}.png`) });
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();

  // 4. a document edited: its card opens on the section added (a phone has no toast when the card is in view)
  page = await fresh(browser, options);
  await say(page, "Rédige un document Word sur le plan vélo de l'entreprise");
  await openReady(page);
  await say(page, "Ajoute une section Livrables au document");
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.locator(".turn-bird").last().locator('[data-act^="cv-open-"]').last().click();
  await page.waitForTimeout(1500);
  const bid = await page.evaluate(() => [...document.querySelectorAll("#canvas .cv-sec-head")].find((x) => /Livrables/.test(x.innerText))?.dataset.bid);
  check(!!bid && (await inView(page, `#canvas .cv-sec-head[data-bid="${bid}"]`)), "the card opened on « Livrables »");
  await page.screenshot({ path: path.join(SHOTS, `a4-doc-card-${tag}.png`) });

  // 5. its PDF: headings larger than the body, the contents' page numbers those of the pages
  if (!phone) {
    await page.evaluate(() => { window.print = () => {}; });
    await chooseDownload(page, "pdf");
    await page.waitForTimeout(800);
    await page.emulateMedia({ media: "print" });
    const pr = await page.evaluate(() => {
      const box = document.querySelector("#cv-print");
      const fs = (s) => parseFloat(getComputedStyle(box.querySelector(s)).fontSize);
      const sheets = [...box.querySelectorAll(".cv-a4")];
      const toc = [...box.querySelectorAll(".cv-toc li, .cv-toc-row")].map((li) => li.innerText.trim().match(/(\d+)\s*$/)?.[1]).filter(Boolean).map(Number);
      const where = [...box.querySelectorAll(".cv-sec-head")].map((h) => sheets.indexOf(h.closest(".cv-a4")) + 1);
      return { h2: fs(".cv-sec-head h2, .cv-h2, .cv-sec-head"), body: fs(".cv-a4 p, .cv-a4 li"), toc, where };
    });
    await page.emulateMedia({ media: "screen" });
    check(pr.h2 > pr.body * 1.2, `a section heading prints larger than the text: ${pr.h2} > ${pr.body}`);
    check(pr.toc.length && JSON.stringify(pr.toc) === JSON.stringify(pr.where.slice(0, pr.toc.length)), `the contents' page numbers are the pages: ${pr.toc} = ${pr.where}`);
  }
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();

  // 6. a deck with a chart: « Voir les données » at the panel's size, the PDF's cover title larger than its subtitle
  page = await fresh(browser, options);
  await say(page, "Fais un graphique du chiffre d'affaires : T1 120, T2 135, T3 150, T4 170");
  await say(page, "Fais une présentation sur le plan vélo de l'entreprise");
  await openReady(page);
  await say(page, "insère ce graphique dans la présentation");
  await openReady(page);
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide-data summary", { timeout: 15000 });
  const sum = page.locator("#canvas .cv-slide-data summary").first();
  await sum.scrollIntoViewIfNeeded();
  const box = await sum.boundingBox();
  const font = await sum.evaluate((x) => parseFloat(getComputedStyle(x).fontSize));
  check(box.height >= (phone ? 44 : 32) && font >= 12, `« Voir les données » is a real control: ${Math.round(box.height)} px, ${font} px text`);
  await sum.click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, `a4-chart-data-${tag}.png`) });
  if (!phone) {
    await page.evaluate(() => { window.print = () => {}; });
    await chooseDownload(page, "pdf");
    await page.waitForTimeout(800);
    await page.emulateMedia({ media: "print" });
    const sizes = await page.evaluate(() => {
      const fs = (s) => parseFloat(getComputedStyle(document.querySelector(`#cv-print ${s}`)).fontSize);
      return { title: fs(".cv-cover-title"), sub: fs(".cv-cover-sub") };
    });
    await page.emulateMedia({ media: "screen" });
    check(sizes.title > sizes.sub, `the printed cover title is larger than its subtitle: ${sizes.title} > ${sizes.sub}`);
  }
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();

  // 7. a deck in English: bullets named by their text, slide regions « Slide 2 · Context »
  page = await fresh(browser, options, "en-US");
  await say(page, "Make a presentation about the company cycling plan");
  await openReady(page);
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide-wrap", { timeout: 15000 });
  const names = await page.evaluate(() => ({
    regions: [...document.querySelectorAll("#canvas .cv-slide-wrap")].map((x) => x.getAttribute("aria-label")),
    liTitles: [...document.querySelectorAll("#canvas li.cv-ed[title]")].length,
  }));
  check(names.regions.every((r) => !/ : /.test(r)), `no French spacing in English: ${names.regions.slice(0, 3).join(" | ")}`);
  check(names.liTitles === 0, "no bullet is named « Click to edit »");
  check(page.errors.length === 0, `no page error: ${page.errors.join(" / ")}`);
  await page.context().close();
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  if (!ONLY || ONLY === "desktop") await run("desktop", { viewport: { width: 1280, height: 800 } });
  if (!ONLY || ONLY === "phone")
    await run("phone", { ...devices["iPhone 12"], viewport: { width: 360, height: 740 }, deviceScaleFactor: 2 });
  console.log("canvas audit4: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
