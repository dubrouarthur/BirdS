// Run with BIRD_URL pointing at scripts/serve.py --demo. Uses only public About assets.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");

const root = (process.env.BIRD_URL || "http://127.0.0.1:9461").replace(/\/$/, "") + "/a-propos/";
const shots = process.env.SHOTS;
async function gallery(browser, lang, width, dark) {
  const page = await browser.newPage({
    locale: lang, viewport: {width, height: 920}, hasTouch: true,
    reducedMotion: dark ? "reduce" : "no-preference", colorScheme: dark ? "dark" : "light"
  });
  const errors = [], loaded = new Set();
  page.on("pageerror", e => errors.push(e.message));
  page.on("response", r => {
    if (r.url().includes("/assets/office/") && r.ok()) loaded.add(r.url());
  });
  await page.goto(root + (lang === "fr" ? "#apercu" : "en/#preview"));
  await page.evaluate(() => document.fonts.ready);
  const target = page.locator(".folio-stage");
  const caption = page.locator(".folio [role=status]");
  const image = target.locator("img");
  const open = async item => width < 600 ? item.tap() : item.press("Enter");
  await target.scrollIntoViewIfNeeded();
  await image.evaluate(img => img.decode());
  assert.equal(loaded.size, 1);
  assert.doesNotMatch(await page.locator(".demo-home").innerText(), /Word|Excel|PowerPoint/);
  const names = new Set();
  const formats = page.locator(".folio-formats a");
  assert.deepEqual(await formats.allTextContents().then(xs => xs.map(x => x.trim())),
    lang === "fr" ? ["Présentations","Tableurs"] : ["Presentations","Spreadsheets"]);
  for (const [kind, count] of [["covers", 8], ["inside", 6], ["charts", 6], ["sheets", 6]]) {
    const sheets = kind === "sheets";
    const control = sheets ? formats.last() : page.locator('[data-kind="' + kind + '"]');
    await open(control);
    await image.evaluate(img => img.decode());
    assert.equal(await page.locator(".folio-kinds").isHidden(), sheets);
    assert.equal(await page.locator(".folio-formats [aria-current]").getAttribute("data-format"), sheets ? "sheets" : "slides");
    if (shots && ["covers", "sheets"].includes(kind))
      await page.locator(".folio").screenshot({path: path.join(shots, lang + "-" + width + "-" + kind + ".jpg")});
    for (let n = 0; n < count; n++) {
      const frame = await image.evaluate(i => {
        const a = i.parentNode.getBoundingClientRect(), b = i.getBoundingClientRect();
        const scale = i.naturalWidth / b.width;
        return {width:i.naturalWidth, height:i.naturalHeight, x:(a.x-b.x)*scale, y:(a.y-b.y)*scale,
          w:a.width*scale, h:a.height*scale, overflow:document.documentElement.scrollWidth - innerWidth,
          animations:i.parentNode.getAnimations().length};
      });
      assert.equal(frame.overflow, 0);
      assert.equal(frame.width, 2592);
      assert.equal(frame.height, 368 * count);
      assert.ok(Math.abs(frame.x - 8 - (n%2) * 1296) < .3 && Math.abs(frame.y - 8 - Math.floor(n/2)*736) < .3);
      assert.ok(Math.abs(frame.w - 1280) < .25 && Math.abs(frame.h - 720) < .25);
      if (dark) assert.equal(frame.animations, 0);
      const label = await caption.textContent();
      assert.ok(label.endsWith((n+1) + " / " + count));
      names.add(label);
      await page.keyboard.press("ArrowRight");
    }
    assert.ok((await caption.textContent()).endsWith("1 / " + count));
  }
  assert.equal(names.size, 26);
  assert.equal(loaded.size, 4);
  await open(target);
  await page.locator(".folio-dialog[open]").waitFor();
  await page.keyboard.press("ArrowLeft");
  assert.ok((await caption.textContent()).endsWith("6 / 6"));
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement === document.querySelector(".folio-stage"));
  // A queued close must neither steal focus from a new control nor empty a reopened dialog.
  await target.evaluate(async stage => {
    const dialog = document.querySelector(".folio-dialog");
    const next = document.querySelector(".folio-formats a");
    for (const reopen of [true, false]) {
      if (!dialog.open) stage.click();
      await new Promise(resolve => {
        dialog.addEventListener("close", resolve, {once:true});
        dialog.close();
        if (reopen) stage.click();
        else next.focus();
      });
      if (reopen && (!dialog.open || !dialog.querySelector("[data-step]")))
        throw new Error("A stale close emptied the reopened preview");
    }
  });
  assert.ok(await formats.first().evaluate(el => document.activeElement === el));
  await open(formats.first());
  assert.equal(await page.locator(".folio-kinds [aria-current]").getAttribute("data-kind"), "charts");
  await open(formats.last());
  assert.ok((await caption.textContent()).endsWith("6 / 6"));
  const box = await target.boundingBox(), touch = await page.context().newCDPSession(page);
  for (const [type, frac] of [["touchStart",.8], ["touchMove",.5], ["touchMove",.2], ["touchEnd",0]])
    await touch.send("Input.dispatchTouchEvent", {type, touchPoints:frac ? [{x:box.x+box.width*frac, y:box.y+box.height*.4}] : []});
  await page.waitForFunction(() => document.querySelector(".folio [role=status]").textContent.endsWith("1 / 6"));
  assert.deepEqual(errors, []);
  console.log("OK", lang, width, names.size, "examples, crops, keyboard, dialog, touch");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [lang, width, dark] of [["fr",320,true], ["fr",1440,false], ["en",390,false], ["en",1024,true]])
      await gallery(browser, lang, width, dark);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
