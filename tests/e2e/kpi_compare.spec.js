// Two freshly attached tables, one ordered comparison. Only the disposable demo receives files.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const {chromium} = require("playwright");
const base = (process.env.BIRD_URL || "http://127.0.0.1:9464").replace(/\/$/, "");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const csv = (name, rows) => ({name, mimeType:"text/csv", buffer:Buffer.from("Région;Ventes (€)\n" + rows)});
const tables = [csv("janvier-ventes-toutes-regions.csv", "Nord;100\nSud;80"), csv("fevrier.csv", "Sud;120\nNord;90")];

function workbook(index, multiple = false) {
  const buffer = execFileSync(python, ["-IB", "-c", `
from io import BytesIO
from openpyxl import Workbook
import sys
w = Workbook()
w.active.title = "Ventes"
w.active.append(["Région","Ventes (€)"])
for row in ([["Nord",100],["Sud",80]], [["Sud",120],["Nord",90]])[int(sys.argv[1])]:
    w.active.append(row)
if sys.argv[2] == "1":
    ignored = w.create_sheet("Brouillon")
    ignored.append(["Région", "Ventes (€)"])
    ignored.append(["Sud", 99999])
    w.move_sheet(ignored, offset=-1)
    hidden = w.create_sheet("Interne")
    hidden.sheet_state = "hidden"
out = BytesIO()
w.save(out)
sys.stdout.buffer.write(out.getvalue())
`,String(index),multiple ? "1" : "0"]);
  return {name:tables[index].name.replace(/\.csv$/, ".xlsx"), buffer,
    mimeType:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"};
}

async function journey(browser, mobile, pair, files) {
  const lang = mobile ? "fr" : "en", theme = mobile ? "light" : "dark";
  const page = await browser.newPage({
    viewport: mobile ? {width:320, height:710} : {width:1280, height:890},
    isMobile:mobile, hasTouch:mobile, colorScheme:theme, locale:lang,
  });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => { if (r.url() === base + "/api/chat") sent.push(r.postDataJSON()); });
  page.setDefaultTimeout(15000);
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)), {lang, theme, welcomed:true});
  const press = async el => mobile ? el.tap() : el.press("Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-"+pair+"-"+name+".png")});
  };
  try {
    await page.goto(base + "/#kpi");
    const msg = page.locator("#composer-input"), upload = page.locator("#file-input");
    const swap = page.getByRole("button",{name:mobile ? "Inverser les deux périodes" : "Swap the two periods"});
    const prompt = page.locator(".att-kpi");
    await page.waitForFunction(()=>document.getElementById("composer-input").value.includes("KPI"));
    const starter = await msg.inputValue();
    await upload.setInputFiles(files);
    await swap.waitFor();
    assert.deepEqual(await page.locator(".att-period").allTextContents(),
      mobile ? ["Référence","Période comparée"] : ["Baseline","Comparison period"]);
    assert.equal(await prompt.count(),1);
    const comparison = await msg.inputValue();
    assert.match(comparison, mobile ? /^Compare les KPI de ces deux fichiers/ : /^Compare the KPIs of these two files/);
    assert.equal(await page.locator(".att-in .att-card").count(),2);
    if (pair !== "csv") {
      assert.match(await page.locator(".att-tray").innerText(), mobile ? /Tableur/ : /Spreadsheet/);
      assert.doesNotMatch(await page.locator(".att-tray").innerText(), /Excel/);
    }
    await press(page.locator(".att-in .att-x").last());
    await swap.waitFor({state:"hidden"});
    assert.equal(await msg.inputValue(),starter);
    const custom = "Comparer uniquement le Nord";
    await msg.fill(custom);
    await upload.setInputFiles(files[1]);
    await swap.waitFor();
    await press(prompt);
    assert.equal(await msg.inputValue(),custom);
    await msg.fill("");
    await press(prompt);
    assert.equal(await msg.inputValue(),comparison);
    assert.ok(await msg.evaluate(el=>document.activeElement===el));
    await press(swap);
    assert.ok(await swap.evaluate(el=>document.activeElement===el));
    assert.match(await page.locator(".att-in").first().innerText(), /fevrier\.(csv|xlsx)/);
    if (mobile) await press(swap);
    await page.waitForTimeout(300);
    await shot("ready");
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if (mobile && pair === "xlsx") {
      await page.setViewportSize({width:320,height:430});
      await msg.focus();
      await page.waitForTimeout(250);
      await shot("keyboard");
      const tray = page.locator(".att-tray");
      assert.ok(await tray.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight));
      // A second CSS ellipsis must not hide the suffix distinguishing the periods.
      assert.ok(await tray.locator(".att-name").evaluateAll(ns=>ns.length===2 &&
        ns.every(n=>n.scrollHeight<=n.clientHeight+1 && n.scrollWidth<=n.clientWidth+1 && n.textContent.endsWith(".xlsx"))));
      for (const target of [msg,swap,page.locator("#btn-send"), ...await tray.locator(".att-period, .att-name, .att-x").all()]) {
        const b = await target.boundingBox();
        assert.ok(b && b.x >= 0 && b.x + b.width <= 320 && b.y >= 0 && b.y + b.height <= 430, JSON.stringify(b));
      }
      await page.setViewportSize({width:320,height:710});
    }
    assert.deepEqual(sent,[]);
    await press(page.locator("#btn-send"));
    const downloads = page.locator(".file-card .card-dl");
    if (pair.startsWith("multi")) {
      const reply = page.locator("#conversation:not(.is-busy) .turn-bird").last();
      await reply.waitFor();
      assert.match(await reply.innerText(),mobile ? /Plusieurs feuilles/ : /Several sheets/);
      assert.equal(await downloads.count(),0);
      const picker = reply.locator(".kd-sheets");
      await picker.waitFor();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      const selects = picker.locator("select");
      const mixed = pair.endsWith("mixed"), count = mixed ? 1 : 2;
      assert.equal(await selects.count(),count);
      const use = picker.locator("button");
      assert.ok(await use.isDisabled());
      for (const select of await selects.all()) {
        assert.deepEqual((await select.locator("option").allTextContents()).slice(1),["1 · Brouillon","2 · Ventes"]);
        await select.selectOption("2");
      }
      await picker.evaluate(el=>Promise.all(el.getAnimations({subtree:true}).map(a=>a.finished.catch(()=>{}))));
      await shot("clarify");
      const rect = await picker.boundingBox(), dock = await page.locator("#dock").boundingBox();
      assert.ok(rect.y >= 0 && rect.y+rect.height <= dock.y, JSON.stringify({rect,dock}));
      if (pair.startsWith("multi-picker")) {
        await msg.fill("Une note à conserver");
        await press(use);
        assert.equal(await msg.inputValue(),"Une note à conserver");
        assert.ok(await picker.getByRole("status").isVisible());
        await msg.fill("");
        await press(use);
        assert.equal(await msg.inputValue(),mixed ? "Feuille visible n° 2." :
          mobile ? "Feuilles visibles n° 2 et 2." : "Visible sheets #2 and #2.");
        assert.ok(await msg.evaluate(el=>document.activeElement===el));
        assert.equal(sent.length,1);
      } else await msg.fill(mobile ? 'Sur la feuille « Ventes ».' : 'On sheet "Ventes".');
      await press(page.locator("#btn-send"));
      await page.locator("#conversation:not(.is-busy) .turn-bird").nth(1).waitFor();
      assert.deepEqual(sent[1].attachments.map(f=>[f.name,f.fresh]),sent[0].attachments.map(f=>[f.name,false]));
      assert.doesNotMatch(await reply.innerText(), /99999/);
    }
    await downloads.nth(1).waitFor();
    assert.equal(await downloads.count(),2);
    assert.equal(sent.length,pair.startsWith("multi") ? 2 : 1);
    const names = files.map(f=>f.name);
    assert.deepEqual(sent[0].attachments.map(f=>f.name),mobile ? names : names.reverse());
    await shot("files");
    for (const [i, ext] of ["xlsx","pptx"].entries()) {
      const [download] = await Promise.all([page.waitForEvent("download"),press(downloads.nth(i))]);
      assert.equal(download.suggestedFilename(),"Bird-Comparaison."+ext);
      const check = `
import sys
from io import BytesIO
from pathlib import Path
from openpyxl import load_workbook
from pptx import Presentation
data = Path(sys.argv[1]).read_bytes()
if sys.argv[2] == "xlsx":
    sheet = load_workbook(BytesIO(data)).active
    assert len(sheet._charts) == 1 and sheet["D7"].data_type == "f"
    values = load_workbook(BytesIO(data), data_only=True).active
    assert values["D7"].value == int(sys.argv[3])
else:
    deck = Presentation(BytesIO(data))
    assert any(shape.has_chart for slide in deck.slides for shape in slide.shapes)
`;
      execFileSync(python,["-IB","-c",check,await download.path(),ext,mobile ? "30" : "-30"]);
    }
    assert.deepEqual(errors,[]);
    console.log("OK",lang,pair,"draft preserved, swap,",sent.length,"turn(s), two editable exports");
  } finally {
    if (errors.length) console.error(errors);
    await shot("end");
    await page.close();
  }
}
(async () => {
  assert.ok(/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(base));
  const browser = await chromium.launch();
  try {
    const books = [workbook(0),workbook(1)];
    for (const mobile of [true,false]) await journey(browser,mobile,"csv",tables);
    await journey(browser,true,"xlsx",books);
    await journey(browser,false,"mixed",[tables[0],books[1]]);
    const multiple = [workbook(0,true),workbook(1,true)];
    for (const mobile of [true,false]) await journey(browser,mobile,"multi",multiple);
    await journey(browser,true,"multi-mixed",[tables[0],multiple[1]]);
    for (const mobile of [true,false]) await journey(browser,mobile,"multi-picker",multiple);
    await journey(browser,true,"multi-picker-mixed",[tables[0],multiple[1]]);
  }
  finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
