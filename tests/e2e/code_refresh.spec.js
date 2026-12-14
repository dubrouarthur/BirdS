// Four turns, a manual edit and delayed project snapshots. Chat and Git responses are simulated.
// BIRD_URL=http://127.0.0.1:9707/ SHOTS=/tmp/shots node tests/e2e/code_refresh.spec.js
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { chooseDownload, closeMenus, openReady, pickVersion, versionCount } = require("./canvas-ui.js");

const url = process.env.BIRD_URL || "http://127.0.0.1:9707/";
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(url).hostname));
const shots = process.env.SHOTS;
if (shots) fs.mkdirSync(shots, { recursive: true });
const aid = "ac123456789ab";
const black = "rgb(24, 24, 24)";
const orange = "rgb(243, 112, 33)";
const green = "rgb(21, 107, 73)";

function site(n, lang) {
  const title = lang === "en" ? "The collection" : "La collection";
  const updated = n === 5;
  const html = (name, heading, archive, prefix = "") => ({
    name, lang: "html",
    text: '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
      (n >= 2 ? '<link rel="stylesheet" href="' + prefix + 'tokens.css">' : "") +
      '<link rel="stylesheet" href="' + prefix + 'site.css">' +
      (archive ? '<link rel="stylesheet" href="archive.css"><script defer src="archive.js"></script>' : "") +
      '</head><body><header>Maison<span>2026</span></header><main><h1>' + heading +
      '</h1><a href="' + prefix + 'pages/collection.html">Collection</a> ' +
      (updated ? (prefix ? '<a href="../index.html">' + (lang === "en" ? "Home" : "Accueil") + '</a>' +
        '<p><button>+1</button> <output>0</output></p><script src="../assets/count.js"></script>' : "")
        : '<a href="' + prefix + 'archive.html">Archives</a>') + '</main></body></html>',
  });
  const files = [
    html("index.html", n >= 4 ? title + " 2027" : title, false),
    html("pages/collection.html", updated ? "Collection 2027" : "Collection 2026", false, "../"),
    { name: "site.css", lang: "css", text: "body{margin:0;background:#fbf8f2;color:#181818;font:18px Georgia}" +
      "main{padding:10%}header{display:flex;justify-content:space-between;padding:1.5rem;color:white;background:" +
      (n >= 3 ? "var(--brand)" : "#181818") + "}a{color:inherit}main{border-bottom:8px solid var(--brand,#181818)}" },
  ];
  if (updated) files.push({ name: "assets/count.js", lang: "js",
    text: 'document.querySelector("button").onclick=()=>document.querySelector("output").value++' });
  else files.push(html("archive.html", "Archives", true),
    { name: "archive.css", lang: "css", text: "header{background:#181818}" },
    { name: "archive.js", lang: "js", text: 'document.body.dataset.archive="yes"' });
  if (n >= 2) files.push({ name: "tokens.css", lang: "css", text: updated ? ":root{--brand:#156b49}" : ":root{--brand:#f37021}" });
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

async function downloadZip(page, trigger, doc, name) {
  const download = page.waitForEvent("download");
  await trigger();
  const file = await download;
  const files = JSON.parse(execFileSync("python3", ["-I", "-c",
    'import sys,json,zipfile; z=zipfile.ZipFile(sys.argv[1]); print(json.dumps([[f,z.read(f).decode()] for f in z.namelist()]))',
    await file.path()]));
  assert.deepEqual(files.map(([f]) => f).sort(), doc.code.files.map(f => f.name).sort(), "exact files, no restored deletions");
  const contents = Object.fromEntries(files);
  for (const f of doc.code.files) assert.equal(contents[f.name], f.text, f.name);
  if (shots) await file.saveAs(path.join(shots, name + ".zip"));
  return contents;
}

// Both the running preview and the actual downloaded site must pass the same interactive journey.
async function exercise(page, title, preview, mobile, tag) {
  const active = () => preview ? page.frameLocator("#canvas .cv-frame").last() : page;
  const press = el => mobile ? el.tap() : el.press("Enter");
  const check = async heading => {
    await active().getByRole("heading", { name: heading, exact: true }).waitFor();
    const root = preview ? await displayed(page) : page;
    assert.equal(await root.locator("header").evaluate(el => getComputedStyle(el).backgroundColor), green);
    assert.equal(await root.locator('a[href$="archive.html"]').count(), 0);
    assert.equal(await root.locator("body").getAttribute("data-archive"), null);
  };
  await check(title);
  await press(active().getByRole("link", { name: "Collection" }));
  await check("Collection 2027");
  for (const count of [1, 2]) {
    await press(active().getByRole("button", { name: "+1" }));
    assert.equal(await active().locator("output").innerText(), String(count));
  }
  if (shots) await page.screenshot({path: path.join(shots, tag + (preview ? "-preview" : "-export") + ".png")});
  if (preview) {
    assert.ok(await page.locator("#canvas .cv-tabs").evaluate(el => el.scrollWidth <= el.clientWidth));
    const reload = page.locator('#canvas [data-k="reload"]');
    if (mobile) assert.ok(await reload.evaluate(el => el.offsetWidth >= 44 && el.offsetHeight >= 44));
    await press(reload);
  } else await page.reload();
  await active().locator("output").filter({hasText: "0"}).waitFor();
  await check("Collection 2027");
  await press(active().locator('a[href="../index.html"]'));
  await check(title);
}

async function run(browser, width, lang, colorScheme) {
  const mobile = width < 600;
  const page = await browser.newPage({ viewport: { width, height: 800 }, locale: lang, colorScheme, isMobile: mobile, hasTouch: mobile });
  page.setDefaultTimeout(20000);
  const errors = [];
  const tag = lang + "-" + width + "-" + colorScheme;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({lang,files}) => {
    if (window !== window.top) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    const fetch = window.fetch;
    window.states = [];
    window.reads = 0;
    window.fetch = (input, init) => {
      if (input === "/api/code/project/state") return new Promise(resolve => {
        window.states.push(st => resolve(st ? {ok:true,json:async () => st}
          : {ok:false,status:503,json:async () => ({})}));
      });
      if (input === "/api/code/project/files") {
        window.reads++;
        return Promise.resolve({ok:true,json:async () => ({files})});
      }
      return fetch(input,init);
    };
  }, {lang,files:site(1,lang).code.files.map(f=>({path:f.name,text:f.text}))});
  const projectId = "cp_"+"1".repeat(32);
  const snapshot = n => ({project:projectId,head:String(n).repeat(40),branch:"main",name:"Studio",
    files:site(n,lang).code.files.map(f=>({path:f.name})),branches:[{name:"main",current:true}],log:[]});
  const release = async (index,n) => page.evaluate(async ({index,st}) => {
    window.states[index](st);
    await new Promise(resolve=>setTimeout(resolve,0));
  }, {index,st:snapshot(n)});
  await page.route("**/*",route => new URL(route.request().url()).origin === new URL(url).origin ?
    route.continue() : route.abort());
  await page.route("**/api/code/project/commit",route=>route.fulfill({ json:{state:snapshot(4)} }));
  const turns = [];
  await page.route("**/api/chat", async route => {
    const count = turns.push(route.request().postDataJSON());
    const n = count === 4 ? 5 : count; // v4 is a manual edit
    const doc = site(n, lang);
    const project = { id: projectId, head: String(n).repeat(40), branch: "main", name: doc.title };
    const canvas = { type: "canvas", aid, base: n > 1 ? n - 1 : null, kind: "code", open: true, project };
    const events = [
      { ...canvas, phase: "stream", doc: site(Math.max(1, n - 1), lang) },
      { ...canvas, phase: "final", doc },
      // An older, partial project snapshot arrived after the CSS-only edit was saved.
      ...(n === 3 ? [{ ...canvas, phase: "stream",
        doc: { ...doc, code: { ...doc.code, files: [doc.code.files[0]] } } }] : []),
      { type: "answer", content: doc.title, canvas: { aid, version: n } },
      { type: "final" }, { type: "done" },
    ];
    await route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(url);
  await page.locator("#starters .starter").first().waitFor();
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
    assert.equal(await page.locator("#canvas .cv-status.is-writing").count(), 0);
    const banner = await frame.locator("header").evaluate(el => getComputedStyle(el).backgroundColor);
    const border = await frame.locator("main").evaluate(el => getComputedStyle(el).borderBottomColor);
    console.log(tag, i + 1, banner, border);
    if (shots) await page.screenshot({ path: path.join(shots, tag + "-v" + (i + 1) + ".png") });
    assert.equal(banner, i === 2 ? orange : black);
    assert.equal(border, i > 0 ? orange : black);
    await page.waitForFunction(count=>window.states.length >= count, i+1);
    if (!i) await release(0,1);
  }
  const doc = site(3, lang);
  await inspect(page, doc.title, orange);
  // A state fetch begun on v2 completes after the final v3 has already arrived.
  await release(1,8);
  assert.equal(await versionCount(page),3,"a previous turn must not replace the current project");
  await inspect(page,doc.title,orange);
  await downloadZip(page, () => chooseDownload(page, "zip"), doc, tag);
  await closeMenus(page);
  // The pane still had the v1 file list. Opening v3 must read it afresh, stop on a network failure
  // and wait for an explicit retry. The late retry must not roll the manual edit back.
  await page.locator("#cv-tab-project").click();
  await page.waitForFunction(() => window.states.length === 4, null, {timeout:4000});
  await page.evaluate(() => window.states[3](null));
  const retry = page.locator("#cv-pane-project").getByRole("button", {
    name: lang === "en" ? "Refresh project" : "Actualiser le projet", exact:true,
  });
  await retry.waitFor({timeout:3000});
  assert.equal(await page.evaluate(()=>window.states.length),4);
  if (shots) await page.screenshot({path:path.join(shots,tag+"-retry.png")});
  if (mobile) await retry.tap();
  else { await retry.focus(); await retry.press("Enter"); }
  await page.waitForFunction(() => window.states.length === 5);
  const manual = doc.title+" 2027";
  const text = doc.code.files[0].text.replace(doc.title,manual);
  await page.locator("#cv-tab-code").click();
  await page.locator('#canvas [data-k="file-index.html"]').click();
  const editor = page.locator("#canvas textarea.cv-code");
  await editor.fill(text);
  const commit = page.waitForRequest("**/api/code/project/commit");
  const apply = page.locator('#canvas [data-k="apply"]');
  if (mobile) await apply.tap();
  else {
    // Choose v1 within the same tick, before the debounced commit reads its files.
    await apply.evaluate(btn=>{
      btn.click();
      Array.from(document.querySelectorAll("#canvas .cv-versions .cv-ver")).at(-1).click();
    });
    await commit;
    await pickVersion(page,3);
  }
  await release(2,9);
  assert.equal(await versionCount(page),4,"a pending state must not overwrite a manual edit");
  assert.equal(await page.evaluate(()=>window.reads),0);
  await page.locator("#cv-tab-preview").click();
  await inspect(page,manual,orange);
  if (shots) await page.screenshot({path:path.join(shots,tag+"-manual.png")});
  assert.deepEqual((await commit).postDataJSON().files,[{path:"index.html",text}]);
  const chip = page.locator('#canvas [data-k="git-chip"] .cv-gitchip-text');
  await page.waitForFunction(()=>document.querySelector("#canvas .cv-gitchip-text")?.textContent === "4444444");
  await release(4,1);
  assert.equal(await chip.textContent(),"4444444");
  await page.locator("#cv-tab-project").click();
  await page.locator("#cv-pane-project .cg-file-name").filter({hasText:"tokens.css"}).waitFor();
  assert.equal(await page.evaluate(()=>window.states.length),5);
  await page.locator("#cv-tab-preview").click();
  await inspect(page,manual,orange);
  await pickVersion(page, 1);
  await inspect(page, doc.title, black);
  await pickVersion(page, 2);
  await inspect(page, doc.title, orange);
  for (const [name, title, color, archive] of [["collection", "Collection 2026", orange, false], ["archive", "Archives", black, true]]) {
    await (await displayed(page)).locator('a[href$="' + name + '.html"]').click();
    await page.frameLocator("#canvas .cv-frame").last().getByRole("heading", { name: title, exact: true }).waitFor();
    await inspect(page, title, color, archive);
  }
  const close = () => page.locator('#canvas [data-k="close"]').click();
  const cards = page.locator(".turn-bird .cv-card-code");
  const zip = card => () => card.locator('[data-act^="cv-zip-"]').click();
  const reopen = async (version, color) => {
    await close();
    await page.reload({waitUntil:"domcontentloaded"});
    await cards.nth(turns.length - 1).waitFor();
    await cards.last().locator(".cv-card-open").click();
    await inspect(page, manual, color);
    assert.equal(await page.locator("#canvas .cv-ver[aria-checked=true]").getAttribute("data-k"), "ver-" + version);
  };
  // Browsing v3 must not make the last answer reopen or download v3 instead of the saved manual v4.
  await reopen(4, orange);
  await close();
  await downloadZip(page, zip(cards.last()), site(4, lang), tag + "-manual");
  await downloadZip(page, zip(cards.first()), site(1, lang), tag + "-original");
  await cards.last().locator(".cv-card-open").click();
  await inspect(page, manual, orange);
  if (mobile) await close();
  await page.fill("#composer-input", lang === "fr" ? "Retire les archives, passe au vert et ajoute un compteur."
    : "Remove the archives, switch to green and add a counter.");
  await page.keyboard.press("Control+Enter");
  await cards.nth(3).waitFor();
  await page.waitForSelector("#btn-send:not([hidden])");
  assert.equal(turns[3].canvas.version, 4);
  if (mobile) await openReady(page);
  await inspect(page, manual, green);
  await reopen(5, green);
  await exercise(page, manual, true, mobile, tag);
  await close();
  const files = await downloadZip(page, zip(cards.last()), site(5, lang), tag + "-final");
  // Serve only the extracted bytes via intercepted local requests, without any preview rewriting.
  const exported = await browser.newPage({ viewport: { width, height: 800 }, locale: lang, colorScheme,
    isMobile: mobile, hasTouch: mobile, serviceWorkers: "block" });
  exported.on("pageerror", e => errors.push(e.message));
  await exported.route("**/*", route => {
    const {origin, pathname} = new URL(route.request().url());
    const file = pathname.slice(1);
    if (origin !== new URL(url).origin || !Object.hasOwn(files, file)) return route.abort();
    const type = file.endsWith(".css") ? "text/css" : file.endsWith(".js") ? "text/javascript" : "text/html";
    return route.fulfill({ contentType: type + "; charset=utf-8", body: files[file] });
  });
  await exported.goto(new URL("index.html", url).href);
  await exercise(exported, manual, false, mobile, tag);
  await exported.close();
  console.log(tag, "v4 reopened, v5 preview and ZIP navigation, counter, reload and return OK");
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await run(browser, 360, "en", "dark");
    await run(browser, 1280, "fr", "light");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
