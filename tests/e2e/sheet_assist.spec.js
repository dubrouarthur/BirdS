// « Demander à Bird » inside the workbook (sheet-assist.js): the person stays on the sheet, a Bird panel opens beside
// the grid (a bottom sheet on a phone) and Bird acts there. On the demo server (no model: the harness's rules plan,
// with the selection as the default range): the panel opens without closing the workbook, the context chip follows
// the selection, « mets en euros » on euros changes nothing (no empty version), « nettoie ça » applies (cells marked,
// counted, the energy line, « Annuler » restores the version), a calculated column, a deletion is previewed then
// applied, a chart is added on the sheet (never over another), a formula is explained inline, Escape closes the panel
// only, Ctrl+I reopens it, F6 moves between grid and panel, an error offers « Réessayer », the exchange is in the
// conversation too. In both of the viewer's places: beside the chat on a laptop (the canvas pane: a column when the
// pane is wide, a bottom sheet when it is narrow), full screen (« Plein écran », remembered), and on a phone.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9251 &
//   BIRD_URL=http://127.0.0.1:9251/ SHOTS=/tmp/shots [AXE=/path/to/axe.min.js] node tests/e2e/sheet_assist.spec.js
// Uses the preinstalled Playwright (require('playwright')). AXE: axe-core's axe.min.js, run when given (no violation
// of the panel's region is accepted). ONLY=<config part>. Checks too: no third-party request, no CSP or script error,
// no horizontal page scroll.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9251/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const AXE = process.env.AXE ? fs.readFileSync(process.env.AXE, "utf8") : "";
const ROOT = path.join(__dirname, "..", "..");
const XLSX = path.join(ROOT, "tests", "fixtures", "data", "classeur_ventes.xlsx");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "desk-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark" },
  { name: "full-light", viewport: { width: 1440, height: 900 }, colorScheme: "light", full: true },
  { name: "m360-light", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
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

/** Select a range of the grid with the keyboard (the active cell first, then Shift+arrows). */
async function selectRange(page, from, to) {
  const grid = page.locator(".wb-viewer .wb-grid");
  await grid.focus();
  await page.keyboard.press("Control+Home");
  for (let c = 1; c < from.c; c++) await page.keyboard.press("ArrowRight");
  for (let r = 1; r < from.r; r++) await page.keyboard.press("ArrowDown");
  for (let c = from.c; c < to.c; c++) await page.keyboard.press("Shift+ArrowRight");
  for (let r = from.r; r < to.r; r++) await page.keyboard.press("Shift+ArrowDown");
  await page.waitForTimeout(250); // the chip follows after 150 ms
}

/** Ask in the panel and wait for the answer to end. */
async function ask(page, text, { shot = null } = {}) {
  const panel = page.locator(".wb-assist");
  const n = await panel.locator(".wb-as-msg.is-bird").count();
  for (let attempt = 0; ; attempt++) {
    // the conversation may still be busy with the turn before (its late events): the panel says so, try again
    await panel.locator(".wb-as-input").fill(text);
    await panel.locator(".wb-as-input").press("Enter");
    const sent = await page.waitForFunction((k) => document.querySelectorAll(".wb-assist .wb-as-msg.is-bird").length > k, n, { timeout: 5000 })
      .then(() => true, () => false);
    if (sent) break;
    if (attempt >= 3) throw new Error(`not sent: « ${await panel.locator(".wb-as-note").innerText()} »`);
  }
  if (shot) await page.screenshot({ path: shot });
  await page.waitForFunction(() => !document.querySelector('.wb-assist .wb-as-msg.is-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(900); // the grid reloads the new version
  return panel.locator(".wb-as-msg.is-bird").last();
}

async function axe(page, problems, name, label) {
  if (!AXE) return;
  await page.evaluate(AXE);
  const res = await page.evaluate(async () =>
    // eslint-disable-next-line no-undef
    (await axe.run(document.querySelector(".wb-viewer"), { resultTypes: ["violations"] })).violations.map((v) => `${v.id} (${v.nodes.length}): ${v.nodes[0]?.target}`));
  for (const v of res) problems.push(`${name}: axe ${label}: ${v}`);
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    const { name, full, ...opts } = cfg;
    const phone = cfg.viewport.width < 640;
    // where the workbook is: beside the chat on a laptop, full screen when chosen (« Plein écran ») or on a phone
    const host = !phone && !full ? "#canvas > .wb-viewer.is-docked" : "dialog.wb-viewer.is-full[open]";
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    let failing = false; // the error case: its 500 is expected
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:"))
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if ((m.type() === "error" && !(failing && /status of 500/.test(m.text()))) || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text().slice(0, 200)}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    if (full) await ctx.addInitScript(() => localStorage.setItem("bird.wb.full", "1"));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    await page.setInputFiles("#file-input", XLSX);
    await page.waitForTimeout(500);
    await send(page, "vérifie mon fichier Excel");
    const card = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
    await card.locator(".wb-actions .wb-btn").first().click();
    const dlg = page.locator(".wb-viewer");
    await dlg.locator(".wb-grid").waitFor({ timeout: 15000 });
    await page.waitForTimeout(400);
    const open = () => page.locator(host).count().then((n) => n === 1);
    if (!(await open())) problems.push(`${name}: the workbook is not in ${host}`);

    // ---- « Demander à Bird »: the panel opens, the workbook stays
    await selectRange(page, { r: 4, c: 5 }, { r: 15, c: 5 }); // E4:E15 (Prix)
    const askBtn = dlg.locator(".wb-ask");
    await askBtn.click();
    const panel = page.locator(".wb-assist");
    await panel.waitFor({ timeout: 8000 });
    if (!(await open())) problems.push(`${name}: the workbook closed on « Demander à Bird »`);
    // the panel's place: a column beside the grid, or a bottom sheet under it (a phone, a narrow pane)
    const place = await page.evaluate(() => {
      const v = document.querySelector(".wb-viewer").getBoundingClientRect();
      const p = document.querySelector(".wb-assist").getBoundingClientRect();
      const g = document.querySelector(".wb-viewer .wb-grid").getBoundingClientRect();
      return { sheet: document.querySelector(".wb-viewer").classList.contains("is-wbsheet"), vw: v.width, pw: p.width,
        beside: p.left >= g.right - 1, under: p.top >= g.bottom - 1, inside: p.left >= v.left - 1 && p.right <= v.right + 1 };
    });
    if (!place.inside) problems.push(`${name}: the panel overflows the workbook ${JSON.stringify(place)}`);
    if (place.sheet ? !place.under : !place.beside) problems.push(`${name}: the panel is neither beside nor under the grid ${JSON.stringify(place)}`);
    if (phone && !place.sheet) problems.push(`${name}: a phone without the bottom sheet`);
    if (place.vw >= 760 && place.sheet) problems.push(`${name}: a bottom sheet in a ${place.vw} px viewer`);
    if ((await askBtn.getAttribute("aria-expanded")) !== "true") problems.push(`${name}: aria-expanded not true`);
    const focused = await page.evaluate(() => document.activeElement?.className || "");
    if (!/wb-as-input/.test(focused)) problems.push(`${name}: focus is on « ${focused} », not the panel's input`);
    // the bar's button asks about the whole workbook: no selection chip, « Utiliser la sélection » brings it
    if (await panel.locator(".wb-as-chip:not(.is-all)").count()) problems.push(`${name}: « Demander à Bird » opened on the selection`);
    if ((await panel.locator(".wb-as-chip.is-all").innerText().catch(() => "")).trim() !== "Tout le classeur") problems.push(`${name}: no « Tout le classeur »`);
    await page.screenshot({ path: path.join(OUT, `sa-all-${name}.png`) });
    await panel.locator(".wb-as-chipback").click();
    const chip = (await panel.locator(".wb-as-chip").innerText()).trim();
    if (chip !== "E4:E15 · Ventes") problems.push(`${name}: chip reads « ${chip} »`);
    await page.screenshot({ path: path.join(OUT, `sa-empty-${name}.png`) });
    await axe(page, problems, name, "empty panel");
    if (!phone && !full) {
      // « Plein écran » with the panel open: the panel goes along (its draft too), then back beside the chat
      await panel.locator(".wb-as-input").fill("brouillon");
      await dlg.locator(".wb-mode").click();
      await page.locator("dialog.wb-viewer.is-full[open] .wb-assist").waitFor({ timeout: 5000 })
        .catch(() => problems.push(`${name}: the panel did not follow to full screen`));
      if ((await panel.locator(".wb-as-input").inputValue()) !== "brouillon") problems.push(`${name}: the draft was lost going full screen`);
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT, `sa-full-${name}.png`) });
      await page.locator("dialog.wb-viewer .wb-mode").click();
      await page.locator("#canvas > .wb-viewer.is-docked .wb-assist").waitFor({ timeout: 5000 })
        .catch(() => problems.push(`${name}: the panel did not come back beside the chat`));
      await panel.locator(".wb-as-input").fill("");
    }

    // the chip and the suggestions follow the selection (B3:D15: labels and quantities → a chart is suggested)
    await selectRange(page, { r: 3, c: 2 }, { r: 15, c: 4 });
    const chip2 = (await panel.locator(".wb-as-chip").innerText()).trim();
    if (chip2 !== "B3:D15 · Ventes") problems.push(`${name}: chip did not follow (« ${chip2} »)`);
    const sugg = await panel.locator(".wb-as-sug").allInnerTexts();
    if (!sugg.includes("Créer un graphique")) problems.push(`${name}: suggestions ${JSON.stringify(sugg)}`);
    await page.screenshot({ path: path.join(OUT, `sa-suggestions-${name}.png`) });

    // ---- « mets en euros » on prices already in euros: nothing to change, no empty version
    await selectRange(page, { r: 4, c: 5 }, { r: 15, c: 5 });
    let msg = await ask(page, "mets en euros");
    // said once: by the answer, or by the card's line when the answer does not say it
    const same = await msg.innerText().catch(() => "");
    const times = (same.match(/Rien à changer/g) || []).length;
    if (times !== 1) problems.push(`${name}: « mets en euros » on euros: « Rien à changer » said ${times} times (« ${same.slice(0, 120)} »)`);
    if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v1") problems.push(`${name}: a version made for nothing`);

    // ---- « nettoie ça » on A4:D15: applied, cells marked, counted, the receipt's energy, then « Annuler ». The demo
    // has no energy figure: this one answer's receipt is given one, to see the line (the rest of the stream is Bird's)
    await selectRange(page, { r: 4, c: 1 }, { r: 15, c: 4 });
    await page.route("**/api/chat", async (r) => {
      const res = await r.fetch();
      const body = (await res.text()).replace('"energy_wh": null, "energy_kind": null', '"energy_wh": 0.42, "energy_kind": "estimated"');
      await r.fulfill({ response: res, body });
    });
    msg = await ask(page, "nettoie ça");
    await page.unroute("**/api/chat");
    const ver = (await msg.locator(".wb-as-ver").innerText().catch(() => "")).replace(/\s+/g, " ");
    if (!/v2/.test(ver) || !/cellules? modifiées?/.test(ver)) problems.push(`${name}: applied block reads « ${ver} »`);
    if (!(await open())) problems.push(`${name}: the workbook closed while Bird answered`);
    const marked = await dlg.locator(".wb-c.is-wbchanged").count();
    if (marked < 2) problems.push(`${name}: ${marked} cells marked as changed`);
    if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v2") problems.push(`${name}: toolbar version is not v2`);
    const said = await panel.locator(".wb-live").innerText();
    if (!/Version 2/.test(said)) problems.push(`${name}: aria-live says « ${said} »`);
    const chipNow = (await panel.locator(".wb-as-chip").innerText()).trim();
    if (!/^[A-D]\d+:[A-D]\d+ · Ventes$/.test(chipNow)) problems.push(`${name}: after the change the chip reads « ${chipNow} »`);
    if (!/0,42/.test(await msg.locator(".wb-as-energy").innerText().catch(() => ""))) problems.push(`${name}: no energy line under the answer`);
    if ((await msg.locator(".wb-as-next .wb-as-sug").count()) < 2) problems.push(`${name}: fewer than 2 next steps`);
    await page.screenshot({ path: path.join(OUT, `sa-applied-${name}.png`) });
    await axe(page, problems, name, "applied");
    await msg.locator(".wb-btn", { hasText: "Annuler" }).click();
    await page.waitForFunction(() => document.querySelector(".wb-viewer .wb-vtop .wb-ver")?.textContent === "v1", null, { timeout: 15000 })
      .catch(() => problems.push(`${name}: « Annuler » did not go back to v1`));
    if (await dlg.locator(".wb-c.is-wbchanged").count()) problems.push(`${name}: cells still marked after « Annuler »`);
    await page.waitForTimeout(300);
    const onRedo = await page.evaluate(() => document.activeElement?.closest?.(".wb-assist") && document.activeElement.textContent);
    if (!/Rétablir/.test(onRedo || "")) problems.push(`${name}: after « Annuler » the focus is on « ${onRedo} », not « Rétablir »`);
    // the undo is kept with the file: the panel and the conversation drawn again never put v2 back
    await page.keyboard.press("Control+i");
    await page.waitForTimeout(200);
    await page.keyboard.press("Control+i");
    await page.waitForTimeout(400);
    if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v1") problems.push(`${name}: v2 came back after a redraw`);
    // Ctrl+I opens on the whole workbook; Alt+I is the selection's shortcut
    if (await panel.locator(".wb-as-chip:not(.is-all)").count()) problems.push(`${name}: Ctrl+I reopened on the selection`);
    await page.keyboard.press("Alt+i");
    await page.waitForTimeout(200);
    if (!(await panel.locator(".wb-as-chip:not(.is-all)").count())) problems.push(`${name}: Alt+I did not bring the selection's chip`);
    const undoneCard = panel.locator(".wb-as-msg.is-bird").last();
    if (!(await undoneCard.locator(".wb-btn", { hasText: "Rétablir" }).count())) problems.push(`${name}: the undone card lost « Rétablir »`);
    const logLen = await page.evaluate(() => {
      const c = JSON.parse(localStorage.getItem(`bird.conv.${localStorage.getItem("bird.current")}`) || "null");
      return c ? (c.attachments || []).map((a) => [(a.wb?.patches || []).length, (a.wb?.undone || []).length]) : null;
    });
    if (logLen && !logLen.some(([n, u]) => n === 0 && u === 1)) problems.push(`${name}: stored log after undo ${JSON.stringify(logLen)}`);

    // ---- a calculated column (the suggestion starts the request, the person finishes it)
    await selectRange(page, { r: 4, c: 6 }, { r: 15, c: 6 });
    const addCol = panel.locator('.wb-as-sug[data-sugg="addColumn"]');
    if (await addCol.count()) await addCol.click();
    else problems.push(`${name}: no « Ajouter une colonne calculée »`);
    const started = await panel.locator(".wb-as-input").inputValue();
    if (started !== "Ajoute une colonne ") problems.push(`${name}: the column request starts with « ${started} »`);
    msg = await ask(page, "Ajoute une colonne Montant = Qté * Prix", { shot: path.join(OUT, `sa-streaming-${name}.png`) });
    const head = await dlg.locator(".wb-ch .wb-hname", { hasText: "Montant" }).count();
    if (!head) problems.push(`${name}: no « Montant » column on the grid`);
    if (!/v2/.test(await msg.locator(".wb-as-ver").innerText().catch(() => ""))) problems.push(`${name}: the column is not v2`);

    // ---- a deletion: previewed on the grid, then applied
    msg = await ask(page, "supprime les doublons");
    const dedupeTurn = await msg.getAttribute("data-turn");
    if (!(await msg.locator(".wb-as-change.is-confirm").count())) problems.push(`${name}: no confirmation for a deletion`);
    else {
      await msg.locator(".wb-btn", { hasText: "Aperçu" }).click();
      await dlg.locator(".wb-preview:not([hidden])").waitFor({ timeout: 10000 }).catch(() => problems.push(`${name}: no preview banner`));
      const bannerText = await dlg.locator(".wb-preview").innerText().catch(() => "");
      if (!/non appliqué/.test(bannerText)) problems.push(`${name}: banner reads « ${bannerText} »`);
      if ((await dlg.locator(".wb-vtop .wb-ver").innerText()) !== "v2") problems.push(`${name}: the preview changed the version`);
      await page.screenshot({ path: path.join(OUT, `sa-preview-${name}.png`) });
      await msg.locator(".wb-btn", { hasText: "Appliquer" }).click();
      await page.waitForFunction(() => document.querySelector(".wb-viewer .wb-vtop .wb-ver")?.textContent === "v3", null, { timeout: 15000 })
        .catch(() => problems.push(`${name}: « Appliquer » did not make v3`));
      if (await dlg.locator(".wb-preview:not([hidden])").count()) problems.push(`${name}: preview banner left after applying`);
      await page.waitForTimeout(300);
      const onUndo = await page.evaluate(() => document.activeElement?.closest?.(".wb-assist") && document.activeElement.textContent);
      if (!/Annuler/.test(onUndo || "")) problems.push(`${name}: after « Appliquer » the focus is on « ${onUndo} »`);
      if (phone && !(await panel.evaluate((p) => p.classList.contains("is-peek")))) problems.push(`${name}: the sheet did not lower after « Appliquer »`);
      await page.screenshot({ path: path.join(OUT, `sa-confirmed-${name}.png`) });
      // the count keeps its own zeros (10 modified cells never read « 1 cellules »): plural wording needs a count > 1
      const v3card = await panel.locator(".wb-as-change", { hasText: "v3" }).last().innerText().catch(() => "");
      const m3 = /(\d[\d   ]*) cellules? modifiées?/.exec(v3card);
      if (!m3) problems.push(`${name}: the v3 card reads « ${v3card} »`);
      else if (/cellules/.test(m3[0]) && Number(m3[1].replace(/\D/g, "")) < 2) problems.push(`${name}: v3 card count « ${m3[0]} »`);
      // only the last version offers « Annuler »: the card of v2 no longer does
      const undos = await panel.locator(".wb-as-change .wb-btn", { hasText: "Annuler" }).count();
      if (undos !== 1) problems.push(`${name}: ${undos} « Annuler » in the panel after v3`);
    }

    // ---- a chart on the sheet, from the selection's suggestion
    const charts0 = await dlg.locator(".wb-chartbox").count();
    await selectRange(page, { r: 3, c: 3 }, { r: 14, c: 4 });
    const chartSugg = panel.locator('.wb-as-sug[data-sugg="chart"]');
    if (!(await chartSugg.count())) problems.push(`${name}: no « Créer un graphique » on C3:D14`);
    else {
      await chartSugg.click();
      await page.waitForFunction(() => !document.querySelector('.wb-assist .wb-as-msg.is-bird[aria-busy="true"]'), null, { timeout: 60000 });
      await page.waitForTimeout(1200);
      const charts1 = await dlg.locator(".wb-chartbox").count();
      if (charts1 !== charts0 + 1) problems.push(`${name}: ${charts0} → ${charts1} charts on the sheet`);
      if (!(await dlg.locator(".wb-chartbox.is-new svg").count())) problems.push(`${name}: the new chart is not shown`);
      await page.screenshot({ path: path.join(OUT, `sa-chart-${name}.png`) });
      const over = await dlg.evaluate((d) => {
        const r = [...d.querySelectorAll(".wb-chartbox")].map((n) => ({ at: n.dataset.at, ...n._at }));
        return r.filter((a, i) => r.some((b, j) => j > i && Math.abs(a.r - b.r) < 18 && Math.abs(a.c - b.c) < 9)).map((a) => a.at);
      });
      if (over.length) problems.push(`${name}: charts drawn over one another at ${over.join(", ")}`);
      const asked = panel.locator(`.wb-as-msg[data-turn="${dedupeTurn}"]`);
      if (await asked.locator(".wb-btn", { hasText: "Appliquer" }).count()) problems.push(`${name}: the applied deletion asks again`);
      if (!(await asked.locator(".wb-as-ver").count())) problems.push(`${name}: the applied deletion shows no version`);
    }

    // ---- a formula explained inline
    await selectRange(page, { r: 5, c: 7 }, { r: 5, c: 7 }); // G5
    const ex = panel.locator('.wb-as-sug[data-sugg="explain"]');
    if (!(await ex.count())) {
      problems.push(`${name}: no « Expliquer cette formule » on G5 (chip « ${await panel.locator(".wb-as-chip").innerText().catch(() => "")} », ${JSON.stringify(await panel.locator(".wb-as-sug").allInnerTexts())})`);
      await page.screenshot({ path: path.join(OUT, `sa-explain-missing-${name}.png`) });
    }
    else {
      await ex.click();
      await page.waitForFunction(() => !document.querySelector('.wb-assist .wb-as-msg.is-bird[aria-busy="true"]'), null, { timeout: 60000 });
      await page.waitForTimeout(500);
      const exp = panel.locator(".wb-as-msg.is-bird").last().locator(".wb-as-explain");
      if (!(await exp.locator("code.wb-f").count())) problems.push(`${name}: the formula is not shown inline`);
      await page.screenshot({ path: path.join(OUT, `sa-explain-${name}.png`) });
    }

    // ---- keyboard: Escape closes the panel only, Ctrl+I reopens it, F6 moves between grid and panel
    await panel.locator(".wb-as-input").focus();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    if (await page.locator(".wb-assist").count()) problems.push(`${name}: Escape did not close the panel`);
    if (!(await open())) problems.push(`${name}: Escape closed the workbook`);
    const back = await page.evaluate(() => document.activeElement?.classList.contains("wb-ask"));
    if (!back) problems.push(`${name}: focus did not return to « Demander à Bird »`);
    await page.keyboard.press("Control+i");
    await page.waitForTimeout(300);
    if (!(await page.locator(".wb-assist").count())) problems.push(`${name}: Ctrl+I did not reopen the panel`);
    if ((await panel.locator(".wb-as-msg.is-bird").count()) < 5) problems.push(`${name}: the panel lost its exchanges`);
    await page.keyboard.press("F6");
    if (!(await page.evaluate(() => document.activeElement?.classList.contains("wb-grid")))) problems.push(`${name}: F6 did not reach the grid`);
    await page.keyboard.press("F6");
    if (!(await page.evaluate(() => document.activeElement?.classList.contains("wb-as-input")))) problems.push(`${name}: F6 did not reach the panel`);

    // ---- an error: the panel says it where the person looks
    failing = true;
    await page.route("**/api/chat", (r) => r.fulfill({ status: 500, contentType: "application/json", body: '{"error":{"code":"internal","message":"x"}}' }));
    await ask(page, "trie par CA décroissant").catch(() => problems.push(`${name}: no answer after an error`));
    if (!(await panel.locator(".wb-as-msg.is-bird").last().locator(".wb-as-error").count())) problems.push(`${name}: no error in the panel`);
    await page.screenshot({ path: path.join(OUT, `sa-error-${name}.png`) });
    await page.unroute("**/api/chat");
    failing = false;
    const nBird = await panel.locator(".wb-as-msg.is-bird").count();
    await panel.locator(".wb-as-retry").last().click();
    await page.waitForFunction((k) => document.querySelectorAll(".wb-assist .wb-as-msg.is-bird").length > k, nBird, { timeout: 15000 })
      .catch(() => problems.push(`${name}: « Réessayer » sent nothing`));
    await page.waitForFunction(() => !document.querySelector('.wb-assist .wb-as-msg.is-bird[aria-busy="true"]'), null, { timeout: 60000 });
    if (await panel.locator(".wb-as-msg.is-bird").last().locator(".wb-as-error").count()) problems.push(`${name}: the retry failed too`);

    if (phone) {
      await panel.locator(".wb-as-grab").click();
      await page.waitForTimeout(200);
      if (await panel.locator(".wb-as-log").isVisible()) problems.push(`${name}: the bottom sheet does not collapse`);
      await page.screenshot({ path: path.join(OUT, `sa-collapsed-${name}.png`) });
      await panel.locator(".wb-as-grab").click();
    }
    const [sw, cw] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (sw > cw + 1) problems.push(`${name}: horizontal scroll ${sw} > ${cw}`);
    const [dsw, dcw] = await dlg.evaluate((d) => [d.scrollWidth, d.clientWidth]);
    if (dsw > dcw + 1) problems.push(`${name}: the workbook scrolls sideways ${dsw} > ${dcw}`);

    // ---- the exchanges are in the conversation too, the range named on the question
    await page.keyboard.press("Escape"); // the panel
    await page.keyboard.press("Escape"); // the workbook
    await page.waitForTimeout(400);
    const scoped = await page.locator(".turn-user .bubble-scope").count();
    if (scoped < 5) problems.push(`${name}: ${scoped} scoped questions in the conversation`);
    if (!(await page.locator(".turn-user .bubble-scope", { hasText: "E4:E15 · Ventes" }).count())) problems.push(`${name}: no « E4:E15 · Ventes » in the chat`);
    await page.screenshot({ path: path.join(OUT, `sa-chat-${name}.png`) });
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("sheet_assist: all checks passed");
})();
