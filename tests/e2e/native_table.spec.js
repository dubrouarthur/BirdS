// BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/native_table.spec.js
// Run against scripts/serve.py --demo. Only chat delivery and the desktop preview image are simulated.
// Native read/save go through the real API. Reopen its PowerPoint output independently of Bird's parser.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Local demo only");
const digest = data => createHash("sha256").update(Buffer.from(data, "base64")).digest("hex");
const native = response => new URL(response.url()).pathname === "/api/office/native";

function pptx(data = "") {
  const script = `
import base64, io, json, sys
from pptx import Presentation
from pptx.util import Inches

encoded = sys.stdin.buffer.read()
if not encoded:
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    table = slide.shapes.add_table(2, 3, Inches(1), Inches(1.5), Inches(7), Inches(3)).table
    table.cell(0,0).merge(table.cell(0,1))
    table.cell(0,0).text, table.cell(0,2).text = 'Ventes', 'Total'
    heading = table.cell(0,0).text_frame.paragraphs[0]
    heading.runs[0].font.italic = True
    heading.add_run().text = ' France'
    table.cell(1,0).text, table.cell(1,1).text, table.cell(1,2).text = 'Janv.', 'Fév.', '405'
    out = io.BytesIO()
    doc.save(out)
    print(base64.b64encode(out.getvalue()).decode('ascii'))
else:
    doc = Presentation(io.BytesIO(base64.b64decode(encoded, validate=True)))
    frame, = doc.slides[0].shapes
    table = frame.table
    assert table.cell(0,0).is_merge_origin and table.cell(0,1).is_spanned
    assert sum(c.width for c in table.columns) == frame.width
    assert sum(r.height for r in table.rows) == frame.height
    runs = table.cell(0,0).text_frame.paragraphs[0].runs
    assert [(r.text, bool(r.font.bold), bool(r.font.italic)) for r in runs] == [
        ("Ventes", True, True), (" ", False, False), ("France", False, True)]
    print(json.dumps(dict(
        x=frame.left/doc.slide_width, y=frame.top/doc.slide_height,
        w=frame.width/doc.slide_width, h=frame.height/doc.slide_height,
        cells=[c.text for c in table.iter_cells() if not c.is_spanned])))
`;
  const python = path.resolve(__dirname, "../../.venv/bin/python");
  const result = execFileSync(python, ["-I", "-c", script], {
    input: data, encoding: "utf8", env: { PATH: process.env.PATH, LANG: "C.UTF-8" },
  }).trim();
  return data ? JSON.parse(result) : result;
}

function preview() {
  const canvas = document.createElement("canvas");
  canvas.width = 1000;
  canvas.height = 750;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.font = "24px sans-serif";
  for (const [row, col, span, text] of [[0,0,2,"Ventes France"],[0,2,1,"Total"],[1,0,1,"Janv."],[1,1,1,"Fév."],[1,2,1,"405"]]) {
    const x = 100 + 700 * col / 3, y = 150 + 150 * row;
    ctx.fillStyle = row ? "#f5f7fc" : "#143853";
    ctx.fillRect(x, y, 700 * span / 3, 150);
    ctx.fillStyle = row ? "#143853" : "#fff";
    ctx.fillText(text, x + 12, y + 34);
  }
  return { kind:"slides", v:2, title:"Ventes", total:1, rendered:true,
    media:{ cover:canvas.toDataURL("image/jpeg").split(",")[1] },
    slides:[{ n:1, shapes:[{ img:"cover", alt:"Ventes", x:0, y:0, w:1000, h:750 }] }] };
}

async function shift(page, grip, dx, dy) {
  const box = await grip.boundingBox();
  const x = Math.round(box.x + box.width/2), y = Math.round(box.y + box.height/2);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx, y + dy, { steps:5 });
  await page.mouse.up();
}

