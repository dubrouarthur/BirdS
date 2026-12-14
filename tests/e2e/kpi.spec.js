// Real demo server, real imports and native .pptx. No model or billing requests.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { chromium } = require("playwright");

const base = (process.env.BIRD_URL || "http://127.0.0.1:9462").replace(/\/$/, "");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const csv = "Mois;Ventes;Coûts;Objectif\nMars;12,5;5;15\nJanv;25,5;18;20\nFévr;12;6;13";
const xlsx = path.resolve(__dirname, "../fixtures/data/budget_suivi.xlsx");

async function journey(browser, mobile) {
  const lang = mobile ? "fr" : "en";
  const theme = mobile ? "light" : "dark";
  const page = await browser.newPage({
    viewport: mobile ? { width:320, height:650 } : { width:1280, height:840 },
    isMobile:mobile, hasTouch:mobile, colorScheme:theme, locale:lang,
  });
  const errors = [], uploads = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", req => {
    if (req.url() === base + "/api/kpi") uploads.push(req.postDataJSON());
  });
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)),
    {lang, theme, welcomed:true});
  const nav = page.locator("#nav-kpi");
  await page.goto(base + (mobile ? "/#kpi" : "/"));
  if (!mobile) {
    await nav.locator("svg").waitFor();
    await nav.press("Enter");
  }
  const dialog = page.locator("#kpi-dialog[open]");
  const stats = dialog.locator(".kd-stats");
  const amounts = async () => (await stats.locator("strong").allTextContents()).map(s => s.replace(/\s/g, ""));
  const widths = async () => {
    assert.ok(await dialog.evaluate(d => [d, d.querySelector(".kd-body")].every(el => el.scrollWidth <= el.clientWidth + 1)));
    assert.ok(await dialog.locator("#kpi-export").evaluate(el => el.getBoundingClientRect().bottom <= innerHeight + 1));
  };
  const update = async (change, expected = 200) => {
    const [response] = await Promise.all([page.waitForResponse(r => r.url() === base + "/api/kpi"), change()]);
    assert.equal(response.status(), expected);
    await dialog.locator("#kpi-import:enabled").waitFor();
  };
  const file = dialog.locator("#kpi-file");
  const send = (text, expected) => update(() => file.setInputFiles({
    name:"ventes.csv", mimeType:"text/csv", buffer:Buffer.from(text),
  }), expected);
  const change = (name, value) => update(() => dialog.locator("select[name=" + name + "]").selectOption(value));
  await stats.waitFor();
  await page.evaluate(() => document.fonts.ready);
  assert.equal(uploads.length, 0);
  assert.deepEqual(await amounts(), ["600", "32%", mobile ? "107,1%" : "107.1%"]);
  const variance = dialog.locator(".kd-gap");
  const toggle = variance.locator("summary");
  if (mobile) await toggle.tap();
  else await toggle.press("Enter");
  assert.deepEqual(await variance.locator("td").allInnerTexts(), ["+40", "2 / 6", "14", "54", "-8"]);
  assert.match(await variance.locator("th").last().innerText(), mobile ? /Mars/ : /Mar/);
  await widths();
  if (mobile) {
    await send(csv);
    assert.deepEqual(await amounts(), ["50", "42%", "104,2%"]);
    await toggle.tap();
    assert.deepEqual(await variance.locator("td").allInnerTexts(), ["+2", "2 / 3", "3,5", "5,5", "-2,5"]);
    await send(csv.replace("12;6;13", "12;6;0"));
    assert.equal(await variance.count(), 0);
    await send(csv);
    await change("target", "-");
    assert.equal(await variance.count(), 0);
    assert.match(await stats.innerText(), /Maximum/);
    assert.deepEqual(await amounts(), ["50", "42%", "25,5"]);
    const good = await stats.innerText();
    await send("invalid", 422);
    assert.match(await dialog.getByRole("alert").innerText(), /précédent/);
    assert.equal(await stats.innerText(), good);
  } else {
    await update(() => file.setInputFiles(xlsx));
    assert.equal((await amounts())[0], "261,464.02");
    await change("sheet", "Budget");
    assert.equal(await dialog.locator('select[name="value"]').inputValue(), "Budget annuel");
    assert.equal((await amounts())[0], "230,000");
  }
  await widths();
  if (process.env.SHOTS) await dialog.screenshot({path:path.join(process.env.SHOTS, "kpi-" + lang + ".png")});
  const save = dialog.locator("#kpi-export");
  const [download] = await Promise.all([page.waitForEvent("download"), mobile ? save.tap() : save.press("Enter")]);
  assert.equal(download.suggestedFilename(), "Bird-KPI.pptx");
  const last = uploads.at(-1);
  assert.equal(last.export, true);
  assert.equal(last.content, uploads[0].content);
  assert.equal(mobile ? last.target : last.sheet, mobile ? "-" : "Budget");
  // Reopen the actual browser download. Check the editable chart, not just the ZIP header.
  const values = execFileSync(python, ["-IB", "-c", `
import json, sys
from pptx import Presentation
presentation = Presentation(sys.argv[1])
chart = next(s.chart for s in presentation.slides[0].shapes if s.has_chart)
assert len(chart.series) == 1
assert any(s.has_table for slide in presentation.slides for s in slide.shapes)
print(json.dumps(list(chart.series[0].values)))
`, await download.path()], { encoding:"utf8" });
  const points = JSON.parse(values);
  if (mobile) assert.deepEqual(points, [12.5, 25.5, 12]);
  else assert.equal(points.reduce((a,b) => a+b, 0), 230000);
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  if (!mobile) assert.equal(await nav.evaluate(el => document.activeElement === el), true);
  assert.deepEqual(errors, []);
  console.log("OK", lang, theme, mobile ? "CSV" : "XLSX", "→ PPTX");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await journey(browser, true);
    await journey(browser, false);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
