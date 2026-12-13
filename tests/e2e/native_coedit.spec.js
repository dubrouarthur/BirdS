// BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/native_coedit.spec.js
// Run against scripts/serve.py --demo. Simulate chat SSE, desktop preview pixels and one failed mobile save.
// The browser reads/patches real OOXML through /api/office/native and Python reopens the bytes sent back to chat.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Local demo only");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const original = "Bilan 2024";
const untouched = "Mars · 405 commandes";
const third = "Avril · 413 commandes";
const digest = data => createHash("sha256").update(Buffer.from(data, "base64")).digest("hex");

// Generate in memory and reopen independently of Bird's own parser. No fixture files or user data.
function office(ext, data = "", geometry = false) {
  const script = `
import base64, io, json, sys
from docx import Document
from pptx import Presentation
from pptx.util import Inches

ext, title, note, third, geometry = sys.argv[1:]
data = sys.stdin.buffer.read()
if data:
    f = io.BytesIO(base64.b64decode(data, validate=True))
    if ext == "pptx":
        deck = Presentation(f)
        shapes = [s for slide in deck.slides for s in slide.shapes if s.has_text_frame]
        texts = [s.text for s in shapes]
        if geometry == "true":
            texts = [dict(text=s.text, x=s.left/deck.slide_width, y=s.top/deck.slide_height,
                          w=s.width/deck.slide_width, h=s.height/deck.slide_height) for s in shapes]
    else:
        texts = [p.text for p in Document(f).paragraphs]
    print(json.dumps(texts))
else:
    if ext == "pptx":
        doc = Presentation()
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        from pptx.dml.color import RGBColor
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string("EEF4FF")
        for top, text in [(1, title), (3, note)]:
            slide.shapes.add_textbox(Inches(1), Inches(top), Inches(8), Inches(1)).text = text
    else:
        doc = Document()
        doc.add_heading(title, 0)
        doc.add_paragraph(note)
        doc.add_paragraph(third)
    f = io.BytesIO()
    doc.save(f)
    print(base64.b64encode(f.getvalue()).decode("ascii"))
`;
  const result = execFileSync(python, ["-I", "-c", script, ext, original, untouched, third, String(geometry)],
    { input: data, encoding: "utf8", env: { PATH: process.env.PATH, LANG: "C.UTF-8" } }).trim();
  return data ? JSON.parse(result) : result;
}

function rendered({ ext, original, untouched, third }) {
  const deck = ext === "pptx", canvas = document.createElement("canvas");
  canvas.width = deck ? 1280 : 640;
  canvas.height = deck ? 960 : 900;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#143853";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#fff";
  ctx.font = "bold 42px sans-serif";
  ctx.fillText(original, deck ? 142 : 50, deck ? 182 : 106);
  ctx.font = "24px sans-serif";
  ctx.fillText(untouched, deck ? 142 : 50, deck ? 424 : 210);
  if (!deck) ctx.fillText(third, 50, 255);
  const media = { cover: canvas.toDataURL("image/jpeg").split(",")[1] };
  const page = { img: "cover", alt: original };
  return {
    kind: deck ? "slides" : "document", v: 2, title: original, total: 1, media, rendered: true,
    ...(deck ? { slides: [{ n: 1, shapes: [{ ...page, x: 0, y: 0, w: 1280, h: 960 }] }] } : { pages: [page] }),
  };
}

