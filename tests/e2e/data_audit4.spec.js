// Data cards, audit 4 (03/12/2026), on the demo server (no model), at 1280 and 360, light and dark:
// the English research starter finds its papers; a public statistics chart ends with 2-3 next steps; a source footer
// is a line of text (no 44 px bands); every map label stays inside its frame; a map whose tiles failed keeps its pins
// and offers « Réessayer » (no zoom of a missing image); the data card folds its column tiles on a phone and shows the
// figures once under its chart; holidays, entity chips and places read well.
//   BIRD_RATE_LIMIT=0 PYTHONPATH=. .venv/bin/python scripts/serve.py --demo --port 9602 &
//   BIRD_URL=http://127.0.0.1:9602/ SHOTS=/tmp/shots node tests/e2e/data_audit4.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part>.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9602/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const CSV = path.join(__dirname, "..", "fixtures", "data", "ventes.csv");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
]; // prettier-ignore

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(900);
}

async function open(browser, cfg, lang = "fr") {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts, locale: lang === "en" ? "en-GB" : "fr-FR", timezoneId: "Europe/Paris" });
  const page = await ctx.newPage();
  await page.addInitScript((l) => {
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true, lang: l }));
    } catch {}
  }, lang);
  page._problems = [];
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
      page._problems.push(`${name}: third-party request ${u}`);
  });
  page.on("pageerror", (e) => page._problems.push(`${name}: pageerror ${e.message}`));
  page.on("console", (m) => {
    if (/Content Security Policy|Refused/.test(m.text())) page._problems.push(`${name}: ${m.text()}`);
  });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  return { ctx, page };
}

