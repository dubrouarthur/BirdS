// The same rich DOCX fixture as tests/test_docx_round.py. Use a local demo with the real Office API.
// ROUTED=1 BIRD_URL=http://127.0.0.1:9462/ SHOTS=/tmp/shots node tests/e2e/documents_docx.spec.js [desktop|phone] [light|dark]
// Optionally pass DOCX=/path/to/note.docx made with _word(). Only ROUTED=0 sends the second question to a live model.
const { chromium, devices } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9462/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Local server only");
const shots = process.env.SHOTS, live = process.env.ROUTED === "0";
const root = path.resolve(__dirname, "../..");
const digest = data => createHash("sha256").update(data).digest("hex");
const name = process.env.DOCX ? path.basename(process.env.DOCX) : "ecole.docx";
const python = (script, input = Buffer.alloc(0)) => execFileSync(path.join(root, ".venv/bin/python"),
  ["-I", "-c", "import sys, io, json\nsys.path.insert(0,sys.argv[1])\n" + script, root],
  { input, env: { PATH: process.env.PATH, LANG: "C.UTF-8" } });
const original = process.env.DOCX ? fs.readFileSync(process.env.DOCX) :
  python("from tests.test_docx_round import _word\nsys.stdout.buffer.write(_word())");

// Reopen exactly what the browser downloaded. A change to one number must leave all unrelated parts alone.
function checkWord(downloaded, fromModel = false) {
  python(`
from docx import Document
from tests.test_docx_round import _body, _parts_changed
import zipfile
before, after, model = json.load(sys.stdin)
from base64 import b64decode
before, after = b64decode(before), b64decode(after)
doc = Document(io.BytesIO(after))
p = next(p for p in doc.paragraphs if "260 élèves" in p.text)
assert "240 élèves" not in p.text
assert "".join(r.text for r in p.runs if r.bold) == "260 élèves", "lost bold formatting"
assert "".join(r.text for r in p.runs if r.italic and str(r.font.color.rgb) == "C00000") == "100 000 euros"
assert any(link.url == "https://www.lyon.fr/ecoles" and link.text == "site de la ville" for link in p.hyperlinks)
assert [p.text for p in doc.paragraphs if p.style.style_id == "Heading1"] == ["Contexte", "Objectifs", "Budget"]
bullets = [p.text for p in doc.paragraphs if p.style.style_id == "ListBullet"]
assert len(bullets) == (4 if model else 3)
assert [p.text for p in doc.paragraphs if p.style.style_id == "ListNumber"] == ["Diagnostic en mars", "Chantier en juillet"]
assert len(doc.tables) == 1 and [c.text for c in doc.tables[0].rows[2].cells] == ["Fenêtres", "30 000 €", "En étude"]
assert len(doc.inline_shapes) == 1
assert doc.sections[0].header.paragraphs[0].text == "Mairie de Lyon — Service des bâtiments"
assert doc.sections[0].footer.paragraphs[0].text == "Document interne"
if model:
    assert any("Former les agents" in text for text in bullets)
else:
    assert _parts_changed(before, after) == ["word/document.xml"]
    with zipfile.ZipFile(io.BytesIO(before)) as a, zipfile.ZipFile(io.BytesIO(after)) as b:
        assert set(a.namelist()) == set(b.namelist())
    assert sum(a != b for a,b in zip(_body(before), _body(after), strict=True)) == 1
`, JSON.stringify([original.toString("base64"), downloaded.toString("base64"), fromModel]));
}

// Select only the original bold run and replace it with a real editing action.
async function replaceStudents(page, field) {
  const bold = field.locator("span").filter({hasText:/^240 élèves$/});
  await bold.click();
  assert.ok(await bold.evaluate(el => Number(getComputedStyle(el).fontWeight) >= 600));
  const selected = await bold.evaluate(el => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    return selection.toString();
  });
  assert.equal(selected, "240 élèves");
  await page.keyboard.insertText("260 élèves");
  assert.match(await field.textContent(), /accueille 260 élèves\. Le budget/);
}