async function openEditor(browser, width, ext, data, firstText=original, withMockPreview=true) {
  const mobile = width < 600, lang = mobile ? "fr" : "en";
  const page = await browser.newPage({ viewport: { width, height: mobile ? 780 : 900 },
    isMobile: mobile, hasTouch: mobile, locale: lang, colorScheme: mobile ? "light" : "dark", serviceWorkers: "block" });
  page.setDefaultTimeout(10000);
  const errors = [], sent = [], writes = [];
  let opening = false;
  const file = { name: "Rapport." + ext, data, size: Buffer.from(data, "base64").length };
  if (!mobile && withMockPreview) file.preview = await page.evaluate(rendered, firstText==="Lire le ciel" ?
    { ext, original:firstText, untouched:"Journal des observations", third:"Carnet de terrain" } :
    firstText===original ? { ext, original, untouched, third } :
    { ext, original:"La CSRD en Europe", untouched:"Calendrier de publication", third:"Union européenne" });
  page.on("pageerror", e => errors.push(e.message));
  page.on("response", r => {
    if (r.headers()["x-test-outage"]) return console.log("Simulated outage", r.status(), ext, width);
    if (new URL(r.url()).pathname === "/api/office/native" && r.status() !== 200)
      console.error("Native Office request failed", r.status(), ext, width);
  });
  page.on("request", r => {
    const url = new URL(r.url());
    if (!opening && /\/(native-arrange|native-find|native-replace|workbook-entry)\.(js|css)$/.test(url.pathname))
      errors.push("Editor extension loaded in chat before opening a file");
    if (url.pathname === "/api/office") errors.push("legacy regeneration");
    if (url.pathname === "/api/office/native" && r.method() === "POST") {
      const body = r.postDataJSON();
      if (body.edits?.length) writes.push(body);
    }
  });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    errors.push("unexpected external request");
    return route.abort();
  });
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const answer = { type: "answer", content: "OK", stop_reason: "answer", files: sent.length === 1 ? [file] : [] };
    return route.fulfill({ contentType: "text/event-stream",
      body: [answer, { type: "done" }].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  const send = async text => {
    const next = sent.length + 1;
    if (text !== undefined) await input.fill(text);
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), next);
  };
  await send(mobile ? "Prépare le bilan." : "Prepare the report.");
  const inspected = page.waitForResponse(r => new URL(r.url()).pathname === "/api/office/native");
  opening = true;
  await page.locator('.file-card [data-act="open-office"]').click();
  const panel = page.locator("#canvas.is-hosted dialog.dr[open]");
  await panel.waitFor();
  assert.equal(await page.locator("dialog.dr[open]").count(), 1);
  await panel.locator('.ne-edit[aria-pressed=true]').waitFor();
  assert.equal(await page.locator(".file-current").count(),1);
  assert.equal(await page.locator(".file-current .card-preview").isVisible(),false);
  const title = panel.locator(".ne-text").first();
  await title.waitFor();
  assert.equal(await title.textContent(), firstText);
  const source = await (await inspected).json();
  return { page, panel, input, title, send, sent, errors, writes, source, file, mobile, lang, width, ext };
}

async function check(browser, width, ext, data) {
  const session = await openEditor(browser, width, ext, data);
  const { page, panel, title, mobile } = session;
  if (ext==="pptx") assert.equal(await panel.locator(".ne-slide").evaluate(el=>el.style.backgroundColor),"rgb(238, 244, 255)");
  const updated = mobile ? "Bilan révisé 2026" : "Updated report 2026";
  const inserted = "New quarterly target";
  await title.fill(updated);
  if(ext==="pptx" && !mobile) {
    const palette=panel.locator(".nc-format.nc-floating");
    await palette.waitFor();
    const [bar,r]=await Promise.all([palette.boundingBox(),title.boundingBox()]);
    assert.ok(bar.y+bar.height<=r.y || bar.y>=r.y+r.height, "format controls stay clear of text");
  }
  await title.press("Control+End");
  await title.press("Control+u");
  assert.equal(await panel.locator(".ne-underline").getAttribute("aria-pressed"),"true");
  await panel.locator('[data-align="center"]').click();
  assert.equal(await title.evaluate(el=>getComputedStyle(el).textAlign),"center");
  if (ext==="docx") {
    await panel.locator(".ne-paragraph").selectOption("heading1");
    await panel.locator(".nw-font").selectOption("Georgia");
    await panel.locator(".nw-spacing").selectOption("1.5");
    assert.equal(await title.evaluate(el=>el.style.fontFamily),"Georgia, serif");
    assert.equal(await title.evaluate(el=>el.parentElement.dataset.paragraph),"heading1");
  } else {
    await panel.locator(".ne-arrange").selectOption("top");
    assert.equal(await title.evaluate(el=>el.parentElement.style.top),"0%");
  }
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1), "editor should fit its panel");
  if (ext === "pptx" && mobile) {
    const slide = await panel.locator(".ne-slide").boundingBox();
    assert.ok(Math.abs(slide.width / slide.height - 4 / 3) < 0.01, "respect original slide size without a render");
  }
  if (process.env.SHOTS) {
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({path: path.join(process.env.SHOTS, "coedit-" + width + "-" + ext + ".png")});
  }
  if (!mobile) {
    await panel.locator(".ne-bold").click();
    await panel.locator(".ne-insert-tab").click();
    await panel.locator(".ne-add").click();
    await panel.locator(".ne-text:focus").fill(inserted);
    await panel.getByRole("button", { name: "Undo", exact: true }).click();
    await panel.getByRole("button", { name: "Redo", exact: true }).click();
    assert.equal(await panel.locator(".ne-active .ne-text").textContent(), inserted);
  }
  if (mobile) await failPendingSave(session);
  else await truncateSave(session);
  const fallback = !mobile && ext==="docx";
  if (fallback) await page.evaluate(()=>Object.defineProperty(crypto,"subtle",{value:undefined}));
  const checks = [];
  page.on("request",request=>{
    if (new URL(request.url()).pathname !== "/api/office/native") return;
    const body = request.postDataJSON();
    if (!body.edits.length && body.sha256) checks.push([body.sha256,digest(body.data)]);
  });
  const { saved, source } = await saveAndReuse(session, false, true);
  assert.deepEqual(checks, fallback ? [[saved.sha256,saved.sha256]] : []);
  const savedTitle=saved.blocks.find(b=>b.text===updated);
  assert.equal(savedTitle.align,"center");
  assert.equal(savedTitle.underline,true);
  if (ext==="docx") {
    assert.equal(savedTitle.paragraphStyle,"heading1");
    assert.equal(savedTitle.font,"Georgia");
    assert.equal(savedTitle.spacing,1.5);
  }
  else assert.equal(savedTitle.y,0);
  if (!mobile) assert.ok(saved.blocks.some(b => b.text === updated && b.bold === true));
  const expected = mobile ? [updated, untouched] :
    ext === "pptx" ? [updated, untouched, inserted] : [updated, inserted, untouched];
  if (ext === "docx") expected.push(third);
  assert.deepEqual(office(ext, source.content), expected);
}

