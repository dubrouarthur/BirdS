// Exercise the scene used in the private-VM audit without a service, model, or package registry.
// Use the exact runtime that Bird injects in previews, bundled with the repository.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

async function play(browser, mobile) {
  const page = await browser.newPage({
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 800 },
    isMobile: mobile, hasTouch: mobile,
  });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
  const origin = "https://game.test/";
  await page.route("**/*", route => {
    const url = route.request().url();
    const name = url.slice(origin.length);
    if (url.startsWith(origin) && ["index.html", "game.js", "style.css", "three.min.js"].includes(name)) {
      const file = name === "three.min.js" ? "../../birds/web/static/vendor/three/three.global.min.js" :
        "../fixtures/game3d/" + name;
      return route.fulfill({ path: path.resolve(__dirname, file) });
    }
    errors.push("external request");
    return route.abort();
  });
  await page.context().setOffline(true);
  await page.goto(origin + "index.html");
  const act = id => mobile ? page.tap(id) : page.click(id);
  assert.match(await page.locator("#score").innerText(), /^0 sur 3/);
  await act("#play");
  let release;
  if (mobile) {
    const box = await page.locator("#stick").boundingBox();
    const x = box.x + box.width / 2, y = box.y + box.height / 2;
    const touch = await page.context().newCDPSession(page);
    const input = (type, touchPoints) => touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    await input("touchStart", [{ x, y }]);
    await input("touchMove", [{ x, y: y - 42 }]);
    release = () => input("touchEnd", []);
  } else {
    await page.keyboard.down("ArrowUp");
    release = () => page.keyboard.up("ArrowUp");
  }
  await page.waitForFunction(text => document.querySelector("#hint").textContent.includes(text),
    mobile ? "Mords" : "Espace");
  await release();
  if (mobile) await act("#bite");
  else await page.keyboard.press("Space");
  assert.equal(await page.locator("#score").innerText(), "1 sur 3 attrapée");
  if (mobile) await act("#camera");
  else await page.keyboard.press("c");
  assert.match(await page.locator("#scene").getAttribute("aria-label"), /hauteur/);
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS,
    mobile ? "capture-mobile.jpg" : "capture-desktop.jpg"), quality: 85});
  await act("#pause");
  assert.equal(await page.locator("#title").innerText(), "Pause");
  await act("#play");
  assert.equal(await page.locator("#intro").isVisible(), false);
  assert.deepEqual(errors, []);
  console.log("OK WebGL, chase, score, camera, pause and resume", mobile ? "touch" : "keyboard");
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined,
    args: ["--enable-unsafe-swiftshader"] });
  try {
    await play(browser, false);
    await play(browser, true);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
