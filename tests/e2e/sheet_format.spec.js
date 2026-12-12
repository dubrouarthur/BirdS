// The spreadsheet's editing pass (07/12/2026, the owner's ask: « mettre en forme », « Demander à Bird » on the whole
// workbook, an icon beside the selection, several items selected as in Excel, tables of the chat into the editor):
//   1. « Mise en forme »: bold, italic, underline, text and fill colours, alignment, wrap, number formats and
//      decimals, clear — each a version (the same validated patch as an edit), drawn by the grid, undone by Ctrl+Z;
//      a toolbar in a wide pane, a popover behind « Mise en forme » in a narrow one;
//   2. the bar's « Demander à Bird » opens the panel on the whole workbook (no selection chip);
//   3. the button at the selection's corner opens it with the selection's chip (Alt+I too), never over the selected
//      cells, hidden while a cell is typed in;
//   4. drag, Shift + click, Ctrl + click, column and row heads, the corner, Ctrl+A, Shift / Ctrl + Space, the status
//      line over several ranges, a grip for a finger;
//   5. a table of an answer opens in the spreadsheet in one click, numbers as numbers (« 1 234,5 », « 12 % »).
// 1280 px and 360 px, light and dark; no third-party request, no CSP or script error, no horizontal page scroll.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9377 &
//   .venv/bin/python tests/e2e/sheet_tables_server.py 9379 &
//   BIRD_URL=http://127.0.0.1:9377/ TABLES_URL=http://127.0.0.1:9379/ SHOTS=/tmp/shots node tests/e2e/sheet_format.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part>.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
const TABLES = process.env.TABLES_URL || "http://127.0.0.1:9379/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
const XLSX = path.join(__dirname, "..", "fixtures", "data", "classeur_ventes.xlsx");
fs.mkdirSync(OUT, { recursive: true });
const CONFIGS = [
  { name: "desk-light", viewport: { width: 1280, height: 860 }, colorScheme: "light" },
  { name: "desk-dark", viewport: { width: 1280, height: 860 }, colorScheme: "dark" },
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

function watch(page, base, name, problems) {
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(base) && !/^(data|blob|about):/.test(u)) problems.push(`${name}: third-party request ${u}`);
  });
  page.on("console", (m) => {
    if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text())) problems.push(`${name}: console ${m.type()}: ${m.text().slice(0, 200)}`);
  });
  page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
}

const noSideScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

