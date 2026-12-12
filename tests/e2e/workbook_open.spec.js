// The chat quick action should open the input sheet even when the answer is prose.
// Run against a local demo server with an isolated storage partition per scenario.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const base = process.env.BIRD_URL || "http://127.0.0.1:9631/";
const xls = path.resolve(__dirname, "../fixtures/data/ventes_biff8.xls");
const xlsx = path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx");
(async () => {
  const b = await chromium.launch();
  try {
    for (const [width, fixture, name] of [[1380,xls,"evolution-des-loyers.xls"],[360,xlsx,"bilan.xls"],[1200,xlsx,"ventes.xlsx"],[1200,xlsx,"multiple"]]) {
      const mobile = width === 360;
      const pg = await b.newPage({ viewport: { width, height: 820 }, isMobile: mobile, hasTouch: mobile, locale: "fr-FR" });
      const errors = [], reads = [];
      pg.on("pageerror", e => errors.push(e.message));
      pg.on("request", r => { if (r.url().endsWith("/api/workbook/open")) reads.push(r.postDataJSON().name); });
      pg.setDefaultTimeout(10000);
      await pg.goto(base, { waitUntil: "networkidle" });
      if (await pg.locator("#welcome-start").isVisible()) await pg.click("#welcome-start");
      const file = { name, mimeType:"application/vnd.ms-excel", buffer:fs.readFileSync(fixture) };
      await pg.setInputFiles("#file-input", name === "multiple" ? [xls, xlsx] : file);
      const cmd = pg.locator('[data-example="doc.sheet"]');
      if (name === "multiple") {
        await pg.waitForSelector('[data-att="classeur_ventes.xlsx"]');
        await pg.fill("#composer-input","Analyse ou améliore mon fichier Excel");
        await pg.press("#composer-input","Control+Enter");
        await pg.waitForSelector(".turn-user");
        await pg.waitForTimeout(500);
        assert.equal(await pg.locator('[data-act="open-sheet"]').count(), 2);
        assert.deepEqual(reads, []);
      } else {
        await cmd.click();
        await pg.waitForSelector(".wb-grid .wb-c");
        assert.equal(await pg.locator(".wb-vtitle").first().innerText(), name);
        assert.equal(reads[0],name);
        assert.equal(await pg.locator(".wb-delivered").count(),fixture===xls?1:0);
        if (process.env.SHOTS) await pg.screenshot({path:path.join(process.env.SHOTS, "book-"+width+".png")});
        await pg.click(".wb-close");
        await pg.waitForSelector(".wb-grid", { state:"hidden" });
        await pg.locator('.turn-user [data-act="open-sheet"]').first().click();
        await pg.waitForSelector(".wb-grid .wb-c");
        assert.equal(await pg.locator(".wb-vtitle").first().innerText(),name);
        assert.equal(await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth),false);
      }
      console.log(width,name,reads,errors);
      assert.deepEqual(errors,[]);
      await pg.close();
    }
  } finally { await b.close(); }
})();
