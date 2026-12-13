// BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/native_upload.spec.js
// Run against scripts/serve.py --demo. Only chat SSE is scripted. Answers are text only.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Local demo only");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const original = "Bilan 2024", updated = "Prévisions 2026", other = "Mars · 405 commandes";
const digest = data => createHash("sha256").update(data).digest("hex");

// Build a real local Office file, then independently read the version sent to the model.
function office(ext, input = Buffer.alloc(0)) {
  return execFileSync(python, ["-I", "-c", `
import io, json, sys
from docx import Document
from pptx import Presentation
slides = sys.argv[1] == "pptx"
raw = sys.stdin.buffer.read()
if raw:
    f = io.BytesIO(raw)
    print(json.dumps([s.shapes.title.text for s in Presentation(f).slides] if slides
                     else [p.text for p in Document(f).paragraphs]))
else:
    doc = Presentation() if slides else Document()
    for title in sys.argv[2:]:
        if slides:
            doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text = title
        else:
            doc.add_paragraph(title)
    data = io.BytesIO()
    doc.save(data)
    sys.stdout.buffer.write(data.getvalue())
`, ext, original, other], { input, env: { PATH: process.env.PATH, LANG: "C.UTF-8" } });
}

async function check(browser, width, ext, buffer) {
  const mobile = width === 360;
  const name = "Bilan." + ext, slides = ext === "pptx";
  const page = await browser.newPage({ viewport: { width, height: mobile ? 780 : 900 },
    isMobile: mobile, hasTouch: mobile, locale: mobile ? "en-US" : "fr-FR", colorScheme: mobile ? "dark" : "light",
    serviceWorkers: "block", acceptDownloads: true });
  page.setDefaultTimeout(12000);
  const errors = [], sent = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => {
    const url = new URL(r.url());
    if (url.pathname === "/api/office") errors.push("legacy regeneration");
    if (url.pathname === "/api/office/native" && r.method() === "POST") {
      const body = r.postDataJSON();
      if (body.edits?.length) writes.push(body);
    }
  });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })),
    mobile ? "en" : "fr");
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === base.origin || ["blob:", "data:"].includes(url.protocol)) return route.continue();
    errors.push("unexpected external request");
    return route.abort();
  });
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const summary = mobile ? (slides ? "Two slides." : "Two paragraphs.") :
      (slides ? "Deux diapositives." : "Deux paragraphes.");
    const answer = { type: "answer", content: summary, stop_reason: "answer" };
    return route.fulfill({ contentType: "text/event-stream",
      body: [answer, { type: "done" }].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  async function send(text) {
    const next = sent.length + 1;
    await input.fill(text);
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), next);
    assert.equal(sent.length, next);
  }
  const mimeType = "application/vnd.openxmlformats-officedocument." +
    (slides ? "presentationml.presentation" : "wordprocessingml.document");
  await page.setInputFiles("#file-input", { name, buffer, mimeType });
  await page.locator('.att-tray [data-att="' + name + '"]').waitFor();
  await send(mobile ? (slides ? "How many slides are there?" : "How many paragraphs are there?") :
    (slides ? "Combien de diapositives contient cette présentation ?" : "Combien de paragraphes contient ce document ?"));
  const upload = sent[0].attachments;
  assert.equal(upload.length, 1);
  assert.equal(upload[0].name, name);
  assert.equal(upload[0].encoding, "base64");
  assert.equal(digest(Buffer.from(upload[0].content, "base64")), digest(buffer));
  assert.equal(sent[0].made?.length || 0, 0);
  assert.equal(await page.locator(".turn-bird .file-card").count(), 0);
  const open = page.locator('.turn-user [data-act="open-' + ext + '"]');
  const panel = page.locator("#canvas.is-hosted dialog.dr[open]");
  const title = panel.locator(".ne-text").first();
  async function openOriginal() {
    if (mobile) await open.tap();
    else await open.click();
    await panel.waitFor();
    assert.equal(await page.locator("dialog.dr[open]").count(), 1);
    await panel.locator(".ne-edit:visible, .ne-text:visible").first().waitFor();
    if (await panel.locator(".ne-edit").isVisible()) await panel.locator(".ne-edit").click();
    assert.equal(await title.textContent(), original);
  }
  await openOriginal();
  await title.fill(updated);
  if (process.env.SHOTS) {
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({path: path.join(process.env.SHOTS, "upload-" + width + "-" + ext + ".png")});
  }
  if (mobile && slides) {
    const gap = await title.evaluate(field => {
      const handle = field.closest(".ne-block").querySelector(".ne-move");
      return handle.getBoundingClientRect().top - field.getBoundingClientRect().bottom;
    });
    assert.ok(gap >= 4, "move handle must clear the active text editor, gap = " + gap);
  }
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === "/api/office/native" &&
      r.request().method() === "POST" && !!r.request().postDataJSON().edits?.length),
    panel.locator(".ne-save").click(),
  ]);
  assert.equal(response.status(), 200);
  const saved = await response.json();
  assert.equal(writes.length, 1);
  assert.equal(writes[0].sha256, digest(buffer));
  assert.equal(digest(Buffer.from(saved.data, "base64")), saved.sha256);
  assert.notEqual(saved.sha256, digest(buffer));
  await page.waitForFunction(text => {
    const editor = document.querySelector("#canvas.is-hosted dialog.dr[open]");
    const field = editor?.querySelector(".ne-text");
    return field?.textContent === text && editor?.querySelector(".ne-save")?.disabled;
  }, updated);
  await panel.locator(".ne-close").click();
  await panel.waitFor({ state: "hidden" });
  assert.equal(sent.length, 1, "manual editing must not issue another model request");

  const followup = mobile ? (slides ? "Change the title of slide one" : "Edit the first sentence") :
    (slides ? "Change le titre de la première diapositive" : "Modifie la première phrase du document");
  await send(followup);
  assert.equal(sent[1].messages.at(-1).content, followup);
  assert.equal(sent[1].attachments?.length || 0, 0, "the old upload must not shadow the edited file");
  assert.equal(sent[1].made?.length, 1);
  const source = sent[1].made[0];
  assert.equal(source.name, "Bilan-v2." + ext);
  const next = Buffer.from(source.content, "base64");
  assert.equal(digest(next), saved.sha256);
  assert.deepEqual(JSON.parse(office(ext, next).toString()), [updated, other]);

  await send(mobile ? "Make an English version" : "Fais une version en français");
  assert.equal(sent[2].attachments?.length || 0, 0, "asking for a version must not restore the upload");
  assert.deepEqual(sent[2].made, sent[1].made, "reuse exactly the last saved edit");

  // Omitting the initial attachment from the next model input must not remove it from its message.
  await openOriginal();
  const [download] = await Promise.all([page.waitForEvent("download"), panel.locator(".dr-download").click()]);
  assert.equal(download.suggestedFilename(), name);
  assert.equal(digest(fs.readFileSync(await download.path())), digest(buffer));
  await panel.locator(".ne-close").click();
  assert.equal(sent.length, 3);
  assert.equal(writes.length, 1);
  assert.deepEqual(errors, []);
  console.log("native upload", width, ext, "source intact, V2 alone reused by chat");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const ext of ["pptx", "docx"]) {
      const buffer = office(ext);
      for (const width of [1280, 360]) await check(browser, width, ext, buffer);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
