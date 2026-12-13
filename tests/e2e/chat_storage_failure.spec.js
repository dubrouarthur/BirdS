// Local demo, real Chromium IndexedDB and PDF. No model or remote storage.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs/promises");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));

async function report(browser, fr) {
  const p = await browser.newPage();
  await p.setContent(fr ? "<h1>Rapport de visite</h1>" : "<h1>Visit report</h1>");
  const bytes = await p.pdf();
  await p.close();
  const marker = bytes.lastIndexOf("startxref");
  assert.ok(marker > 0);
  // PDF comments push the file beyond the inline history limit without shifting the xref.
  return Buffer.concat([bytes.subarray(0, marker), Buffer.from("% Test metadata\n".repeat(20000)), bytes.subarray(marker)]);
}

function setup({ lang, mode }) {
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const open = IDBFactory.prototype.open;
  IDBFactory.prototype.open = function(name, ...args) {
    if (name !== "bird-files") return open.call(this, name, ...args);
    if (mode === "blocked") throw new DOMException("Test", "SecurityError");
    const request = open.call(this, name, ...args);
    if (mode === "delayed" && sessionStorage.getItem("test-reloading")) {
      // Only delay the callback during reload. Writes and reads use the actual database.
      Object.defineProperty(request, "onsuccess", {
        set(cb) { request.addEventListener("success", event => { window.releaseOpen = () => cb.call(request, event); }); },
      });
    }
    return request;
  };
}

async function check(browser, lang, mode, pdf) {
  const mobile = lang === "fr", temporary = mode === "temporary";
  const p = await browser.newPage({
    viewport: mobile ? { width: 360, height: 780 } : { width: 1280, height: 840 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "light" : "dark",
  });
  p.setDefaultTimeout(12000);
  const errors = [], requests = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.addInitScript(setup, { lang, mode });
  await p.route("**/*", route => {
    const u = new URL(route.request().url());
    if (u.origin !== base.origin) return route.abort();
    if (u.pathname !== "/api/chat") return route.continue();
    requests.push(route.request().postDataJSON().temporary);
    const files = [{ name: "visit.pdf", mime: "application/pdf", size: pdf.length, data: pdf.toString("base64") }];
    // Five deliverables expose search. Its filter and keyboard focus must survive the PDF read.
    if (mode === "delayed") for (let n = 1; n <= 4; n++)
      files.push({ name: `journal-${n}.txt`, mime: "text/plain", size: 3, data: "TG9n" });
    const answer = { type: "answer", content: mobile ? "Le rapport est prêt." : "The report is ready.", files };
    return route.fulfill({ contentType: "text/event-stream",
      body: [answer, { type: "done" }].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  const shot = async label => {
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (process.env.SHOTS) await p.screenshot({path: path.join(process.env.SHOTS, `${lang}-${mode}-${label}.png`)});
  };
  const card = p.locator('.file-card[data-file="visit.pdf"]');
  // The initial render may be replaced as lazy modules load. Scroll the current node synchronously.
  const reveal = () => card.evaluate(el => el.scrollIntoView({ block: "nearest", behavior: "instant" }));
  const button = card.locator(".card-dl");
  const warning = card.locator("[data-local-only]");
  const opening = card.locator("[data-restoring]");
  const download = async (control = button) => {
    const [copy] = await Promise.all([p.waitForEvent("download"), mobile ? control.tap() : control.press("Enter")]);
    assert.ok(pdf.equals(await fs.readFile(await copy.path())));
  };
  await p.goto(base.href);
  await p.waitForSelector("#composer-input");
  if (temporary) {
    if (await p.locator("#pz-temp").isVisible()) await p.click("#pz-temp");
    else {
      await p.click("#md-button");
      await p.click('#model-menu [data-act="temp"]');
    }
    await p.waitForSelector('#pz-temp[aria-pressed="true"]', { state: "attached" });
  }
  await p.fill("#composer-input", mobile ? "Prépare le rapport de visite." : "Prepare the visit report.");
  await p.press("#composer-input", "Control+Enter");
  await button.waitFor();
  const storage = await p.evaluate(async () => {
    const src = document.querySelector('script[src$="app.js"]').src;
    const { state } = await import(new URL("core.js", src));
    const K = await import(new URL("keep.js", src));
    const id = state.conv.id;
    const saved = localStorage.getItem("bird.conv." + id);
    return { count: (await K.load(id)).size, history: !!saved, inline: !!JSON.parse(saved)?.turns.at(-1).files[0].data };
  });
  assert.deepEqual(storage, { count: mode === "delayed" ? 1 : 0, history: !temporary, inline: false });
  if (mode === "blocked") {
    await warning.waitFor();
    assert.match(await warning.innerText(), mobile ? /téléchargez/i : /download/i);
  } else assert.equal(await warning.count(), 0);
  await reveal();
  await shot("ready");
  await download();
  await p.evaluate(() => sessionStorage.setItem("test-reloading", "1"));
  await p.reload();
  if (temporary) {
    await p.waitForSelector("#composer-input");
    assert.equal(await card.count(), 0);
  } else if (mode === "blocked") {
    await card.locator(".card-note:not([data-restoring])").waitFor();
    assert.equal(await button.count(), 0);
    assert.equal(await warning.count(), 0);
    await shot("unavailable");
  } else {
    await p.waitForFunction(() => !!window.releaseOpen);
    await opening.waitFor();
    assert.doesNotMatch(await card.innerText(), /régénérez|regenerate/i);
    await reveal();
    await shot("opening");
    const dialog = p.locator("#deliverables[open]");
    const search = dialog.locator('input[type="search"]');
    const results = dialog.locator(".deliv-item:visible");
    const getPdf = results.locator('[data-deliv="download"]');
    await p.click("#btn-deliverables");
    await search.fill("visit");
    assert.equal(await results.count(), 1);
    assert.match(await results.innerText(), /visit\.pdf/);
    assert.equal(await getPdf.count(), 0);
    await shot("search-loading");
    await p.evaluate(() => window.releaseOpen());
    await getPdf.waitFor();
    assert.equal(await search.inputValue(), "visit");
    assert.ok(await search.evaluate(el => document.activeElement === el));
    assert.equal(await results.count(), 1);
    assert.doesNotMatch(await results.innerText(), /ouverture du fichier|opening file/i);
    await shot("search-ready");
    await download(getPdf);
    await p.click("#deliverables-close");
    await button.waitFor();
    assert.equal(await card.locator(".card-note").count(), 0);
    await reveal();
    await download();
    await shot("restored");
  }
  assert.deepEqual(requests, [temporary]);
  assert.deepEqual(errors, []);
  await p.close();
  console.log(lang, mode, pdf.length, "bytes, one submission");
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) {
      const pdf = await report(browser, lang === "fr");
      for (const mode of ["blocked", "delayed", "temporary"]) await check(browser, lang, mode, pdf);
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
