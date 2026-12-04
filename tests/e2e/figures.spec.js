// « Zéro chiffre inventé » in the browser, on the demo server with a stored conversation whose reports are the ones
// birds/harness/figures.py computes (tests/fixtures/figures_answer.json, built by tests/fixtures/figures_build.py):
//   BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9361 &
//   BIRD_URL=http://127.0.0.1:9361/ SHOTS=/tmp/shots node tests/e2e/figures.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: each figure underlined with its status (green only for found or computed, amber for not verified, grey for
// a known date), one Tab stop and arrows between figures, the origin popover (source, licence, file page, line,
// formula) tied to its mark and closed by Escape back on the mark, the « Vérifications faites » card and its
// « 8/9 chiffres retrouvés » badge, the next steps for the figure not verified; no third-party request, no CSP or
// script error, no horizontal scroll. Screenshots at 360 px and 1280 px, light and dark (look at them). ONLY=<config>.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9361/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });
const FIXTURE = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "fixtures", "figures_answer.json"), "utf8"));
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
];

function seed(fixture) {
  const id = "figfixture01";
  const now = Date.now();
  const turns = fixture.turns.map(({ _evidence, ...t }) => t);
  const conv = { id, title: fixture.title, created: now - 60000, updated: now, turns, attachments: [], canvas: { list: {}, active: null }, lang: "fr" };
  localStorage.setItem(`bird.conv.${id}`, JSON.stringify(conv));
  localStorage.setItem("bird.convs", JSON.stringify([{ id, title: fixture.title, created: conv.created, updated: now, n: turns.length }]));
  localStorage.setItem("bird.current", id);
  localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", theme: "system", thinking: true, thinkingV: 2, mode: "", endpoint: "", token: "", model: "", access: "", welcomed: true }));
}

const birds = (page) => page.locator(".turn-bird");

