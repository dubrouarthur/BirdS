// Local demo. Only model replies and the interrupted SSE transport are simulated.
// The actual editor saves the manual version. Inspect the bytes delivered by chat at turns 2, 3 and 4.
const { chromium } = require("playwright");
const { openEditor } = require("./native_coedit.spec.js");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const path = require("node:path");
const python = path.resolve(__dirname, "../../.venv/bin/python");
const digest = data => createHash("sha256").update(Buffer.from(data, "base64")).digest("hex");
const id = "u".repeat(22);
const events = (...frames) => frames.map(e => "data: " + JSON.stringify(e) + "\n\n").join("");

// Independently reopen real OOXML after every turn, as a second writer would do.
function revise(ext, data = "", year = "2024") {
  return execFileSync(python, ["-I", "-B", "-c", [
    "import base64, io, sys",
    "from pptx import Presentation",
    "from docx import Document",
    "ext, year = sys.argv[1:]",
    "raw = sys.stdin.buffer.read()",
    "source = io.BytesIO(base64.b64decode(raw, validate=True)) if raw else None",
    "if ext == 'pptx':",
    "    doc = Presentation(source)",
    "    slide = doc.slides[0] if raw else doc.slides.add_slide(doc.slide_layouts[5])",
    "    if not raw: slide.notes_slide.notes_text_frame.text = 'Atlas'",
    "    assert slide.notes_slide.notes_text_frame.text == 'Atlas' and len(doc.slides) == 1",
    "    title = slide.shapes.title",
    "else:",
    "    doc = Document(source)",
    "    title = doc.paragraphs[0] if raw else doc.add_heading('Bilan 2024', 0)",
    "    if not raw: doc.add_paragraph('Atlas')",
    "    assert doc.paragraphs[1].text == 'Atlas'",
    "if raw: assert title.text == 'Orion ' + str(int(year)-1), title.text",
    "title.text = 'Orion ' + year if raw else 'Bilan 2024'",
    "buf = io.BytesIO()",
    "doc.save(buf)",
    "print(base64.b64encode(buf.getvalue()).decode())",
  ].join("\n"), ext, String(year)], { input: data, encoding: "utf8", env: { PATH: process.env.PATH, LANG: "C.UTF-8" } }).trim();
}

async function exercise(browser, ext, width) {
  const session = await openEditor(browser, width, ext, revise(ext), "Bilan 2024", false);
  const { page, send, writes, sent, title, errors, mobile, lang, panel } = session;
  const press = button => mobile ? button.tap() : button.press("Enter");
  const shot = async label => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (process.env.SHOTS) await page.screenshot({ animations: "disabled",
      path: path.join(process.env.SHOTS, [ext, lang, label].join("-") + ".png") });
  };
  await title.fill("Orion 2025");
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith("/api/office/native") && r.request().postDataJSON().edits?.length),
    press(panel.locator(".ne-save")),
  ]);
  const saved = await response.json();
  assert.equal(writes.length, 1);
  assert.equal(digest(saved.data), saved.sha256);
  await panel.locator(".dr-title").filter({ hasText: "Rapport-v2." + ext }).waitFor();
  await shot("saved");
  await press(panel.locator(".ne-close"));
  await panel.waitFor({ state: "hidden" });

  const versions = [null, null, saved.data, revise(ext, saved.data, 2026)];
  versions.push(revise(ext, versions[3], 2027));
  const respond = (route, n) => {
    const data = versions[n];
    const files = data ? [{ name: "Rapport-v" + n + "." + ext, data, size: Buffer.from(data, "base64").length }] : [];
    return route.fulfill({ contentType: "text/event-stream",
      body: events({ type: "answer", content: data ? "Orion " + (2023 + n) : "OK", stop_reason: "answer", files },
        { type: "done" }) });
  };
  const reads = [];
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 3) return route.fulfill({ contentType: "text/event-stream", headers: { "X-Bird-Turn": id },
      body: events({ type: "delta", content: mobile ? "En cours…" : "Working…" }) });
    return respond(route, sent.length === 2 ? 3 : 0);
  });
  await page.route("**/api/chat/resume?*", route => {
    const url = new URL(route.request().url());
    reads.push([route.request().method(), url.searchParams.get("turn"), url.searchParams.get("after")]);
    if (mobile) return route.fulfill({ contentType: "text/event-stream",
      body: events({ type: "error", code: "turn_gone" }, { type: "done" }) });
    return respond(route, 4);
  });
  const check = (turn, version) => {
    assert.equal(sent.length, turn, "a resume must not replay the chat request");
    const made = sent.at(-1).made || [];
    assert.deepEqual(made.map(f => f.name), ["Rapport-v" + version + "." + ext]);
    assert.equal(digest(made[0].content), digest(versions[version]), "the selected bytes must be the latest saved copy");
  };
  await send(mobile ? "Remplace 2025 par 2026 dans le titre." : "Replace 2025 with 2026 in the title.");
  check(2, 2);
  await send(mobile ? "Remplace 2026 par 2027 dans le titre." : "Replace 2026 with 2027 in the title.");
  check(3, 3);
  assert.deepEqual(reads, [["GET", id, "1"]]);
  const last = page.locator(".turn-bird").last();
  if (mobile) await last.getByText(/plus disponible/).waitFor();
  else await last.locator('[data-act="open-office"]').waitFor();
  await shot("interrupted");
  // Repaint existing turns before the server has reported its mode. A send
  // during that gap must survive the transition from startup to demo.
  await page.route("**/api/health", async route => {
    await new Promise(resolve => setTimeout(resolve, 550));
    return route.continue();
  });
  await page.reload();
  await last.waitFor();
  await send(mobile ? "Remplace Orion par Atlas dans le titre." : "Replace Orion with Atlas in the title.");
  check(4, mobile ? 3 : 4);
  assert.equal(reads.length, 1);
  await shot("fourth");
  assert.deepEqual(errors, []);
  await page.close();
  console.log(ext, lang, width, "manual v2, revision v3,", mobile ? "expired → v3" : "recovered → v4", "after reload");
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const ext of ["pptx", "docx"]) for (const width of [360, 1280]) await exercise(browser, ext, width);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