const last = (page) => page.locator(".turn-bird").last();
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file), fullPage: false });
async function shotLast(page, file) {
  // the end of the answer in view (its card and its chips), as a person sees it
  await last(page).evaluate((el) => el.scrollIntoView({ block: "end" })).catch(() => {});
  await page.waitForTimeout(300);
  await shot(page, file);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const n = cfg.name;
    const narrow = cfg.viewport.width < 500;

    // 1. the English research starter (recorded for the demo): papers, never « No work found »
    {
      const { ctx, page } = await open(browser, cfg, "en");
      await send(page, "Find recent papers on sodium-ion batteries");
      const items = await last(page).locator(".widget li, .od-item").count();
      const text = await last(page).innerText();
      if (/No work found/.test(text) || items < 3) problems.push(`${n}: EN research starter found nothing (${items})`);
      await shotLast(page, `papers-en-${n}.png`);
      problems.push(...page._problems);
      await ctx.close();
    }

    const { ctx, page } = await open(browser, cfg);
    // 2. a public statistics chart ends with its next steps
    await send(page, "Graphique du PIB de la France et du Japon depuis 2010");
    const chips = await last(page).locator(".chips-row .mchip").allInnerTexts();
    if (chips.length < 2) problems.push(`${n}: statistics chart with ${chips.length} chips`);
    if (chips.some((c) => /camembert|Trie/i.test(c))) problems.push(`${n}: pie or sort under a timeline: ${chips}`);
    await shotLast(page, `gdp-${n}.png`);

    // 3. a source footer is a line of text: no 44 px band between its lines
    await send(page, "convertis 100 euros en dollars");
    const foot = await last(page).locator(".widget-source").first().evaluate((f) => {
      const cs = getComputedStyle(f);
      const lines = Math.round(f.getBoundingClientRect().height / parseFloat(cs.lineHeight || "18"));
      return { h: f.getBoundingClientRect().height, lh: parseFloat(cs.lineHeight), lines };
    }).catch(() => null);
    if (foot && foot.h > 4 * 22) problems.push(`${n}: fx footer ${Math.round(foot.h)} px tall`);
    await shotLast(page, `fx-${n}.png`);

    // 4. holidays: each date once, « 1er » in the list
    await send(page, "Jours fériés 2027");
    const htext = await last(page).innerText();
    if (/1er janvier \(1er janvier 2027\)/.test(htext)) problems.push(`${n}: holidays repeat the date`);
    if (/\b1 janv\./.test(htext)) problems.push(`${n}: holiday list says « 1 janv. »`);
    await shotLast(page, `holidays-${n}.png`);

    // 5. map labels inside the frame
    await send(page, "restaurants près de la gare de Lyon");
    const out = await last(page).locator(".map-frame").first().evaluate((f) => {
      const r = f.getBoundingClientRect();
      return [...f.querySelectorAll(".map-pin:not([hidden])")].filter((p) => {
        const b = p.getBoundingClientRect();
        return b.width && (b.left < r.left - 0.5 || b.right > r.right + 0.5 || b.top < r.top - 0.5 || b.bottom > r.bottom + 0.5);
      }).map((p) => p.textContent.trim());
    }).catch(() => []);
    if (out.length) problems.push(`${n}: map pins cut by the frame: ${out}`);
    const details = await last(page).locator(".place-meta, .place-card").allInnerTexts().catch(() => []);
    if (details.some((d) => /Restaurant · (chinoise|japonaise)/.test(d))) problems.push(`${n}: cuisine without its noun`);
    await shotLast(page, `places-${n}.png`);
    await last(page).locator(".map-frame").first().screenshot({ path: path.join(OUT, `places-frame-${n}.png`) }).catch(() => {});

    // 6. a map whose tiles failed: pins kept, « Réessayer », no zoom
    await send(page, "mets sur une carte : Paris ; Lyon ; Marseille ; Bordeaux");
    await page.waitForTimeout(1500);
    const broken = await last(page).locator(".map-frame").first().evaluate((f) => ({
      broken: f.classList.contains("is-broken"),
      pins: [...f.querySelectorAll(".map-pin:not([hidden])")].filter((p) => p.getBoundingClientRect().width > 0).length,
      zoom: [...f.querySelectorAll(".map-zoom-in, .map-zoom-out")].filter((b) => b.getBoundingClientRect().width > 0).length,
      retry: !!f.querySelector(".map-retry") && f.querySelector(".map-retry").getBoundingClientRect().width > 0,
    })).catch(() => null);
    if (broken?.broken && (broken.pins < 4 || broken.zoom || !broken.retry))
      problems.push(`${n}: broken map ${JSON.stringify(broken)}`);
    await shotLast(page, `map-${n}.png`);
    await last(page).locator(".map-frame").first().screenshot({ path: path.join(OUT, `map-frame-${n}.png`) }).catch(() => {});

    // 7. entity chips without a dangling article
    await send(page, "C'est quoi l'Unesco ?");
    const echips = await last(page).locator(".chips-row .mchip").allInnerTexts();
    if (echips.some((c) => /photos de Unesco|sur Unesco/.test(c))) problems.push(`${n}: entity chips ${echips}`);
    await shotLast(page, `entity-${n}.png`);
    problems.push(...page._problems);
    await ctx.close();

    // 8. the data card: tiles folded on a phone, the figures once under the chart
    {
      const { ctx: c2, page: p2 } = await open(browser, cfg);
      await p2.setInputFiles("#file-input", CSV);
      await p2.waitForTimeout(500);
      await send(p2, "quel est le CA moyen par mois ?");
      const card = last(p2).locator(".dk-card");
      const st = await card.evaluate((c) => ({
        fold: c.querySelector(".dk-colfold")?.open,
        tables: c.querySelectorAll(".dk-analysis .dk-result-wrap").length,
        chart: c.querySelectorAll(".dk-analysis .chart-card").length,
        toChart: c.querySelector(".dk-analysis")?.getBoundingClientRect().top - c.getBoundingClientRect().top,
        notes: c.querySelector(".dk-notes")?.textContent || "",
      })).catch(() => null);
      if (!st) problems.push(`${n}: no data card`);
      else {
        if (narrow && st.fold) problems.push(`${n}: column tiles open on a phone`);
        if (!narrow && !st.fold) problems.push(`${n}: column tiles folded on a wide screen`);
        if (st.chart && st.tables) problems.push(`${n}: the figures twice (chart + table)`);
        if (/\(s\)/.test(st.notes)) problems.push(`${n}: « (s) » plural: ${st.notes}`);
        if (narrow && st.toChart > 400) problems.push(`${n}: result ${Math.round(st.toChart)} px under the card's top`);
      }
      await card.scrollIntoViewIfNeeded().catch(() => {});
      await card.evaluate((c) => c.scrollIntoView({ block: "start" })).catch(() => {});
      await p2.waitForTimeout(300);
      await shot(p2, `datacard-${n}.png`);
      problems.push(...p2._problems);
      await c2.close();
    }
    console.log(`${n}: done`);
  }
  await browser.close();
  if (problems.length) {
    console.log(`FAIL ${problems.length}\n${problems.join("\n")}`);
    process.exit(1);
  }
  console.log("OK data audit 4");
})();