async function shot(page, el, file, pad = 12) {
  await el.scrollIntoViewIfNeeded();
  await page.waitForTimeout(250);
  const box = await el.boundingBox();
  const vp = page.viewportSize();
  const top = Math.max(0, box.y - pad);
  await page.screenshot({ path: path.join(OUT, file), clip: { x: 0, y: top, width: vp.width, height: Math.min(vp.height - top, Math.max(box.height + 2 * pad, 200)) } });
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  let checks = 0;
  const check = (ok, msg) => {
    checks += 1;
    if (!ok) problems.push(msg);
  };
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:")) problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      const text = m.text();
      if (m.type() === "error" || /Content Security Policy|Refused/.test(text)) problems.push(`${name}: console ${m.type()}: ${text}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.evaluate(seed, FIXTURE);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(1200);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    check((await birds(page).count()) === 2, `${name}: answers drawn`);

    // ---- the underlined figures: every figure of the report, its status, never green when not verified
    const devis = birds(page).nth(1);
    const marks = devis.locator(".md .fig-mark");
    const statuses = await marks.evaluateAll((els) => els.map((e) => [e.textContent, e.dataset.status]));
    check(statuses.length === 10, `${name}: ${statuses.length} figures marked in the quote answer (${JSON.stringify(statuses)})`);
    const st = Object.fromEntries(statuses.map(([raw, s]) => [raw.replace(/\s/g, " "), s]));
    check(st["600 €"] === "unverified" && st["330 €"] === "computed" && st["1998"] === "known", `${name}: statuses ${JSON.stringify(st)}`);
    const colours = await marks.evaluateAll((els) => els.map((e) => [e.dataset.status, getComputedStyle(e).textDecorationColor]));
    const green = new Set(colours.filter(([s]) => s === "found").map(([, c]) => c));
    const amber = colours.find(([s]) => s === "unverified")?.[1];
    check(green.size === 1 && !green.has(amber), `${name}: not verified drawn like found (${amber})`);
    const nyc = await birds(page).nth(0).locator(".md .fig-mark").count();
    check(nyc === 9, `${name}: ${nyc} figures marked in the first answer`);
    // nothing marked inside the table header or a link; marks inside the table cells are fine
    check((await devis.locator(".md th .fig-mark").count()) === 0, `${name}: a header marked`);
    await shot(page, devis.locator(".md"), `answer-${name}.png`);

    // ---- keyboard: one Tab stop for the figures, arrows move, Enter opens the origin, Escape closes on the mark
    const tabbable = await marks.evaluateAll((els) => els.filter((e) => e.tabIndex === 0).length);
    check(tabbable === 1, `${name}: ${tabbable} tab stops among the figures`);
    if (!opts.hasTouch) {
      await marks.first().focus();
      await page.keyboard.press("ArrowRight");
      const second = await page.evaluate(() => document.activeElement?.dataset.fig);
      check(second === "1", `${name}: ArrowRight went to figure ${second}`);
      await page.keyboard.press("Enter");
      await page.waitForTimeout(200);
      const pop = page.locator(".fig-pop");
      check((await pop.count()) === 1, `${name}: Enter opened no origin`);
      check(/devis-A\.pdf · page 2/.test(await pop.innerText().catch(() => "")), `${name}: origin « ${await pop.innerText().catch(() => "")} »`);
      const tied = await page.evaluate(() => document.activeElement?.getAttribute("aria-controls"));
      check(tied && tied === (await pop.getAttribute("id")), `${name}: popover not tied to its mark`);
      await page.keyboard.press("Escape");
      await page.waitForTimeout(150);
      check((await page.locator(".fig-pop").count()) === 0, `${name}: Escape did not close the origin`);
      check((await page.evaluate(() => document.activeElement?.dataset.fig)) === "1", `${name}: focus not back on the mark`);
    }

    // ---- the origin of a figure from a public source: source link and licence
    const first = birds(page).nth(0).locator(".md .fig-mark").first();
    await first.scrollIntoViewIfNeeded();
    if (opts.hasTouch) await first.tap();
    else await first.click();
    await page.waitForTimeout(250);
    const pop = page.locator(".fig-pop");
    const popText = await pop.innerText().catch(() => "");
    check(/DVF — DGFiP/.test(popText) && /Licence Ouverte 2\.0/.test(popText) && /Retrouvé/.test(popText), `${name}: public source popover « ${popText} »`);
    const box = await pop.boundingBox().catch(() => null);
    const vp = page.viewportSize();
    check(box && box.x >= 0 && box.x + box.width <= vp.width, `${name}: popover outside the screen`);
    if (box) await page.screenshot({ path: path.join(OUT, `popover-source-${name}.png`), clip: { x: 0, y: Math.max(0, box.y - 60), width: vp.width, height: Math.min(box.height + 120, vp.height - Math.max(0, box.y - 60)) } });
    await page.mouse.click(4, 4);
    await page.waitForTimeout(150);
    // the figure not verified: amber, its own words
    const loose = devis.locator('.md .fig-mark[data-status="unverified"]').first();
    await loose.scrollIntoViewIfNeeded();
    if (opts.hasTouch) await loose.tap();
    else await loose.click();
    await page.waitForTimeout(250);
    const lp = page.locator(".fig-pop");
    check(/Non vérifié/.test(await lp.innerText().catch(() => "")), `${name}: not-verified popover`);
    const lbox = await lp.boundingBox().catch(() => null);
    if (lbox) await page.screenshot({ path: path.join(OUT, `popover-unverified-${name}.png`), clip: { x: 0, y: Math.max(0, lbox.y - 60), width: vp.width, height: Math.min(lbox.height + 120, vp.height - Math.max(0, lbox.y - 60)) } });
    await page.mouse.click(4, 4);
    await page.waitForTimeout(150);

    // ---- the « Vérifications faites » card: the badge, the counts, the figure to check first, the next steps
    const card = devis.locator(".fig-card");
    check((await card.count()) === 1, `${name}: no card under the quote answer`);
    const head = await card.locator(".vc-head").innerText().catch(() => "");
    check(/Vérifications faites/.test(head) && /8\/9\s+chiffres retrouvés/.test(head) && /1\s+non vérifié/.test(head), `${name}: card head « ${head} »`);
    const full = await birds(page).nth(0).locator(".fig-card .vc-head").innerText().catch(() => "");
    check(/9\/9\s+chiffres retrouvés/.test(full), `${name}: first card « ${full} »`);
    await shot(page, card, `card-closed-${name}.png`);
    await card.locator(".vc-head").click();
    await page.waitForTimeout(250);
    const firstGroup = await card.locator(".vc-group-title").first().innerText().catch(() => "");
    check(/À vérifier/.test(firstGroup), `${name}: first group « ${firstGroup} »`);
    const chips = card.locator(".fig-chips .mchip");
    check((await chips.count()) === 3, `${name}: ${await chips.count()} next steps`);
    check(/600 €/.test((await chips.first().getAttribute("title")) || ""), `${name}: next step does not name the figure`);
    check((await card.locator(".fig-item.is-computed .fig-formula").count()) === 1, `${name}: computed figure without its calculation`);
    await shot(page, card, `card-open-${name}.png`);
    await shot(page, card.locator(".fig-chips"), `card-next-steps-${name}.png`, 120);

    const scroll = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(scroll <= 0, `${name}: horizontal scroll ${scroll}px`);
    await ctx.close();
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems`);
  for (const p of problems) console.log(`  ✗ ${p}`);
  process.exit(problems.length ? 1 : 0);
})();
