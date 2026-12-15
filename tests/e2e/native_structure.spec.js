// BIRD_URL=http://127.0.0.1:9843/ node tests/e2e/native_structure.spec.js
// Run against scripts/serve.py --demo. Only chat SSE is scripted. Each modification
// uses the real Office API and the final bytes are reopened with independent readers.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9843/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Local demo only");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const digest = data => createHash("sha256").update(Buffer.from(data, "base64")).digest("hex");
const native = res => new URL(res.url()).pathname === "/api/office/native" && res.request().method() === "POST";
const first = "Bilan du trimestre", last = "Budget prévisionnel";
const revised = "Bilan révisé 2026", closing = "Prochaines étapes", cellText = "Mars · 405 commandes";

function office(ext, data = "") {
  const script = `
import base64, io, json, sys
from docx import Document
from docx.text.paragraph import Paragraph
from pptx import Presentation
ext, first, last = sys.argv[1:]
raw = sys.stdin.buffer.read()
if not raw:
    if ext == "pptx":
        doc = Presentation()
        for title in [first, last]:
            slide = doc.slides.add_slide(doc.slide_layouts[5])
            slide.shapes.title.text = title
            slide.notes_slide.notes_text_frame.text = "Note · " + title
    else:
        doc = Document()
        doc.add_paragraph(first)
        doc.add_paragraph().add_run(last).bold = True
    buf = io.BytesIO()
    doc.save(buf)
    print(base64.b64encode(buf.getvalue()).decode())
else:
    buf = io.BytesIO(base64.b64decode(raw, validate=True))
    if ext == "pptx":
        slides = Presentation(buf).slides
        assert len({s.slide_id for s in slides}) == len(slides)
        print(json.dumps([dict(texts=[s.text for s in slide.shapes if s.has_text_frame and s.text],
            notes=slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "") for slide in slides]))
    else:
        doc = Document(buf)
        assert doc.paragraphs[-1].runs[0].bold
        print(json.dumps([item.text if isinstance(item, Paragraph)
            else [[cell.text for cell in row.cells] for row in item.rows] for item in doc.iter_inner_content()]))
`;
  const result = execFileSync(python, ["-I", "-c", script, ext, first, last],
    { input:data, encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" } }).trim();
  return data ? JSON.parse(result) : result;
}

async function check(browser, width, ext, data) {
  const mobile = width === 360, lang = mobile ? "fr" : "en", slides = ext === "pptx";
  const page = await browser.newPage({ viewport:{ width, height:mobile ? 780 : 900 },
    isMobile:mobile, hasTouch:mobile, locale:lang, colorScheme:mobile ? "dark" : "light",
    serviceWorkers:"block", acceptDownloads:true });
  page.setDefaultTimeout(15000);
  const errors = [], sent = [], writes = [];
  const file = { name:"Bilan." + ext, data, size:Buffer.from(data, "base64").length };
  const act = button => mobile ? button.tap() : button.press("Enter");
  const shot = async stage => {
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, {recursive:true});
    await page.screenshot({ animations:"disabled",
      path:path.join(process.env.SHOTS, "structure-" + width + "-" + ext + "-" + stage + ".png") });
  };
  page.on("pageerror", e => errors.push(e.message));
  page.on("dialog", async d => { errors.push(d.message()); await d.dismiss(); });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed:true })), lang);
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== base.origin && !["blob:", "data:"].includes(url.protocol)) {
      errors.push("external request");
      return route.abort();
    }
    if (url.pathname === "/api/chat") {
      sent.push(req.postDataJSON());
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files:sent.length === 1 ? [file] : []};
      return route.fulfill({ contentType:"text/event-stream",
        body:[answer, {type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    if (["/api/office", "/api/canvas/import", "/api/canvas/export", "/api/tool"].includes(url.pathname))
      errors.push("unexpected regeneration via " + url.pathname);
    if (url.pathname === "/api/office/native" && req.method() === "POST") {
      const body = req.postDataJSON();
      if (body.sha256) writes.push(body);
    }
    return route.continue();
  });
  const panel = page.locator("#canvas.is-hosted dialog.dr[open]");
  const title = panel.locator(".ne-text").first();
  const menu = panel.locator(".ne-structure");
  const pageNumber = panel.locator(".ne-mode select");
  const send = async text => {
    const count = sent.length + 1, input = page.locator("#composer-input");
    await input.fill(text);
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), count);
    assert.equal(sent.length, count);
    assert.equal(sent.at(-1).messages.at(-1).content, text);
  };
  let version = 1, current = digest(data);
  const versionName = () => "Bilan-v" + version + "." + ext;

  async function save(button) {
    const [response] = await Promise.all([page.waitForResponse(native), act(button)]);
    assert.equal(response.status(), 200, "native edit failed on V" + version);
    const request = response.request().postDataJSON(), saved = await response.json();
    assert.equal(request.sha256, current);
    assert.equal(digest(request.data), current);
    assert.equal(digest(saved.data), saved.sha256);
    assert.notEqual(saved.sha256, current);
    current = saved.sha256;
    version++;
    // A save replaces the dialog. Resolve subsequent controls only in the new revision.
    await panel.locator(".dr-title strong").filter({hasText:versionName()}).waitFor();
    await panel.locator(".ne-save:disabled").waitFor();
    assert.equal(await page.locator("dialog.dr[open]").count(), 1);
    const status = panel.locator(".ne-status");
    assert.equal(await status.textContent(), mobile ? "Version créée" : "Version created");
    assert.ok(await status.isVisible());
    assert.equal(await page.locator('#toasts [data-key="office-save"]').count(), 0);
    assert.equal(writes.length, version - 1, "one request per saved revision");
    assert.equal(sent.length, 1, "manual save must not invoke the model");
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    return office(ext, saved.data);
  }

  try {
    await page.goto(base.href);
    await page.waitForSelector("#starters .starter");
    await send(mobile ? "Prépare le bilan." : "Prepare the report.");
    const [read] = await Promise.all([page.waitForResponse(native),
      act(page.locator('.file-card [data-act="open-office"]'))]);
    assert.equal(read.status(), 200);
    assert.equal((await read.json()).sha256, current);
    await title.waitFor();
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await title.textContent(), first);
    if (mobile) await title.tap(); else await title.click();
    if (slides) {
      assert.equal(await pageNumber.inputValue(), "1");
      await title.fill(revised);
      await act(panel.locator(".nc-play"));
      await panel.locator(".nc-stop").waitFor();
      assert.equal(await panel.locator(".dr-stage").evaluate(el=>el.inert),true);
      await page.keyboard.press("ArrowRight");
      assert.equal(await pageNumber.inputValue(),"2");
      await act(panel.locator(".nc-previous"));
      await page.keyboard.press("Escape");
      assert.equal(await panel.locator(".dr-stage").evaluate(el=>el.inert),false);
      assert.equal(await title.textContent(),revised);
      assert.equal(writes.length,0);
    }

    // Dismiss the small menu without losing the selection, unsaved text, or entire editor.
    const action = page.locator(slides ? ".ne-later" : ".ne-create");
    await act(panel.locator(".ne-insert-tab"));
    await act(menu);
    await action.waitFor();
    await page.keyboard.press("Escape");
    await action.waitFor({state:"hidden"});
    assert.ok(await panel.isVisible());
    assert.equal(await title.textContent(), slides ? revised : first);
    assert.equal(writes.length, 0);
    await act(menu);
    await action.waitFor();

    let expected;
    if (!slides) {
      await page.locator(".ne-rows").fill("3");
      assert.equal(await page.locator(".ne-rows").evaluate(input=>input.dispatchEvent(
        new KeyboardEvent("keydown",{key:"z",bubbles:true,cancelable:true,ctrlKey:true}))),true,
        "Ctrl+Z belongs to the field, not the document");
      await page.locator(".ne-cols").fill("2");
      await shot("menu");
      const table = [["", ""], ["", ""], ["", ""]];
      assert.deepEqual(await save(action), [first, table, last], "table follows the selected paragraph");
      const cells = panel.locator('.ne-grid [role="cell"] .ne-text');
      assert.equal(await cells.count(), 6);
      assert.ok(await cells.first().evaluate(el => el === document.activeElement), "first new cell has focus");
      await cells.first().fill(cellText);
      await shot("cell");
      table[0][0] = cellText;
      expected = [first, table, last];
      assert.deepEqual(await save(panel.locator(".ne-save")), expected);
      assert.equal(await cells.first().textContent(), cellText);
    } else {
      await shot("menu");
      const reordered = [{texts:[last], notes:"Note · " + last}, {texts:[revised], notes:"Note · " + first}];
      assert.deepEqual(await save(action), reordered, "moving a slide must include its unsaved text and speaker notes");
      assert.equal(await pageNumber.inputValue(), "2");
      assert.equal(await title.textContent(), revised);
      await shot("moved");
      await act(panel.locator(".ne-insert-tab"));
      await act(menu);
      assert.deepEqual(await save(page.locator(".ne-insert")), [...reordered, {texts:[], notes:""}]);
      assert.equal(await pageNumber.inputValue(), "3");
      assert.equal(await pageNumber.locator("option").count(), 3);
      await act(panel.locator(".ne-insert-tab"));
      await act(panel.locator(".ne-add"));
      await panel.locator(".ne-text:focus").fill(closing);
      expected = [...reordered, {texts:[closing], notes:""}];
      assert.deepEqual(await save(panel.locator(".ne-save")), expected);
      assert.equal(await pageNumber.inputValue(), "3");
      assert.equal(await title.textContent(), closing);
    }
    await shot("saved");
    assert.equal(version, slides ? 4 : 3);
    const [download] = await Promise.all([page.waitForEvent("download"), act(panel.locator(".dr-download"))]);
    assert.equal(download.suggestedFilename(), versionName());
    assert.equal(digest(fs.readFileSync(await download.path()).toString("base64")), current);
    await act(panel.locator(".ne-close"));
    await panel.waitFor({state:"hidden"});
    await send(mobile ? "Résume ce document." : "Summarize this document.");
    assert.equal(sent.length, 2);
    assert.equal(sent[1].attachments?.length || 0, 0);
    assert.equal(sent[1].made?.length, 1);
    const latest = sent[1].made[0];
    assert.equal(latest.name, versionName());
    assert.equal(digest(latest.content), current);
    assert.deepEqual(office(ext, latest.content), expected);
    assert.deepEqual(errors, []);
    console.log("native structure", lang, width, versionName(), "saved, downloaded and reused in chat");
  } catch (error) {
    await shot("failure");
    throw error;
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const ext of ["docx", "pptx"]) {
      const data = office(ext);
      for (const width of [360, 1280]) await check(browser, width, ext, data);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
