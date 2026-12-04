// « Énergie maintenant » (energy_now) and the brief's « L'énergie aujourd'hui » in the browser, on the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9487 &
//   ENERGY_FIXTURE=widgets.json BIRD_URL=http://127.0.0.1:9487/ SHOTS=/tmp/shots node tests/e2e/energy.spec.js
// ENERGY_FIXTURE holds the cards the real tool computed on the schema sample (tests/fixtures/
// eco2mix_national_tr_sample.json): { card_fr, card_en, card_tonight_fr, card_tonight_en, card_late_fr, brief_fr }
// (card_late_fr: « aujourd'hui » asked at 22:30, the slot looked for over the next 24 h and said so), so the browser
// draws tool output, never hand-written widgets. Uses the preinstalled Playwright (require('playwright')); never run
// `playwright install`.
// Checks per width (360 px, 1280 px) and scheme (light, dark), FR and EN: one card per widget with the figure, the
// verdict, the 24 h curve (svg role=img with its label), the slot band, the mix bar and its legend, the source
// « RTE éCO2mix » and the licence; the table view; the brief's energy section after the markets; no request to any
// third party, no CSP or script error, no horizontal scroll. Screenshots of every card.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9487/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const FIX = JSON.parse(fs.readFileSync(process.env.ENERGY_FIXTURE, "utf8"));
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

function check(cond, what) {
  if (cond) return;
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, width, scheme, lang) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1400 },
    colorScheme: scheme,
    locale: lang === "en" ? "en-GB" : "fr-FR",
    deviceScaleFactor: 1,
  });
  const page = await ctx.newPage();
  page.errors = [];
  page.thirdParty = [];
  page.csp = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  page.on("console", (m) => /Content Security Policy|Refused to/.test(m.text()) && page.csp.push(m.text()));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data") && u.protocol !== "blob:")
      page.thirdParty.push(r.url());
  });
  await page.goto(URL);
  await page.evaluate((l) => {
    const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
    localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l }));
  }, lang);
  await page.reload();
  await page.locator("#welcome-start").click({ timeout: 4000 }).catch(() => {});
  await page.waitForTimeout(300);
  return { ctx, page };
}

/** Draws the widgets with the page's own modules (same instances as the app: its language, its icons). */
async function gallery(page, widgets) {
  await page.evaluate(async (ws) => {
    const base = performance
      .getEntriesByType("resource")
      .map((e) => e.name)
      .find((n) => /\/static\/[^?]*core\.js/.test(n));
    const at = (f) => new URL(`./${f}`, base).href;
    const lazy = await import(at("lazy.js"));
    await lazy.load(true);
    const { renderEnergy } = await import(at("energy.js"));
    const { renderBrief } = await import(at("brief.js"));
    const box = document.createElement("div");
    box.id = "en-gallery";
    box.style.cssText =
      "display:grid;gap:18px;padding:16px;max-width:760px;margin:0 auto;background:var(--bg);box-sizing:border-box";
    for (const el of document.body.children) el.style.display = "none";
    // the app shell fixes the page to the viewport: the gallery scrolls like a document
    for (const el of [document.documentElement, document.body]) el.style.cssText += ";overflow:auto;height:auto;max-height:none;position:static";
    document.body.append(box);
    for (const w of ws) {
      const card = w.type === "brief" ? renderBrief(w) : renderEnergy(w);
      const wrap = document.createElement("div");
      wrap.className = "en-shot";
      wrap.append(card);
      box.append(wrap);
    }
  }, widgets);
  await page.waitForTimeout(500);
}

async function run() {
  const browser = await chromium.launch();
  for (const lang of ["fr", "en"]) {
    for (const width of [360, 1280]) {
      for (const scheme of ["light", "dark"]) {
        const name = `${lang}-${width}-${scheme}`;
        console.log(name);
        const { ctx, page } = await open(browser, width, scheme, lang);
        const late = lang === "fr" && FIX.card_late_fr ? [FIX.card_late_fr] : [];
        const widgets = lang === "fr" ? [FIX.card_fr, FIX.card_tonight_fr, ...late, FIX.brief_fr] : [FIX.card_en, FIX.card_tonight_en];
        await gallery(page, widgets);
        const cards = page.locator("#en-gallery .widget-energy");
        check((await cards.count()) === 2 + late.length, `${name}: ${2 + late.length} energy cards`);
        if (late.length) check(/moins de 2 h aujourd'hui/.test(await cards.nth(2).innerText()), `${name}: the short window said`);
        // the slot's legend key only where its band is drawn
        for (let i = 0; i < (await cards.count()); i++) {
          const c = cards.nth(i);
          check((await c.locator(".en-slot").count()) === (await c.locator(".en-key.is-slot").count()), `${name}: card ${i} slot key follows its band`);
        }
        // the axis text is drawn near its real size (never below 10 px on screen)
        const axis = await cards.first().locator(".en-axis").first().evaluate((el) => el.getBoundingClientRect().height);
        check(axis >= 10, `${name}: axis text ${axis.toFixed(1)} px`);
        const t = await cards.first().innerText();
        check(t.includes(String(FIX.card_fr.now.co2)), `${name}: the figure`);
        check(/RTE éCO2mix/.test(t), `${name}: the source`);
        check(/Licence Ouverte/.test(t), `${name}: the licence`);
        check(lang === "fr" ? /Créneau|créneau/.test(t) : /slot/i.test(t), `${name}: the slot`);
        check(await cards.first().locator("svg[role=img][aria-label]").count(), `${name}: the curve has a label`);
        check(await cards.first().locator(".en-slot").count(), `${name}: the slot band`);
        check((await cards.first().locator(".en-seg").count()) >= 4, `${name}: the mix bar`);
        check((await cards.first().locator(".en-legend li").count()) >= 4, `${name}: the mix legend`);
        check(await cards.first().locator("details.en-table table").count(), `${name}: the table view`);
        if (lang === "fr") {
          const sec = page.locator('#en-gallery [data-sec="energy"]');
          check((await sec.count()) === 1, `${name}: the brief's energy section`);
          const order = await page.$$eval("#en-gallery .brief-sec", (els) => els.map((e) => e.dataset.sec));
          check(order.indexOf("energy") > order.indexOf("markets"), `${name}: energy after the markets (${order})`);
          check(/éCO2mix/.test(await sec.innerText()), `${name}: the brief's source`);
        }
        const over = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        check(!over, `${name}: no horizontal scroll`);
        await page.mouse.move(0, 0); // no hover column in the pictures
        const shots = page.locator("#en-gallery .en-shot");
        const n = await shots.count();
        const kinds = lang === "fr" ? ["card", "tonight", ...(late.length ? ["late"] : []), "brief"] : ["card", "tonight"];
        for (let i = 0; i < n; i++)
          await shots.nth(i).screenshot({ path: path.join(OUT, `energy-${kinds[i]}-${name}.png`) });
        check(!page.errors.length, `${name}: script errors ${page.errors}`);
        check(!page.csp.length, `${name}: CSP ${page.csp}`);
        check(!page.thirdParty.length, `${name}: third-party ${page.thirdParty}`);
        await ctx.close();
      }
    }
  }
  await browser.close();
  console.log(failures.length ? `${failures.length} failure(s)` : "all checks passed");
  process.exit(failures.length ? 1 : 0);
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
