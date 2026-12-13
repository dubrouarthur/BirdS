// Local lesson, no model and no quiz grades. Exercise the real network, including the output bias.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420/");
assert.equal(root.hostname, "127.0.0.1");

async function check(browser,width,lang,colorScheme) {
  const mobile = width < 600, fr = lang === "fr";
  const page = await browser.newPage({viewport:{width,height:800},locale:lang,hasTouch:mobile,isMobile:mobile,
    colorScheme,reducedMotion:mobile ? "reduce" : "no-preference"});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(9000);
  await page.route("**/*", r => new URL(r.request().url()).origin === root.origin ? r.continue() : r.abort());
  await page.goto(root.origin + (fr ? "/academie/" : "/en/academy/") + "decouvrir/neurones#ac-activity");
  const w = page.locator("#ac-activity"), sliders = w.locator("input[type=range]");
  const press = button => mobile ? button.tap() : button.press("Enter");
  const next = w.locator(".ac-btn-primary");
  const score = () => w.locator(".aw-node-v").last().textContent().then(parseFloat);
  async function checkWidth() {
    // Following #ac-activity can scroll the document sideways before we measure it.
    const sizes = await w.evaluate(el => ({
      width: innerWidth,
      widget: el.scrollWidth - el.clientWidth,
      page: document.documentElement.scrollWidth - innerWidth,
      right: el.getBoundingClientRect().right + scrollX - innerWidth,
    }));
    assert(sizes.widget <= 1 && sizes.page <= 1 && sizes.right <= 1, JSON.stringify(sizes));
  }
  async function shot(key) {
    const overflow = await w.evaluate(el => [...el.querySelectorAll("svg.aw-net text")].flatMap(t => {
        const rect=t.getBoundingClientRect(),box=t.ownerSVGElement.getBoundingClientRect();
        return rect.left >= box.left && rect.right <= box.right ? [] : [[t.textContent,rect.left-box.left,rect.right-box.right]];
      }));
    assert.deepEqual(overflow,[]);
    await checkWidth();
    if (!process.env.SHOTS) return;
    const clip = await w.evaluate(el => {
      const {x,y,width,height} = el.getBoundingClientRect();
      return {x:x+scrollX, y:y+scrollY, width, height};
    });
    await page.screenshot({fullPage:true,clip,animations:"disabled",path:path.join(process.env.SHOTS,key+"-"+width+"-"+lang+".png")});
  }
  try {
    await sliders.first().waitFor();
    await page.evaluate(()=>document.fonts.ready);
    assert.equal(await sliders.count(),1);
    assert.equal(await score(),24);
    assert(await next.isDisabled());
    await shot("start");
    if (width === 1024) {
      // The outline and reading column first share a row at 981 px.
      for (const size of [980,981,1080,1081,width]) {
        await page.setViewportSize({width:size,height:800});
        await checkWidth();
      }
    }
    if (mobile) {
      const r = await sliders.first().boundingBox();
      await page.touchscreen.tap(r.x+r.width-9,r.y+r.height/2);
    } else await sliders.first().press("End");
    assert.equal(await score(),96);
    assert(await next.isEnabled());
    await sliders.first().press("Home");
    assert.equal(await score(),17);
    assert(await next.isDisabled());
    await sliders.first().fill("55");
    assert.equal(await score(),84);
    await press(next);
    await sliders.first().fill("0");
    assert(await next.isDisabled());
    await sliders.first().press("ArrowLeft");
    assert.equal(await w.locator(".aw-link.is-neg").count(),1);
    assert(await score()<50);
    await shot("reverse");
    await press(next);
    const answers=w.locator(".aw-options button");
    await press(answers.first());
    assert(await next.isDisabled());
    await press(answers.nth(1));
    assert.equal(await score(),50);
    await sliders.first().press("Home");
    assert.equal(await score(),50);
    assert.equal(await w.locator(".aw-link.is-off").count(),6);
    await shot("zero");
    await press(next);
    const select=w.locator("select");
    await select.selectOption({index:3});
    assert.equal(await sliders.count(),3);
    await sliders.nth(0).fill("0");
    await sliders.nth(1).fill("0");
    assert.equal(await score(),5);
    await sliders.nth(2).fill("0");
    assert.equal(await score(),50);
    await w.locator(".aw-knobs button").first().click();
    assert.equal(await score(),24);
    await shot("bias");
    await press(w.locator(".ac-actions").last().locator("button").last());
    assert.equal(await sliders.count(),1);
    await sliders.first().fill("70");
    await press(w.locator(".aw-stage button"));
    await w.locator(".aw-knobs button").last().click();
    assert.equal(await score(),50);
    await press(w.locator(".aw-stage button"));
    assert.equal(await score(),91);
    assert.deepEqual(errors,[]);
    console.log("Network",lang,width,colorScheme,"solved, replayed and resumed");
  } finally { await page.close(); }
}

(async()=>{
  const browser=await chromium.launch();
  try {
    for(const args of [[320,"fr","dark"],[1280,"fr","light"],[390,"en","light"],[1024,"en","dark"]])
      await check(browser,...args);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
