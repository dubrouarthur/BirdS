// The canvas beside the chat on the demo server (no model): the divider between the chat and the canvas (drag with
// the mouse, arrow keys, Home / End, Enter or a double click to reset, the share remembered after a reload, the chat
// never under 420 px, the canvas never under 360 px, a code preview's frame never swallowing the drag), and the
// spreadsheets beside the chat: the mini-sheet fills the panel's height, the workbook (« Classeur ») opens in the
// panel with « Plein écran » and back, its frozen header rows and columns, its tools behind « ⋯ » in a narrow pane.
// Phones keep the full-screen sheet and the full-screen workbook, without a divider.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9241 &
//   BIRD_URL=http://127.0.0.1:9241/ SHOTS=/tmp/shots node tests/e2e/canvas_resize.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part>.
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
  { name: "w1440-light", viewport: { width: 1440, height: 900 }, colorScheme: "light", full: true },
  { name: "w1440-dark", viewport: { width: 1440, height: 900 }, colorScheme: "dark" },
  { name: "w1280-light", viewport: { width: 1280, height: 800 }, colorScheme: "light" },
  { name: "w1024-dark", viewport: { width: 1024, height: 768 }, colorScheme: "dark" },
  { name: "m390-light", viewport: { width: 390, height: 844 }, colorScheme: "light", isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
]; // prettier-ignore

const problems = [];
let current = "";
function check(cond, what) {
  if (cond) console.log(`  ok  ${current}: ${what}`);
  else {
    problems.push(`${current}: ${what}`);
    console.log(`  FAIL ${current}: ${what}`);
  }
}

// a workbook with frozen panes on both axes (B3: two header rows, one key column) and 24 columns: generated here
function frozenXlsx() {
  const p = path.join(os.tmpdir(), "bird_volets_b3.xlsx");
  if (fs.existsSync(p)) return p;
  const py = path.join(ROOT, ".venv", "bin", "python");
  execFileSync(py, ["-c", [
    "import openpyxl, sys",
    "wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Mois'",
    "ws.append(['Suivi des ventes par magasin'] + [''] * 23)",
    "ws.append(['Magasin'] + ['M%02d' % m for m in range(1, 24)])",
    "for i in range(60):",
    "    ws.append(['Magasin %02d' % (i + 1)] + [(i * 7 + m * 13) % 97 + 10 for m in range(1, 24)])",
    "ws.freeze_panes = 'B3'",
    "wb.save(sys.argv[1])"].join("\n"), p]);
  return p;
}

async function idle(page) {
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

async function say(page, text) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"], #canvas .wb-close').first().click();
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await idle(page);
  await page.waitForTimeout(400);
}

const widths = (page) =>
  page.evaluate(() => {
    const cv = document.getElementById("canvas");
    const main = document.querySelector(".app > .main");
    const sep = document.querySelector(".cv-resizer");
    return {
      canvas: Math.round(cv?.getBoundingClientRect().width || 0),
      chat: Math.round(main?.getBoundingClientRect().width || 0),
      now: Number(sep?.getAttribute("aria-valuenow")),
      min: Number(sep?.getAttribute("aria-valuemin")),
      max: Number(sep?.getAttribute("aria-valuemax")),
      sepShown: !!sep && !sep.hidden && sep.getBoundingClientRect().height > 0,
      scroll: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      stored: (() => {
        try {
          return localStorage.getItem("bird.cv.ratio");
        } catch {
          return "x";
        }
      })(),
    };
  });

/** Drags the divider by `dx` px (negative: to the left, a wider canvas), in steps; `shot` mid-drag. */
async function dragBy(page, dx, shot = null) {
  const box = await page.locator(".cv-resizer").boundingBox();
  const x = box.x + box.width / 2;
  const y = box.y + Math.min(box.height / 2, 300);
  await page.mouse.move(x, y);
  await page.mouse.down();
  const steps = 8;
  for (let i = 1; i <= steps; i++) {
    await page.mouse.move(x + (dx * i) / steps, y);
    await page.waitForTimeout(16);
    if (shot && i === steps / 2) await page.screenshot({ path: path.join(OUT, shot) });
  }
  await page.waitForTimeout(60);
  await page.mouse.up();
  await page.waitForTimeout(120);
}

