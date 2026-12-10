// « Réflexion · 4 s · 310 jetons » in the browser (docs/measures/thinking-kimi-trace-tokens-2026-12-10.md):
//  1. while Bird thinks, the activity line previews the reasoning's last two lines;
//  2. a finished trace: each reasoning folded, « 0,4 s · 52 jetons » on its row; the receipt's « dont N de
//     réflexion » and the panel's « dont réflexion » row say the trace's total, the same figure;
//  3. a pure reasoning (no tool): its one fold reads « Réflexion · 0,4 s · 52 jetons ».
// Light and dark, 360 px and 1280 px, FR and EN; no CSP or script error, no third-party request, no horizontal
// scroll. Uses the preinstalled Playwright (never `playwright install`).
//   .venv/bin/python scripts/serve.py --demo --port 9392 &
//   BIRD_URL=http://127.0.0.1:9392/ SHOTS=docs/screenshots/thinking-kimi-trace-tokens-2026-12-10 \
//     node tests/e2e/thinking_trace_tokens.spec.js
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const BASE = process.env.BIRD_URL || "http://127.0.0.1:9392/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const ASK = {
  fr: "Cherche pourquoi les petits modèles consomment moins, cite tes sources",
  en: "Search why small models use less energy, cite your sources",
};
const HELLO = { fr: "Bonjour", en: "Hello" };
const CONFIGS = [
  { name: "360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "1280-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "1280-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark", reducedMotion: "reduce" },
];
let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.log(`  FAIL ${what}`);
  } else console.log(`  ok   ${what}`);
};
const num = (s) => Number(String(s).replace(/[\s  ]/g, ""));

async function prepare(ctx, lang) {
  const page = await ctx.newPage();
  const problems = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && !u.protocol.startsWith("blob"))
      problems.push(`third party: ${r.url()}`);
  });
  await page.addInitScript((lg) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang: lg, welcomed: true, thinking: true, thinkingV: 2, mode: "demo" }));
    localStorage.setItem("bird.reflexion", "faucon");
  }, lang);
  await page.goto(BASE);
  await page.waitForSelector("#composer-input", { timeout: 20000 });
  return { page, problems };
}

async function ask(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(300);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
}
const done = (page) =>
  page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 120000 }).then(() => page.waitForTimeout(500));
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);

