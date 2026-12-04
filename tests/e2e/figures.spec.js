// « Zéro chiffre inventé » in the browser, on the demo server with a stored conversation whose reports are the ones
// birds/harness/figures.py computes (tests/fixtures/figures_answer.json, built by tests/fixtures/figures_build.py):
//   BIRD_RATE_LIMIT=0 BIRD_IMG_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9361 &
//   BIRD_URL=http://127.0.0.1:9361/ SHOTS=/tmp/shots node tests/e2e/figures.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: each figure underlined with its status (green only for found or computed, amber for not verified; the years
// Bird found listed but not underlined), each figure on the occurrence the server read (« Section 1500 » is not the
// rent's 1500), one Tab stop and arrows between figures, the origin popover (source, licence, file page, line,
// formula) taking the focus from the keyboard, tied to its mark and closed by Escape back on the mark, the
// « Vérifications faites » card and its « 8/10 chiffres retrouvés » badge, the next steps under the closed card; in
// French and in English; no third-party request, no CSP or script error, no horizontal scroll. Screenshots at 360 px
// and 1280 px, light and dark (look at them). ONLY=<config>.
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
  // English parity: the same card, popover and next steps in English
  { name: "m360-dark-en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true, lang: "en" },
  { name: "desk-light-en", viewport: { width: 1280, height: 900 }, colorScheme: "light", lang: "en" },
];

