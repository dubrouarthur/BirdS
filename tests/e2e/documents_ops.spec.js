// Documents: targeted edits (docs/measures/documents-2026-12-10.md). A fact added to one section, a chart made from
// the figures the user typed, the user's own picture: each a new version, the other sections byte-identical, the
// version strip naming the sections changed (+/− words), the history menu listing every version.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --from-env --port 9462 &   (the real model)
//   BIRD_URL=http://127.0.0.1:9462/ SHOTS=/tmp/shots PHOTO=/path/800x600.png \
//     node tests/e2e/documents_ops.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9462/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const PHOTO = process.env.PHOTO;
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}
async function say(page, text) {
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 120000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 120000 });
  // the 2-3 next steps under the answer, once they are written (never the empty placeholders)
  await page
    .waitForFunction(() => {
      const last = [...document.querySelectorAll(".turn-bird")].at(-1);
      return !last?.querySelector(".mchip-ghost");
    }, null, { timeout: 20000 })
    .catch(() => {});
}
async function openCanvas(page) {
  if (await page.locator("#canvas").isHidden()) await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
}
const sectionTexts = (page) =>
  page.locator("#canvas .cv-sec-head .cv-h1-text").evaluateAll((hs) => hs.map((h) => h.textContent.trim()));

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const narrow = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/status of 4\d\d/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  const tag = `${name}-${scheme}`;
  const shot = async (what) => {
    await page.waitForTimeout(350);
    await page.screenshot({ path: path.join(SHOTS, `${what}-${tag}.png`) });
  };

  await say(
    page,
    "Rédige un rapport court sur la rénovation énergétique de l'école Jules Ferry : contexte, objectifs, travaux, budget (100 000 euros), calendrier.",
  );
  await openCanvas(page);
  const before = await sectionTexts(page);
  check(before.length >= 3, `a document with ${before.length} sections: ${before.join(" · ")}`);
  if (narrow) await page.locator('#canvas [data-k="close"]').first().click();

  // 1. a fact added: one section changes, the strip names it
  await say(page, "ajoute que le budget évoluera de 100 000 à 120 000 euros en 2027");
  await openCanvas(page);
  const strip = page.locator("#canvas .cv-doc-changes");
  await strip.waitFor({ timeout: 10000 });
  const chips = await strip.locator("button.cv-change").count();
  check(chips >= 1 && chips <= 2, `the version strip names ${chips} changed section(s): « ${(await strip.innerText()).replace(/\s+/g, " ")} »`);
  check((await sectionTexts(page)).length >= before.length, "no section lost");
  await strip.locator("button.cv-change").first().click();
  await page.waitForTimeout(500);
  check(await strip.isVisible(), "the strip stays in view once the section is brought up");
  await shot("doc-edit-diff");

  // 2. a chart from the figures the user typed
  if (narrow) await page.locator('#canvas [data-k="close"]').first().click();
  await say(page, "insère un graphique de la consommation dans le document : 2022 215, 2023 190, 2024 160");
  await openCanvas(page);
  await page.waitForSelector("#canvas .cv-figure-chart", { timeout: 15000 });
  check((await page.locator("#canvas .cv-figure-chart").count()) === 1, "the chart is in the document, from the user's figures");
  await page.locator("#canvas .cv-figure-chart").last().evaluate((el) => el.scrollIntoView({ block: "center" }));
  await shot("doc-chart");

  // 3. the user's own picture
  if (PHOTO) {
    if (narrow) await page.locator('#canvas [data-k="close"]').first().click();
    await page.setInputFiles("#file-input", PHOTO);
    await page.waitForTimeout(800);
    const first = (await sectionTexts(page))[0].split(/\s+/)[0].toLowerCase();
    await say(page, `insère l'image jointe dans le document après la section ${first}`);
    await openCanvas(page);
    await page.waitForSelector("#canvas .cv-doc img", { timeout: 15000 });
    check((await page.locator("#canvas .cv-doc img").count()) >= 1, "the user's picture is in the document");
    const titles = await sectionTexts(page);
    check(/photo|image|picture/i.test(titles[1] || ""), `right after the section « ${first}… »: ${titles.join(" · ")}`);
    await page.locator("#canvas .cv-doc img").first().evaluate((el) => el.scrollIntoView({ block: "center" }));
    await shot("doc-image");
  }

  // 4. the version history
  const versions = page.locator('#canvas [data-k="versions"]');
  // a phone: the history is in the header's « ⋯ » menu
  if (!(await versions.isVisible())) await page.locator('#canvas .cv-head [data-k="more"]').click();
  await versions.click();
  const items = await page.locator("#canvas .cv-ver-wrap [role='menuitemradio'], #canvas .cv-ver-wrap [role='menu'] button").count();
  check(items >= 3, `the history lists ${items} versions`);
  await shot("doc-history");
  await page.keyboard.press("Escape");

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
