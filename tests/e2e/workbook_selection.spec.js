// Local workbook API, no assistant or provider requests.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");

async function exercise(browser, mobile) {
  const lang = mobile ? "en" : "fr";
  const page = await browser.newPage({ viewport: { width: mobile ? 360 : 1280, height: 800 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(7500);
  const errors = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname === "/api/chat" || url.pathname === "/api/workbook/apply") writes.push(url.pathname);
    return route.continue();
  });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.goto(root.href, { waitUntil: "networkidle" });
  await page.addStyleTag({ url: "/static/workbook.css" });
  await page.evaluate(async ({ data, lang }) => {
    const { __test: { Viewer } } = await import("/static/workbook.js");
    const v = window.viewer = new Viewer({ name: "Ventes.xlsx", content: data, encoding: "base64" }, lang);
    await v.open("full");
  }, { data, lang });
  const bar = page.locator(".wb-status");
  const checkFit = async name => {
    await bar.waitFor();
    assert.ok(await bar.evaluate(el => [el, el.parentElement].every(n =>
      n.scrollWidth <= n.clientWidth + 1 && n.scrollHeight <= n.clientHeight + 1) &&
      [...el.children].every(n => {
        const box = n.getBoundingClientRect();
        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight;
      })), "Selection information must fit without clipping");
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SHOTS, "selection-" + lang + "-" + name + ".png") });
  };
  const jump = async address => {
    if (mobile) await page.tap(".wb-namebox");
    else await page.locator(".wb-grid").press("Control+g");
    const input = page.locator(".wb-address");
    await input.fill(address);
    await input.press("Enter");
    await page.locator(".wb-namebox").waitFor();
  };
  await page.locator(".wb-grid").waitFor();
  assert.ok(await bar.isHidden());
  await jump("D4:D8");
  // D6 is text. It counts as a filled cell but is not part of the mean.
  assert.deepEqual(await bar.locator("span").allTextContents(), mobile ?
    ["Sum 41", "Average 10.25", "Count 5"] : ["Somme 41", "Moyenne 10,25", "Nb 5"]);
  await checkFit("numbers");
  await jump("D4:D7;D5:D8");
  assert.equal(await bar.locator("strong").first().innerText(), "41");
  await jump("F4:F6");
  assert.equal(await bar.locator("strong").first().innerText(), "681");
  await jump("F4:F10");
  assert.equal(await bar.innerText(), mobile ? "Error in F10" : "Erreur en F10");
  assert.equal(await bar.locator("strong").count(), 0);
  await checkFit("formula-error");
  await jump("D4");
  assert.ok(await bar.isHidden());
  await page.evaluate(async lang => {
    window.viewer.close();
    const { __test: { Viewer } } = await import("/static/workbook.js");
    const content = "Item,Amount\n" + Array.from({ length: 720 }, (_, i) => "Line " + i + ",12").join("\n");
    const v = window.viewer = new Viewer({ name: "items.csv", content }, lang);
    await v.open("full");
  }, lang);
  await jump("B2:B700");
  assert.match(await bar.innerText(), mobile ? /not loaded/ : /pas chargées/);
  await checkFit("missing");
  await jump("B2");
  assert.ok(await bar.isHidden());
  assert.deepEqual(writes, []);
  assert.deepEqual(errors, []);
  console.log(lang, "totals, overlaps, error, single cell and missing rows passed");
  await page.close();
}

(async () => {
  const executablePath = process.env.BROWSER_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser = await chromium.launch({ executablePath });
  try {
    await exercise(browser, false);
    await exercise(browser, true);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
