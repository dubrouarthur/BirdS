// Real chat and workbook reader, scripted answer events. No account or model required.
// BIRD_RATE_LIMIT=0 BIRD_SESSION_PANEL=1 .venv/bin/python scripts/serve.py --demo --port 9728
// BIRD_URL=http://127.0.0.1:9728/ node tests/e2e/deliverables.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9728/";
const bytes = name => fs.readFileSync(path.resolve(__dirname, "../fixtures/data/" + name + ".xlsx")).toString("base64");
const old = bytes("classeur_ventes"), current = bytes("budget_fusion");
const xlsx = data => ({ name: "budget.xlsx", data, mime: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });

async function run(browser, width, lang) {
  const page = await browser.newPage({
    viewport: { width, height: width < 500 ? 780 : 860 }, locale: lang, isMobile: width < 500, hasTouch: width < 500,
    colorScheme: lang === "en" ? "dark" : "light",
  });
  const errors = [], reads = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => {
    if (r.url().endsWith("/api/workbook/open")) reads.push(r.postDataJSON().content);
    if (/^https?:/.test(r.url()) && !r.url().startsWith(base)) errors.push(r.url());
  });
  page.setDefaultTimeout(9000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  const shot = async label => {
    if (process.env.SHOTS) {
      await page.waitForTimeout(300);
      await page.screenshot({path: path.join(process.env.SHOTS, lang + "-" + width + "-" + label + ".png")});
    }
  };
  const events = [
    { files: [xlsx(old), { name: "synthèse-équipe.txt", data: "b2s=" }, { name: "archive.zip" }] },
    { draft_email: { subject: "Invitation", to: ["camille@example.org"], body: "Bonjour" } },
    { files: [xlsx(current), { name: "export.xlsx", workbook_too_large: true, data: current }] },
  ];
  await page.route("**/api/chat", route => {
    const answer = { type: "answer", content: "OK", stop_reason: "answer", ...events.shift() };
    return route.fulfill({ contentType: "text/event-stream", body: [answer, { type: "done" }].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base);
  await page.waitForSelector("#starters .starter");
  const button = page.locator("#btn-deliverables");
  assert.ok(await button.isHidden());
  for (const [i, text] of ["A", "B", "C"].entries()) {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n && !document.querySelector('.turn-bird[aria-busy="true"]'), i+1);
  }
  await button.waitFor();
  assert.equal(await page.locator("#deliverables-n").innerText(), "6");
  if (await page.locator("#btn-session").isVisible()) assert.equal(await page.locator(".sp-chip-fact").innerText(), "");
  const dlg = page.locator("#deliverables");
  const find = dlg.getByRole("searchbox");
  const visible = dlg.locator(".deliv-item:visible");
  await button.press("Enter");
  await find.waitFor();
  await shot("gallery");
  assert.equal(await visible.count(), 6);
  assert.match(await visible.first().innerText(), /budget.xlsx/);
  assert.equal(await visible.filter({hasText:"export.xlsx"}).locator('[data-deliv="open"]').count(), 0);
  assert.equal(await visible.filter({hasText:"archive.zip"}).locator('[data-deliv="download"]').count(), 0);
  assert.ok(await dlg.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  assert.ok(await page.locator(".top").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await find.fill("equipe SYNTHese");
  assert.equal(await visible.count(), 1);
  await find.fill("absent");
  assert.match(await dlg.getByRole("status").innerText(), lang === "en" ? /No deliverables/ : /Aucun livrable/);
  await find.fill("excel budget");
  assert.equal(await visible.count(), 2);
  assert.match(await visible.first().innerText(), /(?:Réponse|Answer) 3/);
  assert.match(await visible.last().innerText(), /(?:Réponse|Answer) 1/);
  const [dl] = await Promise.all([page.waitForEvent("download"), visible.last().locator('[data-deliv="download"]').click()]);
  assert.equal(fs.readFileSync(await dl.path()).toString("base64") === old, true);
  await visible.last().locator('[data-deliv="open"]').click();
  await page.waitForSelector(".wb-grid .wb-c");
  assert.equal(reads[0] === old, true, "must open exactly the selected version");
  await page.click(".wb-close");
  await page.locator(".wb-grid").waitFor({ state: "hidden" });
  await button.click();
  await find.fill("Invitation");
  await visible.locator('[data-deliv="show"]').click();
  await page.waitForFunction(() => document.activeElement?.closest(".email-card"));
  await button.click();
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.id === "btn-deliverables");
  await button.click();
  await dlg.locator('[data-deliv="tools"]').click();
  const options = page.locator("#slash-list [role=option]");
  assert.deepEqual((await options.evaluateAll(items => items.map(el => el.id))).slice(0, 3), ["slash-deck", "slash-doc", "slash-sheet"]);
  await page.keyboard.press("ArrowRight");
  assert.equal(await page.locator("#composer-input").getAttribute("aria-activedescendant"), "slash-doc");
  await page.keyboard.press("Enter");
  assert.ok((await page.inputValue("#composer-input")).trim());
  assert.deepEqual(errors, []);
  console.log(lang, width, "OK");
  await page.close();
}
(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, lang] of [[1280,"fr"], [360,"en"], [320,"fr"]]) await run(browser, width, lang);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
