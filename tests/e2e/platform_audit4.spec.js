// Audit 4, platform: the demo's exchanges keep going (each chip gives a new version or a recorded card), and the
// platform screens stay honest (Réglages without accounts, the Studio at 360 px, the owner's console).
//   BIRD_RATE_LIMIT=0 BIRD_API_ENABLED=1 BIRD_LOCAL_BETA=closed BIRD_ADMIN_CODE=audit4-code-0000 \
//     .venv/bin/python -I scripts/serve.py --demo --port 9603 &
//   BIRD_URL=http://127.0.0.1:9603/ ADMIN_CODE=audit4-code-0000 SHOTS=/tmp/shots node tests/e2e/platform_audit4.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1280 px, light and dark:
//   - the mail starter: a draft for the meeting asked (lundi → mardi), its chips; the first chip gives « Version 2 »;
//   - the GDP chart: chips that fit a series over time (no pie, no sort); « En barres » keeps the World Bank source;
//   - the near-search map: only routes the recording has (never « Itinéraire vers le plus proche » into a dead end);
//   - the composer's own example « Crée un site pour mon café »: a page in the canvas, two next steps or more;
//   - Réglages without accounts: no « Bird API » entry in the menu, no empty sync block;
//   - the Studio's tabs fit or scroll on one row at 360 px; the owner's console with the code.
// No CSP or script error, no third-party request, no horizontal scroll. Screenshots: look at them. ONLY narrows.
const { chromium } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9603/";
const CODE = process.env.ADMIN_CODE || "";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
];

async function settle(page) {
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector(".chips-ghost"), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(500);
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await settle(page);
}

const lastChips = (page) => page.locator(".turn-bird").last().locator(".chips-row .mchip");

async function fresh(page) {
  const narrow = await page.evaluate(() => innerWidth < 900);
  await page.click(narrow ? "#btn-new-top" : "#btn-new").catch(() => {});
  await page.waitForTimeout(200);
}

async function shot(page, file, tall = true) {
  const vp = page.viewportSize();
  if (tall) {
    await page.setViewportSize({ width: vp.width, height: 2200 });
    await page.waitForTimeout(300);
  }
  await page.screenshot({ path: path.join(OUT, file) });
  if (tall) await page.setViewportSize(vp);
  await page.waitForTimeout(150);
}

