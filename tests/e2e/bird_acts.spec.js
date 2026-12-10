// « Voir Bird agir » (editor-actions E1, bird-cursor.js): when Bird changes a workbook or a document, its own cursor (a
// pointer with the Bird mark and its name) glides to each target, the target is selected, the change appears, then
// the next step; a live line says what Bird does (« Bird corrige F9… », aria-live polite) with Stop; at the end a
// summary card with « Annuler ce tour ». On the demo server (no model: the harness's rules plan, the fake model of the
// e2e), in light and dark, at 1280 px and 360 px:
//   - the Classeur: « corrige les formules » asked in the Bird panel: the stream's act event starts the replay while the
//     answer is written; mid-action screenshots, a strip of frames of the cursor moving, the cells reached one by one,
//     the summary, « Annuler ce tour » back to v1; Stop shows the rest at once; reduced motion: no glide;
//   - a document: « Ajoute une section Livrables au document »: the cursor goes to the new section, the summary.
// Checks too: no third-party request, no CSP or script error, the cursor hidden from screen readers, no horizontal
// page scroll.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9273 &
//   BIRD_URL=http://127.0.0.1:9273/ SHOTS=/tmp/shots node tests/e2e/bird_acts.spec.js [ONLY=desk-light]
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9273/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const ROOT = path.join(__dirname, "..", "..");
const XLSX = path.join(ROOT, "tests", "fixtures", "data", "classeur_ventes.xlsx");
fs.mkdirSync(path.join(OUT, "frames"), { recursive: true });
const CONFIGS = [
  { name: "desk-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark" },
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "still-light", viewport: { width: 1280, height: 860 }, colorScheme: "light", reducedMotion: "reduce" },
]; // prettier-ignore

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(500);
}

async function send(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
}

