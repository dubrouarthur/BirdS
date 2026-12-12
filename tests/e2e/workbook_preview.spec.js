// Real workbook API, local demo server. Only the broken page responses are intercepted.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, lang] of [[1280, "fr"], [390, "en"]]) {
      const page = await browser.newPage({ viewport: { width, height: 800 }, isMobile: width < 600 });
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9241/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.locator("#welcome-start").click();
      await page.evaluate(async lang => {
        const { __test: { Viewer } } = await import("/static/workbook.js");
        const css = document.createElement("link");
        css.rel = "stylesheet";
        css.href = "/static/workbook.css";
        document.head.append(css);
        const content = "Client,Total\n" + Array.from({ length: 720 }, (_, i) => "Client " + i + ",10").join("\n");
        const v = window.viewer = new Viewer({ name: "test.csv", content }, lang);
        await v.open("full");
        if (!v.sheet) throw Error(v.root.innerText);
        const edit = (ref, value) => ({ op: "set_values", range: v.sheet.name + "!" + ref, values: [[value]] });
        await v.commit(edit("B511", "77"));
        await v.previewPatch({ ops: [edit("B512", "93")] });
      }, lang);
      const view = () => page.evaluate(() => {
        const v = window.viewer;
        return [v.cell(511, 2)?.[1], v.cell(512, 2)?.[1], v.version, v.att.wb.patches.length];
      });
      await page.waitForFunction(() => window.viewer.cell(512, 2));
      assert.deepEqual(await view(), ["77", "93", 2, 1]);
      const retry = page.getByRole("button", { name: lang === "en" ? "Try again" : "Réessayer", exact: true });
      await page.route("**/api/workbook/open", route => route.fulfill({ status: 503 }), { times: 1 });
      await page.evaluate(() => window.viewer.endPreview());
      await retry.waitFor({ timeout: 5000 });
      assert.equal(await page.locator(".wb-preview:visible").count(), 2);
      assert.deepEqual(await view(), ["77", "93", 2, 1]);
      await retry.click();
      await page.waitForFunction(() => !window.viewer.previewing);
      await page.waitForFunction(() => window.viewer.cell(512, 2));
      assert.deepEqual(await view(), ["77", "10", 2, 1]);

      let n = 0;
      await page.route("**/api/workbook/rows", route => {
        const { sheet, r0, r1 } = route.request().postDataJSON();
        const bad = { ok: true, version: 2, window: { sheet, r0, r1, rows: [] } };
        if (++n === 1) bad.version = 1;
        else if (n === 2) bad.window.sheet = "Other";
        else delete bad.window;
        return route.fulfill({ json: bad });
      });
      await page.evaluate(() => {
        const v = window.viewer;
        v.resetRows();
        v.paint();
      });
      await retry.waitFor({ timeout: 5000 });
      assert.equal(n, 3);
      await page.unroute("**/api/workbook/rows");
      await retry.click();
      await page.waitForFunction(() => window.viewer.cell(512, 2));
      assert.deepEqual(await view(), ["77", "10", 2, 1]);
      await page.evaluate(async () => {
        const v = window.viewer;
        // A -> B -> A is three edits, even if the first and last operations have identical text.
        for (const value of ["42", "77"])
          await v.commit({ op: "set_values", range: v.sheet.name + "!B511", values: [[value]] });
        await v.reload();
      });
      await page.waitForFunction(() => window.viewer.cell(512, 2));
      assert.deepEqual(await view(), ["77", "10", 4, 3]);
      await page.evaluate(async () => {
        const v = window.viewer;
        await v.commit({ op: "add_chart", data: v.sheet.name + "!A1:B12", type: "bar" });
        v.revealChart();
      });
      const chart = page.locator(".wb-chartbox.is-new");
      await chart.locator(".c2-title-row button").click({ timeout: 5000 });
      const plot = page.locator(".wb-plot[open]");
      await plot.locator("svg").first().waitFor();
      assert.ok(await plot.evaluate(d => d.scrollWidth <= d.clientWidth + 1));
      await page.keyboard.press("Escape");
      assert.equal(await plot.count(), 0);
      assert.equal(await page.locator("dialog.wb-viewer[open]").count(), 1);
      await page.evaluate(() => window.viewer.undo());
      await page.evaluate(async () => {
        const v = window.viewer;
        v.att.wb.patches.push({ ops: [{ op: "obsoleted" }] });
        await v.reload();
      });
      const recover = page.getByRole("button", { name: lang === "en" ? "Download v4" : "Télécharger v4" });
      assert.equal(await page.locator(".wb-viewer .wb-grid").count(), 0);
      const [download] = await Promise.all([page.waitForEvent("download"), recover.click()]);
      assert.match(download.suggestedFilename(), /v4\.xlsx$/);
      assert.equal(await page.evaluate(() => window.viewer.att.wb.patches.length), 4);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