async function truncateSave({ page, panel, writes }) {
  const before = await panel.locator(".ne-text").allTextContents();
  await page.route("**/api/office/native", async route => {
    const response = await route.fetch();
    const payload = await response.json();
    assert.equal(digest(payload.data),payload.sha256);
    // HTTP and JSON are valid. Only the base64 file is incomplete.
    payload.data = payload.data.slice(0,112);
    await route.fulfill({response,json:payload});
  }, { times:1 });
  const save = panel.locator(".ne-save");
  await save.click();
  await panel.locator(".ne-info").filter({hasText:"Could not save"}).waitFor();
  assert.equal(writes.length,1);
  assert.ok(await save.isEnabled());
  assert.deepEqual(await panel.locator(".ne-text").allTextContents(),before);
  assert.equal(await page.locator(".file-card").count(),1);
}

async function failPendingSave({ page, panel, ext, writes }) {
  const before = await panel.locator(".ne-text").allTextContents();
  const save = panel.locator(".ne-save");
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route("**/api/office/native", async route => {
    await gate;
    await route.fulfill({ status:503, headers:{ "x-test-outage":"1" }, json:{ detail:"simulated outage" } });
  }, { times:1 });
  try {
    await save.click();
    await panel.locator(".dr-stage[inert]").waitFor();
    assert.ok(await save.isDisabled());
    const add = panel.locator(ext === "pptx" ? ".nc-text" : ".nw-add");
    const { x, y, width, height } = await add.boundingBox();
    await page.touchscreen.tap(x + width/2, y + height/2);
    assert.deepEqual(await panel.locator(".ne-text").allTextContents(), before, "no unsaved insertion during save");
    assert.ok(await add.evaluate(el => !!el.closest("[inert]")));
    // Shortcut handlers can still dispatch a programmatic click on an inert control.
    await add.evaluate(el => el.click());
    await panel.locator(".nr-history button").first().evaluate(el => el.click());
    assert.deepEqual(await panel.locator(".ne-text").allTextContents(), before, "save owns the history until settled");
    assert.match(await panel.locator(".ne-info").textContent(), /Enregistrement…/);
  } finally { release(); }
  await panel.locator(".ne-info").filter({hasText:"Enregistrement impossible"}).waitFor();
  assert.equal(writes.length, 1);
  assert.ok(await save.isEnabled());
  assert.ok(await panel.locator(".nc-dock").evaluate(el => !el.inert));
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, "save-retry-" + ext + ".png")});
  const history = panel.locator(".nr-history button");
  await history.first().tap();
  await history.last().tap();
  assert.deepEqual(await panel.locator(".ne-text").allTextContents(), before);
}

