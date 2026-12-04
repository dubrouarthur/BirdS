// A pilot logbook exported in UTF-16 (owner's report, 04/12/2026), on the demo server (no model): the file is
// attached under its real name, « Analyse mon total d'heures de vol » is answered with the exact total, the card
// names its 23 columns (never « D□a□t□e »), shows hours as « 1 h 25 » and offers analyses that make sense.
//   .venv/bin/python scripts/serve.py --demo --port 9233 &
//   BIRD_URL=http://127.0.0.1:9233/ SHOTS=/tmp/shots node tests/e2e/logbook_csv.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. Synthetic data only.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9233/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const NAME = "Liste-Vols-Aerogest-Logbook-04_12_2026.csv";
const FILE = path.join(__dirname, "..", "fixtures", "data", process.env.LOGBOOK || "carnet_vol_synthetique_utf16le_bom.csv");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
]; // prettier-ignore
const COLUMNS = ["Date", "Lieu Départ", "Heure Départ", "Lieu Arrivée", "Heure Arrivée", "Type Appareil"];

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(500);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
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
    await page.setInputFiles("#file-input", { name: NAME, mimeType: "text/csv", buffer: fs.readFileSync(FILE) });
    await page.waitForTimeout(500);
    await send(page, "Analyse mon total d'heures de vol");
    const turn = page.locator(".turn-bird").last();
    const card = turn.locator(".dk-card");
    if (!(await card.count())) {
      problems.push(`${name}: no data card`);
      await page.screenshot({ path: path.join(OUT, `FAIL-logbook-${name}.png`), fullPage: true });
      await ctx.close();
      continue;
    }
    const text = await turn.innerText();
    if (!/177 h 05 sur 121 vols/.test(text)) problems.push(`${name}: the answer lacks « 177 h 05 sur 121 vols »`);
    if (/base nette|\u0000|�/.test(text)) problems.push(`${name}: a give-up line or a broken character`);
    // a single total comes with computed breakdowns, and no « click a bar » under a key figure (review 04/12/2026)
    if (!/Par type appareil\s*:\s*DR400\s77\sh\s15/.test(text) || !/Par année\s*:\s*2023/.test(text))
      problems.push(`${name}: no computed breakdown under the total`);
    if (/Cliquez sur une barre/.test(text)) problems.push(`${name}: « Cliquez sur une barre » under a key figure`);
    const meta = await card.locator(".dk-head-row .card-meta").first().innerText();
    if (!/121 lignes × 23 colonnes/.test(meta)) problems.push(`${name}: card meta « ${meta} »`);
    const names = await card.locator(".dk-col-name").evaluateAll((els) => els.map((e) => e.textContent.trim()));
    for (const c of COLUMNS) if (!names.includes(c)) problems.push(`${name}: column « ${c} » missing (${names.slice(0, 6).join(" | ")})`);
    const chips = await card.locator(".dk-chip").allInnerTexts();
    if (!chips.some((x) => /Heures par/.test(x))) problems.push(`${name}: no hours analysis (${chips.join(" | ")})`);
    if (chips.some((x) => /Nombre de lignes|Lignes par/.test(x))) problems.push(`${name}: a row count chip (${chips.join(" | ")})`);
    const cells = await card.locator(".dk-body .dk-row").first().allInnerTexts();
    if (!/\d+ h( \d\d)?/.test(cells.join(" "))) problems.push(`${name}: no hours in the first row (${cells.join(" ")})`);
    const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw > cw + 1) problems.push(`${name}: horizontal scroll ${sw} > ${cw}`);
    const vp = page.viewportSize();
    await page.setViewportSize({ width: vp.width, height: 3200 });
    await page.waitForTimeout(400);
    await turn.screenshot({ path: path.join(OUT, `logbook-answer-${name}.png`) });
    await card.locator(".dk-chip", { hasText: /Heures par catégorie/ }).click().catch(() => problems.push(`${name}: no « Heures par catégorie » chip`));
    await page.waitForTimeout(400);
    // night, IFR, PIC… overlap: never a donut or a pie of « Heures par catégorie »
    const kinds = await card.locator(".dk-stage .c2-type-name").allInnerTexts();
    if (kinds.some((k) => /Anneau|Camembert/.test(k))) problems.push(`${name}: a share view of overlapping hours (${kinds.join(" | ")})`);
    await card.locator(".dk-stage").screenshot({ path: path.join(OUT, `logbook-parts-${name}.png`) });
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("logbook_csv: ok");
})();
