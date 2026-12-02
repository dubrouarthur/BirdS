// Verification cards in the browser, on the demo server (the real tool: checks computed by the harness, VIES and
// company-register answers recorded by scripts/identifier_live.py, no model):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9482 &
//   BIRD_URL=http://127.0.0.1:9482/ SHOTS=/tmp/shots node tests/e2e/identifier.spec.js [case ...]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks per ask: one verification card with the identifier as written, the verdict in words (valid, not valid,
// format only), the checks listed with their result, the facts (bank, company, VIES holder), the source line, the
// privacy line; a next ask starts a new card (continuity); look-alikes show no card; no request to any third
// party, no CSP or script error, no horizontal scroll. Screenshots at 360 px and 1280 px, light and dark.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9482/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const failures = [];

const CASES = {
  iban: { ask: "vérifie cet IBAN : FR14 2004 1010 0505 0001 3M02 606", kind: "iban", status: "valid",
    verdict: "Valide", has: ["La Banque Postale", "Clé de contrôle (mod 97)", "Clé RIB", "n'a été envoyé à aucun service"], links: 0 },
  "iban-bad": { ask: "l'iban FR76 3000 6000 0112 3456 7890 188 est faux ?", kind: "iban", status: "invalid",
    verdict: "Non valide", has: ["Clé de contrôle (mod 97)", "non conforme"], links: 0 },
  siret: { ask: "le SIRET 383 474 814 00027 est-il valide ?", kind: "siret", status: "valid", verdict: "Valide",
    has: ["AIRBUS", "Clé de Luhn", "FR89383474814", "Annuaire des entreprises"], links: 2, next: "Vérifie le numéro de TVA FR89383474814", nextKind: "vat" },
  "siren-bad": { ask: "vérifie ce SIREN : 383474815", kind: "siren", status: "invalid", verdict: "Non valide",
    has: ["Clé de Luhn"], links: 0 },
  vat: { ask: "vérifie le numéro de TVA FR89383474814", kind: "vat", status: "valid", verdict: "Valide",
    has: ["SAS AIRBUS", "Registre VIES", "VIES — Commission européenne"], links: 2 },
  "vat-down": { ask: "TVA NL859048078B01 valide ?", kind: "vat", status: "format_only",
    verdict: "Format correct, non confirmé", has: ["VIES n'a pas répondu", "service ou État membre indisponible"], links: 2 },
  "vat-en": { ask: "is the VAT number DE129273398 valid?", kind: "vat", status: "valid", verdict: "Valid",
    has: ["not given by the member state", "VIES register"], links: 2, lang: "en" },
  "no-howto": { ask: "comment vérifier un IBAN ?", none: true },
  "no-mail": { ask: "rédige un mail à la compta avec notre IBAN FR76 3000 6000 0112 3456 7890 189", none: true },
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
  const cards = page.locator(".widget-identifier");
  if (c.none) {
    check((await cards.count()) === 0, `${label}: no verification card`);
    check((await page.locator(".turn-bird").count()) > 0, `${label}: an answer is shown`);
  } else {
    check((await cards.count()) === 1, `${label}: one verification card (${await cards.count()})`);
    const card = cards.last();
    if (await card.count()) {
      check((await card.getAttribute("data-kind")) === c.kind, `${label}: kind ${c.kind}`);
      check((await card.getAttribute("data-status")) === c.status, `${label}: status ${c.status}`);
      check((await card.locator(".id-verdict-main").innerText()) === c.verdict, `${label}: verdict « ${c.verdict} »`);
      check((await card.locator(".id-verdict-icon svg").count()) === 1, `${label}: the verdict has an icon`);
      const text = await card.innerText();
      for (const s of c.has) check(text.includes(s), `${label}: card says « ${s} »`);
      check(/Données|Data/.test(await card.locator(".od-source").innerText()), `${label}: source line`);
      const links = await card.locator(".od-source a[href]").count();
      check(links >= c.links, `${label}: ${links} source and licence links (≥ ${c.links})`);
      check((await card.locator(".id-private").count()) === 1, `${label}: privacy line`);
      const box = await card.boundingBox();
      check(box && box.width <= width, `${label}: card fits the screen`);
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({ path: path.join(OUT, `ident-${label}.png`) });
      if (c.next && width === 1280 && scheme === "light") {
        const chip = page.locator(".turn-bird").last().locator(".chips-row .mchip", { hasText: c.next });
        check((await chip.count()) === 1, `${label}: next ask « ${c.next} »`);
        if (await chip.count()) {
          await chip.click();
          await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });
          await page.waitForTimeout(500);
          check((await cards.count()) === 2, `${label}: the next ask shows a new card`);
          check((await cards.last().getAttribute("data-kind")) === c.nextKind, `${label}: the new card is ${c.nextKind}`);
          await page.screenshot({ path: path.join(OUT, `ident-${label}-next.png`) });
        }
      }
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
