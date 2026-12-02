// The code kit on the demo server (no model): a minisite, a showcase site and a dashboard are written from the kit's
// templates; the harness adds kit.css; the preview is themed in light and dark, fits 360 px, and the chat names the
// template. A page that asks for an online picture or an API shows a placeholder and its sample data, never a broken
// icon or a silent error.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9252 &
//   BIRD_URL=http://127.0.0.1:9252/ SHOTS=/tmp/shots node tests/e2e/canvas_codekit.spec.js [desktop|phone]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9252/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.argv[2] || "";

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

async function shownFrame(page) {
  await page.waitForSelector("#canvas .cv-frame:not(.cv-loading)", {
    timeout: 15000,
  });
  const handles = await page.$$("#canvas .cv-frame:not(.cv-loading)");
  return handles.at(-1).contentFrame();
}

const CASES = [
  [
    "minisite",
    "Crée un minisite pour parler des Lychaons",
    /lychaons/i,
    "Minisite",
  ],
  [
    "landing",
    "Crée un site vitrine pour un atelier de vélos",
    /atelier de vélos/i,
    "Landing page",
  ],
  [
    "dashboard",
    "Crée un tableau de bord des ventes mensuelles avec un graphique",
    /ventes mensuelles/i,
    "Tableau de bord",
  ],
  // the home screen's own example: a business showcase (landing), never the animal minisite (UX lot 3)
  [
    "home",
    "Crée un mini-site vitrine pour ma boulangerie à Lyon",
    /boulangerie à lyon/i,
    "Landing page",
  ],
];

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    locale: "fr-FR",
    colorScheme: scheme,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on(
    "pageerror",
    (e) =>
      /\b(?:script\.js|index\.html@\d+):\d+/.test(e.stack || "") ||
      errors.push(String(e)),
  );
  page.on("console", (m) => {
    if (
      m.type() === "error" &&
      !/Content Security Policy|Refused to/i.test(m.text())
    )
      errors.push(m.text());
  });
  const outward = (r) =>
    !r.url().startsWith(URL) && !/^(blob|data|about):/.test(r.url());
  page.on(
    "response",
    (res) => outward(res.request()) && external.push(res.url()),
  );
  const phone = (options.viewport?.width || 1280) < 700;

  for (const [id, ask, title, label] of CASES) {
    await page.goto(URL);
    await page
      .locator("#welcome-start")
      .click({ timeout: 8000 })
      .catch(() => {});
    await page.fill("#composer-input", ask);
    await page.keyboard.press("Control+Enter");
    await idle(page);
    // a phone: the sheet never opens by itself over the answer (docs/UX.md, lot 2); its toast opens it
    if (phone && !(await page.locator("#canvas:not([hidden])").count()))
      await page.locator("#toasts .toast-action").last().click({ timeout: 10000 });
    const frame = await shownFrame(page);
    const h1 =
      (await frame
        .locator("h1")
        .first()
        .textContent({ timeout: 5000 })
        .catch(() => "")) || "";
    check(
      title.test(h1),
      `${id}: the page is about the request (${h1.trim()})`,
    );
    const look = await frame.evaluate(() => {
      const cs = getComputedStyle(document.body);
      return {
        font: cs.fontFamily,
        bg: cs.backgroundColor,
        over:
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
        width: window.innerWidth,
        broken: [...document.images].filter(
          (i) => i.complete && i.naturalWidth === 0,
        ).length,
      };
    });
    check(
      !/^"?Times/i.test(look.font),
      `${id}: kit.css applied (font ${look.font.slice(0, 24)})`,
    );
    const dark =
      /rgb\((\d+), (\d+), (\d+)\)/
        .exec(look.bg)
        .slice(1)
        .map(Number)
        .reduce((a, b) => a + b, 0) < 150;
    check(
      dark === (scheme === "dark"),
      `${id}: the page follows the ${scheme} theme (${look.bg})`,
    );
    check(look.over <= 1, `${id}: no horizontal scroll at ${look.width} px`);
    check(look.broken === 0, `${id}: no broken picture`);
    const card = (await page.locator(".turn-bird").last().textContent()) || "";
    check(
      new RegExp(`modèle\\s«\\s${label}\\s»\\sdu kit Bird`).test(card),
      `${id}: the chat names the template`,
    );
    await page.locator('#canvas [data-k="tab-code"]').click();
    const files = (
      await page.locator("#canvas .cv-file").allTextContents()
    ).join(",");
    check(
      files.startsWith("index.html,kit.css"),
      `${id}: kit.css is one of the files (${files})`,
    );
    await page.locator('#canvas [data-k="tab-preview"]').click();
    await page.waitForTimeout(500);
    await page.screenshot({
      path: path.join(SHOTS, `codekit-${id}-${name}-${scheme}.png`),
    });
    if (!phone) {
      await page.locator('#canvas [data-k="device-mobile"]').click();
      await page.waitForTimeout(500);
      const f2 = await shownFrame(page);
      const over = await f2.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      );
      check(over <= 1, `${id}: the mobile preview has no horizontal scroll`);
      await page.screenshot({
        path: path.join(SHOTS, `codekit-${id}-${name}-mobile-${scheme}.png`),
      });
      await page.locator('#canvas [data-k="device-mobile"]').click();
    }
  }
  check(errors.length === 0, `no page error: ${errors.join(" / ")}`);
  check(external.length === 0, `no third-party request: ${external.join(" ")}`);
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  if (!ONLY || ONLY === "desktop") {
    await run(
      "desktop-1280",
      { viewport: { width: 1280, height: 860 } },
      "light",
    );
    await run(
      "desktop-1280",
      { viewport: { width: 1280, height: 860 } },
      "dark",
    );
  }
  if (!ONLY || ONLY === "phone") {
    const phone = {
      ...devices["Pixel 5"],
      viewport: { width: 360, height: 780 },
    };
    await run("phone-360", phone, "light");
    await run("phone-360", phone, "dark");
  }
  console.log("canvas code kit e2e: all good");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
