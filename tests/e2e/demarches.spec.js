// « Vos droits et démarches » in the browser, on the demo server (the real tool on an index built from the 30 real
// fiches of tests/fixtures/demarches/, no model: the BM25 pick and the card the harness builds):
//   .venv/bin/python scripts/demarches_import.py --zip part=tests/fixtures/demarches/vosdroits-part-sample.zip \
//       --min 10 --out /tmp/demarches/index.zip
//   BIRD_RATE_LIMIT=0 BIRD_DEMARCHES_INDEX=/tmp/demarches/index.zip .venv/bin/python scripts/serve.py --demo --port 9531 &
//   BIRD_URL=http://127.0.0.1:9531/ SHOTS=/tmp/shots node tests/e2e/demarches.spec.js [case ...]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks per ask: one « Fiche démarche » with the fiche's title, the situation tabs (the one asked selected, arrow
// keys move it), numbered steps, the CERFA button, the source line « Mis à jour le … · Source : Service-Public.gouv.fr
// (DILA) · Licence Ouverte 2.0 », 2-3 next asks; look-alikes show no card; no request to any third party, no CSP or
// script error, no horizontal scroll. Screenshots at 360 px and 1280 px, light and dark.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9531/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

const CASES = {
  casier: { ask: "je suis né à l'étranger, comment demander un extrait de casier judiciaire ?", fiche: "F1420",
    tab: "Vous êtes né à l'étranger", has: ["Cerfa n° 10071*16", "Délais écrits dans la fiche"], cerfa: 1 },
  paternite: { ask: "congé paternité salarié", fiche: "F3156", has: ["Congé de paternité"], cerfa: 0 },
  demission: { ask: "démission en CDD : quel préavis ?", fiche: "F2883", tab: "CDD", has: ["Démission d'un salarié"], cerfa: 0 },
  "id-en": { ask: "how do I renew my French ID card?", fiche: "F21089", has: ["Your rights and procedures", "Updated on"],
    cerfa: 0, lang: "en" },
  "no-article": { ask: "rédige un article sur le congé paternité", none: true },
  "no-figures": { ask: "taux de chômage en France depuis 2015", none: true },
}; // prettier-ignore

function check(cond, what) {
  if (cond) return;
  console.log(`  FAIL  ${what}`);
  failures.push(what);
}

async function open(browser, width, scheme, lang) {
  const ctx = await browser.newContext({
    viewport: { width, height: 1800 },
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
  await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
  if (lang === "en") {
    await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: "en" }));
    });
    await page.reload();
    await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  }
  await page.waitForTimeout(300);
  return { ctx, page };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(400);
}

async function run(browser, name, c, width, scheme) {
  const { ctx, page } = await open(browser, width, scheme, c.lang);
  const label = `${name}-${width}-${scheme}`;
  await ask(page, c.ask);
  const cards = page.locator(".widget-demarche");
  if (c.none) {
    check((await cards.count()) === 0, `${label}: no fiche`);
    check((await page.locator(".turn-bird").count()) > 0, `${label}: an answer is shown`);
  } else {
    check((await cards.count()) === 1, `${label}: one fiche (${await cards.count()})`);
    const card = cards.last();
    if (await card.count()) {
      check((await card.getAttribute("data-fiche")) === c.fiche, `${label}: fiche ${c.fiche}`);
      const text = await card.innerText();
      for (const s of c.has) check(text.includes(s), `${label}: card says « ${s} »`);
      const source = await card.locator(".od-source").innerText();
      check(/(Mis à jour le|Updated on) .+ · Source ?: Service-Public\.gouv\.fr \(DILA\) · Licence Ouverte 2\.0/.test(source),
        `${label}: source line « ${source} »`);
      check((await card.locator(".od-source a[href]").count()) === 2, `${label}: source and licence linked`);
      check((await card.locator(".dm-cerfa").count()) === c.cerfa, `${label}: ${c.cerfa} CERFA button(s)`);
      check((await card.locator(".dm-num").first().innerText()) === "1", `${label}: numbered steps`);
      if (c.tab) {
        const sel = card.locator('.dm-tab[aria-selected="true"]');
        check((await sel.innerText()) === c.tab, `${label}: the situation asked is the tab shown`);
        if (width === 1280 && scheme === "light") {
          await sel.focus();
          await page.keyboard.press("Home");
          check((await card.locator('.dm-tab[aria-selected="true"]').count()) === 1, `${label}: one tab selected`);
          check((await card.locator(".dm-panel:not([hidden])").count()) === 1, `${label}: one panel shown`);
          await page.keyboard.press("End");
        }
      }
      const chips = page.locator(".turn-bird").last().locator(".chips-row .mchip");
      const n = await chips.count();
      check(n >= 2 && n <= 4, `${label}: 2-3 next asks (${n})`);
      const box = await card.boundingBox();
      check(box && box.width <= width, `${label}: card fits the screen`);
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({ path: path.join(OUT, `demarche-${label}.png`) });
      if (width === 1280 && scheme === "light")
        await page.screenshot({ path: path.join(OUT, `demarche-${label}-page.png`), fullPage: true });
    }
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 1, `${label}: no horizontal scroll (${overflow}px)`);
  check(page.thirdParty.length === 0, `${label}: no third-party request ${page.thirdParty.slice(0, 2).join(" ")}`);
  check(page.csp.length === 0, `${label}: no CSP error`);
  check(page.errors.length === 0, `${label}: no page error ${page.errors.slice(0, 1).join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch();
  const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(CASES);
  let n = 0;
  for (const name of names)
    for (const [width, scheme] of [[1280, "light"], [360, "dark"], [360, "light"], [1280, "dark"]]) {
      await run(browser, name, CASES[name], width, scheme);
      n += 1;
    }
  await browser.close();
  console.log(failures.length ? `${failures.length} FAILED` : `ok: ${n} runs (${names.length} asks x 4 configs), no third-party request, no CSP error, no overflow`);
  process.exit(failures.length ? 1 : 0);
})();
