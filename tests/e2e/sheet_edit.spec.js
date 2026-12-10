// The spreadsheet as one edits in Excel (10/12/2026): a range pasted from another spreadsheet, Ctrl+D and the fill
// handle, a column's edge dragged or double-clicked, rows and columns inserted / deleted from their menus, Ctrl+Z
// then Ctrl+Y. Each gesture is ONE validated patch, one version; a deletion asks first.
// 1280 px and 360 px, light and dark; no third-party request, no CSP or script error, no horizontal page scroll.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9377 &
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/sheet_edit.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`. ONLY=<config part>.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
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

(async () => {
  const launch = () => chromium.launch({ args: ["--disable-dev-shm-usage", "--single-process", "--no-zygote"] });
  const problems = [];
  for (const cfg of CONFIGS) {
    const { name, ...opts } = cfg;
    if (ONLY && !name.includes(ONLY)) continue;
    const phone = !!cfg.isMobile;
    const bad = (what) => problems.push(`${name}: ${what}`);
    const browser = await launch();
    const ctx = await browser.newContext({ locale: "fr-FR", ...opts });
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
    const text = async (r, c) => (await cell(r, c).innerText().catch(() => "")).trim();
    const nameBox = async () => (await v.locator(".wb-namebox").innerText()).trim();
    const version = async () => (await v.locator(".wb-vtop .wb-ver").innerText().catch(() => "")).trim();
    const settle = () => page.waitForTimeout(900);
    const vnum = async () => Number((await version()).replace(/\D/g, "")) || 1;
    /** The columns are drawn as they scroll into view: the grid is scrolled until the cell exists. */
    const reach = async (r, c) => {
      for (let i = 0; i < 12 && !(await cell(r, c).count()); i++) {
        await v.locator(".wb-grid").evaluate((g, right) => (g.scrollLeft = right ? g.scrollLeft + 160 : 0), c > 4);
        await page.waitForTimeout(120);
      }
      await cell(r, c).evaluate((el) => el.scrollIntoView({ block: "nearest", inline: "nearest" }));
      await page.waitForTimeout(200);
    };
    const select = async (r, c) => {
      await reach(r, c);
      if (phone) {
        const b = await cell(r, c).boundingBox();
        await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
      } else await cell(r, c).click();
      await page.waitForTimeout(150);
    };
    if (!(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1))) bad("horizontal page scroll");

    // ---- 1. a range pasted from Excel at the active cell: one version, the formula kept as a formula (below the
    // file's own chart, anchored at J4)
    await select(20, 10);
    let v0 = await vnum();
    await v.locator(".wb-grid").evaluate((g) => {
      const dt = new DataTransfer();
      dt.setData("text/plain", "Nord\t12\r\nSud\t=K20*2\r\n");
      g.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    });
    await settle();
    if ((await vnum()) !== v0 + 1) bad(`a paste made « ${await version()} » (from v${v0})`);
    if ((await text(20, 10)) !== "Nord" || (await text(21, 10)) !== "Sud") bad(`pasted J20:J21 reads ${await text(20, 10)} / ${await text(21, 10)}`);
    if ((await nameBox()) !== "J20:K21") bad(`after a paste the selection is « ${await nameBox()} », not J20:K21`);
    if (phone) await select(24, 9); // a finger: K21 is under the grip at the pasted range's corner, tapped once it is gone
    await select(21, 11);
    if ((await v.locator(".wb-fbar").inputValue()) !== "=K20*2") bad(`the pasted formula holds « ${await v.locator(".wb-fbar").inputValue()} »`);
    if ((await text(21, 11)) !== "24") bad(`=K20*2 shows « ${await text(21, 11)} »`);
    await page.screenshot({ path: path.join(OUT, `sheet-paste-${name}.png`) });

    if (!phone) {
      // ---- 2. Ctrl+D: the formula of the first row filled down with relative references
      await cell(21, 11).click();
      await cell(24, 11).click({ modifiers: ["Shift"] });
      v0 = await vnum();
      await page.keyboard.press("Control+d");
      await settle();
      if ((await vnum()) !== v0 + 1) bad(`Ctrl+D made « ${await version()} »`);
      await cell(23, 11).click();
      if ((await v.locator(".wb-fbar").inputValue()) !== "=K22*2") bad(`Ctrl+D wrote « ${await v.locator(".wb-fbar").inputValue()} » in K23`);
      if ((await text(23, 11)) !== "96") bad(`K23 shows « ${await text(23, 11)} », not 96`);

      // ---- 3. the fill handle at the range's corner, dragged down
      await cell(20, 10).click();
      const fh = v.locator(".wb-fillh");
      if (!(await fh.isVisible())) bad("no fill handle at the active cell's corner");
      const hb = await fh.boundingBox();
      const tgt = await cell(23, 10).boundingBox();
      v0 = await vnum();
      await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
      await page.mouse.down();
      await page.mouse.move(tgt.x + tgt.width / 2, tgt.y + tgt.height / 2, { steps: 8 });
      if ((await nameBox()) !== "J20:J23") bad(`while the handle is dragged the range reads « ${await nameBox()} »`);
      await page.screenshot({ path: path.join(OUT, `sheet-fill-drag-${name}.png`) });
      await page.mouse.up();
      await settle();
      if ((await vnum()) !== v0 + 1) bad(`the fill handle made « ${await version()} »`);
      if ((await text(22, 10)) !== "Nord" || (await text(23, 10)) !== "Nord") bad(`the fill handle wrote ${await text(22, 10)} / ${await text(23, 10)}`);
      if (await page.evaluate(() => String(getSelection()).trim().length)) bad("the drag selected text on the page");

      // ---- 4. a column's edge dragged: one version, the width kept
      await v.locator(".wb-grid").evaluate((g) => (g.scrollLeft = 0));
      await page.waitForTimeout(300);
      const head = v.locator('.wb-ch[data-c="3"]');
      const w0 = (await head.boundingBox()).width;
      const edge = await head.locator(".wb-rsz").boundingBox();
      v0 = await vnum();
      await page.mouse.move(edge.x + edge.width / 2, edge.y + edge.height / 2);
      await page.mouse.down();
      await page.mouse.move(edge.x + 60, edge.y + edge.height / 2, { steps: 6 });
      await page.screenshot({ path: path.join(OUT, `sheet-resize-${name}.png`) });
      await page.mouse.up();
      await settle();
      const w1 = (await v.locator('.wb-ch[data-c="3"]').boundingBox()).width;
      if ((await vnum()) !== v0 + 1 || Math.abs(w1 - w0 - 60) > 10) bad(`a dragged edge: ${w0} → ${w1} px, « ${await version()} »`);

      // ---- 5. Ctrl+Z then Ctrl+Y: the width comes back as the next version
      const before = await vnum();
      await cell(6, 3).click();
      await page.keyboard.press("Control+z");
      await settle();
      if ((await vnum()) !== before - 1) bad(`Ctrl+Z left « ${await version()} »`);
      await page.keyboard.press("Control+y");
      await settle();
      if ((await vnum()) !== before) bad(`Ctrl+Y left « ${await version()} », not v${before}`);
      if (!(await page.locator(".toast, [aria-live]", { hasText: "rétablie" }).count())) bad("Ctrl+Y said nothing");
    }

    // ---- 6. a row inserted from its number's menu (right click; the menu key on a keyboard)
    await v.locator(".wb-grid").evaluate((g) => { g.scrollTop = 0; g.scrollLeft = 0; }); // prettier-ignore
    await page.waitForTimeout(300);
    await select(6, 2);
    if ((await nameBox()) !== "B6") bad(`row 6: the active cell is « ${await nameBox()} »`);
    const below = await text(6, 2);
    v0 = await vnum();
    const rh = v.locator('.wb-rh[data-r="6"]');
    if (phone) // a long press on the number (Chrome on Android sends contextmenu), where it is
      await rh.evaluate((el) => {
        const b = el.getBoundingClientRect();
        el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: b.right - 4, clientY: b.top + b.height / 2 }));
      });
    else await rh.click({ button: "right" });
    const menu = v.locator('.wb-menu[role="menu"]');
    await menu.waitFor({ timeout: 3000 }).catch(() => bad("no menu on a row number"));
    if ((await menu.getAttribute("aria-label")) !== "Actions de la ligne 6") bad(`the row menu is « ${await menu.getAttribute("aria-label")} »`);
    if ((await page.evaluate(() => document.activeElement?.getAttribute("role"))) !== "menuitem") bad("the row menu's first item has no focus");
    const mb = await menu.boundingBox();
    const rb = await rh.boundingBox();
    const vb = await v.boundingBox();
    if (!mb || mb.y < rb.y - 4 || mb.y > rb.y + rb.height + 4 || mb.x + mb.width > vb.x + vb.width + 1) bad(`the row menu opens at ${JSON.stringify(mb)}, the row at ${JSON.stringify(rb)}`);
    await page.screenshot({ path: path.join(OUT, `sheet-row-menu-${name}.png`) });
    await menu.locator(".wb-menu-item", { hasText: "Insérer une ligne au-dessus" }).click();
    await settle();
    if ((await vnum()) !== v0 + 1) bad(`inserting a row made « ${await version()} »`);
    if ((await text(6, 2)) !== "" || (await text(7, 2)) !== below) bad(`after the insertion row 6 reads « ${await text(6, 2)} », row 7 « ${await text(7, 2)} »`);

    // ---- 7. a column deleted from its menu: asks first (nothing applied before « Appliquer »)
    v0 = await vnum();
    await reach(4, 10);
    await v.locator('.wb-ch[data-c="10"] .wb-cmenu').click({ force: true });
    const cmenu = v.locator('.wb-menu[role="menu"]');
    await cmenu.waitFor({ timeout: 3000 }).catch(() => bad("no column menu"));
    for (const label of ["Insérer une colonne à gauche", "Insérer une colonne à droite", "Supprimer la colonne"])
      if (!(await cmenu.locator(".wb-menu-item", { hasText: label }).count())) bad(`the column menu has no « ${label} »`);
    await page.screenshot({ path: path.join(OUT, `sheet-col-menu-${name}.png`) });
    let asked = "";
    page.once("dialog", (d) => {
      asked = d.message();
      d.dismiss(); // « Annuler »: nothing is deleted
    });
    await cmenu.locator(".wb-menu-item", { hasText: "Supprimer la colonne" }).click();
    await settle();
    if (!/Supprim/i.test(asked)) bad(`a column deletion asked « ${asked} »`);
    if ((await vnum()) !== v0) bad(`a column deletion was applied without asking (« ${await version()} »)`);
    await page.screenshot({ path: path.join(OUT, `sheet-col-delete-ask-${name}.png`) });
    if (!(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1))) bad("horizontal page scroll at the end");
    await browser.close();
    console.log(`${name}: done`);
  }
  if (problems.length) {
    console.log(problems.join("\n"));
    process.exit(1);
  }
  console.log("sheet edit: ok");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