(async () => {
  const launch = () => chromium.launch({ args: ["--disable-dev-shm-usage", "--single-process", "--no-zygote"] });
  const problems = [];
  for (const cfg of CONFIGS) {
    const { name, ...opts } = cfg;
    if (ONLY && !name.includes(ONLY)) continue;
    const phone = !!cfg.isMobile;
    const bad = (what) => problems.push(`${name}: ${what}`);
    let browser = await launch(); // one browser per page (a single-process Chromium does not outlive its context)
    const ctx = await browser.newContext({ locale: "fr-FR", permissions: ["clipboard-read", "clipboard-write"], ...opts });
    const page = await ctx.newPage();
    watch(page, URL, name, problems);
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    await page.setInputFiles("#file-input", XLSX);
    await page.waitForTimeout(500);
    await send(page, "vérifie mon fichier Excel");
    await page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading) .wb-actions .wb-btn").first().click();
    const v = page.locator(".wb-viewer");
    await v.locator(".wb-grid").waitFor({ timeout: 15000 });
    await page.waitForTimeout(500);
    const cell = (r, c) => v.locator(`#wbc-${r}-${c}`);
    const box = (r, c) => cell(r, c).boundingBox();
    const nameBox = async () => (await v.locator(".wb-namebox").innerText()).trim();
    const version = async () => (await v.locator(".wb-vtop .wb-ver").innerText().catch(() => "")).trim();
    const settle = () => page.waitForTimeout(700);
    /** A range drawn with the mouse (a laptop) or with a tap then the grip (a phone). */
    const drag = async (a, b, mods = []) => {
      if (phone) {
        // the format popover of a narrow pane lies over the grid: closed first, as a person would
        if (await v.locator(".wb-formula.is-fmtopen").count()) await v.locator(".wb-fmt-toggle").click();
        // a narrow screen: the range's columns scrolled into view
        await v.locator(".wb-grid").evaluate((g) => { g.scrollLeft = 0; g.scrollTop = 0; });
        await page.waitForTimeout(120);
        await cell(b.r, b.c).evaluate((el) => el.scrollIntoView({ block: "nearest", inline: "nearest" }));
        await page.waitForTimeout(150);
      }
      const p = await box(a.r, a.c);
      const q = await box(b.r, b.c);
      if (phone) {
        await page.touchscreen.tap(p.x + p.width / 2, p.y + p.height / 2);
        await page.waitForTimeout(150);
        const g = await v.locator(".wb-selgrip").boundingBox();
        if (!g) { await page.screenshot({ path: path.join(OUT, `FAIL-grip-${name}.png`) }); return bad(`no grip at the selection's corner after a tap (${await nameBox()}; ${await page.evaluate(() => document.activeElement?.className)})`); }
        await page.mouse.move(g.x + g.width / 2, g.y + g.height / 2);
        await page.mouse.down();
        await page.mouse.move(q.x + q.width / 2, q.y + q.height / 2, { steps: 6 });
        await page.mouse.up();
      } else {
        for (const m of mods) await page.keyboard.down(m);
        await page.mouse.move(p.x + 12, p.y + p.height / 2);
        await page.mouse.down();
        await page.mouse.move(q.x + 12, q.y + q.height / 2, { steps: 6 });
        await page.mouse.up();
        for (const m of mods) await page.keyboard.up(m);
      }
      await page.waitForTimeout(250);
    };
    /** The format bar: in view in a wide pane, behind its button in a narrow one. */
    const fmt = async (key) => {
      const btn = v.locator(`.wb-fmt [data-fmt="${key}"]`);
      if (!(await btn.isVisible())) await v.locator(".wb-fmt-toggle").click();
      return btn;
    };
    const press = async (key) => {
      await (await fmt(key)).click();
      await settle();
    };
    const pick = async (key, color) => {
      await (await fmt(key)).click();
      await v.locator(`.wb-fpick[open] .wb-swatch[data-color="${color}"]`).click();
      await settle();
    };

    // The selection action belongs beside the address on phones. A4 used to cover B5.
    if (phone) {
      await cell(4, 1).tap();
      const ask = v.locator(".wb-fline .wb-askfloat");
      if ((await ask.getAttribute("aria-label")) !== "Demander à Bird sur A4") bad("wrong cell for mobile assistance");
      const fbar = v.locator(".wb-fbar");
      const before = await fbar.boundingBox();
      await fbar.focus();
      const typing = await fbar.boundingBox();
      if (await ask.isVisible() || typing.x !== before.x || typing.width !== before.width) bad("formula shifted while editing");
      await page.keyboard.press("Escape");
      const b = await box(5, 2);
      await page.touchscreen.tap(b.x + 16, b.y + b.height / 2);
      if ((await nameBox()) !== "B5" || await v.locator(".wb-assist").isVisible()) bad("the selection action intercepted B5");
      await page.setViewportSize({ width: 760, height: 480 });
      await v.locator(".wb-selfloat .wb-askfloat").waitFor({ timeout: 3000 });
      await page.setViewportSize(opts.viewport);
      await ask.waitFor({ timeout: 3000 });
      if ((await nameBox()) !== "B5") bad("the selection changed on rotation");
    }

    // ---- 4. several items selected, as in Excel
    await drag({ r: 4, c: 2 }, { r: 8, c: 3 });
    if ((await nameBox()) !== "B4:C8") bad(`a drag selects « ${await nameBox()} », not B4:C8`);
    const outline = await page.evaluate(() => {
      const q = (id) => document.getElementById(id);
      const cs = (el) => getComputedStyle(el);
      return { tl: q("wbc-4-2").className, br: q("wbc-8-3").className, tint: cs(q("wbc-5-3"), "::before").content,
        shadow: cs(q("wbc-4-2")).boxShadow, heads: document.querySelectorAll(".wb-ch.is-on").length, rows: document.querySelectorAll(".wb-rh.is-on").length };
    });
    if (!/sel-t/.test(outline.tl) || !/sel-l/.test(outline.tl) || !/sel-b/.test(outline.br) || !/sel-r/.test(outline.br)) bad(`no outline on the range's corners ${JSON.stringify(outline)}`);
    if (outline.heads !== 2 || outline.rows !== 5) bad(`the heads of the selection are not marked ${JSON.stringify(outline)}`);
    if ((await v.locator(".wb-c.is-wbsel").count()) !== 10) bad("B4:C8 is not 10 selected cells");
    if (!phone) {
      await drag({ r: 4, c: 4 }, { r: 8, c: 4 }, ["Control"]); // + D4:D8
      if ((await nameBox()) !== "D4:D8 +1") bad(`Ctrl + drag: the name box reads « ${await nameBox()} »`);
      if ((await v.locator(".wb-c.is-wbsel").count()) !== 15) bad("two ranges are not 15 selected cells");
      const status = await v.locator(".wb-status").innerText();
      if (!/Somme 41\b/.test(status) || !/Nb 15/.test(status)) bad(`the status line over two ranges reads « ${status} »`);
      await page.keyboard.press("Control+c");
      await page.waitForTimeout(200);
      if (!(await page.locator(".toast", { hasText: "sélection multiple" }).count())) bad("copy on a multiple selection says nothing");
      await page.screenshot({ path: path.join(OUT, `sheet-multi-${name}.png`) });
      // Shift + click extends the active range from its anchor
      await cell(5, 2).click();
      await cell(9, 4).click({ modifiers: ["Shift"] });
      if ((await nameBox()) !== "B5:D9") bad(`Shift + click: « ${await nameBox()} »`);
      // a single range copies as before (tab-separated)
      await cell(4, 2).click();
      await cell(5, 3).click({ modifiers: ["Shift"] });
      await page.keyboard.press("Control+c");
      const tsv = await page.evaluate(() => navigator.clipboard.readText()).catch(() => null);
      if (tsv !== null && tsv !== "Nord\tAlpha\nSud\tBeta") bad(`copy of B4:C5 gives ${JSON.stringify(tsv)}`);
      // a column's letter, Shift and Ctrl on it, a row's number, the corner, the keyboard
      await v.locator('.wb-ch[data-c="4"] .wb-letter').click();
      if ((await nameBox()) !== "D:D") bad(`a click on D: « ${await nameBox()} »`);
      if (!/Somme/.test(await v.locator(".wb-status").innerText())) bad("no sum for a whole column");
      await v.locator('.wb-ch[data-c="5"] .wb-letter').click({ modifiers: ["Shift"] });
      if ((await nameBox()) !== "D:E") bad(`Shift + click on E: « ${await nameBox()} »`);
      await v.locator('.wb-ch[data-c="2"] .wb-letter').click({ modifiers: ["Control"] });
      if ((await nameBox()) !== "B:B +1") bad(`Ctrl + click on B: « ${await nameBox()} »`);
      await v.locator('.wb-rh[data-r="5"]').click();
      if (!/^5:5$/.test(await nameBox())) bad(`a click on row 5: « ${await nameBox()} »`);
      await v.locator('.wb-rh[data-r="7"]').click({ modifiers: ["Shift"] });
      if (!/^5:7$/.test(await nameBox())) bad(`Shift + click on row 7: « ${await nameBox()} »`);
      await v.locator(".wb-corner").click();
      const all = await nameBox();
      if (!/^A1:[A-Z]+\d+$/.test(all)) bad(`the corner: « ${all} »`);
      await cell(6, 3).click();
      await page.keyboard.press("Control+a");
      if ((await nameBox()) !== all) bad(`Ctrl+A: « ${await nameBox()} »`);
      await cell(6, 3).click();
      await page.keyboard.press("Shift+Space");
      if ((await nameBox()) !== "6:6") bad(`Shift+Space: « ${await nameBox()} »`);
      await cell(6, 3).click();
      await page.keyboard.press("Control+Space");
      if ((await nameBox()) !== "C:C") bad(`Ctrl+Space: « ${await nameBox()} »`);
      const nodes = await page.evaluate(() => document.querySelectorAll(".wb-viewer *").length);
      if (nodes > 2000) bad(`${nodes} nodes in the viewer`);
      // ten ranges at most: an eleventh Ctrl + click keeps the selection as it is and says so (a toast)
      await cell(4, 2).click();
      for (let i = 0; i < 9; i++) await cell(4 + ((i + 1) % 5), 2 + ((i + 1) % 3)).click({ modifiers: ["Control"] });
      const ten = await nameBox();
      if (!/ \+9$/.test(ten)) bad(`ten Ctrl + clicks: the name box reads « ${ten} »`);
      await cell(9, 5).click({ modifiers: ["Control"] });
      await page.waitForTimeout(200);
      if ((await nameBox()) !== ten) bad(`an 11th Ctrl + click changed the selection: « ${ten} » → « ${await nameBox()} »`);
      if (!(await page.locator(".toast", { hasText: "Dix plages au plus" }).count())) bad("an 11th Ctrl + click says nothing in view");
      await page.screenshot({ path: path.join(OUT, `sheet-ten-ranges-${name}.png`) });
    } else await page.screenshot({ path: path.join(OUT, `sheet-multi-${name}.png`) });

    // ---- 3. the button at the selection's corner
    await drag({ r: 4, c: 2 }, { r: 8, c: 3 });
    const float = v.locator(".wb-askfloat");
    if (!(await float.isVisible())) bad("no « Demander à Bird » at the selection's corner");
    if ((await float.getAttribute("aria-label")) !== "Demander à Bird sur B4:C8") bad(`the corner button is labelled « ${await float.getAttribute("aria-label")} »`);
    const over = await page.evaluate(() => {
      const b = document.querySelector(".wb-askfloat").getBoundingClientRect();
      return [...document.querySelectorAll(".wb-c.is-wbsel")].some((el) => {
        const r = el.getBoundingClientRect();
        return b.left < r.right - 1 && b.right > r.left + 1 && b.top < r.bottom - 1 && b.bottom > r.top + 1;
      });
    });
    if (over) bad("the corner button covers selected cells");
    if (phone) {
      const button = await float.boundingBox();
      const grid = await v.locator(".wb-grid").boundingBox();
      if (button.y + button.height > grid.y) bad("the selection action covers the grid");
    }
    if (!phone) {
      // it follows the scroll; it steps aside while a cell is typed in; an empty cell alone has none
      const y0 = (await float.boundingBox()).y;
      await v.locator(".wb-grid").evaluate((g) => { g.scrollTop = 28; });
      await page.waitForTimeout(150);
      const y1 = (await float.boundingBox())?.y;
      if (!(Math.abs(y0 - 28 - y1) <= 2)) bad(`the corner button did not follow the scroll (${y0} → ${y1})`);
      await v.locator(".wb-grid").evaluate((g) => { g.scrollTop = 0; });
      await v.locator(".wb-fbar").focus();
      if (await float.isVisible()) bad("the corner button stays while a cell is typed in");
      await page.keyboard.press("Escape");
      await cell(20, 3).click();
      if (await float.isVisible()) bad("a corner button on an empty cell");
      await cell(5, 3).click();
      if (!(await float.isVisible())) bad("no corner button on a filled cell");
      await drag({ r: 4, c: 2 }, { r: 8, c: 3 });
    }

    // ---- 1. « Mise en forme » (the selection is B4:C8)
    const v0 = await version();
    if (!phone && !(await v.locator(".wb-fmt").isVisible())) bad("the format bar is not in view on a laptop");
    if (phone && (await v.locator(".wb-fmt").isVisible())) bad("the format bar is not folded on a phone");
    await press("bold");
    if (!/is-bold/.test(await cell(4, 2).getAttribute("class"))) bad("bold is not drawn");
    if (!phone && (await version()) !== "v2") bad(`bold made « ${await version()} » (from ${v0})`);
    if ((await (await fmt("bold")).getAttribute("aria-pressed")) !== "true") bad("the bold button is not pressed");
    if ((await nameBox()) !== "B4:C8") bad(`the selection is lost after a format (« ${await nameBox()} »)`);
    await press("italic");
    await press("underline");
    await pick("fill", "#FFF2CC");
    await pick("color", "#C00000");
    await press("center");
    const look = await page.evaluate(() => {
      const el = document.getElementById("wbc-4-2");
      const cs = getComputedStyle(el);
      return { cls: el.className, bg: cs.backgroundColor, fg: cs.color, align: getComputedStyle(el.querySelector(".wb-t")).textAlign };
    });
    if (!/is-ital/.test(look.cls) || !/is-under/.test(look.cls)) bad(`italic / underline not drawn ${look.cls}`);
    if (look.bg !== "rgb(255, 242, 204)") bad(`the fill is ${look.bg}`);
    if (look.fg !== "rgb(192, 0, 0)") bad(`the text colour is ${look.fg}`);
    if (look.align !== "center") bad(`the alignment is ${look.align}`);
    // numbers: D4:D8 in euros, a decimal more, one fewer
    await drag({ r: 4, c: 4 }, { r: 8, c: 4 });
    await (await fmt("number")).selectOption("euro");
    await settle();
    let d4 = (await cell(4, 4).innerText()).replace(/\s/g, " ");
    if (d4 !== "12,00 €") bad(`« Euro » shows « ${d4} »`);
    await press("more");
    d4 = (await cell(4, 4).innerText()).replace(/\s/g, " ");
    if (d4 !== "12,000 €") bad(`a decimal more shows « ${d4} »`);
    await press("fewer");
    await press("fewer");
    d4 = (await cell(4, 4).innerText()).replace(/\s/g, " ");
    if (d4 !== "12,0 €") bad(`a decimal fewer shows « ${d4} »`);
    await (await fmt("number")).selectOption("percent");
    await settle();
    if ((await cell(4, 4).innerText()).replace(/\s/g, " ") !== "1200%") bad(`« Pourcentage » shows « ${await cell(4, 4).innerText()} »`);
    await (await fmt("number")).selectOption("thousands");
    await settle();
    // wrap: a text longer than its column goes on two lines (D4:D8 are short numbers: a sentence typed in C18 is not)
    await press("wrap");
    if ((await (await fmt("wrap")).getAttribute("aria-pressed")) !== "true") bad("the wrap button is not pressed");
    if (phone && (await v.locator(".wb-formula.is-fmtopen").count())) await v.locator(".wb-fmt-toggle").click();
    await cell(18, 3).click();
    await v.locator(".wb-fbar").fill("Un texte bien plus long que sa colonne");
    await v.locator(".wb-fbar").press("Enter");
    await settle();
    await press("wrap");
    const wrapped = await page.evaluate(() => {
      const el = document.getElementById("wbc-18-3");
      return { cls: el.className, lines: Math.round(el.querySelector(".wb-t").getBoundingClientRect().height / parseFloat(getComputedStyle(el.querySelector(".wb-t")).lineHeight)) };
    });
    if (!/is-wrap/.test(wrapped.cls) || wrapped.lines < 2) bad(`wrap is not drawn on a long text ${JSON.stringify(wrapped)}`);
    await drag({ r: 4, c: 2 }, { r: 8, c: 3 });
    if (phone && !(await v.locator(".wb-fmt").isVisible())) await v.locator(".wb-fmt-toggle").click();
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(OUT, `sheet-format-${name}.png`) });
    if (!phone) {
      // the colour list, open
      await (await fmt("fill")).click();
      await page.waitForTimeout(150);
      await page.screenshot({ path: path.join(OUT, `sheet-format-colours-${name}.png`) });
      await page.keyboard.press("Escape");
      // the keyboard: Ctrl+B toggles bold on the selection, Ctrl+I stays « Demander à Bird »
      await v.locator(".wb-grid").focus();
      const before = await version();
      const sideWas = await page.evaluate(() => document.body.classList.contains("side-open"));
      await page.keyboard.press("Control+b");
      await settle();
      if ((await page.evaluate(() => document.body.classList.contains("side-open"))) !== sideWas) bad("Ctrl+B in the grid also folds or opens the chat's sidebar");
      if (/is-bold/.test(await cell(4, 2).getAttribute("class"))) bad("Ctrl+B did not remove the bold");
      if ((await version()) === before) bad("Ctrl+B made no version");
      // « Annuler » (Ctrl+Z) undoes a format like any change
      await page.keyboard.press("Control+z");
      await settle();
      if (!/is-bold/.test(await cell(4, 2).getAttribute("class"))) bad("Ctrl+Z did not bring the bold back");
      if ((await version()) !== before) bad(`Ctrl+Z left « ${await version()} », not ${before}`);
      // the toolbar is one tab stop; the arrows move inside; the focus stays on the pressed button
      await (await fmt("bold")).focus();
      await page.keyboard.press("ArrowRight");
      if ((await page.evaluate(() => document.activeElement?.dataset.fmt)) !== "italic") bad("ArrowRight does not move in the toolbar");
      await page.keyboard.press("Enter");
      await settle();
      if ((await page.evaluate(() => document.activeElement?.dataset.fmt)) !== "italic") bad("the focus left the format button after its change");
    }
    // clear: the default look again
    await press("clear");
    const cleared = await page.evaluate(() => {
      const el = document.getElementById("wbc-4-2");
      return { cls: el.className, bg: getComputedStyle(el).backgroundColor };
    });
    if (/is-bold|is-ital|has-bg|has-fg|al-c/.test(cleared.cls)) bad(`« Effacer la mise en forme » left ${cleared.cls}`);
    if (!(await noSideScroll(page))) bad("the page scrolls sideways with the format bar");
    if (phone && (await v.locator(".wb-fmt").isVisible())) await v.locator(".wb-fmt-toggle").click();

    // ---- 2. the bar's « Demander à Bird »: the whole workbook, no selection chip, even with cells selected
    await v.locator(".wb-ask").click();
    const panel = page.locator(".wb-assist");
    await panel.waitFor({ timeout: 8000 });
    await page.waitForTimeout(350);
    if (await panel.locator(".wb-as-chip:not(.is-all)").count()) bad("the bar's « Demander à Bird » opens with a selection chip");
    if ((await panel.locator(".wb-as-chip.is-all").innerText()).trim() !== "Tout le classeur") bad("no « Tout le classeur » in the panel");
    if (await panel.locator(".wb-as-sug").count()) bad("suggestions for a selection on a whole-workbook request");
    await page.screenshot({ path: path.join(OUT, `sheet-ask-all-${name}.png`) });
    await panel.locator(".wb-as-close").click();
    await page.waitForTimeout(300);
    // ---- 3. the corner button: the panel with the selection's chip
    await drag({ r: 4, c: 2 }, { r: 8, c: 3 });
    if (phone) await float.tap();
    else await float.click();
    await panel.waitFor({ timeout: 8000 });
    await page.waitForTimeout(350);
    const chip = (await panel.locator(".wb-as-chip:not(.is-all) .wb-as-chiptext").innerText().catch(() => "")).trim();
    if (chip !== "B4:C8 · Ventes") bad(`the corner button opens with the chip « ${chip} »`);
    if (!/wb-as-input/.test(await page.evaluate(() => document.activeElement?.className || ""))) bad("the focus is not in the panel's input");
    await page.screenshot({ path: path.join(OUT, `sheet-ask-sel-${name}.png`) });
    if (phone) {
      await panel.locator(".wb-as-chipx").tap();
      await panel.locator(".wb-as-chipback").tap();
      if ((await panel.locator(".wb-as-chiptext").innerText()).trim() !== chip) bad("the mobile panel lost the selection");
    }
    if (!phone) {
      // the bar's button on an open panel closes it; Ctrl+I opens on the workbook, Alt+I on the selection
      await panel.locator(".wb-as-close").click();
      await v.locator(".wb-grid").focus();
      await page.keyboard.press("Control+i");
      await panel.waitFor({ timeout: 8000 });
      await page.waitForTimeout(300);
      if (await panel.locator(".wb-as-chip:not(.is-all)").count()) bad("Ctrl+I opens with a selection chip");
      await v.locator(".wb-grid").focus();
      await page.keyboard.press("Alt+i");
      await page.waitForTimeout(300);
      if (!(await panel.locator(".wb-as-chip:not(.is-all)").count())) bad("Alt+I does not bring the selection's chip");
      // several ranges: since 10/12/2026 a request carries all of them (attachments[].selection.ranges), the chip
      // counts the others
      if (await panel.locator(".wb-as-chipnote").count()) bad("one range selected: the chip has a note about other ranges");
      await drag({ r: 4, c: 2 }, { r: 5, c: 2 });
      await drag({ r: 4, c: 4 }, { r: 5, c: 4 }, ["Control"]);
      await page.waitForTimeout(400);
      const multi = (await panel.locator(".wb-as-ctx").innerText().catch(() => "")).replace(/\s+/g, " ");
      if (!/D4:D5 · Ventes/.test(multi) || !/et 1 autre plage sélectionnée/.test(multi)) bad(`two ranges selected: the panel's context reads « ${multi} »`);
      await page.screenshot({ path: path.join(OUT, `sheet-ask-multi-${name}.png`) });
    }
    if (!(await noSideScroll(page))) bad("the page scrolls sideways");
    await browser.close();

    // ---- 5. a table of an answer → the spreadsheet, in one click
    browser = await launch();
    const ctx2 = await browser.newContext({ locale: "fr-FR", ...opts });
    const p2 = await ctx2.newPage();
    watch(p2, TABLES, `${name} (table)`, problems);
    await p2.goto(TABLES, { waitUntil: "networkidle" });
    await p2.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    await send(p2, "donne-moi les ventes du trimestre en tableau");
    const turn = p2.locator(".turn-bird").last();
    const open = turn.locator(".tbl-open");
    if ((await open.count()) !== 1) problems.push(`${name}: ${await open.count()} « Ouvrir dans le tableur » on the answer's table`);
    else {
      const label = (await open.innerText()).trim();
      if (label !== (phone ? "Tableur" : "Ouvrir dans le tableur")) bad(`the table's action reads « ${label} »`);
      if ((await open.getAttribute("aria-label")) !== "Ouvrir ce tableau dans le tableur de Bird") bad("the table's action has no full name");
      await open.scrollIntoViewIfNeeded();
      await p2.screenshot({ path: path.join(OUT, `sheet-chat-table-${name}.png`) });
      if (!(await noSideScroll(p2))) bad("the page scrolls sideways with the table's bar");
      await open.click();
      const v2 = p2.locator(".wb-viewer");
      await v2.locator("#wbc-2-2").waitFor({ timeout: 15000 }).catch(() => bad("the table did not open in the spreadsheet"));
      await p2.waitForTimeout(500);
      const got = await p2.evaluate(() => {
        const c = (r, k) => document.getElementById(`wbc-${r}-${k}`);
        const t = (r, k) => (c(r, k)?.textContent || "").replace(/\s/g, " ");
        return { head: [1, 2, 3, 4, 5].map((k) => t(1, k)), headBold: c(1, 1)?.className.includes("is-bold"),
          qty: t(2, 2), qtyNum: c(2, 2)?.className.includes("is-wbnum"), part: t(2, 3), partNum: c(2, 3)?.className.includes("is-wbnum"),
          price: t(4, 4), priceNum: c(4, 4)?.className.includes("is-wbnum"), date: t(3, 5), dateNum: c(3, 5)?.className.includes("is-wbnum") };
      });
      if (got.head.join("|") !== "Produit|Quantité|Part|Prix moyen|Dernière vente" || !got.headBold) bad(`the header row is ${JSON.stringify(got.head)}`);
      if (got.qty !== "1 234,5" || !got.qtyNum) bad(`« 1 234,5 » opened as ${JSON.stringify([got.qty, got.qtyNum])}`);
      if (got.part.replace(/\s/g, " ") !== "12,0 %" || !got.partNum) bad(`« 12 % » opened as ${JSON.stringify([got.part, got.partNum])}`);
      if (got.price !== "1 200,00 €" || !got.priceNum) bad(`« 1 200,00 € » opened as ${JSON.stringify([got.price, got.priceNum])}`);
      if (got.date !== "04/01/2026" || !got.dateNum) bad(`a date opened as ${JSON.stringify([got.date, got.dateNum])}`);
      // the percentage keeps its number (the formula bar): 12, shown with its sign
      await v2.locator("#wbc-2-3").click();
      if ((await v2.locator(".wb-fbar").inputValue()) !== "12") bad(`« 12 % » holds ${await v2.locator(".wb-fbar").inputValue()}`);
      await p2.screenshot({ path: path.join(OUT, `sheet-chat-table-open-${name}.png`) });
      // kept with the conversation as a document in context (never a file waiting in the composer), once
      await v2.locator(".wb-close").click();
      await p2.waitForTimeout(400);
      if (await p2.locator("#attachments .att-tray").count()) bad("the table waits in the composer as a file to send");
      await open.click();
      await v2.locator("#wbc-2-2").waitFor({ timeout: 15000 }).catch(() => bad("the table did not open a second time"));
      const files = await p2.evaluate(() => JSON.parse(localStorage.getItem(Object.keys(localStorage).find((k) => /^bird\.conv\./.test(k)) || "") || "{}")?.attachments?.length ?? -1);
      if (files > 1) bad(`the same table opened twice made ${files} files`);
    }
    await browser.close();
    console.log(`${name}: done`);
  }
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("sheet format: ok");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
