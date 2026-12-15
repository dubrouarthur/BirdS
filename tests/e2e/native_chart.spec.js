// Local demo. Only chat delivery is simulated. No preview image, model or renderer.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { openEditor } = require("./native_coedit.spec.js");

const cover = "La tour Eiffel", original = "Une prouesse technique, étage par étage";
const revised = "La tour Eiffel, étage par étage", caption = "Hauteur des plateformes en mètres";
const values = [57, 115, 276];
const digest = bytes => createHash("sha256").update(bytes).digest("hex");

// Check the chart cache and the embedded workbook independently of Bird's block model.
function presentation(bytes = undefined, expectedValues = values) {
  const script = `
import base64, io, json, sys
from zipfile import ZipFile
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt
cover, original, revised, caption, numbers = sys.argv[1:]
values = json.loads(numbers)
labels = ["1er étage", "2e étage", "Sommet"]
second = "Recettes par région"
regions, amounts = ["Europe", "Asia"], [44625, 45517.5]
series = "Hauteur (m)"
raw = sys.stdin.buffer.read()
if not raw:
    doc = Presentation()
    doc.slide_width, doc.slide_height = Inches(12), Inches(6.75)
    def text(slide, label, x, y, w, h, size):
        box = slide.shapes.add_textbox(*map(Inches, (x, y, w, h)))
        box.text = label
        box.text_frame.word_wrap = True
        font = box.text_frame.paragraphs[0].runs[0].font
        font.size, font.bold = Pt(size), size > 24
        font.color.rgb = RGBColor.from_string("153652")
    for title in [cover, second, original]:
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        text(slide, title, .6, .5, 10.8, .9, 30)
    goals = CategoryChartData(number_format='#,##0 "k€"')
    goals.categories = ["T1", "T2", "T3", "T4"]
    goals.add_series("Réalisé", [42, 59, 51, 76])
    goals.add_series("Objectif", [45, 50, 55, 60])
    from pptx.oxml.xmlchemy import OxmlElement
    panel = doc.slides[0].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches, (.6, 1.7, 10.8, 4.4)), goals)
    panel.chart._chartSpace.xpath(".//c:plotArea")[0].append(OxmlElement("c:dTable"))
    kpi = CategoryChartData()
    kpi.categories = regions
    kpi.add_series("Total", amounts)
    doc.slides[1].shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches, (.6, 1.7, 10.8, 4.4)), kpi)
    data = CategoryChartData(number_format='0.0 "m"')
    data.categories = labels
    data.add_series(series, values)
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches, (.6, 1.7, 6.6, 4.4)), data)
    text(slide, caption, 7.8, 3.1, 3.7, 1.6, 21)
    out = io.BytesIO()
    doc.save(out)
    print(base64.b64encode(out.getvalue()).decode())
else:
    slides = Presentation(io.BytesIO(raw)).slides
    assert [[s.text for s in page.shapes if s.has_text_frame] for page in slides] == [
        [cover], [second], [revised, caption]]
    money, = [s for s in slides[1].shapes if s.has_chart]
    assert list(money.chart.series[0].values) == amounts
    frame, = [s for s in slides[2].shapes if s.has_chart]
    chart = frame.chart
    assert chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
    assert [c.label for c in chart.plots[0].categories] == labels
    assert len(chart.series) == 1 and list(chart.series[0].values) == values
    with ZipFile(io.BytesIO(raw)) as archive:
        books = [n for n in archive.namelist() if n.startswith("ppt/embeddings/") and n.endswith(".xlsx")]
        sheets = [list(load_workbook(io.BytesIO(archive.read(book)), data_only=True).active.values) for book in books]
        assert len(sheets) == 3
        assert [(None, series), *zip(labels, values)] in sheets
        assert [(None, "Total"), *zip(regions, amounts)] in sheets
        assert [(None, "Réalisé", "Objectif"), ("T1", 42, 45), ("T2", 59, 50), ("T3", 51, 55), ("T4", 76, 60)] in sheets
`;
  return execFileSync(path.resolve(__dirname, "../../.venv/bin/python"),
    ["-IB", "-c", script, cover, original, revised, caption, JSON.stringify(expectedValues)],
    { input:bytes || "", encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" } }).trim();
}

async function check(browser, width, data) {
  const { page, panel, mobile, lang, source, writes, sent, errors } =
    await openEditor(browser, width, "pptx", data, cover, false);
  const act = button => mobile ? button.tap() : button.press("Enter");
  const slide = panel.locator(".ne-slide"), title = slide.locator(".ne-text").first();
  const chart = slide.locator("button.ne-chart");
  const shot = async stage => {
    if (process.env.SHOTS) await page.screenshot({ animations:"disabled",
      path:path.join(process.env.SHOTS, "chart-" + lang + "-" + width + "-" + stage + ".png") });
  };
  async function inspect(expected) {
    const cards = panel.locator(".nf-strip button");
    await cards.nth(2).waitFor();
    assert.equal(await cards.count(), 3);
    await act(cards.nth(1));
    const amount = lang === "fr" ? "45 517,5" : "45,517.5";
    await chart.locator('[data-value="45517.5"]').waitFor();
    await cards.nth(1).locator('svg [data-value="45517.5"]').waitFor({state:"attached"});
    assert.ok((await chart.locator("svg text").allTextContents()).includes(amount));
    assert.ok((await chart.getAttribute("aria-label")).includes(amount));
    if (mobile) await cards.nth(2).tap();
    else await cards.first().press("End");
    assert.equal(await panel.locator(".ne-mode select").inputValue(), "3");
    assert.deepEqual(await slide.locator(".ne-text").allTextContents(), [expected, caption]);
    await chart.locator("svg").waitFor();
    assert.equal(await chart.count(), 1);
    assert.equal(await chart.and(slide.getByRole("button", {name:/\S/})).count(), 1, "chart needs an accessible name");
    await page.evaluate(() => document.fonts.ready);
    const points = await chart.locator("svg [data-point]").evaluateAll(nodes => nodes.map(node => {
      const box = node.getBoundingClientRect();
      return { value:Number(node.dataset.value), visible:box.width > 0 && box.height > 0 &&
        node.checkVisibility({opacityProperty:true, visibilityProperty:true}) };
    }));
    assert.deepEqual(points.filter(p => p.visible).map(p => p.value), values);
    const [plot, text] = await Promise.all([chart.boundingBox(), slide.locator(".ne-text").last().boundingBox()]);
    assert.ok(plot.x >= 0 && plot.x + plot.width <= text.x && text.x + text.width <= width + 1,
      "the chart and right-hand text must be separate and fit on screen");
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    assert.equal(await page.locator("dialog.dr[open]").count(), 1);
  }
  try {
    assert.equal(source.blocks.filter(b => b.page === 3 && b.label === "chart" && b.chart).length, 1);
    const tableValues = chart.locator("svg text[data-table-value]");
    await tableValues.first().waitFor();
    assert.deepEqual(await tableValues.allTextContents(),
      [42,59,51,76,45,50,55,60].map(v=>v+" k€"));
    if (mobile) {
      await chart.tap();
      await act(panel.locator(".ne-values"));
      const grid = page.locator("dialog.nv-grid[open]");
      await grid.waitFor();
      await page.evaluate(() => document.fonts.ready);
      assert.deepEqual(await grid.locator("thead th").allTextContents(),
        ["Catégorie", "Réalisé (k€)", "Objectif (k€)"]);
      assert.ok(await grid.locator(".nv-scroll").evaluate(el => el.scrollWidth <= el.clientWidth + 1),
        "both data columns must fit at phone width");
      await act(grid.locator('button[type="button"]'));
      await grid.waitFor({state:"hidden"});
      assert.equal(writes.length, 0);
    }
    await inspect(original);
    await shot("before");
    if (mobile) await chart.tap();
    else await chart.focus();
    assert.ok(await panel.locator(".ne-save").isDisabled(), "selecting the chart does not edit it");
    if (mobile) await title.tap();
    else await title.focus();
    await title.fill(revised);
    const [response] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === "/api/office/native" &&
        r.request().method() === "POST" && r.request().postDataJSON().edits?.length > 0),
      act(panel.locator(".ne-save")),
    ]);
    assert.equal(response.status(), 200);
    const saved = await response.json();
    assert.equal(writes[0].sha256, source.sha256);
    assert.deepEqual(writes[0].edits, [{ id:source.blocks.find(b => b.text === original).id, text:revised }]);
    assert.notEqual(saved.sha256, source.sha256);
    assert.equal(digest(Buffer.from(saved.data, "base64")), saved.sha256);
    await panel.locator(".dr-title strong").filter({hasText:"Rapport-v2.pptx"}).waitFor();
    await panel.locator(".ne-save:disabled").waitFor();
    await act(panel.locator(".ne-close"));
    await panel.waitFor({state:"hidden"});
    const file = page.locator(".turn-bird .file-card");
    assert.equal(await file.count(), 1, "revisions share one card");
    assert.equal(await file.locator(".deck-versions option").count(), 2);
    await act(file.locator('[data-act="open-office"]'));
    await panel.locator('.ne-edit[aria-pressed="true"]').waitFor();
    await inspect(revised);
    await shot("after");
    const [download] = await Promise.all([page.waitForEvent("download"), act(panel.locator(".dr-download"))]);
    assert.equal(download.suggestedFilename(), "Rapport-v2.pptx");
    const bytes = fs.readFileSync(await download.path());
    assert.equal(digest(bytes), saved.sha256);
    presentation(bytes);
    assert.equal(writes.length, 1);
    // On the exported V2 change only one source value. Editing and cancelling,
    // undo and redo must neither generate a file nor post a new model turn.
    const command=panel.locator(".ne-values");
    if (mobile) {
      await chart.tap();
      await act(command);
    } else await chart.dblclick();
    const grid=page.locator("dialog.nv-grid[open]");
    const cell=grid.locator("input").nth(1);
    await grid.waitFor();
    assert.match(await grid.getAttribute("aria-label"),/ · m$/);
    assert.match(await cell.getAttribute("aria-label"),/Hauteur \(m\)$/);
    const paste=(field,text)=>field.evaluate((el,text)=>{
      const clipboardData=new DataTransfer();
      clipboardData.setData("text/plain",text);
      el.dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData}));
    },text);
    await paste(cell,"71\n22\n13");
    assert.equal(await cell.inputValue(),"115");
    assert.ok(await grid.locator("[role=alert]").textContent());
    await paste(cell,"71\n22\n");
    assert.equal(await cell.inputValue(),"71");
    assert.equal(await grid.locator("input").last().inputValue(),"22");
    await page.keyboard.press("Escape");
    await grid.waitFor({state:"hidden"});
    assert.ok(await panel.locator(".ne-save").isDisabled());
    if (mobile) await act(command);
    else await chart.press("Enter");
    assert.equal(await cell.inputValue(),"115");
    await cell.fill("");
    const submit=grid.locator("button[type=submit]");
    await act(submit);
    await grid.locator('[aria-invalid=true]').waitFor();
    assert.equal(await grid.evaluate(el=>el.scrollWidth>el.clientWidth+1),false);
    await cell.fill(lang==="fr"?"116,5":"116.5");
    await shot("edit");
    await act(submit);
    const changed=[57,116.5,276];
    const point=value=>Promise.all([chart,panel.locator(".nf-strip button").nth(2)].map(frame=>
      frame.locator('[data-value="'+value+'"]').waitFor({state:"attached"})));
    await point(116.5);
    await act(panel.getByRole("button",{name:lang==="fr"?"Annuler":"Undo",exact:true}).first());
    await point(115);
    await act(panel.getByRole("button",{name:lang==="fr"?"Rétablir":"Redo",exact:true}).first());
    await point(116.5);
    assert.equal(writes.length,1);
    await act(panel.locator(".ne-save"));
    await panel.locator(".dr-title strong").filter({hasText:"Rapport-v3.pptx"}).waitFor();
    await panel.locator(".ne-save:disabled").waitFor();
    assert.equal(writes.length,2);
    assert.deepEqual(writes[1].edits,[{id:saved.blocks.find(b=>b.page===3 && b.chart).id,chartValues:[changed]}]);
    await act(panel.locator(".ne-close"));
    await panel.waitFor({state:"hidden"});
    assert.equal(await file.count(),1);
    assert.equal(await file.locator(".deck-versions option").count(),3);
    await act(file.locator('[data-act="open-office"]'));
    await act(panel.locator(".nf-strip button").nth(2));
    await point(116.5);
    const [exported]=await Promise.all([page.waitForEvent("download"),act(panel.locator(".dr-download"))]);
    presentation(fs.readFileSync(await exported.path()),changed);
    assert.equal(sent.length, 1);
    assert.deepEqual(errors, []);
    console.log("native chart", lang, width, "slide 3, title and series revisions, SVG and embedded workbook verified");
  } catch (error) {
    await shot("failure");
    throw error;
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    const data = presentation();
    for (const width of [360, 1280]) await check(browser, width, data);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
