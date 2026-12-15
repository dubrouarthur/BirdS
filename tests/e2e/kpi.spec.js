// Full chat round trip on the local demo service. No model, third-party API or billing.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const {chromium} = require("playwright");
const base = (process.env.BIRD_URL || "http://127.0.0.1:9464").replace(/\/$/, "");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const csv = "Bilan 2026;;;;\n;;;;\nMois;Ventes;Coûts;Objectif;\nMars;12,5;5;15;\nJanv;25,5;18;20;\nFévr;12;6;13;";
const xlsx = path.resolve(__dirname, "../fixtures/data/budget_suivi.xlsx");

async function journey(browser, mobile, workbook = !mobile) {
  const lang = mobile ? "fr" : "en", theme = mobile ? "light" : "dark";
  const page = await browser.newPage({
    viewport: mobile ? {width: 320, height: 710} : {width: 1280, height: 890},
    isMobile: mobile, hasTouch: mobile, colorScheme: theme, locale: lang,
  });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(14000);
  page.on("request", req => {
    if (req.url() === base + "/api/chat" || req.url() === base + "/api/kpi") sent.push(req.url());
  });
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)),
    {lang, theme, welcomed:true});
  await page.goto(base + (mobile ? "/#kpi" : "/"));
  const msg = page.locator("#composer-input");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"kpi-"+lang+(workbook ? "-book-" : "-")+name+".png")});
  };
  try {
    assert.equal(await page.locator('#nav-kpi, .side-tools [data-i18n="qa.kpi"]').count(), 0);
    if (mobile) {
      await page.waitForFunction(()=>document.getElementById("composer-input").value.includes("KPI"));
      await msg.fill("");
      await page.locator("#btn-photo").tap();
      await page.locator("#plus-tools").tap();
    } else await page.locator("#btn-tools").press("Enter");
    const tool = page.locator("#slash-kpi");
    await tool.waitFor();
    // The mobile tools menu can be rebuilt while account capabilities arrive.
    await tool.waitFor({ state: "visible" });
    await shot("tools");
    if (mobile) await tool.tap();
    else await tool.click();
    await page.waitForFunction(()=>document.getElementById("composer-input").value.includes("KPI"));
    assert.ok(await msg.evaluate(el => document.activeElement === el));
    assert.equal(await page.locator("#kpi-dialog").count(),0);
    const starter = await msg.inputValue();
    if (!mobile) {
      await msg.fill("/kpi");
      await page.locator("#slash-kpi").waitFor();
      await msg.press("Enter");
      assert.equal(await msg.inputValue(),starter);
    }
    await page.locator("#file-input").setInputFiles(!workbook
      ? {name:"Rapport.csv", mimeType:"text/csv", buffer:Buffer.from(csv)} : xlsx);
    const suggestion = page.locator(".att-kpi");
    await suggestion.waitFor();
    if (!workbook) {
      await msg.fill("Fais des KPI à partir de ça");
      await suggestion.tap();
      assert.equal(await msg.inputValue(),"Fais des KPI à partir de ça");
    } else {
      await msg.fill("");
      await suggestion.click();
      assert.equal(await msg.inputValue(),starter);
    }
    assert.deepEqual(sent,[]);
    await shot("prompt");
    await page.locator("#btn-send").click();
    if (workbook) {
      const picker = page.locator(".kd-sheets"), action = picker.locator("button");
      await picker.waitFor();
      const select = picker.getByRole("combobox", {name:mobile ? /Feuille à analyser/ : /Worksheet/});
      assert.ok(await action.isDisabled());
      assert.equal(await page.locator(".file-card, .kd-report").count(),0);
      assert.deepEqual((await select.locator("option").allTextContents()).slice(1),
        ["1 · Réalisé","2 · Budget","3 · Services"]);
      await select.selectOption("1");
      await picker.evaluate(el=>Promise.all(el.getAnimations({subtree:true}).map(a=>a.finished.catch(()=>{}))));
      await shot("select");
      const rect = await picker.boundingBox(), dock = await page.locator("#dock").boundingBox();
      assert.ok(rect.y >= 0 && rect.y+rect.height <= dock.y, JSON.stringify({rect,dock}));
      assert.ok(await picker.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
      if (!mobile) {
        const field = await select.boundingBox(), button = await action.boundingBox();
        assert.ok(Math.abs(field.y-button.y) < 2 && field.x+field.width < button.x);
      }
      const press = el => mobile ? el.tap() : el.press("Enter");
      await msg.fill("Brouillon");
      await press(action);
      assert.equal(await msg.inputValue(),"Brouillon");
      assert.ok(await picker.getByRole("status").isVisible());
      await msg.fill("");
      await press(action);
      assert.equal(await msg.inputValue(),mobile ? "Feuille visible n° 1." : "Visible sheet #1.");
      assert.ok(await msg.evaluate(el=>document.activeElement===el));
      assert.deepEqual(sent,[base+"/api/chat"]);
      await press(page.locator("#btn-send"));
    }
    const report = page.locator(".kd-report");
    await report.locator(".kd-card strong").first().waitFor();
    const stats = (await report.locator(".kd-card strong").allTextContents()).map(s=>s.replace(/\s/g,""));
    console.log(lang,stats);
    assert.deepEqual(sent,Array(workbook ? 2 : 1).fill(base+"/api/chat"));
    if (!workbook) {
      assert.deepEqual(stats, ["50","42%","104,2%"]);
      assert.equal(await report.locator(".kd-gap summary strong").textContent(), "+2");
      const details = report.locator("details:not(.kd-gap)");
      await details.locator("summary").tap();
      assert.deepEqual(await details.locator("tbody td:last-child").allTextContents(), ["-2,5","+5,5","-1"]);
      assert.equal(await details.locator("tfoot td:last-child").textContent(), "+2");
      assert.ok(await details.locator("thead th").evaluateAll(cells => cells.every(cell =>
        cell.clientHeight < parseFloat(getComputedStyle(cell).lineHeight)*2+16)));
      await details.scrollIntoViewIfNeeded();
      await shot("variances");
      await details.locator("summary").tap();
      await report.locator(".kd-gap summary").click();
      assert.match(await report.innerText(), /Manque cumulé/);
    } else assert.equal(stats[0],mobile ? "261464,02" : "261,464.02");
    await page.waitForFunction(()=>getComputedStyle(document.querySelector(".kd-bars")).display==="flex");
    assert.ok(await report.locator(".kd-chart").evaluate(el=>el.clientHeight<=340));
    await report.evaluate(el=>el.closest(".file-card").scrollIntoView({block:"center",behavior:"instant"}));
    await page.waitForTimeout(200);
    await shot("report");
    assert.ok(await report.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    const card = page.locator(".file-card").filter({has:report});
    const [download] = await Promise.all([page.waitForEvent("download"),card.locator(".card-dl").click()]);
    assert.match(download.suggestedFilename(), /\.pptx$/);
    execFileSync(python, ["-IB","-c",`
import sys
from pptx import Presentation
p=Presentation(sys.argv[1])
assert len(p.slides)>=2
chart,=[s.chart for s in p.slides[0].shapes if s.has_chart]
assert round(sum(chart.series[0].values),2)==float(sys.argv[2])
if sys.argv[2]=="50":
    assert len(p.slides)==3 and list(chart.series[0].values)==[12.5,25.5,12]
`, await download.path(), !workbook ? "50":"261464.02"]);
    await page.reload();
    await report.locator(".kd-card").first().waitFor();
    assert.equal(sent.length,workbook ? 2 : 1);
    assert.deepEqual(errors,[]);
    console.log(lang, "chat, dashboard, native chart, reloaded without replay OK");
  } catch (err) {
    await shot("error");
    console.error(lang, errors, sent, (await page.locator("main").innerText()).slice(-800));
    throw err;
  } finally {await page.close();}
}

(async()=>{
  const browser = await chromium.launch();
  try {
    const settled = await Promise.allSettled([journey(browser,true),journey(browser,false)]);
    for (const result of settled) if(result.status==="rejected") throw result.reason;
    await journey(browser,true,true);
  } finally {await browser.close();}
})().catch(e=>{ console.error(e);process.exitCode=1; });