async function headingStyles(heading) {
  const parts = await heading.locator("span").evaluateAll(nodes=>nodes.map(el=>{
    const style = getComputedStyle(el);
    return [el.textContent, style.fontWeight, style.fontStyle];
  }));
  assert.deepEqual(parts, [["Ventes","700","italic"],[" ","400","normal"],["France","400","italic"]],
    "font changes apply only to selected words, retaining the original italics");
}

async function formatHeading(page, panel, heading, mobile) {
  if (mobile) await heading.tap(); else await heading.click();
  assert.equal(await heading.textContent(), "Ventes France");
  assert.equal(await heading.locator("span").first().evaluate(el=>getComputedStyle(el).fontStyle), "italic");
  await heading.press("Control+End");
  for (let i=0; i<6; i++) await heading.press("Shift+ArrowLeft");
  assert.equal(await page.evaluate(()=>window.getSelection().toString()), "France");
  await heading.press("Control+i");
  assert.equal(await heading.locator("span").last().evaluate(el=>getComputedStyle(el).fontStyle), "italic");
  await heading.press("Control+Home");
  for (let i=0; i<6; i++) await heading.press("Shift+ArrowRight");
  assert.equal(await page.evaluate(()=>window.getSelection().toString()), "Ventes");
  const bold = panel.locator(".ne-bold");
  if (mobile) await bold.tap(); else await bold.click();
  await headingStyles(heading);
}

