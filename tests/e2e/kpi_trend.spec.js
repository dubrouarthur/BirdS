// Synthetic reproduction of the Paris workbook. No model or search is needed.
// Run with check_chat_ux.py (local demo). Only --production enables one public upload.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const live = process.argv.includes("--production");
const base = live ? "https://www.askbird.io" : new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/").origin;
if (!live) assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(base).hostname));
const xlsx = lang => execFileSync(python, ["-IB", "-c", `
import sys, io
from openpyxl import Workbook
book = Workbook()
sheet = book.active
formatted = sys.argv[1] == "en"
sheet.title = "Évolution des loyers à Paris"
sheet.append(["Année", "Valeur", "Variation (%)"] if formatted else ["Année", "Loyer moyen (€/m²)"])
rents = [20.3,20.8,21.6,21.4,22.9,22.5,23.1,23.4,24.5,24.8]
for i in reversed(range(10)):
    sheet.append([2016 + i, rents[i]])
    if formatted:
        sheet.cell(sheet.max_row,2).number_format = '0.0 "€/m²"'
        if i:
            sheet.cell(sheet.max_row,3,rents[i]/rents[i-1]-1).number_format = "0.00%"
out = io.BytesIO()
book.save(out)
sys.stdout.buffer.write(out.getvalue())
`,lang]);

async function check(browser, mobile, lang="fr") {
  const page = await browser.newPage({locale:lang, hasTouch:mobile, isMobile:mobile,
    colorScheme:mobile ? "dark" : "light", viewport:mobile ? {width:360,height:800} : {width:1280,height:940}});
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => {
    if (r.url() === base + "/api/chat" && r.method() === "POST") sent.push(r.url());
  });
  page.setDefaultTimeout(25000);
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
    localStorage.setItem("bird.searchScope", JSON.stringify({sources:"public",depth:"deep"}));
  },lang);
  await page.goto(base + "/#kpi");
  await page.waitForFunction(()=>document.querySelector("#composer-input").value.includes("KPI"));
  const remaining = () => page.evaluate(async () => {
    const {quota} = await (await fetch("/api/health", {cache:"no-store"})).json();
    return quota?.tier === "anon" ? quota.messages.remaining : null;
  });
  const before = await remaining();
  if (before !== null) assert.ok(before > 0, "No visitor trial available");
  await page.locator("#file-input").setInputFiles({name:"evolution-des-loyers-a-paris.xlsx",
    mimeType:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer:xlsx(lang)});
  await page.locator(".att-kpi").waitFor();
  await page.locator("#btn-send").click();
  const report = page.locator(".kd-report"), plot = report.locator(".kd-line");
  await plot.waitFor();
  assert.equal(await page.locator(".file-card").count(), 2);
  assert.equal(await plot.locator(".kd-observation").count(), 10);
  assert.deepEqual((await report.locator(".kd-card strong").allTextContents()).map(s=>s.replace(/\s/g,"")),
                   lang==="fr" ? ["24,8","+4,5","+22,2%"] : ["24.8","+4.5","+22.2%"]);
  assert.match(await plot.getAttribute("aria-label"), /€\/m²/);
  assert.match(await plot.getAttribute("aria-valuetext"), /2025.*24[.,]8/);
  if (mobile) {
    const rect = await plot.boundingBox();
    await plot.tap({position:{x:1,y:rect.height/2}});
  } else await plot.press("Home");
  assert.match(await plot.getAttribute("aria-valuetext"), /2016.*20[.,]3/);
  await plot.press("ArrowRight");
  assert.match(await plot.getAttribute("aria-valuetext"), /2017.*20[.,]8/);
  await plot.press("End");
  assert.ok(await report.evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await report.evaluate(n=>n.scrollIntoView({block:"center",behavior:"instant"}));
  const shot = (mobile ? "trend-mobile" : "trend") + (lang === "fr" ? "" : "-en") + ".png";
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,shot)});
  await report.locator("summary").click();
  assert.equal(await report.locator("tbody tr").count(), 10);
  assert.equal(await report.locator("tfoot").count(), 0);
  const [file] = await Promise.all([page.waitForEvent("download"),page.locator(".file-card").filter({has:report}).locator(".card-dl").click()]);
  assert.match(file.suggestedFilename(),/\.pptx$/);
  execFileSync(python, ["-IB", "-c", `
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
import sys
slides=Presentation(sys.argv[1]).slides
assert len(slides)==3
assert [len(s.table.rows)-1 for slide in slides for s in slide.shapes if s.has_table]==[5,5]
chart, = [s.chart for s in slides[0].shapes if s.has_chart]
assert "€/m²" in chart.series[0].name
assert chart.chart_type==XL_CHART_TYPE.LINE_MARKERS
assert tuple(chart.series[0].values)==(20.3,20.8,21.6,21.4,22.9,22.5,23.1,23.4,24.5,24.8)
`, await file.path()]);
  await page.reload();
  await plot.waitFor();
  if (before !== null) {
    const after = await remaining();
    assert.equal(after, before, "A local KPI operation consumed a hosted trial");
    console.log("Visitor balance", before, after);
  }
  assert.equal(sent.length, 1);
  assert.deepEqual(errors, []);
  console.log("OK",lang,mobile ? "mobile":"desktop","10 years, trend, download, reload",base);
  await page.close();
}

(async()=>{
  const browser = await chromium.launch();
  try {
    await check(browser,false);
    if (!live) {
      await check(browser,true);
      await check(browser,true,"en");
    }
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
