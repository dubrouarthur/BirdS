// A multi-page site revised through three chat turns. Only the model stream is scripted.
// BIRD_URL=http://127.0.0.1:9707/ SHOTS=/tmp/shots node tests/e2e/code_refresh.spec.js
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { chooseDownload, closeMenus, openReady, pickVersion, versionCount } = require("./canvas-ui.js");

const url = process.env.BIRD_URL || "http://127.0.0.1:9707/";
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });
const aid = "ac123456789ab";
const black = "rgb(24, 24, 24)";
const orange = "rgb(243, 112, 33)";

function site(n, lang) {
  const title = lang === "en" ? "The collection" : "La collection";
  const html = (name, heading, archive, prefix = "") => ({
    name, lang: "html",
    text: '<!doctype html><html><head><meta charset="utf-8">' +
      (n >= 2 ? '<link rel="stylesheet" href="' + prefix + 'tokens.css">' : "") +
      '<link rel="stylesheet" href="' + prefix + 'site.css">' +
      (archive ? '<link rel="stylesheet" href="archive.css"><script defer src="archive.js"></script>' : "") +
      '</head><body><header>Maison<span>2026</span></header><main><h1>' + heading +
      '</h1><a href="' + prefix + 'pages/collection.html">Collection</a> <a href="' + prefix + 'archive.html">Archives</a></main></body></html>',
  });
  const files = [
    html("index.html", title, false), html("pages/collection.html", "Collection 2026", false, "../"), html("archive.html", "Archives", true),
    { name: "site.css", lang: "css", text: "body{margin:0;background:#fbf8f2;color:#181818;font:18px Georgia}" +
      "main{padding:10%}header{display:flex;justify-content:space-between;padding:1.5rem;color:white;background:" +
      (n === 3 ? "var(--brand)" : "#181818") + "}a{color:inherit}main{border-bottom:8px solid var(--brand,#181818)}" },
    { name: "archive.css", lang: "css", text: "header{background:#181818}" },
    { name: "archive.js", lang: "js", text: 'document.body.dataset.archive="yes"' },
  ];
  if (n >= 2) files.push({ name: "tokens.css", lang: "css", text: ":root{--brand:#f37021}" });
  return { kind: "code", title, lang, v: 1, code: { files, entry: "index.html", lang: "html", text: files[0].text } };
}

async function displayed(page) {
  await page.waitForFunction(() => {
    const frames = document.querySelectorAll("#canvas .cv-frame");
    return frames.length === 1 && !frames[0].classList.contains("cv-loading");
  });
  return page.frameLocator("#canvas .cv-frame");
}

async function inspect(page, heading, color, archive = false) {
  const frame = await displayed(page);
  assert.equal(await frame.locator("h1").textContent(), heading);
  assert.equal(await frame.locator("header").evaluate(el => getComputedStyle(el).backgroundColor), color, heading);
  assert.equal(await frame.locator("body").getAttribute("data-archive"), archive ? "yes" : null, heading);
}

async function run(browser, width, lang, colorScheme) {
  const mobile = width < 600;
  const page = await browser.newPage({ viewport: { width, height: 800 }, locale: lang, colorScheme, isMobile: mobile, hasTouch: mobile });
  page.setDefaultTimeout(20000);
  const errors = [];
  const tag = lang + "-" + width + "-" + colorScheme;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    if (window === window.top) localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  }, lang);
  const turns = [];
  await page.route("**/api/chat", async route => {
    const n = turns.push(route.request().postDataJSON());
    const doc = site(n, lang);
    const project = { id: "cp_" + "1".repeat(32), head: String(n).repeat(40), branch: "main", name: doc.title };
    const canvas = { type: "canvas", aid, base: n > 1 ? n - 1 : null, kind: "code", open: true, project };
    const events = [
      { ...canvas, phase: "stream", doc: site(Math.max(1, n - 1), lang) },
      { ...canvas, phase: "final", doc },
      { type: "answer", content: doc.title, canvas: { aid, version: n } },
      { type: "final" }, { type: "done" },
    ];
    await route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(url);
  const prompts = lang === "fr" ? ["Crée le site", "Ajoute tokens.css", "Passe le bandeau en orange"]
    : ["Create the site", "Add tokens.css", "Change the banner to orange"];
  for (const [i, prompt] of prompts.entries()) {
    if (i && mobile) await page.locator('#canvas [data-k="close"]').click();
    await page.fill("#composer-input", prompt);
    await page.keyboard.press("Control+Enter");
    await page.locator(".turn-bird").nth(i).locator(".cv-card").waitFor();
    await page.waitForSelector("#btn-send:not([hidden])");
    if (mobile) await openReady(page);
    const frame = await displayed(page);
    assert.equal(await versionCount(page), i + 1);
    const banner = await frame.locator("header").evaluate(el => getComputedStyle(el).backgroundColor);
    const border = await frame.locator("main").evaluate(el => getComputedStyle(el).borderBottomColor);
    console.log(tag, i + 1, banner, border);
    if (shots) await page.screenshot({ path: path.join(shots, tag + "-v" + (i + 1) + ".png") });
    assert.equal(banner, i === 2 ? orange : black);
    assert.equal(border, i > 0 ? orange : black);
  }
  const doc = site(3, lang);
  await inspect(page, doc.title, orange);
  const download = page.waitForEvent("download");
  await chooseDownload(page, "zip");
  const file = await download;
  const zipPath = await file.path();
  const files = JSON.parse(execFileSync("python3", ["-I", "-c",
    'import sys,json,zipfile; z=zipfile.ZipFile(sys.argv[1]); print(json.dumps({f:z.read(f).decode() for f in z.namelist()}))', zipPath]));
  for (const { name, text } of doc.code.files) assert.equal(files[name], text, name);
  if (shots) await file.saveAs(path.join(shots, tag + ".zip"));
  await closeMenus(page);
  await pickVersion(page, 1);
  await inspect(page, doc.title, black);
  await pickVersion(page, 2);
  await inspect(page, doc.title, orange);
  for (const [name, title, color, archive] of [["collection", "Collection 2026", orange, false], ["archive", "Archives", black, true]]) {
    await (await displayed(page)).locator('a[href$="' + name + '.html"]').click();
    await page.frameLocator("#canvas .cv-frame").last().getByRole("heading", { name: title, exact: true }).waitFor();
    await inspect(page, title, color, archive);
  }
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await run(browser, 1440, "fr", "light");
    await run(browser, 390, "en", "dark");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