async function check(browser, width, data) {
  const mobile = width < 600, lang = mobile ? "fr" : "en", errors = [];
  const page = await browser.newPage({ viewport:{ width, height:mobile ? 780 : 900 },
    isMobile:mobile, hasTouch:mobile, locale:lang, colorScheme:mobile ? "dark" : "light", serviceWorkers:"block" });
  page.setDefaultTimeout(10000);
  const file = { name:"Ventes.pptx", data, size:Buffer.from(data, "base64").length };
  if (!mobile) file.preview = await page.evaluate(preview);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed:true })), lang);
  page.on("pageerror", e => errors.push(e.message));
  let chats = 0;
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/office") errors.push("legacy regeneration");
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    errors.push("external request");
    return route.abort();
  });
  await page.route("**/api/chat", route => {
    chats++;
    const answer = {type:"answer", content:"OK", stop_reason:"answer", files:[file]};
    return route.fulfill({ contentType:"text/event-stream",
      body:[answer, {type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const composer = page.locator("#composer-input");
  await composer.fill("Prépare le bilan.");
  await composer.press("Control+Enter");
  const [read] = await Promise.all([page.waitForResponse(native), page.locator('.file-card [data-act="open-office"]').click()]);
  assert.equal(read.status(), 200);
  const source = await read.json();
  const panel = page.locator("#canvas.is-hosted dialog.dr[open]");
  await panel.locator('.ne-edit[aria-pressed=true]').waitFor();
  const table = panel.locator(".ne-table");
  const values = panel.locator(".ne-table > .ne-cell .ne-text");
  const target = values.nth(3);
  await target.waitFor();
  assert.equal(await values.count(), 5, "the covered half of a merged cell should not be editable");
  await formatHeading(page, panel, values.first(), mobile);
  assert.equal(await target.textContent(), "Fév.");
  if (mobile) await target.tap(); else await target.click();
  assert.equal(await table.locator(":scope > .ne-cell.ne-active").count(), 1);
  assert.ok(await panel.locator(".ne-bold").isEnabled(), "the active object should be a text cell");
  await target.fill("Février");
  const move = table.locator(":scope > .ne-move"), resize = table.locator(":scope > .ne-resize");
  await page.evaluate(() => document.fonts.ready);
  async function shot(stage) {
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, {recursive:true});
    await page.screenshot({animations:"disabled", path:path.join(process.env.SHOTS, "table-"+width+"-"+stage+".png")});
  }
  await shot("edit");
  assert.ok(await target.evaluate(el=>Number(getComputedStyle(el).opacity)>0), "the edited cell must be visible");
  assert.ok(await move.isVisible() && await resize.isVisible(), "selecting a cell must reveal both table grips");
  assert.equal(await table.locator(".ne-cell :is(.ne-move,.ne-resize)").count(), 0);
  const before = await table.boundingBox();
  if (mobile) {
    await move.press("Shift+ArrowRight");
    await move.press("Shift+ArrowDown");
    await resize.press("Shift+ArrowLeft");
    await resize.press("Shift+ArrowDown");
  } else {
    await shift(page, move, 19, 13);
    await shift(page, resize, -21, 17);
  }
  const after = await table.boundingBox();
  const slide = await panel.locator(".ne-slide").boundingBox();
  assert.ok(after.x > before.x && after.y > before.y && after.width < before.width && after.height > before.height,
    "only the table frame should be moved and resized");
  const box = await target.boundingBox();
  assert.ok(Math.abs(box.x - after.x - after.width/3) < 3 && Math.abs(box.y - after.y - after.height/2) < 3,
    "cell position must follow table geometry");
  assert.ok(await target.evaluate(el=>Number(getComputedStyle(el).opacity)>0), "edited text must remain visible after moving");
  await shot("move");
  if (!mobile) {
    const card = await page.locator(".file-card.file-slides").boundingBox();
    const chat = await page.locator("#scroll").boundingBox();
    assert.ok(card.x >= chat.x && card.x + card.width <= chat.x + chat.width + 1,
      "the chat card must stay within its column when the editor takes half the viewport");
    assert.ok(await panel.locator(".ne-slide").evaluate(el=>{
      const original = el.querySelector(":scope > img");
      return !original || !original.checkVisibility({opacityProperty:true, visibilityProperty:true});
    }), "after moving the table, its original pixels must not show through at the old location");
  }
  const [response] = await Promise.all([page.waitForResponse(r=>native(r) && !!r.request().postDataJSON().edits?.length),
    panel.locator(".ne-save").click()]);
  assert.equal(response.status(), 200);
  const request = response.request().postDataJSON(), saved = await response.json();
  assert.equal(request.sha256, digest(data));
  assert.equal(saved.sha256, digest(saved.data));
  assert.equal(request.edits.length, 3, "one text edit, one format edit and one frame transformation");
  const title = source.blocks.find(b=>b.row===0 && b.col===0);
  assert.deepEqual(request.edits.find(e=>e.id===title.id), {id:title.id, inline:[
    {start:7, end:13, italic:true}, {start:0, end:6, bold:true},
  ]});
  const cell = source.blocks.find(b=>b.row===1 && b.col===1);
  assert.deepEqual(request.edits.find(e=>e.id===cell.id), {id:cell.id, text:"Février"});
  assert.deepEqual(saved.blocks.map(b=>b.id), source.blocks.map(b=>b.id), "table and cell IDs survive movement");
  const result = pptx(saved.data);
  assert.deepEqual(result.cells, ["Ventes France","Total","Janv.","Février","405"]);
  const expected = { x:(after.x-slide.x)/slide.width, y:(after.y-slide.y)/slide.height,
                     w:after.width/slide.width, h:after.height/slide.height };
  for (const key of Object.keys(expected)) {
    assert.ok(Math.abs(result[key]-expected[key])<.001, "native frame matches editor "+key);
  }
  await page.waitForFunction(()=>document.querySelector("#canvas dialog.dr[open] .ne-close:not(:disabled)"));
  await target.waitFor();
  assert.equal(await target.textContent(), "Février");
  await headingStyles(values.first());
  assert.equal(chats, 1, "manual save must not invoke chat");
  assert.deepEqual(errors, []);
  console.log("native table", width, lang, "cell saved, table transformed, PowerPoint verified");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    const data = pptx();
    for (const width of [360,1280]) await check(browser, width, data);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode = 1;});
