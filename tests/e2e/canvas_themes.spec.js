// Test the real palette menu, keyboard focus and the downloaded Office file against the local demo.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const { openReady, closeMenus, chooseDownload } = require("./canvas-ui.js");

async function scenario(browser, lang, width, scheme, doc) {
  const phone = width <= 640;
  const context = await browser.newContext({
    viewport: { width, height: phone ? 720 : 840 }, locale: lang, hasTouch: phone, colorScheme: scheme,
  });
  const errors = [];
  try {
    await context.addInitScript((lang) => {
      if (top === self) localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    }, lang);
    const p = await context.newPage();
    p.on("pageerror", (e) => errors.push(String(e)));
    await p.goto(process.env.BIRD_URL);
    await p.fill("#composer-input", doc ? "Rédige un document Word : rapport sur la mobilité douce dans notre ville" :
      "Fais une présentation : galerie des mises en page");
    await p.keyboard.press("Control+Enter");
    await p.waitForSelector(".turn-bird");
    await p.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'));
    await p.waitForSelector("#btn-send:not([hidden])");
    if (phone) assert.notEqual(await openReady(p), "none");
    const q = (name) => p.locator('#canvas [data-k="' + name + '"]');
    await p.waitForSelector("#canvas:not([hidden]) .cv-body");
    const trigger = phone ? q("more") : q("themes");
    await trigger.waitFor();
    if (phone) {
      await trigger.tap();
      assert.equal(await p.locator(".cv-themes").isVisible(), false);
      await q("themes").tap();
    } else await trigger.click();
    const group = p.locator("#canvas .cv-themes");
    await group.waitFor();
    const options = group.getByRole("radio");
    assert.equal(await options.count(), 20);
    const labels = await options.allInnerTexts();
    assert.equal(new Set(labels).size, 20);
    assert.ok(!labels.some((label) => label.includes("cv.theme.")));
    assert.match(await q("theme-copper").innerText(), new RegExp(lang === "fr" ? "Cuivre" : "Copper"));
    const tag = [lang, width, scheme, doc ? "docx" : "pptx"].join("-");
    const select = async (name) => {
      const row = q("theme-" + name);
      await row.scrollIntoViewIfNeeded();
      if (phone) await row.tap();
      else await row.click();
      await p.waitForSelector("#canvas .cv-body.cvt-" + name);
      assert.equal(await row.getAttribute("aria-checked"), "true");
      assert.ok(await row.evaluate((el) => el === document.activeElement));
      const box = await row.boundingBox();
      assert.ok(box.x >= 0 && box.x + box.width <= width + 1 && box.y > 0 && box.y + box.height <= 841);
    };
    await select("prism");
    await p.screenshot({path: path.join(process.env.SHOTS, tag + ".png")});
    await p.keyboard.press("End");
    await p.waitForSelector("#canvas .cv-body.cvt-copper");
    await p.keyboard.press("ArrowUp");
    await p.waitForSelector("#canvas .cv-body.cvt-linen");
    assert.ok(await group.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
    if (phone) assert.ok(await p.locator("#canvas .cv-head .cv-tools").evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
    await select("alpine");
    await closeMenus(p);
    const format = doc ? "docx" : "pptx";
    const ready = p.waitForEvent("download", {timeout: 15000});
    await chooseDownload(p, format);
    const out = await ready;
    await out.saveAs(path.join(process.env.SHOTS, tag + "." + format));
    assert.deepEqual(errors, []);
    console.log("OK", tag);
  } finally {
    await context.close();
  }
}
(async () => {
  const browser = await chromium.launch();
  try {
    await scenario(browser, "fr", 1366, "light", false);
    await scenario(browser, "fr", 320, "dark", true);
    await scenario(browser, "en", 360, "light", false);
    await scenario(browser, "en", 1200, "dark", true);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exitCode = 1; });