async function saveAndReuse(session, resume = false, retry = false) {
  const { page, panel, title, input, sent, send, file, mobile, lang, width, ext, writes, errors } = session;
  const { data } = file;
  const followup = mobile ? "Résume ce document." : "Summarize this document.";
  if (resume) {
    await input.fill(followup);
    await input.press("Control+Enter");
    await page.locator("#toasts .toast").filter({ hasText: /Save your document first/i }).waitFor();
    assert.equal(sent.length, 1, "an unsaved file must not be sent to chat");
    assert.equal(await input.inputValue(), followup);
    assert.ok(await panel.locator(".ne-save").isEnabled());
  }
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === "/api/office/native" &&
      r.request().method() === "POST" && !!r.request().postDataJSON().edits?.length),
    panel.locator(".ne-save").click(),
  ]);
  assert.equal(response.status(), 200);
  const saved = await response.json();
  assert.equal(writes.length, retry ? 2 : 1);
  if (retry) assert.deepEqual(writes[1], writes[0], "retry sends the same native changes on the same file");
  assert.equal(writes[0].sha256, digest(data));
  assert.equal(digest(writes[0].data), digest(data));
  assert.equal(saved.sha256, digest(saved.data));
  assert.notEqual(saved.sha256, digest(data));
  assert.equal(sent.length, 1, "manual save must not invoke the chat");
  // The host can replace the dialog after saving. Resolve the visible close button in the new instance.
  await page.waitForFunction(() => {
    const buttons = document.querySelectorAll("#canvas.is-hosted dialog.dr[open] .ne-close");
    return buttons.length === 1 && !buttons[0].disabled;
  });
  if (!saved.preview) {
    await title.waitFor();
    assert.equal(await title.textContent(), saved.blocks[0].text, "saved version must reopen in the same panel");
  }
  await panel.locator(".ne-close").click();
  await panel.waitFor({ state: "hidden" });
  assert.equal(await page.locator(".file-current").count(),0);
  if (resume) assert.equal(await input.inputValue(), followup, "the unsent request must survive saving");
  await send(resume ? undefined : followup);
  assert.equal(sent.length, 2);
  assert.equal(sent[1].messages.at(-1).content, followup);
  const source = sent[1].made?.find(f => f.name.toLowerCase().endsWith("." + ext));
  assert.ok(source, "the next message must carry the edited Office file");
  assert.match(source.name, /-v2\.(pptx|docx)$/i, "manual save must preserve version 1");
  assert.equal(digest(source.content), saved.sha256, "the newest file must be the one selected by default");
  assert.deepEqual(errors, []);
  console.log("native co-edit", lang, width, file.name, resume ? "move" : "edit", "saved, closed, reused and reopened");
  await page.close();
  return { saved, source };
}

async function drag(page, handle, dx, dy) {
  await handle.hover();
  const b = await handle.boundingBox();
  const x = Math.round(b.x + b.width / 2), y = Math.round(b.y + b.height / 2);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx, y + dy, { steps: 6 });
  await page.mouse.up();
}

