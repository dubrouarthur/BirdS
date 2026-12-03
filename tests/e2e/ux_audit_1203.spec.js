// The UX audit of 03/12/2026, on the demo server (no model):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9455 &
//   BIRD_URL=http://127.0.0.1:9455/ SHOTS=/tmp/shots node tests/e2e/ux_audit_1203.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1280 px, light and dark: the question just sent stays on screen (the thread follows it), the
// actions under an answer never leave the screen, the phone drawer is a dialog that takes the focus, the default
// thinking level is a choice of the six levels, every chip of the demo spreadsheet is a change it makes (never the
// generic introduction), the « 2/2 » pager never leaves a lone bar at the start of a line, « /tableur » with a file
// attached never opens a second file picker; no third-party request, no
// script error, no horizontal scroll.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9455/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 740 }, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 740 }, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark" },
];

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(800);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(400);
}

async function chips(page) {
  const row = page.locator(".turn-bird").last().locator(".chips-row .mchip-next");
  await row.first().waitFor({ timeout: 15000 });
  return row;
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS) {
    const { name, ...opts } = cfg;
    console.log(name);
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR" });
    const page = await ctx.newPage();
    // a returning visitor: the first-visit welcome is a modal sheet (home_quick.spec covers it)
    await page.addInitScript(() => {
      try {
        const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
        if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
      } catch {}
    });
    const errors = [];
    const external = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("request", (r) => {
      if (!r.url().startsWith(URL) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) external.push(r.url());
    });
    await page.goto(URL);
    await page.waitForSelector("#composer-input");
    const phone = opts.viewport.width < 500;

    // 1. two questions in a row: the last one is on screen when its answer arrives
    await send(page, "Bonjour");
    await send(page, "Que sais-tu faire ?");
    const box = await page.locator(".turn-user").last().boundingBox();
    const answer = await page.locator(".turn-bird").last().boundingBox();
    check(box && answer && answer.y < opts.viewport.height && answer.y + answer.height > 0, "the thread follows the last exchange (its answer is on screen)");
    // 2. the actions under an answer stay on the screen
    const off = await page.evaluate(() => [...document.querySelectorAll(".actions-row button")]
      .filter((b) => b.offsetParent && b.getBoundingClientRect().right > window.innerWidth + 0.5).length);
    check(off === 0, "no action under an answer leaves the screen");
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "no horizontal scroll");
    // 2b. a second version: the « 2/2 » pager; on a phone it sits alone on its line and no bar opens the next one
    await page.locator(".turn-bird").last().getByRole("button", { name: "Régénérer" }).click();
    await page.waitForTimeout(800);
    await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
    const lone = await page.evaluate(() => {
      const row = [...document.querySelectorAll(".actions-row")].find((r) => r.querySelector(".cx-pager"));
      if (!row) return "no pager";
      const items = [...row.children].filter((el) => el.getClientRects().length);
      const mid = (el) => { const r = el.getBoundingClientRect(); return r.top + r.height / 2; };
      // a separator with nothing before it on its own line
      const bad = items.some((el, k) => el.classList.contains("actions-sep")
        && !items.slice(0, k).some((o) => Math.abs(mid(o) - mid(el)) < 12));
      return bad ? "a line starts with a bar" : "";
    });
    check(lone === "", `the pager row never starts a line with a separator ${lone}`);

    // 3. the drawer on a phone: a dialog that takes the focus
    if (phone) {
      await page.click("#btn-menu");
      await page.waitForTimeout(400);
      const drawer = await page.evaluate(() => {
        const side = document.getElementById("sidebar");
        return { role: side.getAttribute("role"), modal: side.getAttribute("aria-modal"), inside: side.contains(document.activeElement) };
      });
      check(drawer.role === "dialog" && drawer.modal === "true", "the phone drawer is a modal dialog");
      check(drawer.inside, "the focus moves into the drawer");
      await page.keyboard.press("Escape");
      await page.waitForTimeout(300);
    }

    // 4. the demo spreadsheet: each chip is a change it makes
    await send(page, "Fais un tableur Excel du budget d'un séminaire");
    let row = await chips(page);
    const labels = await row.allInnerTexts();
    check(labels.some((l) => /Total/.test(l)), "the spreadsheet offers its Total row");
    await row.filter({ hasText: "Total" }).first().click();
    await page.waitForTimeout(600);
    if ((await page.locator("#composer-input").inputValue()).trim()) await page.press("#composer-input", "Control+Enter");
    await page.waitForFunction(() => /Le tableur est à jour/.test(document.querySelector(".turn-bird:last-of-type")?.textContent
      || [...document.querySelectorAll(".turn-bird")].pop()?.textContent || ""), null, { timeout: 60000 });
    await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
    row = await chips(page);
    const after = await row.allInnerTexts();
    check(!after.some((l) => /Total/.test(l)) && after.length >= 2, "the Total row is not offered again, two steps remain");
    await page.screenshot({ path: path.join(OUT, `ux1203-sheet-${name}.png`) });

    // 4b. « /tableur » with a spreadsheet already attached: its request about the file fills the box, and no second
    // file picker opens (review of 03/12/2026)
    await page.setInputFiles("#file-input", { name: "budget.csv", mimeType: "text/csv", buffer: Buffer.from("poste,qte\nSalle,1\n") });
    await page.waitForSelector("#attachments .att-tray", { timeout: 10000 });
    let chooser = false;
    const onChooser = () => (chooser = true);
    page.on("filechooser", onChooser);
    await page.fill("#composer-input", "/tableur");
    await page.waitForTimeout(300);
    await page.press("#composer-input", "Enter");
    await page.waitForTimeout(800);
    page.off("filechooser", onChooser);
    const filled = await page.inputValue("#composer-input");
    check(!chooser && filled.length > 10 && !filled.startsWith("/"), "« /tableur » with the file attached: its request, no second picker");
    await page.fill("#composer-input", "");

    // 5. the default thinking level: one of the six levels
    await page.goto(URL + "#settings").catch(() => {});
    await page.evaluate(() => document.getElementById("nav-settings")?.click());
    await page.waitForSelector("#set-reflexion", { timeout: 10000 });
    check((await page.locator("#set-reflexion option").count()) === 6, "the default thinking level offers the six levels");

    check(!errors.length, `no script error ${errors.join(" | ")}`);
    check(!external.length, `no third-party request ${external.join(" ")}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
