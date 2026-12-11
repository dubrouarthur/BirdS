// Bird Academy in the real pages (docs/ACADEMY.md): home, course, lesson (with its exercise and its check), the course
// quiz graded by the server, the exam page, the certificate page and its verification. Light / dark, 360 px and
// desktop, FR and EN; checks: no third-party request, no horizontal scroll, no page error.
//
//   .venv/bin/python scripts/academy_demo.py --port 9281 --token-file /tmp/academy-token &
//   BIRD_URL=http://127.0.0.1:9281 TOKEN_FILE=/tmp/academy-token SHOTS=docs/screenshots/academy node scripts/academy_shots.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const BASE = (process.env.BIRD_URL || "http://127.0.0.1:9281").replace(/\/$/, "");
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "academy-shots");
const TOKEN = process.env.TOKEN_FILE ? fs.readFileSync(process.env.TOKEN_FILE, "utf8").trim() : "";
const ONLY = process.env.ONLY || "";
const SIZES = [
  ["m360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ["desk", { viewport: { width: 1280, height: 900 } }],
];
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function open(browser, size, theme, lang) {
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, reducedMotion: "reduce", ...size });
  await ctx.addInitScript(([th]) => {
    try { localStorage.setItem("bird.prefs", JSON.stringify({ theme: th })); } catch {}
  }, [theme]);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !["data:", "blob:"].includes(u.protocol)) outside.push(r.url());
  });
  return { ctx, page, errors, outside };
}

async function visit(page, url) {
  await page.goto(BASE + url, { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.documentElement.classList.contains("ac-ready"), null, { timeout: 15000 });
  // the sticky header would cover element shots and repeat itself in full-page shots: static for the pictures (CSSOM)
  await page.evaluate(() => document.getElementById("ac-head").style.setProperty("position", "static"));
  await page.waitForTimeout(300);
}
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
async function eager(page) {
  // lazy illustrations load as they come near the viewport: walk down the page once, then come back
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  const step = await page.evaluate(() => window.innerHeight);
  for (let y = 0; y < height; y += step) {
    await page.evaluate((v) => window.scrollTo(0, v), y);
    await page.waitForTimeout(120);
  }
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => Promise.all([...document.images].map((i) => (i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; })))));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(150);
}
async function shot(page, name, full = true) {
  await eager(page);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: full });
}