async function run(browser, layout = "desktop", scheme = "light") {
  const options = layout === "phone" ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } :
    { viewport: { width: 1280, height: 860 } };
  const page = await browser.newPage({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme,
    acceptDownloads: true, serviceWorkers: "block" });
  page.setDefaultTimeout(15000);
  const errors = [], sent = [], tag = layout + "-" + scheme;
  const shot = async label => {
    if (shots) await page.screenshot({path: path.join(shots, label + "-" + tag + ".png")});
  };
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => {
    if (m.type() === "error" && !/status of 4\d\d/.test(m.text())) errors.push(m.text());
  });
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/office" || /^\/api\/canvas\/(import|export)$/.test(url.pathname))
      errors.push("legacy conversion " + url.pathname);
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    errors.push("unexpected external request");
    return route.abort();
  });
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    if (live && sent.length === 2) return route.continue();
    const answer = {type: "answer", content: "La note contient trois sections.", stop_reason: "answer"};
    return route.fulfill({ contentType: "text/event-stream",
      body: [answer, {type:"done"}].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  async function send(text, count) {
    await input.fill(text);
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), count, {timeout: live ? 300000 : 15000});
    assert.equal(sent.length, count);
  }
  await page.setInputFiles("#file-input", { name, buffer: original,
    mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
  await page.locator(".att-tray .att-card").waitFor();
  await send("Voici ma note", 1);
  const open = page.locator('.turn-user [data-act="open-docx"]');
  await open.waitFor();
  await shot("docx-card");
  await open.click();
  const panel = page.locator("#canvas.is-hosted dialog.dr[open]");
  const fields = panel.locator(".ne-text");
  await fields.first().waitFor();
  assert.equal(await page.locator("dialog.dr[open]").count(), 1);
  const texts = await fields.allTextContents();
  assert.equal(texts[0], "Rénovation de l'école Jules Ferry");
  assert.deepEqual(texts.filter(t => /^(Contexte|Objectifs|Budget)$/.test(t)), ["Contexte", "Objectifs", "Budget"]);
  for (const text of ["Réduire de 40 % la consommation", "Diagnostic en mars", "Chantier en juillet",
    "Fenêtres", "30 000 €", "En étude", "Figure 1 : la façade sud"]) assert.ok(texts.includes(text), text);
  const cells = panel.getByRole("table").getByRole("cell");
  assert.equal(await cells.count(), 12);
  assert.equal(await cells.nth(7).locator(".ne-text").textContent(), "30 000 €");
  const picture = panel.locator(".ne-thumbnail");
  await picture.waitFor();
  assert.ok(await picture.evaluate(img => img.decode().then(() => img.naturalWidth > 0)));
  await shot("docx-opened");
  await picture.scrollIntoViewIfNeeded();
  await shot("docx-table-picture");
  const index = texts.findIndex(t => t.includes("240 élèves"));
  assert.ok(index >= 0);
  await replaceStudents(page, fields.nth(index));
  await shot("docx-edited");
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === "/api/office/native" &&
      r.request().method() === "POST" && !!r.request().postDataJSON().edits?.length),
    panel.locator(".ne-save").click(),
  ]);
  assert.equal(response.status(), 200);
  assert.equal(response.request().postDataJSON().sha256, digest(original));
  const saved = await response.json();
  await page.waitForFunction(() => {
    const editor = document.querySelector("#canvas.is-hosted dialog.dr[open]");
    return editor?.querySelector(".ne-save")?.disabled &&
      [...editor.querySelectorAll(".ne-text")].some(n => n.textContent.includes("260 élèves"));
  });
  assert.equal(sent.length, 1, "manual save must not call the model");
  const [download] = await Promise.all([page.waitForEvent("download"), panel.locator(".dr-download").click()]);
  assert.match(download.suggestedFilename(), /-v2\.docx$/i);
  const data = fs.readFileSync(await download.path());
  assert.equal(digest(data), saved.sha256);
  checkWord(data);
  if (shots) await download.saveAs(path.join(shots, "docx-roundtrip-" + tag + ".docx"));
  assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await panel.locator(".ne-close").click();
  await panel.waitFor({state:"hidden"});

  await send("Dans la section Objectifs, ajoute à la liste à puces « Former les agents à la régulation du chauffage ». Renvoie le fichier Word modifié.", 2);
  assert.equal(sent[1].attachments?.length || 0, 0);
  assert.equal(sent[1].made?.length, 1);
  assert.equal(digest(Buffer.from(sent[1].made[0].content, "base64")), saved.sha256);
  if (live) {
    const card = page.locator(".turn-bird").last().locator('.file-card[data-file$=".docx" i]').first();
    const [revised] = await Promise.all([page.waitForEvent("download"), card.locator(".card-dl").click()]);
    checkWord(fs.readFileSync(await revised.path()), true);
    if (shots) await revised.saveAs(path.join(shots, "docx-live-" + tag + ".docx"));
    await page.locator(".chips-row:not(.chips-ghost) .mchip").first().waitFor({timeout:30000});
    const chips = await page.locator(".chips-row:not(.chips-ghost) .mchip-text").allInnerTexts();
    assert.ok(chips.length >= 2 && chips.length <= 3);
    assert.equal(await page.locator(".chips-ghost").count(), 0);
    await shot("docx-bird-edit");
  }
  assert.deepEqual(errors, []);
  console.log("Word", tag, "native edit, formatted text, media, table, lists, links and follow-up", live ? "live" : "routed");
}

(async () => {
  if (shots) fs.mkdirSync(shots, {recursive:true});
  const browser = await chromium.launch();
  try { await run(browser, process.argv[2], process.argv[3]); } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
