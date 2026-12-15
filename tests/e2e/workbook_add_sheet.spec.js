// Real workbook API and XLSX export. Only the assistant delivery and one rejection are simulated.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");

async function exercise(browser, phone) {
  const lang = phone ? "en" : "fr";
  const page = await browser.newPage({ viewport: { width: phone ? 360 : 1440, height: phone ? 820 : 900 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light", serviceWorkers: "block" });
  const name = phone ? "Sales.xlsx" : "Ventes.xlsx", sheet = phone ? "Forecast" : "Prévisions";
  const errors = [], sent = [], writes = [];
  page.setDefaultTimeout(10000);
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/*", async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== root.origin) return route.abort();
    // A rollout during the mobile export used to cover the Open button with the update line.
    if (phone && url.pathname === "/api/workbook/export" && request.postDataJSON().fmt === "csv") {
      const response = await route.fetch();
      return route.fulfill({ response, headers: { ...response.headers(), "x-bird-version": "0123456789ab" } });
    }
    if (url.pathname === "/api/chat") {
      sent.push(request.postDataJSON());
      const report = phone ? "Sales report.xlsx" : "Suivi des ventes.xlsx";
      const files = [{ name: sent.length === 1 ? name : report, data }];
      const widgets = sent.length === 1 ? [] : [{ id: "report", type: "workbook", name: report, lang,
        made: { file: report }, sheets: [{ name: "Ventes" }], stats: { sheets: 2 } }];
      const frames = [{ type: "answer", content: phone ? "Here are the sales." : "Voici les ventes.", stop_reason: "answer", files, widgets },
        { type: "final" }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream", body: frames.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    if (url.pathname === "/api/workbook/apply") {
      writes.push(request.postDataJSON());
      if (writes.length === 1) return route.fulfill({ json: { ok: false, error: "Refused by test" } });
    }
    return route.continue();
  });
  const activate = el => phone ? el.tap() : el.press("Enter");
  const shot = async label => {
    assert.ok(await page.locator(".wb-vfoot").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SHOTS, "sheet-" + lang + "-" + label + ".png") });
  };
  await page.goto(root.href, { waitUntil: "networkidle" });
  const send = async text => {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
  };
  await send(phone ? "Prepare an Excel sales report." : "Prépare le suivi des ventes dans Excel.");
  const opener = page.locator('[data-act="open-workbook"]').first();
  await opener.waitFor();
  if (!await page.locator(".wb-viewer").count()) await opener.click();
  const plus = page.getByRole("button", { name: phone ? "Add sheet" : "Ajouter une feuille", exact: true });
  const foot = page.locator(".wb-vfoot"), field = foot.locator("input"), submit = foot.locator(".btn-primary");
  const version = n => page.waitForFunction(n => document.querySelector(".wb-vsel")?.value === String(n), n);
  const active = name => page.waitForFunction(name => document.querySelector(".wb-tabsel")?.value === name, name);
  await version(1);
  await plus.waitFor();
  if (!phone && await page.locator(".wb-mode").isVisible()) await page.locator(".wb-mode").click();
  await page.locator("#wbc-4-4").click();
  await shot("sales");
  await activate(plus);
  assert.equal(await field.inputValue(), phone ? "Sheet 1" : "Feuille 1");
  await field.fill(sheet);
  await shot("name");
  if (phone) await foot.locator(".btn-icon").tap();
  else await field.press("Escape");
  await plus.waitFor();
  assert.ok(await plus.evaluate(el => el === document.activeElement));
  assert.equal(await page.locator(".wb-namebox").innerText(), "D4");
  await activate(plus);
  for (const bad of ["   ", "vEnTeS", "Mai/juin", "'Notes", "B".repeat(32)]) {
    await field.fill(bad);
    await activate(submit);
    assert.equal(await field.evaluate(el => el.validity.customError), true);
  }
  assert.equal(writes.length, 0);
  await field.fill(sheet);
  await activate(submit);
  await page.waitForFunction(() => document.querySelector(".wb-sheet-name")?.validationMessage === "Refused by test");
  await version(1);
  assert.equal(await field.inputValue(), sheet);
  assert.equal(await page.locator(".wb-namebox").innerText(), "D4");
  if (phone) await submit.tap();
  else await field.press("Enter");
  await version(2);
  await active(sheet);
  assert.deepEqual(writes[1].patch.ops, [{ op: "add_sheet", name: sheet }]);
  assert.equal(writes[1].sheet, sheet);
  assert.equal(writes[1].patches.length, 0);
  assert.equal(await page.locator(".wb-namebox").innerText(), "A1");
  assert.equal(await page.locator(".wb-grid").evaluate(el => el === document.activeElement), true);
  await shot("added");
  const grid = page.locator(".wb-grid");
  await grid.press("Control+z");
  await version(1);
  assert.equal(await page.locator(".wb-tabsel option").allTextContents().then(names => names.includes(sheet)), false);
  await grid.press("Control+y");
  await version(2);
  const choose = async () => {
    const pick = page.locator(".wb-tabsel");
    if (await pick.isVisible()) await pick.selectOption(sheet);
    else await page.getByRole("tab", { name: sheet }).click();
    await active(sheet);
  };
  await choose();
  await page.locator("#wbc-1-1").click();
  const bar = page.locator(".wb-fbar");
  await bar.fill("Q1");
  await bar.press("Enter");
  await version(3);
  await page.locator(".wb-close").click();
  await page.locator(".wb-viewer").waitFor({ state: "detached" });
  await page.reload({ waitUntil: "networkidle" });
  await opener.click();
  await version(3);
  await choose();
  await page.locator("#wbc-1-1").filter({ hasText: "Q1" }).waitFor();
  await page.locator(".wb-close").click();
  await page.locator(".wb-viewer").waitFor({ state: "detached" });
  const done = page.waitForEvent("download");
  await page.locator('[data-file="' + name + '"] .card-dl').first().click();
  const file = await done;
  assert.equal(await file.failure(), null);
  const content = fs.readFileSync(await file.path(), "base64");
  const read = await page.request.post(root.origin + "/api/workbook/open", { maxRedirects: 0,
    data: { name, content, encoding: "base64", lang, sheet, patches: [], r0: 1, r1: 20 } });
  assert.equal(read.status(), 200);
  const exported = await read.json();
  assert.deepEqual(exported.sheets.map(s => s.name), ["Ventes", "Prix", sheet]);
  assert.equal(exported.window.sheet, sheet);
  assert.equal(exported.window.rows[0].cells[0][1], "Q1");
  const next = page.waitForResponse(root.origin + "/api/chat");
  await send(phone ? "Review the forecast." : "Relis les prévisions.");
  await next;
  assert.deepEqual(sent[1].attachments[0].patches.map(p => p.ops[0].op), ["add_sheet", "set_values"]);
  assert.equal(sent[1].attachments[0].content === data, true);
  await page.setViewportSize({ width: phone ? 360 : 920, height: 620 });
  const menu = page.locator(".wb-card .wb-dl");
  await menu.waitFor();
  if (await page.locator(".wb-viewer").count()) await page.locator(".wb-close").click();
  const trigger = menu.locator("summary");
  const items = menu.getByRole("menuitem");
  await page.waitForFunction(() => document.documentElement.style.getPropertyValue("--vvh") === "620px" &&
    !document.querySelector('.turn-bird[aria-busy="true"]'));
  // Force the trigger just above the composer regardless of the previous auto-scroll.
  const gap = await trigger.evaluate(el => {
    const scroll = el.closest("#scroll");
    const end = Math.min(scroll.getBoundingClientRect().bottom, document.querySelector("#composer").getBoundingClientRect().top);
    scroll.dispatchEvent(new WheelEvent("wheel"));
    scroll.scrollBy({top: el.getBoundingClientRect().bottom - end + 8, behavior: "instant"});
    scroll.dispatchEvent(new Event("scroll"));
    return end - el.getBoundingClientRect().bottom;
  });
  assert.ok(gap > 0 && gap < 12, "Download trigger must be at the bottom of the visible chat");
  const jump = page.locator("#btn-jump");
  assert.equal(await jump.evaluate(el => el.hidden), false, "we are scrolled away from the latest answer");
  const openUp = async () => {
    if (phone) {
      // Tap the trigger in place, without locator.tap() auto-scrolling it into the centre.
      const {x, y, width, height} = await trigger.boundingBox();
      await page.touchscreen.tap(x + width / 2, y + height / 2);
    } else await trigger.press("Enter");
    await items.last().waitFor();
    await page.waitForFunction(() => {
      const trigger = document.querySelector(".wb-card .wb-dl[open] summary");
      return trigger && trigger.nextElementSibling.getBoundingClientRect().bottom <= trigger.getBoundingClientRect().top;
    });
  };
  await openUp();
  await items.first().press("Escape");
  assert.ok(await trigger.evaluate(el => !el.parentElement.open && document.activeElement === el));
  await openUp();
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "download-" + lang + ".png") });
  // Visibility alone doesn't catch a rounded card clipping the bottom of its menu.
  assert.deepEqual(await items.evaluateAll(nodes => nodes.map(node => {
    const r = node.getBoundingClientRect();
    return [r.left + 5, r.right - 5].every(x => [r.top + 5, r.bottom - 5].every(y =>
      node.contains(document.elementFromPoint(x, y))));
  })), [true, true]);
  const download = page.waitForEvent("download");
  // The download menu is open above its trigger. Reproduce the scroll caused by moving
  // focus to the CSV item on a touch device, leaving the item itself visible.
  if (phone) await menu.evaluate(el => el.closest("#scroll").scrollTop -= 64);
  await activate(phone ? items.last() : items.first());
  assert.ok((await download).suggestedFilename().endsWith(phone ? ".csv" : ".xlsx"));
  assert.equal(await menu.evaluate(el => el.open), false);
  if (phone) await page.locator("#update-line").waitFor();
  // Click where the jump arrow used to steal the workbook button (not a locator's auto-scroll).
  const open = page.locator(".wb-card .wb-open");
  const point = await open.evaluate((el, phone) => {
    const r = el.getBoundingClientRect(), dock = document.querySelector("#dock").getBoundingClientRect();
    const x = phone ? r.x + r.width / 2 : dock.x + dock.width / 2, y = r.y + r.height / 2;
    const target = document.elementFromPoint(x, y);
    return { x, y, hit: el.contains(target), overlay: target?.className };
  }, phone);
  assert.ok(point.hit, "workbook action blocked by " + point.overlay);
  if (phone && process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "mobile-update.png") });
  if (phone) await page.touchscreen.tap(point.x, point.y);
  else await page.mouse.click(point.x, point.y);
  await page.locator(".wb-viewer .wb-close").click();
  await page.locator(".wb-viewer").waitFor({ state: "detached" });
  await page.locator("#scroll").evaluate(el => {
    el.dispatchEvent(new WheelEvent("wheel"));
    el.scrollTop = 0;
  });
  await jump.waitFor({ state: "visible" });
  if (phone) await jump.tap(); else await jump.click();
  await jump.waitFor({ state: "hidden" });
  assert.ok(await page.locator("#scroll").evaluate(el => el.scrollHeight - el.clientHeight - el.scrollTop <= 1));
  await page.evaluate(async () => {
    const { __test: { Viewer } } = await import("/static/workbook.js");
    const csv = new Viewer({ name: "test.csv", content: "Item,Price\nA,42\n" }, "fr");
    await csv.open("full");
  });
  await page.locator("dialog.wb-viewer .wb-vfoot").waitFor();
  assert.equal(await page.locator(".wb-add").count(), 0, "CSV cannot contain multiple sheets");
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, "XLSX create, cancel, reject, retry, undo, redo, edit, reload, export, model context and download menu passed");
}

(async () => {
  const executablePath = process.env.BROWSER_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser = await chromium.launch({ executablePath });
  try {
    await exercise(browser, false);
    await exercise(browser, true);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
