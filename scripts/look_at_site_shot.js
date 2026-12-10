// The « Inspiration » card in the real page (scripts/look_at_site_demo.py: a scripted Bird 35B, a real look by a
// local Bird Runner): one turn « inspire-toi de studio-lumen.example », then the card under the answer. Light / dark,
// 360 px and desktop, FR and EN; screenshots served from blob: addresses, no third-party request, no horizontal
// scroll, no page error.
//
//   .venv/bin/python scripts/look_at_site_demo.py --port 9281 &
//   BIRD_URL=http://127.0.0.1:9281/ SHOTS=docs/screenshots node scripts/look_at_site_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9281/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "look-shots");
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};
const SIZES = { 360: { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
  1280: { viewport: { width: 1280, height: 900 } } };

async function run(browser, width, theme, lang) {
  const tag = `${lang}-${width}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...SIZES[width] });
  await ctx.addInitScript((l) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l }));
    } catch {}
  }, lang);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !["data:", "blob:"].includes(u.protocol)) outside.push(r.url());
  });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  await page.keyboard.press("Escape").catch(() => {});
  await page.fill("#composer-input", lang === "en" ? "Make me a homepage inspired by studio-lumen.example"
    : "Fais-moi une page d'accueil inspirée de studio-lumen.example");
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-bird").length > 0, null, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 90000 });
  await page.waitForTimeout(600);
  const card = page.locator(".mod-sitelook").last();
  check((await card.count()) === 1, `${tag}: the « Inspiration » card under the answer`);
  if (await card.count()) {
    const srcs = await card.locator("img").evaluateAll((xs) => xs.map((x) => [x.getAttribute("src"), x.naturalWidth]));
    check(srcs.length === 2 && srcs.every(([s, w]) => s.startsWith("blob:") && w > 0), `${tag}: two screenshots, drawn, from blob:`);
    check((await card.locator(".sl-swatch").count()) >= 4, `${tag}: a palette of 4 colours or more`);
    const t = await card.innerText();
    check(/studio-lumen\.example/.test(t), `${tag}: the source is named`);
    check(lang === "en" ? /Inspiration, not copy/.test(t) : /Inspiration, pas copie/.test(t), `${tag}: the rule is said`);
    check(!/tracked|tracker/.test(t), `${tag}: nothing of the site's script`);
    const wide = await page.evaluate(() => document.scrollingElement.scrollWidth - innerWidth);
    check(wide <= 1, `${tag}: no horizontal scroll (${wide})`);
    fs.mkdirSync(SHOTS, { recursive: true });
    await card.scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(SHOTS, `look-at-site-chat-${tag}.png`) });
    // the card alone, whole: a window tall enough for it (the thread scrolls inside the page)
    const h = Math.ceil((await card.boundingBox()).height) + 400;
    await page.setViewportSize({ width, height: Math.max(SIZES[width].viewport.height, h) });
    await page.waitForTimeout(300);
    await card.scrollIntoViewIfNeeded();
    await card.screenshot({ path: path.join(SHOTS, `look-at-site-card-${tag}.png`) });
  }
  check(errors.length === 0, `${tag}: no page error ${errors.join(" | ")}`);
  check(outside.length === 0, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  for (const [w, theme, lang] of [[1280, "light", "fr"], [1280, "dark", "fr"], [360, "light", "fr"], [360, "dark", "fr"],
    [1280, "light", "en"], [360, "dark", "en"]])
    await run(browser, w, theme, lang);
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "all good");
  process.exit(failures.length ? 1 : 0);
})();
