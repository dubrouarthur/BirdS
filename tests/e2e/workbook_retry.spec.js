// Real Excel engine with injected 429s. No automatic replay, no duplicate sheet uploads.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

(async () => {
  const b = await chromium.launch();
  try {
    const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");
    const page = await b.newPage({ viewport: { width: 1440, height: 900 }, locale: "fr-FR" });
    const errors = [], reads = [];
    page.setDefaultTimeout(7500);
    page.on("pageerror", e => errors.push(e.message));
    // Wait for the chat to be interactive, independently of background asset requests.
    await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
    await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9716/", { waitUntil: "domcontentloaded" });
    await page.locator("#starters .starter").first().waitFor();
    let limit = "open";
    await page.route("**/api/workbook/*", r => {
      const kind = r.request().url().split("/").pop();
      reads.push(kind);
      if (limit !== kind) return r.continue();
      limit = "";
      return r.fulfill({ status: 429, headers: { "Retry-After": "17" }, json: { detail: { message: "too many requests" } } });
    });
    await page.evaluate(async content => {
      const { __test: { Viewer } } = await import("/static/workbook.js");
      const css = document.createElement("link");
      css.rel = "stylesheet";
      css.href = "/static/workbook.css";
      document.head.append(css);
      window.clock = Date.now();
      Date.now = () => window.clock;
      const v = window.viewer = new Viewer({ name: "test.xlsx", content, encoding: "base64" }, "fr");
      await v.open("full");
    }, data);
    const retry = page.getByRole("button", { name: "Réessayer", exact: true });
    const pause = async () => {
      await page.getByRole("alert").getByText(/Réessayez dans 17 s/).waitFor();
      const n = reads.length;
      await page.evaluate(() => window.clock += 12000);
      await retry.click();
      await page.getByRole("alert").getByText(/Réessayez dans 5 s/).waitFor();
      assert.equal(reads.length, n);
      await page.evaluate(() => window.clock += 6000);
      assert.equal(reads.length, n);
      await retry.click();
    };
    await pause();
    await page.locator(".wb-fbar").waitFor();
    assert.equal(await page.locator(".wb-viewer").count(), 1);
    limit = "rows";
    await page.evaluate(() => window.viewer.switchSheet("Prix"));
    await pause();
    await page.waitForFunction(() => window.viewer.cell(2, 1)?.[1] === "Gamma");
    assert.deepEqual(reads, ["open", "open", "rows", "rows"]);
    await page.evaluate(async () => {
      for (const name of ["Ventes", "Prix", "Ventes", "Prix"]) await window.viewer.switchSheet(name);
    });
    assert.equal(reads.length, 4);
    await page.evaluate(() => window.viewer.commit({ op: "set_values", range: "Prix!B2", values: [["79"]] }));
    assert.equal(await page.evaluate(() => window.viewer.cell(2, 2)?.[1]), "79");
    await page.evaluate(() => window.viewer.switchSheet("Ventes"));
    assert.deepEqual(reads.slice(-2), ["apply", "rows"]); // change invalidates the previous version
    limit = "open";
    await page.evaluate(() => window.viewer.undo());
    await pause();
    await page.waitForFunction(() => window.viewer.version === 1);
    assert.deepEqual(reads.slice(-2), ["open", "open"]);
    assert.equal(reads.filter(r => r === "apply").length, 1);
    assert.deepEqual(errors, []);
    console.log("Retry-After honoured on open, rows and undo. Four sheet switches without another request.");
  } finally { await b.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
