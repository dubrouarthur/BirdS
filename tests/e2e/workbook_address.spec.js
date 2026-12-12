// Real Excel file and workbook API. No model or account needed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

(async () => {
  const b = await chromium.launch();
  try {
    const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");
    for (const phone of [false, true]) {
      const page = await b.newPage({ viewport: { width: phone ? 360 : 1280, height: 800 }, isMobile: phone,
        hasTouch: phone, colorScheme: phone ? "dark" : "light" });
      const errors = [], reads = [];
      page.setDefaultTimeout(10000);
      page.on("pageerror", e => errors.push(e.message));
      page.on("request", r => {
        if (r.url().includes("/api/workbook/")) reads.push([r.url().split("/").pop(), r.postDataJSON().sheet]);
      });
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9716/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.click("#welcome-start");
      await page.addStyleTag({ url: "/static/workbook.css" });
      await page.evaluate(async ({ data, phone }) => {
        const { __test: { Viewer } } = await import("/static/workbook.js");
        const { openSelection } = await import("/static/workbook-core.js");
        window.openSelection = () => openSelection(window.v, { any: true });
        const v = window.v = new Viewer({ name: "test.xlsx", content: data, encoding: "base64" }, phone ? "en" : "fr");
        await v.open("full");
        if (!v.sheet) throw Error(v.root.innerText);
      }, { data, phone });
      const jump = page.locator(".wb-namebox");
      const field = page.locator(".wb-address");
      const fbar = page.locator(".wb-fbar");
      const open = async () => {
        if (phone) await jump.tap();
        else await page.locator(".wb-grid").press("Control+g");
        await field.waitFor();
        assert.equal(await field.evaluate(e => e === document.activeElement), true);
        assert.equal(await field.evaluate(e => e.parentNode.scrollWidth <= e.parentNode.clientWidth + 1), true);
      };
      const select = async text => {
        await open();
        await field.fill(text);
        await field.press("Enter");
        await jump.waitFor();
      };
      await select("$f$4");
      assert.equal(await fbar.inputValue(), "=D4*E4");
      assert.equal(await jump.innerText(), "F4");
      await select("B4:C8; D4:D8");
      assert.equal(await jump.innerText(), "D4:D8 +1");
      assert.deepEqual(await page.evaluate(() => window.openSelection().ranges), ["B4:C8", "D4:D8"]);
      await select("d:e");
      assert.equal(await jump.innerText(), "D:E");
      await select("5:7");
      assert.equal(await jump.innerText(), "5:7");
      await open();
      await field.fill("Prix!B999");
      await field.press("Enter");
      await page.locator(".wb-addr-error").waitFor();
      assert.equal(await field.getAttribute("aria-invalid"), "true");
      assert.equal(await page.evaluate(() => window.v.sheet.name), "Ventes");
      await field.press("Escape");
      await jump.waitFor();
      assert.equal(await jump.innerText(), "5:7");
      await select("'prix'!B2");
      await page.waitForFunction(() => document.querySelector(".wb-fbar").value === "42");
      assert.equal(await page.evaluate(() => window.openSelection().sheet), "Prix");
      await select("Ventes!F4");
      assert.equal(await fbar.inputValue(), "=D4*E4");
      assert.deepEqual(reads.map(([kind]) => kind), ["open", "rows"]);
      assert.equal(await page.evaluate(() => window.v.version), 1);
      assert.equal(await page.locator(".wb-viewer").count(), 1);
      if (!phone) {
        await page.evaluate(async () => {
          window.v.close();
          const { __test: { Viewer } } = await import("/static/workbook.js");
          const content = "Client,Total\n" + Array.from({ length: 720 }, (_, i) => "Client " + i + "," + i).join("\n");
          window.v = new Viewer({ name: "t.csv", content }, "fr");
          await window.v.open("full");
        });
        await select("B511");
        await page.waitForFunction(() => document.querySelector(".wb-fbar").value === "509");
        assert.ok(await page.locator(".wb-grid").evaluate(el => el.scrollTop > 1000));
        await select("B2:B700");
        assert.match(await page.locator(".wb-status").innerText(), /pas chargées/);
        assert.equal(reads.filter(r => r[0] === "apply").length, 0);
      }
      assert.deepEqual(errors, []);
      console.log(phone ? "Touch" : "Keyboard", "addresses, ranges, cross-sheet jumps and invalid input passed.");
      await page.close();
    }
  } finally { await b.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
