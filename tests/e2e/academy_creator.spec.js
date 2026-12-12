// .venv/bin/python tests/fixtures/academy_program_server.py --port 19617
// BIRD_URL=http://127.0.0.1:19617 CHROMIUM=/usr/bin/chromium node tests/e2e/academy_creator.spec.js
// Run only on a local fixture. No real contact details and no external programme creation.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:19617").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");
const out = process.env.SHOTS;
const api = origin + "/api/academy/program/create";
const logo = path.resolve(__dirname, "../../birds/web/static/academy/img/obj-mallette-480.webp");
const email = "camille.durand@example.org";
const partner = "Les Éditions Azur · exemple fictif";

async function check(browser, lang, width, mock) {
  const en = lang === "en";
  const base = en ? "/en/academy" : "/academie";
  const target = base + (en ? "/companies" : "/entreprises");
  const title = en ? "AI for editorial teams" : "L’IA pour les équipes éditoriales";
  const context = await browser.newContext({
    viewport: { width, height: width < 600 ? 844 : 960 }, colorScheme: en ? "dark" : "light",
    hasTouch: width < 600, isMobile: width < 600, reducedMotion: "reduce",
    permissions: ["clipboard-read", "clipboard-write"],
  });
  const page = await context.newPage();
  page.setDefaultTimeout(7500);
  const errors = [], submissions = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => { if (r.url() === api) submissions.push(r.postDataJSON()); });
  if (mock) {
    await page.route(api, route => route.fulfill(submissions.length === 1
      ? { status: 429, json: { detail: { code: "rate_limited" } } }
      : { json: { url: base + "#programme=1234-5678-ABCD-EFGH" } }));
    await page.addInitScript(() => Object.defineProperty(navigator, "clipboard", { value: null }));
  }
  const get = selector => page.locator(selector);
  async function shot(name) {
    await page.evaluate(() => document.fonts.ready);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name);
    if (!out) return;
    fs.mkdirSync(out, { recursive: true });
    await page.screenshot({ path: path.join(out, lang + "-" + width + "-" + name + ".png") });
  }
  await page.goto(origin + base);
  const entry = get('a[href="' + target + '"]');
  await entry.first().click();
  await page.waitForURL(origin + target);
  await get(".ac-build").waitFor();
  assert.equal(await get("h1").textContent(), en ? "Create a custom learning path" : "Créez un parcours personnalisé");
  assert.equal(await get("a.ac-lang").getAttribute("href"), en ? "/academie/entreprises" : "/en/academy/companies");
  await get(".ac-build-scene img").evaluate(img => img.decode());
  await shot("start");

  const next = get(".ac-build-editor button[type=submit]");
  await next.click();
  assert.equal(await get(".ac-build-field [aria-invalid=true]").count(), 2);
  await get("#build-title").fill(title);
  await get("#build-partner").fill(partner);
  assert.equal(await get(".ac-build-summary h3").textContent(), title);
  if (width < 600) {
    await get(".ac-build-review").click();
    assert.ok(await get(".ac-build-preview").evaluate(el => el === document.activeElement));
    await get(".ac-build-editor").evaluate(el => el.scrollIntoView());
  }
  const file = get("#build-logo");
  if (!en) {
    await file.setInputFiles({ name: "big.png", mimeType: "image/png", buffer: Buffer.alloc(1048577) });
    await get(".ac-build-error").waitFor();
    assert.ok(await get(".ac-build-mark").isHidden());
    await file.setInputFiles(logo);
    await get(".ac-build-rights").waitFor();
    await next.click();
    assert.ok(await get(".ac-build-error").isVisible());
    await get(".ac-build-rights input").check();
    await get(".ac-build-file button").click();
    assert.ok(await get(".ac-build-rights").isHidden());
    await file.setInputFiles(logo);
    await get(".ac-build-rights").waitFor();
    assert.ok(!await get(".ac-build-rights input").isChecked());
    await get(".ac-build-rights input").check();
    await shot("logo");
  }
  await next.click();
  await next.click();
  assert.ok(await get(".ac-build-error").isVisible());
  await get(".ac-build-all").click();
  assert.equal(await get(".ac-build-option.is-chosen").count(), 8);
  await get(".ac-build-all").click();
  await get("#module-usage").click();
  assert.ok(await get("#module-usage").getAttribute("aria-pressed") === "true");
  await next.click();
  await get(".ac-build-actions .ac-btn-quiet").click();
  await get("#module-travail").click();
  await get("#module-decouvrir").click();
  await get("#move-up-decouvrir").focus();
  await page.keyboard.press("Enter");
  await get("#module-travail").click();
  assert.deepEqual(await get(".is-chosen .ac-build-toggle").evaluateAll(nodes => nodes.map(n => n.id)),
    ["module-usage", "module-decouvrir"]);
  assert.equal(await get(".ac-build-summary li").count(), 2);
  await get(".ac-build-editor").evaluate(e => e.scrollIntoView());
  await shot("modules");
  await next.click();
  await get(".ac-build-actions .ac-btn-quiet").click();
  assert.equal(await get(".ac-build-option.is-chosen").count(), 2);
  await next.click();
  await get("#build-contact_first").fill("Camille");
  await get("#build-contact_last").fill("Durand");
  await get("#build-contact_email").fill("invalid");
  await next.click();
  assert.equal(await get("#build-contact_email").getAttribute("aria-invalid"), "true");
  await get("#build-contact_email").fill(email);
  await shot("contact");
  assert.equal(submissions.length, 0);
  const response = page.waitForResponse(api);
  await next.click();
  const result = await response;
  if (mock) {
    await get(".ac-build-error").waitFor();
    assert.equal(await get("#build-contact_email").inputValue(), email);
    await next.click();
  } else assert.equal(result.status(), 200, "Local API did not accept the programme");
  await get(".ac-build-done").waitFor();
  assert.equal(submissions.length, mock ? 2 : 1);
  const body = submissions[0];
  assert.deepEqual(body.courses, ["usage", "decouvrir"]);
  assert.equal(body.contact_email, email);
  assert.equal(body.partner, partner);
  assert.equal(body.lang, lang);
  assert.equal(Boolean(body.logo), !en);
  const share = await get(".ac-build-done input").inputValue();
  assert.ok(share.startsWith(origin + base + "#programme="));
  assert.equal(await get(".ac-build-done a").getAttribute("href"), share);
  assert.ok(!await page.evaluate(mail => JSON.stringify([localStorage, sessionStorage]).includes(mail), email));
  await get(".ac-build-done button").click();
  if (mock) {
    await page.waitForFunction(() => document.querySelector(".ac-build-done [role=status]").textContent);
    assert.ok(await get(".ac-build-done input").evaluate(i => i.selectionEnd - i.selectionStart === i.value.length));
  } else {
    await page.waitForFunction(() => /copi/i.test(document.querySelector(".ac-build-done button").textContent));
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), share);
  }
  await shot("ready");
  if (!mock) {
    const popup = page.waitForEvent("popup");
    await get(".ac-build-done a").click();
    const guest = await popup;
    await guest.locator("#ac-company-name").waitFor({ timeout: 8000 });
    assert.equal(await guest.locator("#ac-company-name").textContent(), title);
    assert.deepEqual(await guest.locator(".ac-company-step").evaluateAll(nodes => nodes.map(n => n.getAttribute("href"))),
      [base + "/usage", base + "/decouvrir"]);
    assert.ok(!await guest.locator("body").evaluate((body, mail) => body.textContent.includes(mail), email));
    assert.ok(!guest.url().includes("programme="));
  }
  assert.deepEqual(errors, []);
  console.log("OK", lang, width, mock ? "mock" : "API");
  await context.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    await check(browser, "fr", 390, true);
    await check(browser, "en", 1280, true);
    await check(browser, "fr", 1440, false);
    await check(browser, "en", 360, false);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
