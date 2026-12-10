// A Word file opened in Bird and downloaded as the same file (birds/canvas/docx_round.py, canvas.js openDocx):
//   - a .docx attached to a message: « Modifier dans Bird » under its card opens it in the canvas, sections, lists,
//     table and picture as in the file, the page plain (no cover, no numbers);
//   - a section changed by hand in the editor, then one by Bird (the real model, unless ROUTED=1);
//   - « Word (.docx) »: the export is the person's file with the changes written in (X-Bird-Docx: patched), saved to
//     SHOTS/docx-roundtrip-<tag>.docx for the checks that follow (tests/test_docx_round.py, LibreOffice).
// 1280 and 360 px, light and dark; no third-party request, no script error.
//   DOCX=/path/note.docx BIRD_URL=http://127.0.0.1:9462/ SHOTS=/tmp/shots node tests/e2e/documents_docx.spec.js [desktop|phone] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const { chooseDownload } = require("./canvas-ui");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9462/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const DOCX = process.env.DOCX;
const ROUTED = process.env.ROUTED === "1";
fs.mkdirSync(SHOTS, { recursive: true });

const sse = (events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
const READ = sse([
  { type: "user", content: "Voici ma note" },
  { type: "answer", content: "J'ai lu la note : trois sections, un tableau de budget et une photo." },
  { type: "final" },
  { type: "done" },
]);

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const phone = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...options, deviceScaleFactor: 1, locale: "fr-FR", colorScheme: scheme, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && !/status of 4\d\d/.test(m.text()) && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  // the first message (the file sent) is answered here; the edit asked afterwards goes to the model
  let calls = 0;
  await page.route("**/api/chat", (r) => {
    calls += 1;
    if (calls === 1 || ROUTED) return r.fulfill({ status: 200, contentType: "text/event-stream", body: READ });
    return r.continue();
  });
  const tag = `${name}-${scheme}`;
  const shot = async (what) => {
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SHOTS, `${what}-${tag}.png`) });
  };
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.setInputFiles("#file-input", DOCX);
  await page.waitForTimeout(600);
  await page.fill("#composer-input", "Voici ma note");
  await page.keyboard.press("Control+Enter");
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 30000 });

  // 1. « Modifier dans Bird » under the file's card
  const open = page.locator('[data-act="open-docx"]').last();
  check(await open.isVisible(), "« Modifier dans Bird » under the Word file sent");
  await shot("docx-card");
  await open.click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
  await page.waitForTimeout(800);
  const heads = await page.locator("#canvas .cv-h1-text").allInnerTexts();
  check(heads.join("|") === "Contexte|Objectifs|Budget", `its sections: ${heads.join(", ")}`);
  check((await page.locator("#canvas .cv-num").count()) === 0, "no numbers the file does not have");
  check((await page.locator("#canvas .cv-doc li").count()) >= 5, "its bullets and numbered steps");
  check((await page.locator("#canvas .cv-doc table").count()) === 1, "its table");
  check((await page.locator("#canvas .cv-doc img").count()) >= 1, "its picture");
  check((await page.locator("#canvas .cv-doc strong").filter({ hasText: "240 élèves" }).count()) === 1, "its bold words");
  const title = await page.locator("#canvas .cv-doc-title").first().innerText();
  check(title === "Rénovation de l'école Jules Ferry", `its title on the page (${title})`);
  const num = await page.locator("#canvas ol.cv-list > li").first().evaluate((li) => parseFloat(getComputedStyle(li, "::before").fontSize) / parseFloat(getComputedStyle(li).fontSize));
  check(num > 0.85, `a numbered step's number at the text's size (${num.toFixed(2)})`);
  await page.locator("#canvas .cv-doc-title").first().scrollIntoViewIfNeeded();
  await shot("docx-opened");

  // 2. a change by hand: « 240 élèves » → « 260 élèves » in the editor
  await page.locator('#canvas .cv-sec-head[data-bid="b1"]').hover();
  const more = page.locator('#canvas [data-k="tools-b1"]');
  if (await more.isVisible()) await more.click();
  await page.locator('#canvas [data-k="edit-b1"]').click();
  const pm = page.locator("#canvas .cv-pm");
  await pm.waitFor({ timeout: 8000 });
  await pm.locator("strong").first().evaluate((el) => {
    const r = document.createRange();
    r.selectNodeContents(el);
    getSelection().removeAllRanges();
    getSelection().addRange(r);
  });
  await page.keyboard.type("260 élèves");
  await page.waitForTimeout(200);
  if (await pm.isVisible()) await page.locator('#canvas [data-k="pm-done"]').click();
  await page.waitForSelector("#canvas .cv-pm", { state: "detached", timeout: 5000 });
  check((await page.locator("#canvas .cv-doc").innerText()).includes("260 élèves"), "the page shows the change made by hand");

  // 3. a change asked of Bird
  if (!ROUTED) {
    if (phone) await page.locator('#canvas [data-k="close"]').first().click();
    await page.fill("#composer-input", "Dans la section Objectifs, ajoute à la liste à puces : Former les agents à la régulation du chauffage");
    await page.keyboard.press("Control+Enter");
    // the model may first wake up (« Bird démarre une machine pour vous »): the turn's end, not the button
    await page.waitForFunction(() => document.querySelectorAll(".cv-card").length > 0 || /Former les agents/.test(document.querySelector("#canvas")?.innerText || ""), null, { timeout: 300000 }).catch(() => {});
    await page.waitForSelector("#btn-send:not([hidden])", { timeout: 180000 });
    await page.waitForTimeout(800);
    if (await page.locator("#canvas").isHidden()) {
      const card = page.locator('.cv-card [data-act^="cv-open-"]').last();
      if (await card.count()) await card.click();
      else await page.locator('.toast button').filter({ hasText: "Ouvrir" }).first().click().catch(() => {});
    }
    await page.waitForSelector("#canvas:not([hidden]) .cv-doc", { timeout: 20000 });
    const text = await page.locator("#canvas .cv-doc").innerText();
    check(/Former les agents/.test(text), "Bird's change is in the page");
    check(/260 élèves/.test(text), "the change made by hand is still there");
    // continuity: the answer offers 2-3 concrete next steps (never a ghost row left behind)
    await page.waitForSelector(".chips-row:not(.chips-ghost) .mchip", { timeout: 30000 }).catch(() => {});
    const chips = await page.locator(".chips-row:not(.chips-ghost) .mchip-text").allInnerTexts();
    check(chips.length >= 2 && chips.length <= 3 && (await page.locator(".chips-ghost").count()) === 0, `2-3 next steps under the answer: ${JSON.stringify(chips)}`);
    const said = await page.locator(".turn-assistant, .turn-bird, [data-role=assistant]").last().innerText().catch(() => "");
    console.log(`  ..  answer: ${said.split("\n").slice(0, 4).join(" / ").slice(0, 300)}`);
    await page.locator("#canvas .cv-doc li").filter({ hasText: "Former les agents" }).first().scrollIntoViewIfNeeded();
    await shot("docx-bird-edit");
  }

  // 4. « Word (.docx) »: the person's file, the changes written in
  const [resp, download] = await Promise.all([
    page.waitForResponse("**/api/canvas/export"),
    page.waitForEvent("download"),
    chooseDownload(page, "docx"), // a menu on a laptop, rows in the phone's ⋯ sheet
  ]);
  check(resp.headers()["x-bird-docx"] === "patched", `the download is the person's file, patched (${resp.headers()["x-bird-docx"]})`);
  check(download.suggestedFilename() === path.basename(DOCX), `under its own name (${download.suggestedFilename()})`);
  await download.saveAs(path.join(SHOTS, `docx-roundtrip-${tag}.docx`));

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(overflow <= 0, "no horizontal scroll");
  check(errors.length === 0, `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`);
  check(external.length === 0, `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`);
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const opts =
    which === "phone" ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } } : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
