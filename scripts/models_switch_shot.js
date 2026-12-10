// The hosted models switched on and off in the real pages (docs/MODELS.md « Activer les modèles »): the console's
// « Modèles » tab, the model menu with Bird S 4B « En réserve » while Bird 35B wakes, then every model off and the
// « Bird est en bêta » dialog with the film (and its poster + play button under « réduire les animations »).
// Light / dark, 360 px and desktop; no third-party request, no horizontal scroll, no page error.
//
//   .venv/bin/python scripts/models_switch_demo.py --port 9275 --on bird-35b --big waking &
//   BIRD_URL=http://127.0.0.1:9275/ SHOTS=docs/screenshots node scripts/models_switch_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9275/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "models-shots");
const CODE = "models-switch-demo-code";
const SIZES = [
  ["m360", { viewport: { width: 360, height: 760 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ["desk", { viewport: { width: 1280, height: 860 } }],
];
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

let signed = null; // the console's cookie, signed in once (the code door allows 5 tries per 15 minutes)

async function context(browser, size, theme, lang, extra = {}) {
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size, ...extra,
    ...(signed ? { storageState: signed } : {}) });
  await ctx.addInitScript(([l, th]) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l, theme: th }));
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

async function admin(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  console.log(`# admin ${tag}`);
  const { ctx, page, errors, outside } = await context(browser, size, theme, lang);
  await page.goto(new globalThis.URL("/admin", URL).href, { waitUntil: "networkidle" });
  if (lang === "en") await page.locator("#btn-lang").click();
  await page.locator("#tab-models").click();
  await page.waitForSelector(".model-card");
  await page.waitForTimeout(300);
  const n = await page.locator(".model-card").count();
  check(n === 3, `${tag}: three models listed (${n})`);
  check((await page.locator('#model-switch-bird-s-4b[aria-checked="false"]').count()) === 1, `${tag}: 4B paused`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await page.screenshot({ path: path.join(SHOTS, `models-admin-${sizeName}-${theme}${lang === "en" ? "-en" : ""}.png`), fullPage: true });
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

async function warnLast(browser) {
  console.log("# admin: pausing the last model asks first");
  const { ctx, page } = await context(browser, SIZES[1][1], "light", "fr");
  await page.goto(new globalThis.URL("/admin", URL).href, { waitUntil: "networkidle" });
  await page.locator("#tab-models").click();
  await page.waitForSelector(".model-card");
  await page.locator("#model-switch-bird-35b").click();
  await page.waitForSelector("dialog[open]");
  await page.screenshot({ path: path.join(SHOTS, "models-admin-ask-desk-light.png") });
  check((await page.locator("dialog[open] h2").textContent()).includes("pause"), "the warning names the pause");
  await page.locator("dialog[open] .btn-danger").click(); // every model off
  await page.waitForTimeout(500);
  check((await page.locator('#model-switch-bird-35b[aria-checked="false"]').count()) === 1, "35B paused too");
  await page.screenshot({ path: path.join(SHOTS, "models-admin-alloff-desk-light.png"), fullPage: true });
  await ctx.close();
}

async function setModels(browser, enabled) {
  const { ctx, page } = await context(browser, SIZES[1][1], "light", "fr");
  await page.goto(new globalThis.URL("/admin", URL).href, { waitUntil: "networkidle" });
  if (!signed) {
    await page.fill("#admin-code", CODE);
    await page.keyboard.press("Enter");
  }
  await page.waitForSelector("#tab-models");
  signed = await ctx.storageState();
  const r = await page.evaluate(async (en) => {
    const res = await fetch("/api/admin/models", { method: "POST", headers: { "Content-Type": "application/json", "X-Bird-Admin": "1" }, body: JSON.stringify({ enabled: en }) });
    return res.status;
  }, enabled);
  check(r === 200, `models set to [${enabled}]`);
  await ctx.close();
}

async function menu(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  console.log(`# menu ${tag}`);
  const { ctx, page, errors, outside } = await context(browser, size, theme, lang);
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.locator("#welcome-start").click({ timeout: 2000 }).catch(() => {});
  await page.keyboard.press("Escape").catch(() => {});
  await page.waitForSelector("#md-button", { state: "attached", timeout: 10000 });
  await page.waitForTimeout(400);
  await page.locator("#md-button").click();
  await page.waitForSelector("#md-menu:not([hidden])");
  await page.waitForTimeout(300);
  const why = await page.locator("#md-why-bird-s-4b").textContent().catch(() => "");
  check(/En réserve|On standby/.test(why || ""), `${tag}: 4B « ${why} »`);
  const pill = await page.locator("#btn-model").getAttribute("aria-label");
  check(/35B/.test(pill || ""), `${tag}: the pill names Bird 35B (${pill})`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await page.screenshot({ path: path.join(SHOTS, `models-menu-${sizeName}-${theme}${lang === "en" ? "-en" : ""}.png`) });
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

async function beta(browser, sizeName, size, theme, lang, reduced = false) {
  const tag = `${lang}-${sizeName}-${theme}${reduced ? "-reduced" : ""}`;
  console.log(`# beta ${tag}`);
  const { ctx, page, errors, outside } = await context(browser, size, theme, lang, reduced ? { reducedMotion: "reduce" } : {});
  await page.goto(URL, { waitUntil: "networkidle" });
  // a first visit: the welcome first, never two dialogs stacked; « Bird est en bêta » when it closes
  await page.waitForSelector("#welcome[open]", { timeout: 8000 });
  check(!(await page.locator("dialog.bp-sheet[open]").count()), `${tag}: not on top of the welcome`);
  await page.locator("#welcome-start").click();
  await page.waitForSelector("dialog.bp-sheet[open]", { timeout: 10000 });
  check((await page.locator("dialog[open]").count()) === 1, `${tag}: one dialog at a time`);
  await page.waitForTimeout(reduced ? 400 : 1800); // the film's first frames
  const d = page.locator("dialog.bp-sheet[open]");
  check(!/@/.test(await d.textContent()), `${tag}: no address in clear`);
  check(/Nous écrire|Write to us/.test(await d.locator(".bp-write").textContent()), `${tag}: « Nous écrire »`);
  const v = await page.evaluate(() => {
    const el = document.querySelector(".bp-video");
    return { paused: el.paused, muted: el.muted, src: el.currentSrc || el.src, w: el.getBoundingClientRect().width };
  });
  check(v.muted && v.src.startsWith(new globalThis.URL(URL).origin), `${tag}: muted, from Bird's origin`);
  check(reduced ? v.paused : !v.paused, `${tag}: ${reduced ? "waits on its poster" : "plays"}`);
  check(reduced === (await d.locator(".bp-play").isVisible()), `${tag}: play button ${reduced ? "shown" : "hidden"}`);
  const focus = await page.evaluate(() => document.activeElement?.textContent);
  check(/Fermer|Close/.test(focus || ""), `${tag}: focus on « Fermer »`);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await page.screenshot({ path: path.join(SHOTS, `models-beta-${sizeName}-${theme}${reduced ? "-reduced" : ""}${lang === "en" ? "-en" : ""}.png`) });
  await page.keyboard.press("Escape");
  await page.waitForTimeout(300);
  check(!(await page.locator("dialog.bp-sheet[open]").count()), `${tag}: Escape closes it`);
  const send = await page.locator("#btn-send").evaluate((b) => ({ disabled: b.disabled, title: b.title }));
  check(send.disabled && /bêta|beta/.test(send.title), `${tag}: Send held (« ${send.title} »)`);
  await page.fill("#composer-input", "Bonjour");
  if (!reduced) await page.screenshot({ path: path.join(SHOTS, `models-beta-composer-${sizeName}-${theme}${lang === "en" ? "-en" : ""}.png`) });
  check(!errors.length, `${tag}: no page error ${errors.join(" | ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  try {
    await setModels(browser, ["bird-35b"]);
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await admin(browser, n, s, th, "fr");
    await admin(browser, "m360", SIZES[0][1], "light", "en");
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await menu(browser, n, s, th, "fr");
    await menu(browser, "desk", SIZES[1][1], "light", "en");
    await warnLast(browser);
    for (const [n, s] of SIZES) for (const th of ["light", "dark"]) await beta(browser, n, s, th, "fr");
    await beta(browser, "m360", SIZES[0][1], "light", "fr", true);
    await beta(browser, "desk", SIZES[1][1], "dark", "en");
    await setModels(browser, ["bird-35b"]); // as it was
  } finally {
    await browser.close();
  }
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nall ok");
  process.exit(failures.length ? 1 : 0);
})();