async function checkMovement(browser, ext, data) {
  const session = await openEditor(browser, 1280, ext, data);
  const { panel, page, title, source: initial } = session;
  await title.click();
  const move = panel.locator(".ne-active .ne-move");
  if (ext === "pptx") {
    const resize = panel.locator(".ne-active .ne-resize");
    const block = panel.locator(".ne-block").first();
    const before = await block.boundingBox();
    await move.press("ArrowRight");
    await resize.press("ArrowDown");
    const keyed = await block.boundingBox();
    assert.ok(keyed.x > before.x && keyed.height > before.height, "both arrow key controls work");
    await drag(page, move, 14, 11);
    await drag(page, resize, -21, 12);
    // The dirty-state label can change the panel's height. Compare in the final slide frame.
    const slide = await panel.locator(".ne-slide").boundingBox();
    const after = await block.boundingBox();
    for (const [k, delta] of Object.entries({ x:14, y:11, width:-21, height:12 })) {
      assert.ok(Math.abs(after[k] - keyed[k] - delta) <= 1, "drag must update " + k);
    }
    const { source } = await saveAndReuse(session, true);
    const [changed, stable] = office(ext, source.content, true);
    assert.equal(changed.text, original);
    const expected = { x:(after.x-slide.x)/slide.width, y:(after.y-slide.y)/slide.height,
      w:after.width/slide.width, h:after.height/slide.height };
    for (const k of Object.keys(expected)) {
      assert.ok(Math.abs(changed[k] - expected[k]) <= 0.001, "native shape matches editor " + k);
    }
    assert.deepEqual(stable, { text:untouched, x:0.1, y:0.4, w:0.8, h:1/7.5 });
  } else {
    const [a, b, c] = initial.blocks;
    assert.ok(a.moveGroup != null && a.moveGroup === b.moveGroup && b.moveGroup === c.moveGroup);
    const order = () => panel.locator(".ne-text").allTextContents();
    await move.press("ArrowDown");
    assert.deepEqual(await order(), [untouched, original, third]);
    await panel.getByRole("button", { name: "Undo", exact: true }).click();
    assert.deepEqual(await order(), [original, untouched, third]);
    assert.ok(await panel.locator(".ne-save").isDisabled());
    await title.click();
    const target = await panel.locator(".ne-block").nth(1).boundingBox();
    const start = await move.boundingBox();
    await drag(page, move, 0, Math.round(target.y + target.height * 0.8 - start.y - start.height / 2));
    assert.deepEqual(await order(), [untouched, original, third]);
    // The last paragraph keeps its original rank but must still be included in the move.
    const corrected = "Avril · 419 commandes";
    await panel.locator(".ne-text").last().fill(corrected);
    const { source } = await saveAndReuse(session, true);
    assert.deepEqual(office(ext, source.content), [untouched, original, corrected]);
  }
}

function coverFixture() {
  return execFileSync(python, ["-I", "-c", `
import io, base64, sys
sys.path.insert(0, ".")
from birds.canvas import birddoc
birddoc.WORD_LAYOUT=1
doc=birddoc.Doc("La CSRD en Europe", "Calendrier de publication", date="12 décembre 2026")
doc.cover("Union européenne", facts=[("Période", "2026")])
doc.table(["Entreprise", "Année"], [["Lyon", "2026"], ["Paris", "2027"]], widths=[7,3])
f=io.BytesIO()
doc.doc.save(f)
print(base64.b64encode(f.getvalue()).decode("ascii"))
`], { encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" } }).trim();
}

async function checkCover(browser,width) {
  const session=await openEditor(browser,width,"docx",coverFixture(),"UNION EUROPÉENNE");
  const {panel,page}=session;
  await panel.locator(".ne-review").click();
  await panel.locator("aside textarea").fill("Revois ce titre.");
  await panel.locator(".ne-edit").click();
  await panel.locator(".ne-review").click();
  assert.equal(await panel.locator("aside textarea").inputValue(),"Revois ce titre.");
  await panel.locator("aside textarea").fill("");
  await panel.locator(".ne-edit").click();
  const heading=panel.locator('[data-cover="title"]');
  const sheets=panel.locator(".ne-pages > .ne-paper");
  assert.equal(await sheets.count(),2,"preserve the actual cover break");
  assert.equal(await sheets.first().locator(".ne-grid").count(),0);
  assert.equal(await sheets.last().locator(".ne-grid").count(),1);
  await page.evaluate(()=>document.fonts.ready);
  await page.waitForFunction(()=>getComputedStyle(document.querySelector('[data-cover="title"]')).backgroundColor==="rgb(11, 27, 63)");
  assert.equal(await heading.locator(".ne-text").evaluate(el=>getComputedStyle(el).color),"rgb(255, 255, 255)");
  const sizes=await panel.locator(".ne-grid > div").evaluateAll(cells=>cells.map(c=>c.clientWidth));
  assert.ok(sizes[0]>sizes[1]*1.8,"the native column ratio should survive");
  assert.equal(await panel.locator(".ne-grid > div").first().evaluate(el=>el.style.backgroundColor.length>0),true);
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"cover-"+width+".png")});
  await heading.locator(".ne-text").fill("Le calendrier de la CSRD");
  const {saved}=await saveAndReuse(session);
  assert.equal(saved.blocks.find(b=>b.text==="Le calendrier de la CSRD").cover.fill,"#0B1B3F");
}

module.exports = { openEditor, coverFixture, saveAndReuse };
if (require.main===module) (async () => {
  const browser = await chromium.launch();
  try {
    for (const ext of ["pptx", "docx"]) {
      const data = office(ext);
      for (const width of [360, 1280]) await check(browser, width, ext, data);
      await checkMovement(browser, ext, data);
    }
    for (const width of [360,1280]) await checkCover(browser,width);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
