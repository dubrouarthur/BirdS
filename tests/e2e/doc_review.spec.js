// Run on the local demo server: BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/doc_review.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height, locale, colorScheme] of [[360, 740, "fr-FR", "light"], [1440, 900, "en-GB", "dark"]]) {
      const isMobile = width < 600;
      const page = await browser.newPage({ viewport: { width, height }, locale, colorScheme, isMobile, hasTouch: isMobile });
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9241/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.locator("#welcome-start").click();
      for (const slides of [false, true]) {
        const name = slides ? "Plan-v2.pptx" : "Plan-v2.docx";
        await page.evaluate(async ({ slides, name }) => {
          const { state } = await import("/static/core.js");
          const { openReview } = await import("/static/doc-review.js");
          const canvas = document.createElement("canvas");
          canvas.width = slides ? 1280 : 640;
          canvas.height = slides ? 720 : 900;
          const media = {};
          const pages = ["a", "b"].map((img, i) => {
            canvas.getContext("2d").fillText(String(i + 1), 8, 24);
            media[img] = canvas.toDataURL("image/jpeg").split(",")[1];
            return slides ? { shapes: [{ img }] } : { img };
          });
          const kind = slides ? "slides" : "document";
          const file = { name, data: "ok", preview: { kind, media, rendered: true, total: 3, [slides ? "slides" : "pages"]: pages } };
          document.getElementById("composer-input").value = "Intro";
          window.openReviewTest = () => openReview(file, null, state.conv);
          window.openReviewTest();
        }, { slides, name });
        const panel = page.locator("dialog.dr[open]");
        const note = panel.locator("textarea");
        await note.fill("A");
        await panel.locator(".btn-icon").last().click();
        assert.equal(await note.inputValue(), "");
        await note.fill("B");
        await panel.locator('button[title="Zoom"]').click();
        assert.ok(await panel.locator(".dr-stage").evaluate(el => el.scrollWidth > el.clientWidth));
        await page.keyboard.press("Escape");
        await page.evaluate(() => window.openReviewTest());
        assert.equal(await note.inputValue(), "B");
        assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth));
        await panel.locator(".btn-primary").click();
        const value = await page.locator("#composer-input").inputValue();
        const unit = slides ? (isMobile ? "Diapositive" : "Slide") : "Page";
        assert.ok(value.startsWith("Intro") && value.includes(name) && value.includes(unit + " 1 — A\n" + unit + " 2 — B"));
        await page.evaluate(() => window.openReviewTest());
        assert.equal(await note.inputValue(), "");
        await page.keyboard.press("Escape");
      }
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await browser.close();
  }
})();