function seed([fixture, lang]) {
  const id = "figfixture01";
  const now = Date.now();
  const turns = fixture.turns.map(({ _evidence, ...t }) => t);
  const conv = { id, title: fixture.title, created: now - 60000, updated: now, turns, attachments: [], canvas: { list: {}, active: null }, lang };
  localStorage.setItem(`bird.conv.${id}`, JSON.stringify(conv));
  localStorage.setItem("bird.convs", JSON.stringify([{ id, title: fixture.title, created: conv.created, updated: now, n: turns.length }]));
  localStorage.setItem("bird.current", id);
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme: "system", thinking: true, thinkingV: 2, mode: "", endpoint: "", token: "", model: "", access: "", welcomed: true }));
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
    const { name, lang = "fr", ...opts } = cfg;
    const en = lang === "en";
    const L = en
      ? { found: /Found in the results/, unverified: /Not verified/, title: /Checks done/, badge: (a, b) => new RegExp(`${a}/${b}\\s+figures found`), loose: /2\s+not verified/, group: /To check/, chip: /Source these figures/ }
      : { found: /Retrouvé/, unverified: /Non vérifié/, title: /Vérifications faites/, badge: (a, b) => new RegExp(`${a}/${b}\\s+chiffres retrouvés`), loose: /2\s+non vérifiés/, group: /À vérifier/, chip: /Sourcer ces chiffres/ };
    const ctx = await browser.newContext({ ...opts, locale: en ? "en-GB" : "fr-FR", timezoneId: "Europe/Paris" });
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
    await page.evaluate(seed, [FIXTURE, lang]);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(1200);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());
    check((await birds(page).count()) === 3, `${name}: answers drawn`);

    // ---- the underlined figures: every figure of the report, its status, never green when not verified
    const devis = birds(page).nth(1);
    const marks = devis.locator(".md .fig-mark");
    const statuses = await marks.evaluateAll((els) => els.map((e) => [e.textContent, e.dataset.status]));
    check(statuses.length === 10, `${name}: ${statuses.length} figures marked in the quote answer (${JSON.stringify(statuses)})`);
    const st = Object.fromEntries(statuses.map(([raw, s]) => [raw.replace(/\s/g, " "), s]));
    // « l'atelier existe depuis 1998 » is a claim about a company found nowhere: not verified, never « known »
    check(st["600 €"] === "unverified" && st["330 €"] === "computed" && st["1998"] === "unverified", `${name}: statuses ${JSON.stringify(st)}`);
    const colours = await marks.evaluateAll((els) => els.map((e) => [e.dataset.status, getComputedStyle(e).textDecorationColor]));
    const green = new Set(colours.filter(([s]) => s === "found").map(([, c]) => c));
    const amber = colours.find(([s]) => s === "unverified")?.[1];
    check(green.size === 1 && !green.has(amber), `${name}: not verified drawn like found (${amber})`);
    // the years Bird found (« en 2025 », « 2024 ») are listed in the card, not underlined: 9 figures, 6 marks
    const nyc = await birds(page).nth(0).locator(".md .fig-mark").count();
    check(nyc === 6, `${name}: ${nyc} figures marked in the first answer`);
    // the rent's « 1500 » is underlined, not the « Section 1500 » the server skipped before it
    const lease = birds(page).nth(2).locator(".md .fig-mark");
    const leaseMarks = await lease.evaluateAll((els) => els.map((e) => [e.textContent, e.dataset.status, (e.previousSibling?.textContent || "").slice(-8)]));
    check(leaseMarks.length === 3 && leaseMarks[0][0] === "1500" && /rent is $/.test(leaseMarks[0][2]), `${name}: lease marks ${JSON.stringify(leaseMarks)}`);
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
      // opened from the keyboard, the origin takes the focus (read out by a screen reader); the mark is described
      // by it and controls it
      const popId = await pop.getAttribute("id");
      check((await page.evaluate(() => document.activeElement?.id)) === popId, `${name}: the origin did not take the focus`);
      const tied = await marks.nth(1).evaluate((e) => [e.getAttribute("aria-controls"), e.getAttribute("aria-describedby")]);
      check(tied[0] === popId && tied[1] === popId, `${name}: popover not tied to its mark ${JSON.stringify(tied)}`);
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
    check(/DVF — DGFiP/.test(popText) && /Licence Ouverte 2\.0/.test(popText) && L.found.test(popText), `${name}: public source popover « ${popText} »`);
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
    check(L.unverified.test(await lp.innerText().catch(() => "")), `${name}: not-verified popover`);
    const lbox = await lp.boundingBox().catch(() => null);
    if (lbox) await page.screenshot({ path: path.join(OUT, `popover-unverified-${name}.png`), clip: { x: 0, y: Math.max(0, lbox.y - 60), width: vp.width, height: Math.min(lbox.height + 120, vp.height - Math.max(0, lbox.y - 60)) } });
    await page.mouse.click(4, 4);
    await page.waitForTimeout(150);

    // ---- the « Vérifications faites » card: the badge, the counts, the figure to check first, the next steps
    const card = devis.locator(".fig-card");
    check((await card.count()) === 1, `${name}: no card under the quote answer`);
    const head = await card.locator(".vc-head").innerText().catch(() => "");
    check(L.title.test(head) && L.badge(8, 10).test(head) && L.loose.test(head), `${name}: card head « ${head} »`);
    const full = await birds(page).nth(0).locator(".fig-card .vc-head").innerText().catch(() => "");
    check(L.badge(9, 9).test(full), `${name}: first card « ${full} »`);
    // the next steps (last answer only) show under the closed card: no need to open it to act on the figure not
    // verified (« about 120 »)
    const last = birds(page).nth(2);
    const chips = last.locator(".fig-wrap > .fig-chips .mchip");
    check((await chips.count()) === 3 && (await chips.first().isVisible().catch(() => false)), `${name}: ${await chips.count()} next steps under the closed card`);
    check(L.chip.test(await chips.first().innerText().catch(() => "")), `${name}: next step « ${await chips.first().innerText().catch(() => "")} »`);
    check(/120/.test((await chips.first().getAttribute("title").catch(() => "")) || ""), `${name}: next step does not name the figure`);
    check(L.badge(2, 3).test(await last.locator(".fig-card .vc-head").innerText().catch(() => "")), `${name}: lease card`);
    check((await devis.locator(".fig-chips").count()) === 0, `${name}: next steps under an earlier answer`);
    await shot(page, card, `card-closed-${name}.png`);
    await shot(page, last.locator(".fig-wrap"), `card-next-steps-${name}.png`, 60);
    await card.locator(".vc-head").click();
    await page.waitForTimeout(250);
    const firstGroup = await card.locator(".vc-group-title").first().innerText().catch(() => "");
    check(L.group.test(firstGroup), `${name}: first group « ${firstGroup} »`);
    check((await card.locator(".fig-item.is-computed .fig-formula").count()) === 1, `${name}: computed figure without its calculation`);
    check((await card.locator(".fig-line .icon").count()) === 0, `${name}: an icon in a quoted line`);
    await shot(page, card, `card-open-${name}.png`);

    const scroll = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(scroll <= 0, `${name}: horizontal scroll ${scroll}px`);
    await ctx.close();
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems`);
  for (const p of problems) console.log(`  ✗ ${p}`);
  process.exit(problems.length ? 1 : 0);
})();
