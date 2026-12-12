// Local demo, real XLSX open/apply. Simulate the delivery and a network cut on the first write.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");

async function exercise(browser, phone) {
  const lang = phone ? "en" : "fr";
  const page = await browser.newPage({ viewport: { width: phone ? 360 : 1440, height: 900 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(10000);
  const errors = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files:[{name:"Sales.xlsx", data}]};
      return route.fulfill({ contentType:"text/event-stream",
        body:[answer, {type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    if (url.pathname === "/api/workbook/apply") {
      writes.push(req.postDataJSON().patch.ops);
      if (writes.length === 1) return route.abort("internetdisconnected");
    }
    return route.continue();
  });
  await page.goto(root.href, { waitUntil: "networkidle" });
  await page.fill("#composer-input", "Excel");
  await page.press("#composer-input", "Control+Enter");
  const open = page.locator('[data-act="open-workbook"]').first();
  await open.waitFor();
  if (!await page.locator(".wb-viewer").count()) await open.click();
  const bar = page.locator(".wb-fbar"), grid = page.locator(".wb-grid");
  const b = page.locator("#wbc-5-2"), c = page.locator("#wbc-5-3");
  const select = cell => phone ? cell.tap() : cell.click();
  await select(b);
  const before = await b.textContent();
  await bar.fill("=42+1");
  await bar.press("Enter");
  const warning = page.locator('.wb-formula [role="alert"]').filter({hasText: phone ? /B5 not saved/ : /B5 non enregistrée/});
  await warning.waitFor();
  assert.ok(await warning.evaluate(el => {
    const r = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
  }), "error visible inside the active viewer");
  assert.ok(await bar.evaluate(el => document.activeElement === el));
  assert.equal(await b.textContent(), before);
  assert.equal(await bar.inputValue(), "=42+1");
  assert.match(await bar.getAttribute("aria-description"), phone ? /Draft/ : /Brouillon/);
  if (process.env.SHOTS) {
    fs.mkdirSync(process.env.SHOTS, {recursive:true});
    await page.screenshot({path:path.join(process.env.SHOTS, "draft-" + lang + ".png")});
  }
  await select(c);
  const original = await bar.inputValue();
  await grid.press("7"); // start a different draft by typing directly in the grid
  await select(b);
  assert.equal(await bar.inputValue(), "=42+1");
  await select(c);
  assert.equal(await bar.inputValue(), "7");
  await bar.press("Escape");
  assert.equal(await bar.inputValue(), original);
  assert.equal(writes.length, 1, "moving and cancelling never commits drafts");
  await page.locator(".wb-close").click();
  await page.locator(".wb-viewer").waitFor({ state:"detached" });
  await open.click();
  await select(b);
  assert.equal(await bar.inputValue(), "=42+1");
  await bar.press("Enter");
  await page.waitForFunction(() => document.querySelector(".wb-vsel")?.value === "2");
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[1], writes[0]);
  assert.match(await b.textContent(), /43/);
  assert.ok(!(await bar.getAttribute("aria-description")));
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, "XLSX draft recovered, cancelled independently, retried once");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const phone of [false, true]) await exercise(browser, phone); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
