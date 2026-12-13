// Chat delivery is simulated. Inspect, save and reread the actual PowerPoint package.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");
const { openEditor, saveAndReuse } = require("./native_coedit.spec.js");

function pptx(data = "") {
  const script = `
import io, base64, sys
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt
raw = sys.stdin.buffer.read()
if not raw:
    doc = Presentation()
    doc.slide_width = Inches(13.333)
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string('102B45')
    heading = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
    heading.text = 'Ventes 2026'
    p = heading.text_frame.paragraphs[0]
    p.runs[0].font.size = Pt(34)
    p.runs[0].font.bold = True
    p.runs[0].font.color.rgb = RGBColor.from_string('FFFFFF')
    body = slide.shapes.add_textbox(Inches(1), Inches(2.5), Inches(11), Inches(.8))
    body.text = 'Progression'
    p = body.text_frame.paragraphs[0]
    p.runs[0].font.size = Pt(16)
    p.runs[0].font.bold = True
    p.runs[0].font.color.rgb = RGBColor.from_string('FFFFFF')
    detail = p.add_run()
    detail.text = ' des ventes en France'
    detail.font.size = Pt(12)
    detail.font.color.rgb = RGBColor.from_string('D9E8FF')
    table = slide.shapes.add_table(1,2,Inches(1),Inches(5),Inches(11),Inches(1)).table
    for cell, label in zip(table.iter_cells(), ('Premier trimestre','Mai')):
        cell.text = label
        cell.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
    doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text = 'Annexe'
    out = io.BytesIO()
    doc.save(out)
    print(base64.b64encode(out.getvalue()).decode())
else:
    slide = Presentation(io.BytesIO(base64.b64decode(raw))).slides[0]
    title, body, table = slide.shapes
    first, second = body.text_frame.paragraphs[0].runs
    assert first.font.size.pt == 16 and first.font.bold and second.font.size.pt == 12
    assert str(first.font.color.rgb) == 'FFFFFF' and str(second.font.color.rgb) == 'D9E8FF'
    assert body.left == Inches(1) and body.width == Inches(11)
    cell = table.table.cell(0,1)
    assert cell.text == 'Juin' and cell.text_frame.paragraphs[0].runs[0].font.size.pt == 11
`;
  return execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-c", script], {
    input: data, encoding: "utf8", env: { PATH: process.env.PATH, LANG: "C.UTF-8" },
  }).trim();
}

async function check(browser, width, data) {
  const session = await openEditor(browser, width, "pptx", data, "Ventes 2026");
  const { page, panel, mobile, writes, errors } = session;
  const shot = async name => {
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({path: path.join(process.env.SHOTS, "slide-" + width + "-" + name + ".png")});
  };
  const body = panel.locator(".ne-text").nth(1);
  const cell = panel.locator(".ne-cell .ne-text").last();
  await page.waitForFunction(() => Array.from(document.styleSheets).some(s => s.href?.includes("native-layout.css")));
  await page.evaluate(() => document.fonts.ready);
  if (mobile) {
    // Both editors share office-frame.css. Loading the workbook later must leave this header intact.
    const title = panel.locator(".wb-vtitle");
    const dimensions = () => title.evaluate(el => {
      const header = el.closest("header");
      return [getComputedStyle(el).flex, getComputedStyle(header).padding,
        header.offsetHeight, el.offsetWidth, header.scrollWidth];
    });
    const before = await dimensions();
    await page.addStyleTag({ url: "/static/workbook.css" });
    assert.deepEqual(await dimensions(), before);
  }
  const metrics = field => field.evaluate(el => {
    const rect = el.getBoundingClientRect();
    const stage = el.closest(".dr-stage").getBoundingClientRect();
    return {
      font: parseFloat(getComputedStyle(el).fontSize),
      visible: rect.top >= stage.top && rect.bottom <= stage.bottom && rect.left >= 0 && rect.right <= innerWidth,
      width: rect.width,
    };
  });
  const original = await metrics(body);
  const originalField = await body.elementHandle();
  if (mobile) await body.tap(); else await body.click();
  await shot("focused");
  const focused = await metrics(body);
  if (mobile) {
    assert.ok(original.font < 10 && focused.font >= 16 && focused.visible && focused.width >= width - 32,
      JSON.stringify({original, focused}));
    assert.ok(await body.evaluate(el => getComputedStyle(el).backgroundColor === "rgb(255, 255, 255)"
      && el.querySelectorAll("span").length >= 2 && [el, ...el.querySelectorAll("span")].every(node =>
        parseFloat(getComputedStyle(node).fontSize) >= 16 && getComputedStyle(node).color === "rgb(24, 37, 54)")));
    await panel.locator(".nc-copy").waitFor();
    assert.equal(await panel.locator(".nc-copy").getAttribute("aria-hidden"), "true");
  } else assert.deepEqual(focused, original);
  await body.press("Control+End");
  await body.press("Shift+ArrowLeft");
  assert.equal(await page.evaluate(() => getSelection().toString()), "e");
  await body.blur();
  assert.equal(await body.locator("span").last().evaluate(el => getComputedStyle(el).color), "rgb(217, 232, 255)");
  assert.ok(await originalField.evaluate(el => el.isConnected));
  assert.deepEqual(await metrics(body), original);
  assert.equal(writes.length, 0);
  if (mobile) await cell.tap(); else await cell.click();
  if (mobile) await page.setViewportSize({width, height: 390});
  await cell.fill("Juin");
  if (mobile) {
    const edit = await metrics(cell);
    assert.ok(edit.visible && edit.font >= 16, JSON.stringify(edit));
    await panel.locator(".nc-copy").filter({hasText:"Juin"}).waitFor();
    await shot("keyboard");
    await page.setViewportSize({width, height: 780});
  }
  const {saved} = await saveAndReuse(session);
  pptx(saved.data);
  assert.deepEqual(writes[0].edits.map(({id,...patch}) => patch), [{text:"Juin"}]);
  assert.deepEqual(errors, []);
  console.log("PowerPoint", width, "focus", original.font, focused.font);
}

(async () => {
  const browser = await chromium.launch();
  try {
    const data = pptx();
    for (const width of [320, 390, 1280]) await check(browser, width, data);
  } finally { await browser.close(); }
})();