async function divider(page, cfg) {
  const vw = cfg.viewport.width;
  let w = await widths(page);
  check(w.sepShown, "the divider is shown beside the chat");
  const role = await page.locator(".cv-resizer").evaluate((el) => [el.getAttribute("role"), el.getAttribute("aria-orientation"), el.tabIndex, el.getAttribute("aria-label")]);
  check(role[0] === "separator" && role[1] === "vertical" && role[2] === 0 && !!role[3], `separator semantics (${role.join(", ")})`);
  // drag to the left: the canvas widens by the distance (within the bounds)
  const before = w.canvas;
  await dragBy(page, -120, `resize-middrag-${cfg.name}.png`);
  w = await widths(page);
  const want = Math.min(before + 120, w.canvas + w.chat - 420);
  check(Math.abs(w.canvas - want) <= 3, `drag left 120 px: canvas ${before} → ${w.canvas} (want ≈${want})`);
  check(w.stored && Number(w.stored) > 0, `the share is remembered (${w.stored})`);
  check(Math.abs(w.now - Math.round((100 * w.canvas) / (w.canvas + w.chat))) <= 1, `aria-valuenow follows (${w.now} %)`);
  // as far as it goes, both ways: the chat keeps 420 px, the canvas 360 px
  await dragBy(page, -vw);
  w = await widths(page);
  check(w.chat >= 419 && w.chat <= 424, `drag far left: the chat keeps 420 px (${w.chat})`);
  check(w.now === w.max, `at the max: aria-valuenow ${w.now} = aria-valuemax ${w.max}`);
  await dragBy(page, vw);
  w = await widths(page);
  check(w.canvas >= 359 && w.canvas <= 362, `drag far right: the canvas keeps 360 px (${w.canvas})`);
  check(w.now === w.min, `at the min: aria-valuenow ${w.now} = aria-valuemin ${w.min}`);
  check(w.scroll <= 1, `no horizontal page scroll (${w.scroll})`);
  // the keyboard: ← widens by 16 px, Shift+← by 64, End = max, Home = min, Enter = default
  await page.locator(".cv-resizer").focus();
  await page.keyboard.press("ArrowLeft");
  let k = await widths(page);
  check(k.canvas - w.canvas >= 15 && k.canvas - w.canvas <= 17, `ArrowLeft: +16 px (${w.canvas} → ${k.canvas})`);
  await page.keyboard.press("Shift+ArrowLeft");
  const k2 = await widths(page);
  check(k2.canvas - k.canvas >= 63 && k2.canvas - k.canvas <= 65, `Shift+ArrowLeft: +64 px (${k.canvas} → ${k2.canvas})`);
  await page.keyboard.press("ArrowRight");
  k = await widths(page);
  check(k2.canvas - k.canvas >= 15 && k2.canvas - k.canvas <= 17, `ArrowRight: -16 px (${k2.canvas} → ${k.canvas})`);
  await page.keyboard.press("End");
  k = await widths(page);
  check(k.now === k.max && k.chat <= 424, `End: the canvas at its max (chat ${k.chat})`);
  await page.screenshot({ path: path.join(OUT, `resize-focus-max-${cfg.name}.png`) });
  await page.keyboard.press("Home");
  k = await widths(page);
  check(k.now === k.min && k.canvas <= 362, `Home: the canvas at its min (${k.canvas})`);
  await page.keyboard.press("Enter");
  k = await widths(page);
  const def = Math.min(860, Math.max(380, 0.46 * vw));
  check(Math.abs(k.canvas - Math.min(def, k.canvas + k.chat - 420)) <= 2 && k.stored === null, `Enter: back to the default (${k.canvas}, stored ${k.stored})`);
  // a double click resets too
  await dragBy(page, -80);
  const sb = await page.locator(".cv-resizer").boundingBox();
  await page.mouse.dblclick(sb.x, sb.y + 200); // a 0 px wide element: its grip is the 10 px around it
  await page.waitForTimeout(100);
  k = await widths(page);
  check(k.stored === null, "a double click forgets the share");
  // the grab area leans on the canvas side: 3 px left of the divider is still the chat (its scrollbar)
  const hit = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.classList.contains("cv-resizer"), [sb.x - 3, sb.y + 200]);
  check(!hit, "3 px into the chat is the chat's, not the divider's");
  // « Agrandir » survives a plain click on the divider (only a real drag gives it up); ARIA tells its width
  const wideBtn = page.locator('#canvas [data-k="wide"]');
  if (await wideBtn.isVisible()) {
    await wideBtn.click();
    await page.waitForTimeout(250);
    const a = await widths(page);
    check(Math.abs(a.now - Math.round((100 * a.canvas) / (a.canvas + a.chat))) <= 1, `« Agrandir »: aria-valuenow tells its width (${a.now} %, ${a.canvas} px)`);
    const s2 = await page.locator(".cv-resizer").boundingBox();
    await page.mouse.click(s2.x + 2, s2.y + 200);
    await page.waitForTimeout(250);
    const b = await widths(page);
    const pressed = await page.locator('#canvas [data-k="wide"]').getAttribute("aria-pressed");
    check(Math.abs(b.canvas - a.canvas) <= 1 && pressed === "true", `a click on the divider keeps « Agrandir » (${a.canvas} → ${b.canvas}, pressed ${pressed})`);
    await page.locator('#canvas [data-k="wide"]').click();
    await page.waitForTimeout(250);
  }
}

