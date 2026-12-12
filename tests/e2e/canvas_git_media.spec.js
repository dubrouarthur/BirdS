// Import the Academy's ZIP via the Project tab of a real, local demo server. No account or model required.
// BIRD_RATE_LIMIT=0 BIRD_SESSION_PANEL=1 .venv/bin/python scripts/serve.py --demo --port 9457
// BIRD_URL=http://127.0.0.1:9457/ node tests/e2e/canvas_git_media.spec.js [desktop|phone]
const { chromium, devices } = require("playwright");
const { chooseDownload, closeMenus, openReady } = require("./canvas-ui.js");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const path = require("node:path");
const URL = process.env.BIRD_URL || "http://127.0.0.1:9457/";
const sample = path.resolve(__dirname, "../../birds/web/static/academy/exemples/chateaux-de-la-loire.zip");
const jpgs = ["chambord", "amboise", "blois", "chenonceau", "azay-le-rideau"].map(name => "images/" + name + ".jpg");
const bytes = (zip, name) => execFileSync("unzip", ["-p", zip, name], { maxBuffer: 2_000_000 });
const hash = data => createHash("sha256").update(data).digest("hex");
const expected = new Set(jpgs.map(name => hash(bytes(sample, name))));
const shots = process.env.SHOTS;
async function run(browser, phone) {
  const options = {
    ...(phone ? devices["Pixel 5"] : {}), viewport: { width: phone ? 360 : 1280, height: 840 },
    locale: "fr-FR", colorScheme: phone ? "dark" : "light",
  };
  let page = await browser.newPage(options);
  const errors = [];
  const tag = phone ? "phone" : "desktop";
  const shot = name => shots && page.screenshot({path: path.join(shots, tag + "-" + name + ".png")});
  function watch() {
    page.setDefaultTimeout(30000);
    page.on("pageerror", e => errors.push(e.message));
    page.on("response", r => { if (r.status() >= 400) errors.push([r.status(), r.url()]); });
    page.on("request", r => { if (!r.url().startsWith(URL) && /^https?:/.test(r.url())) errors.push(r.url()); });
  }
  watch();
  await page.addInitScript(() => {
    if (top === self) localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
  });
  const click = k => page.locator('#canvas [data-k="' + k + '"]').click();
  async function checkPhotos(label) {
    await click("tab-preview");
    // The previous preview stays behind the new one during its 220 ms fade.
    const el = await page.waitForSelector("#canvas .cv-frame:not(.cv-loading):only-of-type");
    const frame = await el.contentFrame();
    await frame.waitForFunction(() => document.images.length === 6);
    await frame.evaluate(async () => {
      for (const img of document.images) img.loading = 'eager';
      await Promise.all([...document.images].map(img => img.decode().catch(() => {})));
    });
    const data = await frame.evaluate(() => [...document.images].map(img => [img.naturalWidth, img.src, img.dataset.birdPh]));
    console.log(tag, label, data.map(([w]) => w));
    await shot(label);
    assert.ok(data.every(([w, src, ph]) => w > 0 && !ph && src.startsWith("data:image/jpeg;base64,")));
    assert.deepEqual(new Set(data.map(([,src]) => hash(Buffer.from(src.split(",")[1], "base64")))), expected);
    assert.ok(await frame.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    assert.equal(await page.locator("#canvas .cv-console li").count(), 0);
  }
  async function checkZip(resume) {
    const [download] = await Promise.all([page.waitForEvent("download"), chooseDownload(page, "zip").finally(resume)]);
    await closeMenus(page);
    const zip = await download.path();
    const names = execFileSync("unzip", ["-Z1", zip], {encoding:"utf8"}).trim().split("\n");
    assert.deepEqual(names.sort(), ["index.html", "style.css", "script.js", ...jpgs].sort());
    for (const name of jpgs) assert.equal(hash(bytes(zip, name)), hash(bytes(sample, name)));
  }
  try {
    await page.goto(URL);
    await page.fill("#composer-input", "Crée une landing page pour une boulangerie");
    await page.keyboard.press("Control+Enter");
    await page.waitForSelector('.turn-bird [data-act^="cv-open-"]', { timeout: 30000 });
    if (phone) await openReady(page);
    await page.waitForSelector('#canvas [data-k="git-chip"]');
    await click("tab-project");
    await click("git-more");
    await click("git-import-2");
    await page.setInputFiles('.cg-dialog [data-k="imp-file"]', sample);
    await page.click('.cg-dialog [data-k="imp-go"]');
    await page.waitForFunction(() => document.querySelectorAll('#canvas .cg-file-name').length === 8);
    await checkPhotos("import");
    await checkZip();
    await click("tab-code");
    await click("file-index.html");
    const area = page.locator("#canvas textarea.cv-code");
    const original = await area.inputValue();
    await area.fill(original + "\n<!-- version 2 -->");
    await click("apply");
    await click("tab-project");
    await click("git-history");
    await page.waitForFunction(() => document.querySelectorAll("#canvas .cg-commit").length === 2);
    await page.locator("#canvas .cg-commit-btn").nth(1).click();
    await click("git-restore");
    await page.waitForFunction(() => document.querySelectorAll("#canvas .cg-commit").length === 3);
    await click("tab-code");
    await click("file-index.html");
    assert.equal(await area.inputValue(), original);
    await checkPhotos("restored");
    await checkZip();
    await click("close");
    // Same owner, same conversation, empty IndexedDB (evicted by the browser).
    const storageState = await page.context().storageState();
    await page.close();
    page = await browser.newPage({ ...options, storageState });
    watch();
    await page.goto(URL);
    await page.waitForSelector("#btn-session:visible, #btn-deliverables:visible");
    if (await page.locator("#btn-session").isVisible()) {
      await page.click("#btn-session");
      await page.click('#session-panel [data-key="out-all"]');
    } else await page.click("#btn-deliverables");
    // Hold the real response until after the user clicks Download. Even this first ZIP must have all the bytes.
    let resume;
    const wait = new Promise(resolve => { resume = resolve; });
    await page.route("**/api/code/project/files", async route => { await wait; await route.continue(); });
    await Promise.all([
      page.waitForRequest(r => r.url().endsWith("/project/files") && r.postDataJSON().media),
      page.locator("#deliverables .deliv-item").filter({hasText: "chateaux-de-la-loire"}).locator('[data-deliv="open"]').click(),
    ]);
    await checkZip(resume);
    await page.frameLocator("#canvas .cv-frame:not(.cv-loading)").last().locator('img[src^="data:image/jpeg;base64,"]').first().waitFor();
    await checkPhotos("reopened");
    assert.deepEqual(errors, []);
  } catch(e) {
    console.error(errors);
    await shot("failure");
    throw e;
  } finally { await page.close(); }
}

(async()=>{
  const browser = await chromium.launch();
  try {
    if(process.argv[2] !== "phone") await run(browser, false);
    if(process.argv[2] !== "desktop") await run(browser, true);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
