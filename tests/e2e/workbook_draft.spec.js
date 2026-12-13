// Real local XLSX API. Simulate delivery, a network cut before dispatch or a truncated reply after processing.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const python = path.resolve(__dirname, "../../.venv/bin/python");

function sales() {
  return execFileSync(python, ["-I", "-c", `
from io import BytesIO
import sys
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
wb = Workbook()
sales = wb.active
sales.title = "Sales"
sales.append(["Order", "Units", "Amount"])
for i in range(2, 242):
    sales.append([i-1, f"=A{i}*2", f"=B{i}*10"])
summary = wb.create_sheet("Summary")
summary.append(["Month", "Total"])
for i in range(12):
    summary.append([i+1, f"=SUM(Sales!C{2+20*i}:C{21+20*i})"])
for sheet, chart in [(sales, LineChart()), (summary, BarChart())]:
    chart.add_data(Reference(sheet, min_col=sheet.max_column, min_row=1, max_row=sheet.max_row), titles_from_data=True)
    sheet.add_chart(chart, "E3")
out = BytesIO()
wb.save(out)
sys.stdout.buffer.write(out.getvalue())
`]).toString("base64");
}

async function checkExport(page) {
  await page.locator(".wb-close").click();
  await page.reload({waitUntil:"networkidle"});
  const ready = page.waitForRequest(r => r.url().endsWith("/api/workbook/export"));
  const done = page.waitForEvent("download");
  await page.locator('[data-file="Sales.xlsx"] .card-dl').click();
  assert.equal((await ready).postDataJSON().patches.length, 1, "one accepted write even after reload");
  const file = await done;
  assert.equal(await file.failure(), null);
  execFileSync(python, ["-I", "-c", `
import io, sys
from openpyxl import load_workbook
data = sys.stdin.buffer.read()
wb = load_workbook(io.BytesIO(data))
assert wb.sheetnames == ["Sales", "Summary"]
assert wb["Sales"]["B5"].value == "=42+1"
assert wb["Sales"]["C241"].value == "=B241*10"
assert wb["Summary"]["B2"].value == "=SUM(Sales!C2:C21)"
values = load_workbook(io.BytesIO(data), data_only=True)
for name, ref, expected in [("Sales", "C5", 430), ("Summary", "B2", 4550)]:
    assert values[name][ref].value == expected, values[name][ref].value
    chart, = wb[name]._charts
    assert (chart.anchor._from.col, chart.anchor._from.row) == (4,2)
    cache = {p.idx:p.v for p in chart.series[0].val.numRef.numCache.pt}
    assert cache[int(ref[1:])-2] == expected
`], {input:fs.readFileSync(await file.path())});
}

async function exercise(browser, phone) {
  const lang = phone ? "en" : "fr";
  const data = phone ? fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64") : sales();
  const page = await browser.newPage({ viewport: { width: phone ? 360 : 1440, height: 900 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(10000);
  const errors = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files:[{name:"Sales.xlsx", data}]};
      return route.fulfill({ contentType:"text/event-stream",
        body:[answer, {type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    if (url.pathname === "/api/workbook/apply") {
      writes.push(req.postDataJSON().patch.ops);
      if (writes.length === 1) {
        if (phone) return route.abort("internetdisconnected");
        const reply = await (await route.fetch()).json();
        assert.equal(reply.ok, true);
        return route.fulfill({ contentType:"application/json", body:JSON.stringify(reply).slice(0,100) });
      }
    }
    return route.continue();
  });
  await page.goto(root.href, { waitUntil: "networkidle" });
  await page.fill("#composer-input", "Excel");
  await page.press("#composer-input", "Control+Enter");
  const open = page.locator('[data-act="open-workbook"]').first();
  await open.waitFor();
  if (!await page.locator(".wb-viewer").count()) await open.click();
  const bar = page.locator(".wb-fbar"), grid = page.locator(".wb-grid");
  const b = page.locator("#wbc-5-2"), c = page.locator("#wbc-5-3");
  const select = cell => phone ? cell.tap() : cell.click();
  await select(b);
  const before = await b.textContent();
  await bar.fill("=42+1");
  await bar.press("Enter");
  const warning = page.locator('.wb-formula [role="alert"]:visible');
  assert.match(await warning.innerText(), phone ? /B5 not saved/ : /B5 non enregistrée/);
  assert.ok(await warning.evaluate(el => {
    const r = el.getBoundingClientRect();
    return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
  }), "error visible inside the active viewer");
  assert.ok(await bar.evaluate(el => document.activeElement === el));
  assert.equal(await b.textContent(), before);
  assert.equal(await bar.inputValue(), "=42+1");
  assert.match(await bar.getAttribute("aria-description"), phone ? /Draft/ : /Brouillon/);
  if (process.env.SHOTS) {
    fs.mkdirSync(process.env.SHOTS, {recursive:true});
    await page.screenshot({path:path.join(process.env.SHOTS, "draft-" + lang + ".png")});
  }
  await select(c);
  const original = await bar.inputValue();
  await grid.press("7"); // start a different draft by typing directly in the grid
  await select(b);
  assert.equal(await bar.inputValue(), "=42+1");
  await select(c);
  assert.equal(await bar.inputValue(), "7");
  await bar.press("Escape");
  assert.equal(await bar.inputValue(), original);
  assert.equal(writes.length, 1, "moving and cancelling never commits drafts");
  await page.locator(".wb-close").click();
  await page.locator(".wb-viewer").waitFor({ state:"detached" });
  await open.click();
  await select(b);
  assert.equal(await bar.inputValue(), "=42+1");
  await bar.press("Enter");
  await page.waitForFunction(() => document.querySelector(".wb-vsel")?.value === "2");
  assert.equal(writes.length, 2);
  assert.deepEqual(writes[1], writes[0]);
  assert.match(await b.textContent(), /43/);
  assert.ok(!(await bar.getAttribute("aria-description")));
  if (!phone) await checkExport(page);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, "XLSX draft recovered, cancelled independently, retried once");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const phone of [false, true]) await exercise(browser, phone); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
