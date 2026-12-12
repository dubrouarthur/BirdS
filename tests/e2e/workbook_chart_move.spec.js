// Local demo, real workbook patch API. No model or external spreadsheet needed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const phone of [false, true]) {
      const page = await browser.newPage({ viewport: { width: phone ? 390 : 1280, height: 840 },
        isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light" });
      const errors = [];
      page.setDefaultTimeout(7500);
      page.on("pageerror", e => errors.push(e.message));
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9716/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.locator("#welcome-start").click();
      await page.evaluate(async lang => {
        const { __test: { Viewer } } = await import("/static/workbook.js");
        const css = document.createElement("link");
        css.rel = "stylesheet";
        css.href = "/static/workbook.css";
        document.head.append(css);
        const content = "Client,Total\n" + Array.from({ length: 60 }, (_, i) => "Client " + i + "," + 10).join("\n");
        const v = window.viewer = new Viewer({ name: "test.csv", content }, lang);
        await v.open("full");
        await v.commit({ op: "add_chart", data: v.sheet.name + "!A1:B12", type: "bar", at: "A2" });
        v.revealChart();
      }, phone ? "en" : "fr");
      const box = page.locator(".wb-chartbox");
      const handle = box.locator(".wb-chartmove");
      await handle.waitFor();
      const check = async (version, at) => {
        await page.waitForFunction(([n, a]) => window.viewer.version === n &&
          document.querySelector(".wb-chartbox")?.dataset.at === a, [version, at]);
        assert.equal(await page.evaluate(() => getSelection().toString()), "");
        assert.equal(await page.evaluate(() => window.viewer.att.wb.patches.length), version - 1);
      };
      await check(2, "A2");
      const line = box.locator('.c2-type[data-type="line"]');
      await line.click();
      assert.equal(await line.getAttribute("aria-checked"), "true");
      if (!phone) await box.locator(".wb-chartcap").scrollIntoViewIfNeeded();
      const r = await (phone ? handle : box.locator(".wb-chartcap")).boundingBox();
      const x = r.x + 52, y = r.y + r.height / 2;
      const dy = await page.evaluate(() => window.viewer.rowH * 2 - 6);
      if (phone) {
        const client = await page.context().newCDPSession(page);
        for (const type of ["touchStart", "touchMove", "touchEnd"]) {
          await client.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] :
            [{ x, y: type === "touchStart" ? y : y + dy }] });
        }
      } else {
        await page.mouse.move(x, y);
        await page.mouse.down();
        await page.mouse.move(x, y + dy, { steps: 6 });
        await page.keyboard.press("Escape");
        await page.mouse.up();
        await check(2, "A2");
        await page.mouse.move(x, y);
        await page.mouse.down();
        await page.mouse.move(x, y + dy, { steps: 6 });
        await page.mouse.up();
      }
      await check(3, "A4");
      assert.equal(await line.getAttribute("aria-checked"), "true");
      await handle.press("ArrowRight");
      await page.waitForFunction(() => window.viewer.version === 4);
      const target = await box.getAttribute("data-at");
      assert.equal(target, "B4");
      await page.evaluate(() => window.viewer.reload());
      await check(4, target);
      await page.evaluate(() => window.viewer.undo());
      await check(3, "A4");
      if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "chart-" + (phone ? "mobile" : "desktop") + ".png")});
      await box.locator(".c2-title-row button").click();
      await page.locator(".wb-plot[open] svg").first().waitFor();
      await page.keyboard.press("Escape");
      assert.deepEqual(errors, []);
      console.log(phone ? "Touch" : "Pointer", "drag, keyboard, replay, undo and zoom passed");
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