/** What Bird's live line said and where its cursor went, recorded in the page as it happens. */
async function record(page) {
  await page.evaluate(() => {
    const log = (window.__bird = { lines: [], spots: new Set(), sels: 0, pending: 0 });
    new MutationObserver(() => {
      const line = document.querySelector(".bird-act-line");
      const t = line?.textContent || "";
      if (t && log.lines.at(-1) !== t) log.lines.push(t);
      const c = document.querySelector(".bird-cursor.is-on");
      if (c) log.spots.add(`${c.style.getPropertyValue("--bx")},${c.style.getPropertyValue("--by")}`);
      log.sels = Math.max(log.sels, document.querySelectorAll(".bird-sel").length);
      log.pending = Math.max(log.pending, document.querySelectorAll(".is-bird-pending").length);
    }).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
  });
}
const recorded = (page) => page.evaluate(() => ({ ...window.__bird, spots: [...window.__bird.spots] }));

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  const shots = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, ...opts } = cfg;
    const phone = cfg.viewport.width < 640;
    const still = cfg.reducedMotion === "reduce";
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    try {
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:")) problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text())) problems.push(`${name}: console ${m.type()}: ${m.text().slice(0, 200)}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    const shot = async (what) => {
      const file = path.join(OUT, `acts-${what}-${name}.png`);
      await page.screenshot({ path: file });
      shots.push(file);
    };
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    // the cursor module is not part of the first screen
    if (await page.evaluate(() => performance.getEntriesByType("resource").some((e) => /bird-cursor/.test(e.name))))
      problems.push(`${name}: bird-cursor loaded on the first screen`);

    // ---- the Classeur
    await page.setInputFiles("#file-input", XLSX);
    await page.waitForTimeout(500);
    await send(page, "vérifie mon fichier Excel");
    await idle(page);
    await page.locator(".turn-bird").last().locator(".wb-card .wb-actions .wb-btn").first().click();
    const dlg = page.locator(".wb-viewer");
    await dlg.locator(".wb-grid").waitFor({ timeout: 15000 });
    await dlg.locator(".wb-ask").click();
    const panel = page.locator(".wb-assist");
    await panel.waitFor({ timeout: 8000 });
    await record(page);
    await panel.locator(".wb-as-input").fill("corrige les formules");
    await panel.locator(".wb-as-input").press("Enter");
    const live = page.locator('.bird-act[data-state="live"]');
    if (!still) {
      await live.waitFor({ timeout: 15000 }).catch(() => problems.push(`${name}: no live line`));
      await page.waitForTimeout(700);
      await shot("sheet-mid");
      // a strip of frames of the cursor moving (the grid only)
      const grid = dlg.locator(".wb-gridwrap");
      for (let i = 0; i < 8; i++) {
        const f = path.join(OUT, "frames", `sheet-${name}-${i}.png`);
        await grid.screenshot({ path: f }).catch(() => {});
        await page.waitForTimeout(110);
      }
      // the answer was still being written when the grid started to move: Bird works live
      const busyAtStart = await page.evaluate(() => window.__bird.lines.length > 0);
      if (!busyAtStart) problems.push(`${name}: the replay did not start while the turn ran`);
    }
    const done = page.locator('.bird-act[data-state="done"]');
    await done.waitFor({ timeout: 30000 }).catch(() => problems.push(`${name}: no summary card`));
    await idle(page);
    const log = await recorded(page);
    if (!still) {
      if (!log.lines.some((x) => x === "Bird corrige F9…")) problems.push(`${name}: the live line never said « Bird corrige F9… » (${log.lines.slice(0, 4).join(" | ")})`);
      if (log.spots.length < 4) problems.push(`${name}: the cursor went to ${log.spots.length} places`);
    } else if (!(await page.locator(".bird-cursor.is-still").count())) problems.push(`${name}: reduced motion without the still cursor`);
    if (log.pending < 1) problems.push(`${name}: no cell waited for its step`);
    if (await page.locator(".is-bird-pending").count()) problems.push(`${name}: cells left hidden after the replay`);
    if ((await page.locator(".bird-cursor").getAttribute("aria-hidden").catch(() => null)) !== "true") problems.push(`${name}: the cursor is not aria-hidden`);
    const title = (await done.locator(".bird-act-title").innerText().catch(() => "")).trim();
    if (title !== "Bird a fait 21 modifications") problems.push(`${name}: summary title « ${title} »`);
    const items = await done.locator(".bird-act-list li").allInnerTexts();
    if (items[0] !== "corrige F9" || !/et 17 autre/.test(items.at(-1) || "")) problems.push(`${name}: summary items ${JSON.stringify(items)}`);
    if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v2") problems.push(`${name}: not v2 after the turn`);
    const cell = await dlg.locator("#wbc-10-6 .wb-t").innerText().catch(() => "");
    if (/DIV/.test(cell)) problems.push(`${name}: F10 still reads ${cell}`);
    await shot("sheet-done");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    if (overflow) problems.push(`${name}: horizontal page scroll`);
    // « Annuler ce tour »: the version before comes back
    await done.locator(".bird-act-undo").click();
    await page.waitForFunction(() => document.querySelector(".wb-viewer .wb-vtop .wb-ver")?.textContent === "v1", null, { timeout: 10000 })
      .catch(() => problems.push(`${name}: « Annuler ce tour » did not bring v1 back`));
    const undone = (await page.locator('.bird-act[data-state="undone"] .bird-act-line').innerText().catch(() => "")).trim();
    if (!/^Tour annulé/.test(undone)) problems.push(`${name}: after undo the line reads « ${undone} »`);
    await shot("sheet-undone");
    await page.locator(".bird-act-close").click({ timeout: 5000 });

    // ---- Stop, pressed the moment the live line shows: every cell appears at once, the summary comes. (The same
    // request again would give the same patch, undone: another one.)
    if (!still && !phone) {
      await page.evaluate(() => {
        const o = new MutationObserver(() => {
          const b = document.querySelector('.bird-act[data-state="live"] .bird-act-stop');
          if (b) {
            o.disconnect();
            window.__stopped = true;
            b.click();
          }
        });
        o.observe(document.body, { subtree: true, childList: true, attributes: true });
      });
      await panel.locator(".wb-as-input").fill("Remplacer les RECHERCHEV par des RECHERCHEX");
      await panel.locator(".wb-as-input").press("Enter");
      await done.waitFor({ timeout: 20000 }).catch(() => problems.push(`${name}: Stop did not end the replay`));
      if (!(await page.evaluate(() => window.__stopped))) problems.push(`${name}: no Stop button to press`);
      if (await page.locator(".is-bird-pending").count()) problems.push(`${name}: cells hidden after Stop`);
      if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v2") problems.push(`${name}: not v2 after the stopped turn`);
      await idle(page);
      await page.locator(".bird-act-close").click({ timeout: 5000 }).catch(() => {});
    }
    await dlg.locator(".wb-close").click().catch(() => {});
    await page.waitForTimeout(400);

    // ---- a document: a section added, the cursor goes there
    await send(page, "Rédige un document Word : note de cadrage pour le projet CRM de l'équipe commerciale");
    await idle(page);
    if (phone && (await page.evaluate(() => !!document.querySelector(".main")?.inert))) await page.locator('#canvas [data-k="close"]').click();
    await send(page, "Ajoute une section Livrables au document");
    if (phone) {
      await idle(page);
      if (!(await page.locator("#canvas:not([hidden])").count())) {
        await page.waitForTimeout(800);
        const act = page.locator("#toasts .toast-action").last();
        if (await act.count()) await act.click();
        else await page.locator(".turn-bird").last().locator('[data-act^="cv-open-"]').last().click();
      }
    }
    const dlive = page.locator('#canvas .bird-act[data-state="live"]');
    // the moment Bird's cursor is on the new section (a short moment: one step)
    if (!still && (await page.locator('#canvas .bird-cursor.is-on').waitFor({ timeout: 20000 }).then(() => true, () => false)))
      await shot("doc-mid");
    void dlive;
    const ddone = page.locator('#canvas .bird-act[data-state="done"]');
    await ddone.waitFor({ timeout: 20000 }).catch(() => problems.push(`${name}: no summary on the document`));
    const spotsBefore = log.spots.length;
    const dlog = await recorded(page);
    if (!still && dlog.spots.length <= spotsBefore) problems.push(`${name}: the cursor did not move on the document`);
    if (!still && !dlog.lines.includes("Bird ajoute la section « Livrables »…")) problems.push(`${name}: the document's live line ${JSON.stringify(dlog.lines.slice(-3))}`);
    const dtitle = (await ddone.locator(".bird-act-title").innerText().catch(() => "")).trim();
    const ditems = await ddone.locator(".bird-act-list li").allInnerTexts();
    if (!/^Bird a fait 1 modification$/.test(dtitle) || !/Livrables/.test(ditems[0] || "")) problems.push(`${name}: document summary « ${dtitle} » ${JSON.stringify(ditems)}`);
    await idle(page);
    await shot("doc-done");
    const heads = await page.locator("#canvas .cv-h1").allInnerTexts();
    await ddone.locator(".bird-act-undo").click();
    await page.waitForFunction((n) => document.querySelectorAll("#canvas .cv-h1").length === n - 1, heads.length, { timeout: 8000 })
      .catch(() => problems.push(`${name}: « Annuler ce tour » did not take the section away`));
    } catch (err) {
      problems.push(`${name}: ${String(err.message || err).split("\n")[0]}`);
      await page.screenshot({ path: path.join(OUT, `acts-error-${name}.png`) }).catch(() => {});
    }
    await ctx.close();
  }
  await browser.close();
  console.log(shots.join("\n"));
  if (problems.length) {
    console.error(`\n${problems.length} problem(s):\n${problems.join("\n")}`);
    process.exit(1);
  }
  console.log("\nall good");
})();
