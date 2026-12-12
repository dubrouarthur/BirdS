// Start tests/fixtures/academy_program_server.py on loopback. No external identities or partnership.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:19590").origin;
assert.equal(new URL(base).hostname, "127.0.0.1");

async function scenario(browser, lang, width) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, colorScheme: lang === "en" ? "dark" : "light",
    permissions: ["clipboard-read", "clipboard-write"] });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  await page.route("**/*", route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
  await page.addInitScript(l => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l })), lang);
  const loc = sel => page.locator(sel);
  async function check(name) {
    await page.evaluate(() => document.fonts.ready);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name);
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, {recursive:true});
    await page.screenshot({path: path.join(process.env.SHOTS, "program-" + width + "-" + name + ".png"), fullPage: true,
      mask: [loc("#pr-code")]});
  }
  await page.goto(base + "/admin#academy");
  await page.fill("#admin-code", "e2e-owner-console-code");
  await page.keyboard.press("Enter");
  await loc("#pr-new").waitFor();
  await check("home");
  await page.click("#pr-new");
  const name = "Horizon " + width;
  await page.fill("#pr-partner", name);
  await page.fill("#pr-title", lang === "fr" ? "Bien démarrer avec l’IA" : "AI at work");
  await page.setInputFiles("#pr-logo", "birds/web/static/academy/img/obj-ampoule-480.webp");
  await page.click("#pr-create");
  await loc(".pr-root .error").waitFor();
  for (const id of ["usage", "decouvrir", "limites"]) await page.check('.pr-options input[value="' + id + '"]');
  await loc(".pr-sequence li").nth(1).locator("button").first().click();
  const firstCourse = await loc('.pr-options input[value="decouvrir"]').locator("..").innerText();
  assert.equal(await loc(".pr-sequence li span").first().innerText(), firstCourse.trim());
  assert(await loc(".pr-root .error").isHidden());
  await check("form");
  await page.click("#pr-create");
  await loc("#pr-code").waitFor();
  const code = await loc("#pr-code").innerText();
  assert.match(code, /^[A-Z0-9]{4}(?:-[A-Z0-9]{4}){3}$/);
  await check("invitation");
  await page.click("#pr-copy");
  await page.waitForFunction(async c => (await navigator.clipboard.readText()).includes(c), code);
  const link = (await page.evaluate(() => navigator.clipboard.readText())).split("\n").find(x => x.startsWith("http"));
  assert.equal(link, base + (lang === "fr" ? "/academie" : "/en/academy") + "#programme");
  assert(!await page.evaluate(c => [localStorage, sessionStorage].some(k => JSON.stringify(k).includes(c)), code));
  await page.click("#pr-back");
  const row = loc(".pr-item").filter({hasText:name}).first();
  await row.waitFor();
  await row.locator("summary").click();
  assert.equal(await row.locator("li").count(), 3);
  assert.equal(await row.locator("li").first().innerText(), firstCourse.trim());
  assert(!(await page.locator("body").innerText()).includes(code));
  await check("list");
  async function change(action) {
    await row.locator('[data-action="' + action + '"]').click();
    await page.locator("dialog[open] .btn-danger").click();
  }
  await change("pause");
  await row.locator('[data-action="resume"]').waitFor();
  await change("resume");
  await row.locator('[data-action="rotate"]').waitFor();
  await change("rotate");
  await loc("#pr-code").waitFor();
  assert.notEqual(await loc("#pr-code").innerText(), code);
  await page.click("#pr-back");
  await change("revoke");
  await row.locator('[data-action="revoke"]').waitFor({state:"detached"});
  await row.locator(".pr-state:not(.pr-open)").waitFor();
  await page.click("#btn-logout");
  await loc("#admin-code").waitFor();
  assert.equal(await loc(".pr-item").count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("admin Academy OK", lang, width);
}

(async () => {
  const browser = await chromium.launch();
  try {
    await scenario(browser, "fr", 1366);
    await scenario(browser, "fr", 360);
    await scenario(browser, "en", 390);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
