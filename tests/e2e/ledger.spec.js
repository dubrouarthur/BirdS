// « Mes comptes en 2 minutes » in the browser, on the demo server (no model): a FEC is attached, the harness reads and
// computes it, and the « Carte comptes » card shows the SIG cascade, the bank's sparkline, DSO / DPO and the top tiers,
// the debit = credit check, the method and the source line; the chip row offers « Comparer à N-1 », « 3 diapos pour
// le CA », « Exporter en .xlsx avec formules ». Then an unbalanced FEC: the imbalance is the card's first line.
//   .venv/bin/python scripts/serve.py --demo --port 9341 &
//   BIRD_URL=http://127.0.0.1:9341/ SHOTS=/tmp/shots node tests/e2e/ledger.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: card, figures, chips, export file; no third-party request, no CSP or script error, no horizontal scroll.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9341/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const DATA = path.join(__dirname, "..", "fixtures", "data");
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
  await page.waitForTimeout(600);
}

async function fresh(browser, cfg, problems) {
  const { name, ...opts } = cfg;
  const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
  const page = await ctx.newPage();
  await page.addInitScript(() => {
    try {
      const prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      if (!prefs.welcomed) localStorage.setItem("bird.prefs", JSON.stringify({ ...prefs, welcomed: true }));
    } catch {}
  });
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
      problems.push(`${name}: third-party request ${u}`);
  });
  page.on("console", (m) => {
    if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
      problems.push(`${name}: console ${m.type()}: ${m.text()}`);
  });
  page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.locator("#welcome-start").click({ timeout: 4000 }).catch(() => {});
  return { ctx, page };
}

async function noScroll(page, name, problems) {
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  if (sw > cw + 1) problems.push(`${name}: horizontal scroll ${sw} > ${cw}`);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const name = cfg.name;
    const { ctx, page } = await fresh(browser, cfg, problems);
    await page.setInputFiles("#file-input", path.join(DATA, "fec_atelier_2025.txt"));
    await page.waitForTimeout(500);
    await send(page, "Analyse mes comptes");
    const card = page.locator(".turn-bird").last().locator(".widget-ledger");
    if (!(await card.count())) {
      problems.push(`${name}: no ledger card`);
      await page.screenshot({ path: path.join(OUT, `FAIL-ledger-${name}.png`), fullPage: true });
      await ctx.close();
      continue;
    }
    const text = await card.innerText();
    for (const want of ["46 000", "5 900", "8 500", "21 600", "Dupont SA", "Grossiste Nord", "64 jours", "13 jours",
                        "Votre FEC", "22 écritures, 55 lignes", "FEC équilibré"]) // prettier-ignore
      if (!text.replace(/ | /g, " ").includes(want)) problems.push(`${name}: the card lacks « ${want} »`);
    if ((await card.locator(".lg-cascade > li").count()) !== 7) problems.push(`${name}: the cascade has not 7 balances`);
    if (!(await card.locator("svg.lg-spark path.lg-spark-line").count())) problems.push(`${name}: no sparkline`);
    const answer = (await page.locator(".turn-bird").last().innerText()).replace(/ | /g, " ");
    if (!/46 000 €/.test(answer)) problems.push(`${name}: the answer does not give the turnover`);
    const chips = await page.locator(".chips-row:not(.chips-ghost)").last().locator(".mchip").allInnerTexts();
    for (const c of ["Comparer à N-1", "3 diapos pour le CA", "Exporter en .xlsx avec formules"])
      if (!chips.some((x) => x.includes(c))) problems.push(`${name}: no « ${c} » chip (${chips.join(" | ")})`);
    await noScroll(page, name, problems);
    // a balance opens on its parts and formula
    await card.locator('.lg-row[data-key="ebe"] summary').click();
    await page.waitForTimeout(200);
    if (!(await card.locator('.lg-row[data-key="ebe"] .lg-parts li').count())) problems.push(`${name}: EBE has no parts`);
    await card.locator(".lg-method > summary").click();
    const vp = page.viewportSize();
    await page.setViewportSize({ width: vp.width, height: 3600 });
    await page.waitForTimeout(400);
    await card.screenshot({ path: path.join(OUT, `ledger-${name}.png`) });
    await page.setViewportSize(vp);
    // « Exporter en .xlsx avec formules »: the next turn attaches the workbook
    const chip = page.locator(".chips-row .mchip", { hasText: "Exporter en .xlsx avec formules" }).last();
    if (await chip.count()) {
      await chip.click();
      await page.waitForTimeout(1200);
      await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
      await page.waitForTimeout(600);
      const last = page.locator(".turn-bird").last();
      if (!/comptes-2025\.xlsx/.test(await last.innerText())) problems.push(`${name}: the export turn has no comptes-2025.xlsx`);
      if (!(await page.locator('.file-card[data-file="comptes-2025.xlsx"]').count()))
        problems.push(`${name}: no file card for comptes-2025.xlsx`);
      await last.screenshot({ path: path.join(OUT, `ledger-export-${name}.png`) });
    }
    await ctx.close();
    // an unbalanced FEC: the imbalance comes first, never hidden
    const b = await fresh(browser, cfg, problems);
    await b.page.setInputFiles("#file-input", path.join(DATA, "fec_halles_2025_desequilibre.txt"));
    await b.page.waitForTimeout(500);
    await send(b.page, "Mon FEC est-il équilibré ?");
    const c2 = b.page.locator(".turn-bird").last().locator(".widget-ledger");
    if (!(await c2.locator(".lg-alarm").count())) problems.push(`${name}: the imbalance is not shown`);
    else if (!/100,00/.test(await c2.locator(".lg-alarm").innerText())) problems.push(`${name}: the gap is not 100,00 €`);
    await noScroll(b.page, name, problems);
    const vp2 = b.page.viewportSize();
    await b.page.setViewportSize({ width: vp2.width, height: 3600 });
    await b.page.waitForTimeout(400);
    await c2.screenshot({ path: path.join(OUT, `ledger-unbalanced-${name}.png`) });
    await b.ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("ledger: ok");
})();