async function workbookDocked(page, cfg) {
  await page.setInputFiles("#file-input", XLSX);
  await page.waitForTimeout(500);
  await say(page, "corrige les formules");
  const card = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
  if (!(await card.count())) return check(false, "a workbook card");
  await card.locator(".wb-actions .wb-btn").first().click();
  const dock = page.locator("#canvas .wb-viewer.is-docked");
  await dock.locator(".wb-grid .wb-c").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(300);
  check(true, "the workbook opens beside the chat, in the canvas panel");
  check((await page.locator("dialog.wb-viewer").count()) === 0, "no full-screen dialog by default");
  check((await dock.locator(".wb-r.is-frozen").count()) === 3, "its three header rows stay frozen");
  const lbl = await page.locator("#canvas").getAttribute("aria-label");
  check(lbl === "classeur_ventes.xlsx", `the panel is labelled by the file (${lbl})`);
  let w = await widths(page);
  check(w.sepShown && w.chat >= 420, `the divider and the chat beside it (chat ${w.chat})`);
  await page.screenshot({ path: path.join(OUT, `resize-workbook-${cfg.name}.png`) });
  // the keyboard in the grid, as in the dialog
  await dock.locator(".wb-grid").focus();
  for (let i = 0; i < 5; i++) await page.keyboard.press("ArrowRight");
  const nb = (await dock.locator(".wb-namebox").innerText()).trim();
  check(nb === "F4", `the keyboard moves the cell (${nb})`);
  // « Plein écran » and back: the same grid, the same cell
  const mode = dock.locator(".wb-mode");
  check((await mode.getAttribute("aria-label")) === "Plein écran", "« Plein écran » in the toolbar");
  await mode.click();
  const dlg = page.locator("dialog.wb-viewer.is-full[open]");
  await dlg.waitFor({ timeout: 5000 });
  await page.waitForTimeout(300);
  check(await page.locator("#canvas").isHidden(), "full screen: the panel beside the chat closes");
  check((await dlg.locator(".wb-namebox").innerText()).trim() === "F4", "full screen keeps the cell");
  check((await dlg.locator(".wb-mode").getAttribute("aria-label")) === "Afficher à côté du chat", "« Afficher à côté du chat » to go back");
  await page.screenshot({ path: path.join(OUT, `resize-workbook-full-${cfg.name}.png`) });
  await dlg.locator(".wb-mode").click();
  await dock.waitFor({ timeout: 5000 });
  await page.waitForTimeout(300);
  check((await page.locator("dialog.wb-viewer").count()) === 0, "back beside the chat: the dialog is gone");
  check((await dock.locator(".wb-namebox").innerText()).trim() === "F4", "back beside the chat, same cell");
  const focused = await page.evaluate(() => document.activeElement?.classList.contains("wb-mode"));
  check(focused, "the focus stays on the toggle");
  // a narrow pane: the virtual columns follow the divider, the tools go behind « ⋯ »
  await dragBy(page, cfg.viewport.width); // the canvas at its minimum
  await page.waitForTimeout(250);
  const more = dock.locator(".wb-more");
  check(await more.isVisible(), "a narrow pane: « ⋯ » holds the tools");
  check(!(await dock.locator(".wb-vtools").isVisible()), "a narrow pane: the tools row is folded");
  await more.click();
  check((await more.getAttribute("aria-expanded")) === "true" && (await dock.locator(".wb-vtools").isVisible()), "« ⋯ » opens the tools");
  await page.screenshot({ path: path.join(OUT, `resize-workbook-narrow-${cfg.name}.png`) });
  await page.keyboard.press("Escape");
  check((await more.getAttribute("aria-expanded")) === "false" && (await page.locator("#canvas").isVisible()), "Escape closes « ⋯ » first, the panel stays");
  w = await widths(page);
  check(w.scroll <= 1, `no horizontal page scroll (${w.scroll})`);
  // widened again (End on the divider): the virtual columns are drawn up to the pane's right edge, no blank strip
  await page.locator(".cv-resizer").focus();
  await page.keyboard.press("End");
  await page.waitForTimeout(250);
  const cover = await dock.locator(".wb-grid").evaluate((g) => {
    const heads = [...g.querySelectorAll(".wb-colhead .wb-ch")];
    const right = Math.max(...heads.map((x) => x.getBoundingClientRect().right));
    const total = Number(g.getAttribute("aria-colcount")) - 1;
    const last = Math.max(...heads.map((x) => Number(x.getAttribute("aria-colindex")) - 1));
    return { gap: Math.round(g.getBoundingClientRect().right - right), all: last === total };
  });
  check(cover.all || cover.gap <= 0, `the grid repaints for the wider pane (gap ${cover.gap} px, last column drawn: ${cover.all})`);
  check(!(await more.isVisible()) && (await dock.locator(".wb-vtools").isVisible()), "a wide pane: the tools are back in the row");
  await page.waitForTimeout(400);
  const spill = await page.evaluate(() => {
    const main = document.querySelector(".app > .main");
    const edge = main.getBoundingClientRect().right + 1;
    const out = [...main.querySelectorAll(".conversation *")].filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > edge;
    });
    const leaves = out.filter((el) => !out.some((o) => o !== el && el.contains(o)));
    return { n: out.length, first: leaves.slice(0, 6).map((el) => `${el.tagName}.${[...el.classList].join(".")}:${Math.round(el.getBoundingClientRect().width)}`) };
  });
  check(spill.n === 0, `the chat at its 420 px minimum: nothing on screen spills past it (${spill.n} ${spill.first.join(" ")})`);
  await page.screenshot({ path: path.join(OUT, `resize-workbook-wide-${cfg.name}.png`) });
  // Bird makes a new version while the grid is beside the chat: the grid shows it at once (never a stale version)
  await page.keyboard.press("Enter");
  await say(page, "Convertis Ventes en tableau Excel");
  const last = await page.locator(".turn-bird").last().locator(".wb-card .wb-ver").textContent().catch(() => "");
  await page.waitForFunction((v) => document.querySelector("#canvas .wb-viewer .wb-ver")?.textContent === v, last, { timeout: 10000 }).catch(() => {});
  const docked = await page.evaluate(() => ({ ver: document.querySelector("#canvas .wb-viewer .wb-ver")?.textContent, sel: document.querySelector("#canvas .wb-vsel")?.value }));
  check(!!last && docked.ver === last && `v${docked.sel}` === last, `the grid beside the chat follows Bird's new version (card ${last}, grid ${docked.ver}, select ${docked.sel})`);
  await page.screenshot({ path: path.join(OUT, `resize-workbook-synced-${cfg.name}.png`) });
  // Escape in the grid closes the panel, the focus goes back to the card
  await dock.locator(".wb-grid").focus();
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  check(await page.locator("#canvas").isHidden(), "Escape in the grid closes the panel");
  const back = await page.evaluate(() => document.activeElement?.closest(".wb-card") ? "card" : document.activeElement?.id || document.activeElement?.tagName);
  check(back === "card", `the focus goes back to the card (${back})`);
}

