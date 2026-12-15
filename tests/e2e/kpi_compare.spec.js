// Two freshly attached CSVs, one ordered comparison. Only the disposable demo receives files.
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const {chromium} = require("playwright");
const base = (process.env.BIRD_URL || "http://127.0.0.1:9464").replace(/\/$/, "");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const csv = (name, rows) => ({name, mimeType:"text/csv", buffer:Buffer.from("Région;Ventes (€)\n" + rows)});
const files = [csv("janvier-ventes-toutes-regions.csv", "Nord;100\nSud;80"), csv("fevrier.csv", "Sud;120\nNord;90")];

async function journey(browser, mobile) {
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
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-"+name+".png")});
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
    assert.match(comparison, /^Compare /);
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
    assert.match(await page.locator(".att-in").first().innerText(), /fevrier.csv/);
    if (mobile) await press(swap);
    await page.waitForTimeout(300);
    await shot("ready");
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(sent,[]);
    await press(page.locator("#btn-send"));
    const downloads = page.locator(".file-card .card-dl");
    await downloads.nth(1).waitFor();
    assert.equal(await downloads.count(),2);
    assert.equal(sent.length,1);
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
    console.log("OK",lang,"draft preserved, swap, one chat turn, two editable exports");
  } finally {
    if (errors.length) console.error(errors);
    await shot("end");
    await page.close();
  }
}
(async () => {
  assert.ok(/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(base));
  const browser = await chromium.launch();
  try { for (const mobile of [true,false]) await journey(browser,mobile); }
  finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