async function traceCase(browser, cfg, lang) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts, locale: lang === "fr" ? "fr-FR" : "en-GB" });
  const { page, problems } = await prepare(ctx, lang);
  const tag = `${name}-${lang}`;
  await ask(page, ASK[lang]);
  // 1. the live preview: two lines at most while the reasoning is written
  // measured in the page in one go: the live class leaves as soon as the reasoning is whole
  const box = await page
    .waitForFunction(() => {
      const el = document.querySelector(".act-peek.act-peek-live");
      if (!el || (el.textContent || "").length < 30) return null;
      return { h: el.getBoundingClientRect().height, lh: parseFloat(getComputedStyle(el).lineHeight) || 0 };
    }, null, { timeout: 10000, polling: 30 })
    .then((x) => x.jsonValue())
    .catch(() => null);
  if (box) {
    check(box.lh > 0 && box.h <= box.lh * 2 + 2, `${tag}: the live preview holds two lines (${Math.round(box.h)} px, line ${Math.round(box.lh)} px)`);
    await page.screenshot({ path: path.join(OUT, `live-${tag}.png`) });
  } else check(false, `${tag}: a live preview while Bird thinks`);
  await done(page);
  const bird = page.locator(".turn-bird").last();
  // 2. the trace: each reasoning folded by default, with its time and tokens
  const work = bird.locator("details.worklog, details.steps").first();
  check(!(await work.evaluate((d) => d.open)), `${tag}: the work line is folded once the answer is in`);
  await work.locator(":scope > summary").click();
  await page.waitForTimeout(200);
  const rows = bird.locator(".step-thought");
  const n = await rows.count();
  check(n === 3, `${tag}: three reasonings in the trace (${n})`);
  const metas = await rows.locator(".thought-meta").allInnerTexts();
  const word = lang === "fr" ? "jetons" : "tokens";
  check(metas.length === 3 && metas.every((m) => new RegExp(`\\d s · \\d+ ${word}$`).test(m.replace(/[  ]/g, " "))),
    `${tag}: each row says « N s · N ${word} » (${metas.join(" | ")})`);
  const label = await rows.first().locator(".step-label").innerText();
  check(label === (lang === "fr" ? "Réflexion" : "Thought"), `${tag}: the row is « ${label} »`);
  check((await rows.locator("details[open]").count()) === 0, `${tag}: every reasoning folded by default`);
  const total = metas.reduce((s, m) => s + num((m.match(/·\s*([\d\s  ]+)\s/) || [])[1] || 0), 0);
  check(await noScroll(page), `${tag}: no horizontal scroll`);
  await rows.nth(1).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `trace-${tag}.png`) });
  // the receipt: « dont N de réflexion », the trace's total
  const chip = bird.locator(".receipt-chip");
  await chip.click();
  await page.waitForTimeout(300);
  const split = await bird.locator(".receipt .fig-sub").first().innerText();
  const think = num((split.match(lang === "fr" ? /dont ([\d\s  ]+) de réflexion/ : /([\d\s  ]+) of them reasoning/) || [])[1] || -1);
  check(think === total && total > 0, `${tag}: the receipt's reasoning (${think}) is the trace's total (${total})`);
  await bird.locator(".receipt").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `receipt-${tag}.png`) });
  // the panel's detail row « dont réflexion »
  const more = bird.locator(".receipt button, .receipt summary").filter({ hasText: lang === "fr" ? /D'où viennent|empreinte/i : /Where these|footprint/i }).first();
  if (await more.count()) {
    await more.click();
    await page.waitForTimeout(300);
  }
  const row = page.locator("tr, .meter-row, li").filter({ hasText: lang === "fr" ? /^dont réflexion/ : /^of which reasoning/ });
  if (await row.count()) {
    const txt = await row.first().innerText();
    check(num((txt.match(/(\d[\d\s  ]*)/) || [])[1]) === total, `${tag}: the panel row says the same figure (${txt.replace(/\s+/g, " ")})`);
    await row.first().scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(OUT, `panel-${tag}.png`) });
  } else console.log(`  note ${tag}: no detail table opened from the receipt`);
  // 3. a pure reasoning: « Réflexion · 0,4 s · 52 jetons » on its fold
  await ask(page, HELLO[lang]);
  await done(page);
  const last = page.locator(".turn-bird").last();
  // Mode Réflexion's flight holds this turn's reasoning: folded by default, its heading says the time and tokens
  const flight = last.locator("details.rf-flight");
  check((await flight.count()) === 1 && !(await flight.evaluate((d) => d.open)), `${tag}: the reasoning is folded by default`);
  await flight.locator(":scope > summary").click();
  await page.waitForTimeout(200);
  const head = ((await flight.locator(".rf-h").first().innerText()) || "").replace(/[  ]/g, " ");
  check(new RegExp(`^${lang === "fr" ? "R[ée]flexion" : "Thought"} · [\\d,.]+ s · \\d+ ${word}$`, "i").test(head.trim()),
    `${tag}: the pure reasoning reads « ${head.trim()} »`);
  check(await noScroll(page), `${tag}: no horizontal scroll (pure reasoning)`);
  await flight.scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(OUT, `lone-${tag}.png`) });
  check(!problems.length, `${tag}: no script, CSP or third-party problem ${problems.join(" / ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS)
    for (const lang of ["fr", "en"]) {
      if (ONLY && !`${cfg.name}-${lang}`.includes(ONLY)) continue;
      console.log(`# ${cfg.name} ${lang}`);
      await traceCase(browser, cfg, lang);
    }
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all good");
  process.exit(failures ? 1 : 0);
})();
