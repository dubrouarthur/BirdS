// The workbook module (« Classeur ») in the browser, on the demo server (no model: the harness's rules plan): the
// user's own Excel is attached and « corrige les formules » gives the card with version 2, its diff (F9), « Annuler »
// and 2-3 next steps; the grid opens (tabs, frozen header, keyboard), a cell is edited then undone, the new version is
// downloaded and re-read; a 50 000-row CSV scrolls to its end in a virtual grid.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9241 &   (a dozen turns and grid calls per config: no 429)
//   BIRD_URL=http://127.0.0.1:9241/ SHOTS=/tmp/shots node tests/e2e/workbook.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part>.
// Checks too: no third-party request, no CSP or script error, no horizontal page scroll.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");
const os = require("os");
const { execFileSync } = require("child_process");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9241/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const ROOT = path.join(__dirname, "..", "..");
const XLSX = path.join(ROOT, "tests", "fixtures", "data", "classeur_ventes.xlsx");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", viewport: { width: 1440, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
]; // prettier-ignore

// the 50 000-row workbook is generated here (deterministic, not committed): an .xlsx, since a CSV that large is more
// text than one message carries (the attachment text limit); the grid reads it through /api/workbook/rows
function bigXlsx() {
  const p = path.join(os.tmpdir(), "ventes_50k.xlsx");
  if (fs.existsSync(p)) return p;
  const py = path.join(ROOT, ".venv", "bin", "python");
  execFileSync(py, ["-c", [
    "import openpyxl, random, datetime as dt, sys",
    "random.seed(11); wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Ventes'",
    "ws.append(['Date', 'Région', 'Produit', 'Quantité', 'CA (€)'])",
    "for i in range(50000):",
    "    q = random.randint(1, 40)",
    "    ws.append([dt.datetime(2023, 1, 1) + dt.timedelta(days=i % 1000), ['Nord', 'Sud', 'Est', 'Ouest'][i % 4], 'P%02d' % (1 + i % 30), q, round(q * random.uniform(5, 90), 2)])",
    "wb.save(sys.argv[1])"].join("\n"), p]);
  return p;
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForTimeout(1200);
    if ((await page.locator(".turn-user").count()) > before) break;
  }
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(800);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris", acceptDownloads: true });
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text().slice(0, 200)}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    // the welcome dialog is dismissed (it blocks sending). « Tableur » is offered by « / » and « + Outils », not by a
    // card of « Commencer par » (quick-actions.js: no `starter` flag, the home grid stays three large cards and
    // rows of four — tests/js/quick-actions.test.mjs)
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    await page.fill("#composer-input", "/tab");
    await page.waitForTimeout(300);
    if (!(await page.locator("#slash-list #slash-sheet", { hasText: "/tableur" }).count())) problems.push(`${name}: no « /tableur » in the « / » menu`);
    await page.fill("#composer-input", "");
    await page.setInputFiles("#file-input", XLSX);
    await page.waitForTimeout(500);
    await send(page, "corrige les formules");
    const card = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
    if (!(await card.count())) {
      problems.push(`${name}: no workbook card`);
      await page.screenshot({ path: path.join(OUT, `FAIL-wb-${name}.png`), fullPage: true });
      await ctx.close();
      continue;
    }
    if (!(await card.locator(".wb-ver", { hasText: "v2" }).count())) problems.push(`${name}: no v2 chip`);
    if (!(await card.locator(".wb-diff-row .wb-ref", { hasText: /^F9$/ }).count())) problems.push(`${name}: no F9 in the diff`);
    if (!(await card.locator(".wb-btn", { hasText: "Annuler" }).count())) problems.push(`${name}: no « Annuler »`);
    const chips = await card.locator(".wb-next-chip").count();
    if (chips < 2 || chips > 3) problems.push(`${name}: ${chips} next-step chips`);
    const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw > cw + 1) problems.push(`${name}: horizontal scroll ${sw} > ${cw}`);
    const vp = page.viewportSize();
    await page.setViewportSize({ width: vp.width, height: 3000 });
    await page.waitForTimeout(300);
    await card.screenshot({ path: path.join(OUT, `wb-card-${name}.png`) });
    await page.setViewportSize(vp);

    // ---- the grid: tabs, frozen header, keyboard, an edit then undo
    await card.locator(".wb-actions .wb-btn").first().click();
    const dlg = page.locator(".wb-viewer");
    await dlg.locator(".wb-grid").waitFor({ timeout: 15000 });
    await page.waitForTimeout(500);
    // a laptop or a desktop: beside the chat, in the canvas panel; a phone: full screen (tests/e2e/canvas_resize.spec.js)
    const where = cfg.viewport.width > 1000 ? "#canvas > .wb-viewer.is-docked" : "dialog.wb-viewer.is-full[open]";
    if ((await page.locator(where).count()) !== 1) problems.push(`${name}: the grid is not in ${where}`);
    const tabs = cfg.viewport.width < 640 ? await dlg.locator(".wb-tabsel option").count() : await dlg.locator('.wb-tab[role="tab"]').count();
    if (tabs !== 2) problems.push(`${name}: ${tabs} sheet tabs`);
    if ((await dlg.locator(".wb-r.is-frozen").count()) !== 3) problems.push(`${name}: header rows not frozen`);
    // The first window drawn on a sheet switch is one read. A second read used to race the first and
    // could restore cells from another version after a fast edit.
    const reads = [];
    const record = (r) => { if (r.url().endsWith("/api/workbook/rows")) reads.push(r.postDataJSON().sheet); };
    page.on("request", record);
    for (const [sheet, title] of [["Prix", "Produit"], ["Ventes", "Rapport ventes 2025"]]) {
      if (await dlg.locator(".wb-tabsel").isVisible()) await dlg.locator(".wb-tabsel").selectOption(sheet);
      else await dlg.locator(".wb-tab", { hasText: sheet }).click();
      await dlg.locator("#wbc-1-1", { hasText: title }).waitFor();
    }
    page.off("request", record);
    if (reads.join(",") !== "Prix,Ventes") problems.push(`${name}: unexpected sheet reads: ${reads.join(",")}`);
    const grid = dlg.locator(".wb-grid");
    if ((await grid.getAttribute("role")) !== "grid" || !(await grid.getAttribute("aria-rowcount")))
      problems.push(`${name}: grid semantics missing`);
    await grid.focus();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    const nameBox = await dlg.locator(".wb-namebox").innerText();
    if (nameBox.trim() !== "F4") problems.push(`${name}: keyboard moved to ${nameBox} instead of F4`);
    const f = await dlg.locator(".wb-fbar").inputValue();
    if (f !== "=D4*E4") problems.push(`${name}: formula bar shows ${f}`);
    await page.keyboard.press("Shift+ArrowDown");
    await page.keyboard.press("Shift+ArrowDown");
    const status = await dlg.locator(".wb-status").innerText();
    if (!/Somme/.test(status)) problems.push(`${name}: no status line (${status})`);
    await page.screenshot({ path: path.join(OUT, `wb-grid-${name}.png`) });
    // edit J4 → 42, then undo
    await page.keyboard.press("Control+Home");
    await dlg.locator(".wb-fbar").fill("");
    await grid.focus();
    for (let i = 0; i < 9; i++) await page.keyboard.press("ArrowRight");
    for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowDown");
    await page.keyboard.press("F2");
    await dlg.locator(".wb-fbar").fill("=F4*2");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.querySelector(".wb-viewer .wb-ver")?.textContent === "v3", null, { timeout: 15000 })
      .catch(() => problems.push(`${name}: the edit did not make v3`));
    const j4 = await dlg.locator("#wbc-4-10 .wb-t").innerText().catch(() => "");
    if (j4 !== "348") problems.push(`${name}: J4 shows « ${j4} » after the edit`);
    await page.screenshot({ path: path.join(OUT, `wb-edited-${name}.png`) });
    await dlg.locator(".wb-vtools .wb-btn", { hasText: "Annuler" }).click();
    await page.waitForFunction(() => document.querySelector(".wb-viewer .wb-ver")?.textContent === "v2", null, { timeout: 15000 })
      .catch(() => problems.push(`${name}: undo did not go back to v2`));
    // download the version, re-read it (zip magic bytes, then Python)
    await dlg.locator(".wb-vtools .wb-dl > summary").click();
    await page.screenshot({ path: path.join(OUT, `wb-dlmenu-${name}.png`) });
    const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 15000 }), dlg.locator(".wb-dl-item").first().click()]);
    const file = path.join(OUT, `dl-${name}-${dl.suggestedFilename()}`);
    await dl.saveAs(file);
    if (dl.suggestedFilename() !== "classeur_ventes-bird-v2.xlsx") problems.push(`${name}: download named ${dl.suggestedFilename()}`);
    const head = fs.readFileSync(file).subarray(0, 2).toString("latin1");
    if (head !== "PK") problems.push(`${name}: the download is not an xlsx`);
    if (name === "desk-light") {
      const py = path.join(ROOT, ".venv", "bin", "python");
      const got = execFileSync(py, ["-c", "import openpyxl,sys; ws=openpyxl.load_workbook(sys.argv[1], data_only=True)['Ventes']; print(ws['F9'].value)", file]).toString().trim();
      if (got !== "330") problems.push(`${name}: the downloaded F9 is ${got}`);
    }
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);

    // ---- an audit turn (« Analyse ou améliore mon fichier Excel »), then 50 000 rows
    if (name.startsWith("desk")) {
      await send(page, "Analyse ou améliore mon fichier Excel");
      const audit = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
      if (!(await audit.locator(".wb-finding").count())) {
        problems.push(`${name}: the audit lists no point`);
        await page.screenshot({ path: path.join(OUT, `FAIL-audit-${name}.png`), fullPage: true });
      } else await page.setViewportSize({ width: vp.width, height: 3000 }).then(() => audit.screenshot({ path: path.join(OUT, `wb-audit-${name}.png`) })).then(() => page.setViewportSize(vp));
      await send(page, "fais un tableau croisé CA par région et produit dans une nouvelle feuille");
      const piv = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
      if (!(await piv.locator(".wb-ver", { hasText: "v3" }).count())) problems.push(`${name}: the pivot sheet is not v3`);
      await page.setViewportSize({ width: vp.width, height: 3000 });
      await piv.screenshot({ path: path.join(OUT, `wb-pivot-${name}.png`) });
      await send(page, "Graphique du CA par mois");
      const chart = page.locator(".turn-bird").last();
      if (!(await chart.locator(".c2-card svg").count())) problems.push(`${name}: no chart of CA by month`);
      await chart.screenshot({ path: path.join(OUT, `wb-chart-${name}.png`) });
      await page.setViewportSize(vp);

      await page.goto(URL, { waitUntil: "networkidle" });
      await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
      await page.evaluate(() => document.querySelector("#btn-new, [data-new-chat]")?.click());
      await page.setInputFiles("#file-input", bigXlsx());
      await page.waitForTimeout(800);
      await send(page, "quel est le total du CA ?");
      const open = page.locator(".turn-bird").last().locator(".dk-open-wb");
      if (!(await open.count())) problems.push(`${name}: no « Ouvrir comme classeur » on the data card`);
      else {
        const t0 = Date.now();
        await open.click();
        const shown = await page.locator(".wb-viewer .wb-c").first().waitFor({ timeout: 90000 }).then(() => true, () => false); // a loaded machine: the server parse alone can take 30 s
        if (!shown) {
          problems.push(`${name}: the 50 000-row grid did not open (${await page.evaluate(() => document.querySelector(".wb-viewer")?.textContent.slice(0, 120) || "no viewer")})`);
          await page.screenshot({ path: path.join(OUT, `FAIL-50k-${name}.png`) });
          await ctx.close();
          continue;
        }
        const openMs = Date.now() - t0;
        const nodes = await page.evaluate(() => document.querySelectorAll(".wb-viewer *").length);
        if (nodes > 2000) problems.push(`${name}: ${nodes} nodes in the grid`);
        await page.evaluate(() => {
          window.__long = 0;
          new PerformanceObserver((l) => { for (const e of l.getEntries()) if (e.duration > 50) window.__long++; })
            .observe({ type: "longtask", buffered: false });
        });
        for (let i = 0; i < 12; i++) {
          await page.locator(".wb-viewer .wb-grid").evaluate((g, k) => { g.scrollTop = (g.scrollHeight * k) / 12; }, i + 1);
          await page.waitForTimeout(120);
        }
        // the last window arrives from /api/workbook/rows (the server reads the file again: seconds for 50 000 rows)
        const drawn = await page.waitForFunction(() =>
          [...document.querySelectorAll(".wb-viewer .wb-r:not(.is-wbloading) .wb-rh")].some((x) => x.textContent === "50001"),
          null, { timeout: 60000 }).then(() => true, () => false); // prettier-ignore
        if (!drawn) problems.push(`${name}: the end of the 50 000 rows is not drawn`);
        const longs = await page.evaluate(() => window.__long);
        const nodes2 = await page.evaluate(() => document.querySelectorAll(".wb-viewer *").length);
        console.log(`${name}: 50k open ${openMs} ms (server parse included), ${nodes2} nodes, long tasks while scrolling ${longs}`);
        if (nodes2 > 2000) problems.push(`${name}: ${nodes2} nodes after scrolling`);
        if (longs > 0) problems.push(`${name}: ${longs} long task(s) over 50 ms while scrolling`);
        await page.screenshot({ path: path.join(OUT, `wb-50k-${name}.png`) });
      }
    }
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("workbook: ok");
})();