async function noScroll(page, problems, where) {
  const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  if (sw > cw + 1) problems.push(`${where}: horizontal scroll ${sw} > ${cw}`);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  // HEAD on the page and the health route (audit 4: 405 before)
  for (const p of ["", "api/health"]) {
    const r = await fetch(URL + p, { method: "HEAD" });
    if (r.status !== 200) problems.push(`HEAD /${p}: ${r.status}`);
  }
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
      // the owner's console without a database: its calls answer 503 on purpose (said on the page, step 7)
      if (page.url().includes("/admin") && /status of 503/.test(m.text())) return;
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(1200);

    // 1. the mail starter and its first chip
    await fresh(page);
    await send(page, "Rédige un mail pour décaler la réunion de lundi à mardi");
    const mail = await page.locator(".turn-bird").last().innerText();
    if (/Camille|offre/i.test(mail) || !/mardi/.test(mail)) problems.push(`${name}/mail: not the meeting asked`);
    const mchips = await lastChips(page).allInnerTexts();
    if (mchips.length < 2) problems.push(`${name}/mail: ${mchips.length} chip(s)`);
    await lastChips(page).first().click();
    await settle(page);
    if (!/Version 2/.test(await page.locator(".turn-bird").last().innerText()))
      problems.push(`${name}/mail: the chip gave no « Version 2 »`);
    if ((await lastChips(page).count()) < 2) problems.push(`${name}/mail v2: fewer than 2 chips`);
    await noScroll(page, problems, `${name}/mail`);
    await shot(page, `mail-${name}.png`);

    // 1b (review): another mail is said to be outside the recording (never Camille's reply), its chips lead to the
    // recorded drafts; « Un site pour apprendre l'anglais » asks for an address: no page in the canvas
    await fresh(page);
    await send(page, "Rédige un mail de remerciement à mon équipe");
    const other = await page.locator(".turn-bird").last().innerText(); // its chips name Camille: no draft card is asked
    if (/Bonjour Camille|offre du 14/.test(other) || !/enregistrement/.test(other)) problems.push(`${name}/mail-other: ${other.slice(0, 80)}`);
    const ochips = (await lastChips(page).allInnerTexts()).join(" | ");
    if (!/réunion/i.test(ochips) || !/Camille/.test(ochips)) problems.push(`${name}/mail-other chips: ${ochips}`);
    await noScroll(page, problems, `${name}/mail-other`);
    await shot(page, `mail-other-${name}.png`, false);
    await fresh(page);
    await send(page, "Un site pour apprendre l'anglais");
    if (await page.locator(".turn-bird").last().getByText(/Version 1 · \d+ fichiers/).count())
      problems.push(`${name}/site-ask: a page was built for a request for an address`);

    // 2. the chart: chips for a series over time, the source kept through « En barres »
    await fresh(page);
    await send(page, "Graphique du PIB de la France et du Japon depuis 2010");
    const cchips = (await lastChips(page).allInnerTexts()).join(" | ");
    if (/camembert|Trie/i.test(cchips) || (await lastChips(page).count()) < 2)
      problems.push(`${name}/chart: chips ${cchips}`);
    await lastChips(page).filter({ hasText: "En barres" }).first().click();
    await settle(page);
    const v2 = await page.locator(".turn-bird").last().innerText();
    if (!/Banque mondiale|World Bank/.test(v2) || /non vérifiés/.test(v2)) problems.push(`${name}/chart: source lost`);
    await noScroll(page, problems, `${name}/chart`);
    await shot(page, `chart-${name}.png`);

    // 3. the near-search map: recorded routes only
    await fresh(page);
    await send(page, "Montre sur une carte les restaurants près de la gare de Lyon");
    const pchips = await lastChips(page).allInnerTexts();
    if (pchips.some((c) => /plus proche|météo/i.test(c)) || !pchips.some((c) => /Louvre/.test(c)))
      problems.push(`${name}/map: chips ${pchips.join(" | ")}`);
    await lastChips(page).first().click();
    await settle(page);
    const route = await page.locator(".turn-bird").last().innerText();
    if (/enregistrement/.test(route)) problems.push(`${name}/map: the chip led to a dead end`);
    await noScroll(page, problems, `${name}/map`);
    await shot(page, `map-route-${name}.png`);

    // 4. the composer's example: a site
    await fresh(page);
    await send(page, "Crée un site pour mon café");
    const st = await page.locator(".turn-bird").last().innerText();
    if (/Je suis Bird/.test(st)) problems.push(`${name}/site: the greeting instead of a page`);
    const schips = await lastChips(page).allInnerTexts();
    if (schips.length < 2) problems.push(`${name}/site: ${schips.length} chip(s)`);
    else console.log(`  ok  ${name}/site: ${schips.map((c) => c.replace(/[↳\n]/g, "").trim()).join(" · ")}`);
    await shot(page, `site-${name}.png`, false);
    await page.keyboard.press("Escape").catch(() => {});

    // 5. Réglages without accounts: no « Bird API » entry, no empty sync block
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    if (name.startsWith("m360")) await page.click("#btn-menu");
    await page.waitForTimeout(300);
    if (await page.locator("#nav-api-item").isVisible().catch(() => false))
      problems.push(`${name}: « Bird API » in the menu with accounts off`);
    await navTo(page, "#nav-settings");
    await page.waitForTimeout(800);
    const sync = page.locator("#ws-sync, .ws-sync").first();
    if ((await sync.count()) && (await sync.isVisible()) && !(await sync.innerText()).trim())
      problems.push(`${name}: an empty sync block`);
    await noScroll(page, problems, `${name}/settings`);
    await shot(page, `settings-${name}.png`);

    // 6. the Studio: the tabs on one row
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.waitForTimeout(800);
    if (name.startsWith("m360")) await page.click("#btn-menu");
    await navTo(page, "#nav-studio");
    await page.waitForTimeout(1000);
    await noScroll(page, problems, `${name}/studio`);
    await shot(page, `studio-${name}.png`, false);

    // 7. the owner's console
    if (CODE) {
      await page.goto(URL + "admin", { waitUntil: "networkidle" });
      await page.fill("#admin-code", CODE);
      await page.press("#admin-code", "Enter");
      await page.waitForTimeout(1500);
      const failed = await page.locator(".stats-failed").count();
      const blank = await page.evaluate(() => {
        const s = document.querySelector(".stats");
        return !!s && !s.innerText.trim();
      });
      if (blank) problems.push(`${name}/admin: an empty stats band`);
      console.log(`  ok  ${name}/admin: stats ${failed ? "say they could not load" : "shown"}`);
      await noScroll(page, problems, `${name}/admin`);
      await shot(page, `admin-${name}.png`, false);
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("ok: audit 4 platform flows; no third-party request, no CSP error, no overflow");
})();
