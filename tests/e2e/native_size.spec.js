// BIRD_URL=http://127.0.0.1:9241/ node tests/e2e/native_size.spec.js
// Exercise the real composer, canvas and native editor with a small synthetic Office inspection.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));

async function check(browser, ext, lang) {
  const page = await browser.newPage({ viewport: { width:1280, height:800 }, locale:lang,
    colorScheme: lang === "en" ? "dark" : "light" });
  page.setDefaultTimeout(7500);
  const errors = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("dialog", async d => { errors.push(d.message()); await d.dismiss(); });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed:true, lang })), lang);
  const file = { name:"Bilan." + ext, data:"UEsDBA==", size:4 };
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files:[file]};
      return route.fulfill({ contentType:"text/event-stream",
        body:[answer, {type:"done"}].map(e=>"data: "+JSON.stringify(e)+"\n\n").join("") });
    }
    if (url.pathname !== "/api/office/native") return route.continue();
    const edits = route.request().postDataJSON().edits;
    if (edits.length) writes.push(edits);
    const data = edits.length ? "UEsDBQ==" : file.data;
    const sha256 = require("node:crypto").createHash("sha256").update(Buffer.from(data,"base64")).digest("hex");
    return route.fulfill({json:{ sha256, kind:ext==="pptx" ? "slides" : "document", aspect:4/3, total:2,
      blocks:[{id:"b1",kind:"text",page:1,text:edits[0]?.text || "Ventes",x:.1,y:.15,w:.8,h:.3,
          paragraphStyle:ext==="docx"?"title":null},
        {id:"b2",kind:"text",page:2,text:"Budget",x:.1,y:.15,w:.8,h:.3,
          paragraphStyle:ext==="docx"?"heading1":null}],
      ...(edits.length ? {data} : {}) }});
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  await page.fill("#composer-input","Bilan");
  await page.press("#composer-input","Control+Enter");
  await page.locator('.file-card [data-act="open-office"]').click();
  const dialog = page.locator("#canvas dialog.dr[open]");
  const button = dialog.locator(".dr-size");
  const title = dialog.locator(".ne-text").first();
  await title.fill("Ventes France");
  await title.press("Control+End");
  for (let n=0; n<6; n++) await title.press("Shift+ArrowLeft");
  const before = await dialog.boundingBox();
  const selected = () => page.evaluate(() => getSelection().toString());
  assert.equal(await selected(), "France");
  const original = await title.elementHandle();
  assert.equal(await button.getAttribute("aria-label"), lang==="en" ? "Full screen" : "Plein écran");
  await button.click();
  assert.equal(await button.getAttribute("aria-label"), lang==="en" ? "Show beside the chat" : "Afficher à côté du chat");
  assert.deepEqual(await dialog.boundingBox(), {x:0, y:0, width:1280, height:800});
  assert.equal(await selected(), "France");
  assert.equal(await page.locator("dialog.dr[open]").count(), 1);
  assert.ok(await dialog.evaluate(el => el.matches(":modal") && el.scrollWidth <= el.clientWidth));
  if (ext==="pptx") {
    const slide = await dialog.locator(".ne-slide").boundingBox();
    assert.ok(slide.y + slide.height <= 800 && Math.abs(slide.width/slide.height-4/3) < .01);
  }
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"wide-"+ext+".png")});
  await page.keyboard.press("Escape");
  assert.deepEqual(await dialog.boundingBox(), before);
  assert.equal(await selected(), "France");
  assert.ok(await original.evaluate(el => el.isConnected && el === document.activeElement));
  await title.press("Control+z");
  assert.equal(await title.textContent(), "Ventes");
  await title.press("Control+y");
  assert.equal(await title.textContent(), "Ventes France");
  await button.press("Enter");
  await button.press("Enter");
  assert.deepEqual(await dialog.boundingBox(), before);
  await button.click();
  await page.setViewportSize({width:390,height:780});
  await button.waitFor({state:"hidden"});
  await page.waitForFunction(()=>!document.querySelector("dialog.dr:modal"));
  assert.equal(await title.textContent(),"Ventes France");
  await page.setViewportSize({width:1280,height:800});
  await button.click();
  const sections=dialog.locator(".ne-outline button");
  assert.equal(await sections.count(),2);
  await sections.last().click();
  if (ext==="docx") {
    assert.equal(await dialog.locator(".ne-text:focus").textContent(),"Budget");
    await sections.first().click();
    assert.equal(await dialog.locator(".ne-text:focus").textContent(),"Ventes France");
  } else {
    assert.equal(await title.textContent(),"Budget");
    await page.keyboard.press("PageUp");
    assert.equal(await title.textContent(),"Ventes France");
  }
  await dialog.locator(".ne-save").click();
  await dialog.locator(".dr-title").filter({hasText:"Bilan-v2." + ext}).waitFor();
  assert.ok(await dialog.evaluate(el => el.matches(":modal")));
  assert.equal(writes.length,1);
  assert.equal(writes[0][0].text,"Ventes France");
  await page.keyboard.press("Escape");
  await dialog.waitFor();
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  assert.deepEqual(errors,[]);
  console.log(ext,lang,"OK");
  await page.close();
}

(async()=>{
  const browser = await chromium.launch();
  try {
    await check(browser,"docx","fr");
    await check(browser,"pptx","en");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
