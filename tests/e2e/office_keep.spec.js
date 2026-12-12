// Check the browser's real storage, editor, reload and downloads. Synthetic
// payloads stand in for Office files here. Python tests cover the OOXML edits.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { chromium } = require("playwright");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
const payload = ch => Buffer.from("PK\u0003\u0004" + ch.repeat(310000)).toString("base64");
const files = [
  {name:"Rapport.docx",data:payload("A")},
  {name:"Slides.pptx",data:payload("B")},
];
const revision = {name:"Rapport-v2.docx",data:payload("C")};

async function run(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(7500);
  const errors = [], changes = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({lang:"fr",welcomed:true})));
  await page.route("**/*",route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files};
      return route.fulfill({contentType:"text/event-stream",
        body:[answer,{type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("")});
    }
    if (url.pathname === "/api/office/native") {
      const {name,data,edits,sha256} = route.request().postDataJSON();
      if (edits.length) changes.push({name,original:data===files[0].data,edits,sha256});
      return route.fulfill({json:{
        sha256:(edits.length ? "2" : "1").repeat(64),
        blocks:[{id:"p1",page:1,kind:"text",text:edits[0]?.text || "Original"}],
        ...(edits.length ? {data:revision.data} : {}),
      }});
    }
    return route.continue();
  });
  const card = f => page.locator('.file-card[data-file="' + f.name + '"]');
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  await input.fill("Rapport");
  await input.press("Control+Enter");
  await card(files[0]).locator(".file-actions button").click();
  await page.locator(".ne-text").fill("Nouvelle version");
  await page.locator(".ne-save").click();
  await card(revision).waitFor({state:"attached"});
  assert.deepEqual(changes,[{name:files[0].name,original:true,edits:[{id:"p1",text:"Nouvelle version"}],sha256:"1".repeat(64)}]);
  const stored = await page.evaluate(() => {
    const id = localStorage.getItem("bird.current");
    const turn = JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1);
    return turn.files.map(f=>[f.name,f.data===null,f.localRevision]);
  });
  assert.deepEqual(stored.map(x=>x[0]),[revision,...files].map(f=>f.name));
  assert.ok(stored.every(([,empty,key])=>empty && key));
  assert.equal(new Set(stored.map(x=>x[2])).size,3);
  await page.reload();
  for (const f of [revision,...files]) {
    const [download] = await Promise.all([page.waitForEvent("download"),card(f).locator(".card-dl").click()]);
    assert.equal(download.suggestedFilename(),f.name);
    assert.ok(fs.readFileSync(await download.path()).toString("base64")===f.data,f.name);
  }
  assert.deepEqual(errors,[]);
  console.log("Office revisions survived a reload with distinct, byte-identical downloads.");
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