async function frozenColumns(page, cfg) {
  await page.evaluate(() => document.querySelector("#btn-new, [data-new-chat]")?.click());
  await page.setInputFiles("#file-input", frozenXlsx());
  await page.waitForTimeout(500);
  await say(page, "Analyse ou améliore mon fichier Excel");
  const card = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
  if (!(await card.count())) return check(false, "an audit card for the frozen workbook");
  await card.locator(".wb-actions .wb-btn").first().click();
  const dock = page.locator("#canvas .wb-viewer");
  await dock.locator(".wb-grid .wb-c").first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(300);
  check((await dock.locator(".wb-r.is-frozen").count()) === 2, "freeze panes B3: two frozen rows");
  check((await dock.locator(".wb-grid.has-wbfc").count()) === 1, "and a frozen column");
  const grid = dock.locator(".wb-grid");
  await grid.evaluate((g) => (g.scrollLeft = 900));
  await page.waitForTimeout(200);
  const a = await dock.locator("#wbc-10-1").evaluate((el) => {
    const r = el.getBoundingClientRect();
    const g = el.closest(".wb-grid").getBoundingClientRect();
    return Math.round(r.left - g.left);
  }).catch(() => -1);
  const rhw = await grid.evaluate((g) => parseInt(getComputedStyle(g).getPropertyValue("--wb-rhw"), 10));
  check(a === rhw, `scrolled 900 px: column A stays at the left (${a} px, row numbers ${rhw} px)`);
  // the keyboard reaches a far column and back: the cell is never hidden under the frozen one
  await grid.focus();
  await page.keyboard.press("Control+Home");
  await page.keyboard.press("Control+ArrowRight");
  await page.keyboard.press("Control+ArrowLeft");
  await page.keyboard.press("ArrowRight");
  const vis = await dock.locator(".wb-c.is-wbcur").evaluate((el) => {
    const fix = el.closest(".wb-grid").querySelector(".wb-r:not(.is-frozen) .wb-fix").getBoundingClientRect();
    return Math.round(el.getBoundingClientRect().left - fix.right);
  });
  check(vis >= -1, `B is shown right of the frozen column (${vis} px)`);
  await page.screenshot({ path: path.join(OUT, `resize-workbook-frozen-${cfg.name}.png`) });
  const nodes = await page.evaluate(() => document.querySelectorAll(".wb-viewer *").length);
  check(nodes < 2000, `${nodes} nodes in the grid`);
  await page.keyboard.press("Escape");
}

