// A deck WITH real free-licence photos (docs/CANVAS.md § 12): the demo gallery, each picture replaced through the
// canvas's own « Remplacer l'image » / « Une autre image » (POST /api/canvas/image), answered with the entries that
// birds.canvas.images.search_web returned on the server side (scripts/image_fixture.py: Openverse / Commons, licence
// checked, author and source kept). Checks: each photo shows its credit (author — licence — bank) and a source link,
// nothing is fetched from a third party, the .pptx carries the photos and their credits.
//   .venv/bin/python scripts/image_fixture.py $SHOTS/pictures.json
//   .venv/bin/python scripts/serve.py --demo --port 9243 &
//   BIRD_URL=http://127.0.0.1:9243/ SHOTS=$SHOTS node tests/e2e/canvas_images.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9243/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const PICTURES = JSON.parse(
  fs.readFileSync(
    process.env.PICTURES || path.join(SHOTS, "pictures.json"),
    "utf8",
  ),
);

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}
async function idle(page) {
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    locale: "fr-FR",
    colorScheme: scheme,
    acceptDownloads: true,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  const asked = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  // the server's answer for a real search (server mode), replayed: the browser only ever talks to the app
  await page.route("**/api/canvas/image", async (route) => {
    const body = JSON.parse(route.request().postData() || "{}");
    asked.push(body.query);
    const m = PICTURES[body.query];
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(
        m
          ? { ok: true, media: { ...m, id: body.mid || m.id } }
          : { ok: false, reason: "none" },
      ),
    });
  });
  await page.goto(URL);
  await page
    .locator("#welcome-start")
    .click({ timeout: 8000 })
    .catch(() => {});
  const tag = `${name}-${scheme}`;
  await page.fill(
    "#composer-input",
    "Fais une présentation : galerie des mises en page",
  );
  await page.keyboard.press("Enter");
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide", {
    timeout: 20000,
  });
  await idle(page);
  await page.waitForSelector("#canvas .cv-status:not(.is-writing)", {
    timeout: 60000,
  });
  await page.waitForTimeout(300);

  // the cover, then every slide with one picture: « Une autre image » asks the server again (here: a real photo)
  await page.locator('#canvas [data-k="cover-again"]').click();
  await page.waitForTimeout(400);
  const wraps = await page
    .locator("#canvas .cv-slide-wrap[data-block]")
    .evaluateAll((els) =>
      els
        .filter((e) => e.querySelectorAll(".cv-slide img").length >= 1)
        .map((e) => e.dataset.block),
    );
  for (const id of wraps) {
    await page.evaluate((bid) => {
      const wrap = document.querySelector(
        `#canvas .cv-slide-wrap[data-block="${bid}"]`,
      );
      const item = [...wrap.querySelectorAll(".cv-menu-item")].find((b) =>
        /Remplacer l'image/.test(b.textContent),
      );
      item?.click();
    }, id);
    await page.waitForTimeout(400);
  }
  check(
    asked.length >= 4,
    `the canvas asked the server for ${asked.length} pictures: ${asked.join(", ")}`,
  );
  const credits = await page
    .locator("#canvas .cv-credit, #canvas .cv-credit-top")
    .allTextContents();
  const real = credits.filter((c) =>
    /(CC0|CC BY|Domaine public).*(Openverse|Wikimedia Commons)/.test(c),
  );
  check(
    real.length >= 4,
    `real photos credited (author — licence — bank): ${real.length}\n      ${real.slice(0, 3).join("\n      ")}`,
  );
  const links = await page
    .locator("#canvas .cv-credit a, #canvas .cv-credit-top a")
    .evaluateAll((els) => els.map((a) => a.href));
  check(
    links.length >= 3 && links.every((u) => u.startsWith("https://")),
    `a source link per photo (${links.length})`,
  );
  const srcs = await page
    .locator("#canvas .cv-slide img")
    .evaluateAll((els) => els.map((e) => e.src));
  check(
    srcs.every((s) => /^(blob|data):/.test(s)),
    "every picture is served by the app (blob:), never a third-party URL",
  );

  const slides = page.locator("#canvas .cv-slide");
  const n = await slides.count();
  for (let i = 0; i < n; i++) {
    const has = await slides.nth(i).locator("img").count();
    if (!has) continue;
    await slides.nth(i).scrollIntoViewIfNeeded();
    await slides.nth(i).screenshot({
      path: path.join(SHOTS, `images-${tag}-${String(i).padStart(2, "0")}.png`),
    });
  }
  await page.locator("#canvas .cv-slide").first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(SHOTS, `images-${tag}-page.png`) });

  // the .pptx carries the photos and their credit lines
  const [dl] = await Promise.all([
    page.waitForEvent("download", { timeout: 30000 }),
    (async () => {
      await page.locator('#canvas [data-k="download"]').click();
      await page.locator('#canvas [data-k="dl-pptx"]').click();
    })(),
  ]);
  const file = path.join(SHOTS, `images-${tag}.pptx`);
  await dl.saveAs(file);
  const names = execFileSync("unzip", ["-Z1", file]).toString().split("\n");
  const pics = names.filter((x) => /^ppt\/media\/.+\.(jpe?g|png)$/.test(x));
  const xml = names
    .filter((x) => /^ppt\/slides\/slide\d+\.xml$/.test(x))
    .map((x) => execFileSync("unzip", ["-p", file, x]).toString())
    .join(" ");
  const inPptx = Object.values(PICTURES).filter((m) =>
    xml.includes(m.credit.split(" — ")[0].replace(/&/g, "&amp;")),
  );
  check(pics.length >= 4, `pptx: ${pics.length} pictures`);
  check(
    inPptx.length >= 3,
    `pptx: the photos' credits written on the slides (${inPptx.length})`,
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
