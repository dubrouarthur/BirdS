// A document comes with pictures (birds/canvas/pictures.py): a header picture above the title and figures in the
// sections, each with its caption and its source; the header can be removed and brought back; the .docx carries
// them. Demo mode draws labelled illustrations in place of the free-licence photos the server finds.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9461 &
//   BIRD_URL=http://127.0.0.1:9461/ SHOTS=/tmp/shots node tests/e2e/canvas_doc_pictures.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9461/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    deviceScaleFactor: 1,
    locale: "fr-FR",
    colorScheme: scheme,
    acceptDownloads: true,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  await page.goto(URL);
  await page
    .locator("#welcome-start")
    .click({ timeout: 8000 })
    .catch(() => {});
  await page.fill("#composer-input", "Rédige un rapport sur le vélo en ville");
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  if (await page.locator("#canvas").isHidden())
    await page.locator('.cv-card [data-act^="cv-open-"]').last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", {
    timeout: 20000,
  });
  await page.waitForSelector("#canvas .cv-doc-hero img", { timeout: 8000 });
  const tag = `${name}-${scheme}`;

  const hero = page.locator("#canvas .cv-doc-hero");
  check(
    (await hero.locator("img").count()) === 1,
    "the document has a header picture above its title",
  );
  const box = await hero.locator("img").boundingBox();
  check(
    box && box.width / box.height > 2 && box.width / box.height < 2.8,
    `the header is a banner (${(box.width / box.height).toFixed(2)}:1)`,
  );
  check(
    (await hero.locator(".cv-credit").innerText()).trim().length > 5,
    `its credit is written on it: « ${(await hero.locator(".cv-credit").innerText()).trim()} »`,
  );
  check(
    await page.evaluate(() => {
      const h = document
        .querySelector("#canvas .cv-doc-hero")
        .getBoundingClientRect();
      const t = document
        .querySelector("#canvas .cv-doc-title")
        .getBoundingClientRect();
      return h.bottom <= t.top;
    }),
    "the picture sits above the title",
  );
  const figures = await page
    .locator("#canvas .cv-figure:has(img) figcaption.cv-caption")
    .allInnerTexts();
  check(figures.length >= 2, `${figures.length} figures in the sections`);
  check(
    figures.every((c) => /Figure \d/.test(c) && /source/i.test(c)),
    "each figure has its number, caption and source",
  );
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  check(overflow <= 0, "no horizontal scroll");
  await hero.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOTS, `doc-pictures-${tag}.png`) });

  // the header can be removed, and brought back
  await page
    .locator('#canvas [data-k="cover-off"]')
    .evaluate((el) => el.click());
  await page.waitForFunction(
    () => !document.querySelector("#canvas .cv-doc-hero img"),
    null,
    { timeout: 5000 },
  );
  check(
    (await page.locator('#canvas [data-k="cover-search"]').count()) === 1,
    "« Sans image » removes it; « Image d'en-tête » offers it again",
  );
  await page
    .locator('#canvas [data-k="cover-search"]')
    .evaluate((el) => el.click());
  await page.waitForSelector("#canvas .cv-doc-hero img", { timeout: 5000 });
  check(true, "the header picture is back");

  // the .docx carries the header picture and the figures
  const [dl] = await Promise.all([
    page.waitForEvent("download", { timeout: 30000 }),
    page
      .locator('[data-act^="cv-docx-"]')
      .last()
      .evaluate((el) => el.click()),
  ]);
  const file = path.join(SHOTS, `doc-pictures-${tag}.docx`);
  await dl.saveAs(file);
  const names = execFileSync("unzip", ["-Z1", file]).toString().split("\n");
  const pics = names.filter((x) => /^word\/media\/.+\.(jpe?g|png)$/.test(x));
  const xml = execFileSync("unzip", [
    "-p",
    file,
    "word/document.xml",
  ]).toString();
  check(pics.length >= 3, `.docx: ${pics.length} pictures (header + figures)`);
  check(
    (xml.match(/bird-media:/g) || []).length >= 3,
    ".docx: the header picture and the figures are placed",
  );

  check(
    errors.length === 0,
    `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`,
  );
  check(
    external.length === 0,
    `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`,
  );
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const opts =
    which === "phone"
      ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } }
      : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