(async () => {
  const browser = await chromium.launch();
  for (const cfg of CONFIGS) {
    if (ONLY && !cfg.name.includes(ONLY)) continue;
    current = cfg.name;
    const { name, full, ...opts } = cfg;
    console.log(`— ${name}`);
    const ctx = await browser.newContext({ ...opts, locale: "fr-FR", timezoneId: "Europe/Paris" });
    const page = await ctx.newPage();
    page.on("request", (r) => {
      const u = r.url();
      if (!u.startsWith("http://127.0.0.1") && !u.startsWith("data:") && !u.startsWith("blob:") && !u.startsWith("about:"))
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if (m.type() === "error" || /Content Security Policy|Refused/.test(m.text()))
        problems.push(`${name}: console ${m.type()}: ${m.text().slice(0, 200)}`);
    });
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 6000 }).catch(() => {});
    const phone = cfg.viewport.width <= 640;

    // ---- the mini-sheet beside the chat: it fills the panel's height
    await say(page, "Fais un tableur de budget");
    if (await page.locator("#canvas").isHidden()) await page.locator(".cv-card .cv-card-open").last().click();
    await page.waitForSelector("#canvas .cv-grid", { timeout: 15000 });
    await page.waitForTimeout(300);
    if (phone) {
      const w = await widths(page);
      check(!w.sepShown, "a phone: no divider over the full-screen sheet");
      check(w.canvas === cfg.viewport.width, `a phone: the sheet takes the whole width (${w.canvas})`);
      await page.screenshot({ path: path.join(OUT, `resize-sheet-${name}.png`) });
      await page.locator('#canvas [data-k="close"]').click();
      // the workbook stays a full-screen dialog
      await page.setInputFiles("#file-input", XLSX);
      await page.waitForTimeout(500);
      await say(page, "corrige les formules");
      const card = page.locator(".turn-bird").last().locator(".wb-card:not(.is-wbloading)");
      await card.locator(".wb-actions .wb-btn").first().click();
      const dlg = page.locator("dialog.wb-viewer.is-full[open]");
      await dlg.locator(".wb-grid .wb-c").first().waitFor({ timeout: 15000 });
      check(true, "a phone: the workbook opens full screen");
      check(!(await dlg.locator(".wb-mode").isVisible()), "a phone: no « Afficher à côté du chat »");
      check((await dlg.locator(".wb-r.is-frozen").count()) === 3, "a phone: header rows frozen");
      const rowH = await dlg.locator(".wb-r:not(.is-frozen)").first().evaluate((el) => el.getBoundingClientRect().height);
      check(rowH === 36, `a phone: 36 px rows (${rowH})`);
      await page.screenshot({ path: path.join(OUT, `resize-workbook-${name}.png`) });
      await ctx.close();
      continue;
    }
    const fill = await page.evaluate(() => {
      const body = document.querySelector("#canvas .cv-sheetbody").getBoundingClientRect();
      const wrap = document.querySelector("#canvas .cv-grid-wrap").getBoundingClientRect();
      const table = document.querySelector("#canvas .cv-grid").getBoundingClientRect();
      return { body: Math.round(body.height), wrap: Math.round(wrap.height), table: Math.round(table.height), bottom: Math.round(body.bottom - wrap.bottom) };
    });
    check(fill.wrap >= Math.min(fill.table, fill.body - 120), `the grid uses the panel's height (grid ${fill.wrap} px, table ${fill.table} px, body ${fill.body} px)`);
    await page.screenshot({ path: path.join(OUT, `resize-sheet-${name}.png`) });
    await divider(page, cfg);
    // the mini-sheet at the canvas's minimum: the formula bar keeps its row, the rest behind « ⋯ »
    await dragBy(page, cfg.viewport.width);
    const sheetMore = page.locator('#canvas [data-k="sheet-more"]');
    check(await sheetMore.isVisible(), "a narrow mini-sheet: « ⋯ » holds its tools");
    check(!(await page.locator('#canvas [data-k="chart"]').isVisible()), "a narrow mini-sheet: « Graphique » waits behind « ⋯ »");
    await sheetMore.click();
    check(await page.locator('#canvas [data-k="chart"]').isVisible(), "« ⋯ » shows the tools");
    const pop = await page.locator("#canvas .cv-sheet-extra").evaluate((el) => getComputedStyle(el).position);
    check(pop === "absolute", `« ⋯ » is a popover over the grid (${pop})`);
    await page.screenshot({ path: path.join(OUT, `resize-sheet-narrow-${name}.png`) });
    await page.keyboard.press("Escape");
    check(!(await page.locator('#canvas [data-k="chart"]').isVisible()) && (await page.locator("#canvas").isVisible()), "Escape closes « ⋯ », the panel stays");
    await sheetMore.click();
    await page.mouse.click(10, 10);
    check(!(await page.locator('#canvas [data-k="chart"]').isVisible()), "a press outside closes « ⋯ »");
    // « Plein écran » for the mini-sheet: over the whole window, Escape to come back beside the chat
    const sheetFull = page.locator('#canvas [data-k="sheet-full"]');
    check((await sheetFull.getAttribute("aria-label")) === "Plein écran", "the mini-sheet has « Plein écran »");
    await sheetFull.click();
    await page.waitForTimeout(250);
    const fw = await widths(page);
    const inert = await page.evaluate(() => !!document.querySelector(".app > .main")?.inert);
    check(fw.canvas >= cfg.viewport.width - 1 && !fw.sepShown && inert, `full screen: the whole window, no divider, the chat inert (${fw.canvas})`);
    check((await page.locator('#canvas [data-k="sheet-full"]').getAttribute("aria-label")) === "Afficher à côté du chat", "« Afficher à côté du chat » to come back");
    await page.screenshot({ path: path.join(OUT, `resize-sheet-full-${name}.png`) });
    await page.keyboard.press("Escape");
    await page.waitForTimeout(250);
    const bw = await widths(page);
    check(bw.sepShown && bw.canvas < cfg.viewport.width - 400 && (await page.locator("#canvas").isVisible()), `Escape: back beside the chat (${bw.canvas})`);
    // persistence: the share is the same after a reload
    await dragBy(page, -150);
    const saved = await widths(page);
    await page.reload({ waitUntil: "networkidle" });
    await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
    const openCard = page.locator(".cv-card .cv-card-open").last();
    if (await page.locator("#canvas").isHidden()) await openCard.click({ timeout: 10000 }).catch(() => {});
    await page.waitForSelector("#canvas .cv-grid", { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(400);
    const again = await widths(page);
    check(Math.abs(again.canvas - saved.canvas) <= 3, `after a reload, the same width (${saved.canvas} → ${again.canvas})`);

    if (full) {
      // a document, a deck, a web page: the divider works for each; the page's frame never swallows the drag
      await say(page, "Rédige un document Word : note de cadrage pour le projet CRM de l'équipe commerciale");
      await page.waitForSelector("#canvas .cv-doc", { timeout: 20000 }).catch(() => {});
      await page.screenshot({ path: path.join(OUT, `resize-doc-${name}.png`) });
      await say(page, "Fais une présentation sur le plan vélo de l'entreprise");
      await page.waitForSelector("#canvas .cv-slide", { timeout: 20000 }).catch(() => {});
      await page.screenshot({ path: path.join(OUT, `resize-deck-${name}.png`) });
      await say(page, "crée une landing page pour une boulangerie");
      await page.waitForSelector("#canvas iframe.cv-frame", { timeout: 20000 }).catch(() => {});
      await page.waitForTimeout(800);
      const frames = await page.locator("#canvas iframe").count();
      check(frames > 0, `a code preview with its frame (${frames})`);
      const b0 = await widths(page);
      await dragBy(page, 260, `resize-code-middrag-${name}.png`); // to the right: the pointer travels over the frame
      const b1 = await widths(page);
      const want = Math.max(360, b0.canvas - 260);
      check(Math.abs(b1.canvas - want) <= 3, `over the preview's frame the drag still follows (${b0.canvas} → ${b1.canvas}, want ${want})`);
      await page.screenshot({ path: path.join(OUT, `resize-code-${name}.png`) });
      await page.locator('#canvas [data-k="close"]').click();
    }

    // ---- the workbook beside the chat
    await workbookDocked(page, cfg);
    if (full) await frozenColumns(page, cfg);
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.log(`\n${problems.length} problem(s):\n- ${problems.join("\n- ")}`);
    process.exit(1);
  }
  console.log("\nall good");
})();