async function run(browser, sizeName, size, theme, lang) {
  const tag = `${lang}-${sizeName}-${theme}`;
  console.log(`# ${tag}`);
  const { ctx, page, errors, outside } = await open(browser, size, theme, lang);
  const home = lang === "en" ? "/en/academy" : "/academie";
  const seg = lang === "en" ? { exam: "exam", cert: "certificate" } : { exam: "examen", cert: "certificat" };

  await visit(page, home);
  check(await page.locator(".ac-card").count() === 8, `${tag}: eight course cards`);
  check(await noScroll(page), `${tag}: home without horizontal scroll`);
  await shot(page, `home-${tag}`);

  await visit(page, `${home}/decouvrir`);
  check(await page.locator(".ac-lesson-row").count() === 6, `${tag}: six lessons listed`);
  await shot(page, `course-${tag}`);

  await visit(page, `${home}/decouvrir/une-idee`);
  await page.waitForSelector(".ac-widget .aw-card, .ac-widget .aw-opt", { timeout: 8000 });
  check(await noScroll(page), `${tag}: lesson without horizontal scroll`);
  // answer the exercise's first card and the check's first question
  const opt = page.locator(".ac-widget .aw-opt").first();
  if (await opt.count()) await opt.click();
  const choice = page.locator(".ac-check .ac-choice").first();
  await choice.click();
  await page.waitForSelector(".ac-check .ac-feedback");
  await shot(page, `lesson-${tag}`);

  await visit(page, `${home}/decouvrir/apprendre`);
  await page.waitForTimeout(500);
  await page.locator(".ac-widget").first().scrollIntoViewIfNeeded();
  await page.locator(".ac-widget").first().screenshot({ path: path.join(SHOTS, `widget-classifier-${tag}.png`) });
  await visit(page, `${home}/decouvrir/neurones`);
  await page.waitForTimeout(500);
  await page.locator(".ac-widget").first().screenshot({ path: path.join(SHOTS, `widget-neural-${tag}.png`) });
  await visit(page, `${home}/decouvrir/histoire`);
  await page.waitForTimeout(500);
  await page.locator(".ac-widget").first().screenshot({ path: path.join(SHOTS, `widget-timeline-${tag}.png`) });

  // the course quiz: start, answer every question, send, see the explanations
  await visit(page, `${home}/decouvrir`);
  await page.locator(".ac-quiz-card .ac-btn-primary").click();
  await page.waitForSelector(".ac-remote .ac-choice");
  for (let i = 0; i < 10; i++) {
    await page.locator(".ac-remote .ac-choice").nth(i % 2).click();
    const send = page.locator(".ac-remote .ac-quiz-nav .ac-btn-primary");
    if (await send.count()) break;
    await page.locator(".ac-remote .ac-quiz-nav .ac-btn").last().click();
  }
  await page.locator(".ac-remote .ac-quiz-nav .ac-btn-primary").click();
  await page.waitForSelector(".ac-score");
  check(await page.locator(".ac-explain li").count() === 10, `${tag}: ten explanations after the quiz`);
  await page.locator(".ac-quiz-card").screenshot({ path: path.join(SHOTS, `quiz-result-${tag}.png`) });

  await visit(page, `${home}/${seg.exam}`);
  await shot(page, `exam-${tag}`);
  await visit(page, `${home}/${seg.cert}`);
  await shot(page, `cert-form-${tag}`);
  if (TOKEN) {
    await visit(page, `${home}/${seg.cert}/${TOKEN}`);
    await page.waitForSelector(".ac-cert");
    check(await page.locator(".ac-banner.is-good").count() === 1, `${tag}: the signed certificate is valid`);
    check(await page.locator(".ac-cert-qr").count() === 1, `${tag}: the certificate carries its QR code`);
    check(await noScroll(page), `${tag}: certificate without horizontal scroll`);
    await shot(page, `verify-${tag}`);
    await visit(page, `${home}/${seg.cert}/${TOKEN.slice(0, -3)}AAA`);
    await page.waitForSelector(".ac-banner.is-bad");
    check(true, `${tag}: an altered certificate is refused`);
    if (sizeName === "desk" && theme === "light") {
      await visit(page, `${home}/${seg.cert}/${TOKEN}`);
      await page.waitForSelector(".ac-cert");
      await page.emulateMedia({ media: "print" });
      await page.pdf({ path: path.join(SHOTS, `certificate-${lang}.pdf`), format: "A4", landscape: true, printBackground: true }).catch(() => {});
      await page.screenshot({ path: path.join(SHOTS, `print-${lang}.png`), fullPage: true });
      await page.emulateMedia({ media: "screen" });
    }
  }
  check(errors.length === 0, `${tag}: no page error ${errors.slice(0, 3).join(" | ")}`);
  check(outside.length === 0, `${tag}: no third-party request ${outside.slice(0, 3).join(" ")}`);
  await ctx.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await pw.chromium.launch();
  for (const lang of ["fr", "en"])
    for (const [sizeName, size] of SIZES)
      for (const theme of ["light", "dark"]) {
        if (ONLY && !`${lang}-${sizeName}-${theme}`.includes(ONLY)) continue;
        try {
          await run(browser, sizeName, size, theme, lang);
        } catch (err) {
          check(false, `${lang}-${sizeName}-${theme}: ${String(err).split("\n")[0]}`);
        }
      }
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "all good");
  process.exit(failures.length ? 1 : 0);
})();
