// « Nous écrire » in the real pages (birds/web/contact.py, beta-pause.js, docs/ADMIN.md « Contact »): the « Bird est
// en bêta » dialog without any address, the contact form (empty, with its errors announced, a failed send, the
// success) and the messages in the console. Light / dark, 360 px and desktop, FR and EN; no third-party request, no
// horizontal scroll, no page error, no address of the owner anywhere.
//
//   .venv/bin/python scripts/contact_demo.py --port 9276 &
//   BIRD_URL=http://127.0.0.1:9276/ SHOTS=docs/screenshots node scripts/contact_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9276/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "contact-shots");
const CODE = "contact-demo-console-code";
const SIZES = [
  ["m360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ["desk", { viewport: { width: 1280, height: 900 } }],
];
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function context(browser, size, theme, lang, extra = {}) {
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size, ...extra });
  await ctx.addInitScript(([l, th]) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l, theme: th, welcomed: true }));
    } catch {}
  }, [lang, theme]);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && !u.protocol.startsWith("blob"))
      outside.push(r.url());
  });
  return { ctx, page, errors, outside };
}

const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const shot = (page, name, opts = {}) => page.screenshot({ path: path.join(SHOTS, `${name}.png`), ...opts });

async function form(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  const sfx = `${sizeName}-${theme}${lang === "en" ? "-en" : ""}`;
  console.log(`# form ${tag}`);
  const { ctx, page, errors, outside } = await context(browser, size, theme, lang, { reducedMotion: "reduce" });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForSelector("dialog.bp-sheet[open]", { timeout: 10000 });
  const d = page.locator("dialog.bp-sheet[open]");
  await page.waitForTimeout(400);
  check(!/@/.test(await d.textContent()), `${tag}: no address in the dialog`);
  check(!(await page.locator('a[href^="mailto:"]').count()), `${tag}: no mailto link in the page`);
  await shot(page, `contact-beta-${sfx}`);

  // « Nous écrire »: the form in the same dialog, the focus in the message
  await d.locator(".bp-write").click();
  await page.waitForSelector("#bp-msg");
  check((await page.locator("dialog[open]").count()) === 1, `${tag}: one dialog, never two`);
  check(await page.evaluate(() => document.activeElement?.id === "bp-msg"), `${tag}: focus in the message`);
  check(/Nous écrire|Write to us/.test(await d.locator("#bp-title").textContent()), `${tag}: the title says it`);
  const labels = await page.evaluate(() => ["bp-msg", "bp-email", "bp-name"].every((id) => document.querySelector(`label[for="${id}"]`)));
  check(labels, `${tag}: every field has its label`);
  check(await page.evaluate(() => getComputedStyle(document.querySelector(".bp-hp")).position === "absolute"), `${tag}: honeypot off screen`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await shot(page, `contact-form-${sfx}`);

  // errors: announced through the field's description, the focus on the first wrong field
  await page.fill("#bp-msg", "Court");
  await page.fill("#bp-email", "claire@");
  await d.locator('button[type="submit"]').click();
  await page.waitForTimeout(200);
  check((await page.locator('#bp-msg[aria-invalid="true"]').count()) === 1, `${tag}: message marked invalid`);
  check((await page.locator('#bp-email[aria-invalid="true"]').count()) === 1, `${tag}: e-mail marked invalid`);
  check(await page.evaluate(() => document.activeElement?.id === "bp-msg"), `${tag}: focus on the first error`);
  const desc = await page.locator("#bp-msg").getAttribute("aria-describedby");
  check(/bp-msg-err/.test(desc || ""), `${tag}: the error is in the field's description`);
  await shot(page, `contact-errors-${sfx}`, { fullPage: true });

  // a failed send: the text kept, the reason said (role=alert)
  await page.fill("#bp-msg", lang === "en" ? "Hello Bird, a question about installing your model on our servers." : "Bonjour Bird, une question sur l'installation de votre modèle chez nous.");
  await page.fill("#bp-email", "claire.martin@exemple.fr");
  await page.fill("#bp-name", "Claire Martin");
  await page.route("**/api/contact", (route) => route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: { code: "unavailable" } }) }));
  await d.locator('button[type="submit"]').click();
  await page.waitForSelector(".bp-status:not([hidden])");
  check((await page.locator("#bp-msg").inputValue()).length > 20, `${tag}: the text is kept after a failure`);
  if (sizeName === "desk" || theme === "light") await shot(page, `contact-failed-${sfx}`);
  await page.unroute("**/api/contact");

  // the real send: success, focus on « Fermer »
  await d.locator('button[type="submit"]').click();
  await page.waitForSelector(".bp-done");
  check(/claire\.martin@exemple\.fr/.test(await d.locator(".bp-done").textContent()), `${tag}: success names the reply address`);
  check(/Fermer|Close/.test(await page.evaluate(() => document.activeElement?.textContent || "")), `${tag}: focus on « Fermer »`);
  await shot(page, `contact-sent-${sfx}`);
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

let signed = null;
async function admin(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  console.log(`# admin ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size, ...(signed ? { storageState: signed } : {}) });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(new globalThis.URL("/admin", URL).href, { waitUntil: "networkidle" });
  if (!signed) {
    await page.fill("#admin-code", CODE);
    await page.keyboard.press("Enter");
    await page.waitForSelector("#tab-requests");
    signed = await ctx.storageState();
  }
  if (lang === "en") await page.locator("#btn-lang").click();
  check((await page.locator("#tab-contact").textContent()).startsWith("Contact"), `${tag}: the tab is named « Contact »`);
  await page.locator("#tab-contact").click();
  await page.waitForSelector(".msg");
  await page.waitForTimeout(300);
  const n = await page.locator(".msg").count();
  check(n >= 3, `${tag}: messages listed (${n})`);
  check((await page.locator("#tab-contact .badge").count()) === 1, `${tag}: unread counted in the tab's badge`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await page.screenshot({ path: path.join(SHOTS, `contact-admin-${sizeName}-${theme}${lang === "en" ? "-en" : ""}.png`), fullPage: sizeName === "desk" });
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  try {
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await form(browser, n, s, th, "fr");
    await form(browser, "m360", SIZES[0][1], "dark", "en");
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await admin(browser, n, s, th, "fr");
    await admin(browser, "desk", SIZES[1][1], "light", "en");
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nall ok");
  process.exit(failures.length ? 1 : 0);
})();
