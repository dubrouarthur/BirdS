// Check the browser's real storage, editor, reload and downloads. Synthetic
// payloads stand in for Office files here. Python tests cover the OOXML edits.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { createHash } = require("node:crypto");
const { chromium } = require("playwright");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const payload = ch => Buffer.from("PK\u0003\u0004" + ch.repeat(310000)).toString("base64");
const files = [
  {name:"Rapport.docx",data:payload("A")},
  {name:"Slides.pptx",data:payload("B")},
];
const revision = {name:"Rapport-v2.docx",data:payload("C")};
const digest = data => createHash("sha256").update(Buffer.from(data,"base64")).digest("hex");

async function run(browser) {
  const page = await browser.newPage();
  page.setDefaultTimeout(7500);
  const errors = [], changes = [], prompts = [];
  let release, discard = false;
  const saving = new Promise(resolve => { release = resolve; });
  page.on("dialog", async d => {
    prompts.push(d.message());
    if (discard) await d.accept();
    else await d.dismiss();
  });
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({lang:"fr",welcomed:true})));
  await page.route("**/*",async route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname === "/api/chat") {
      const answer = {type:"answer", content:"OK", stop_reason:"answer", files};
      return route.fulfill({contentType:"text/event-stream",
        body:[answer,{type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("")});
    }
    if (url.pathname === "/api/office/native") {
      const {name,data,edits,sha256} = route.request().postDataJSON();
      if (edits.length) {
        changes.push({name,original:data===files[0].data,edits,sha256});
        await saving;
      }
      return route.fulfill({json:{
        kind:name.endsWith(".pptx") ? "slides" : "document",
        sha256:digest(edits.length ? revision.data : data),
        blocks:[{id:"p1",page:1,kind:"text",text:edits[0]?.text || (data===revision.data ? "Nouvelle version" : "Original")}],
        ...(edits.length ? {data:revision.data} : {}),
      }});
    }
    return route.continue();
  });
  const card = f => page.locator('.file-card[data-file="' + f.name + '"]');
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  const text = page.locator(".ne-text"), panel = page.locator("dialog.dr[open]");
  const sidebar = async () => {
    // The editor can still be collapsing. Only a closed drawer needs the menu.
    const toggle = page.locator('#btn-menu[aria-expanded="false"]:visible');
    const open = page.locator("#sidebar:not([inert]) .conv-open:visible").first();
    await open.or(toggle).first().waitFor();
    if (await toggle.isVisible()) await toggle.click();
    await open.waitFor();
  };
  const other = page.locator(".conv-open").filter({hasText:"Calendrier"});
  const report = page.locator(".conv-open").filter({hasText:"Rapport"});
  const current = () => page.evaluate(() => localStorage.getItem("bird.current"));
  const protectsReload = () => page.evaluate(() => !window.dispatchEvent(new Event("beforeunload", {cancelable:true})));
  await input.fill("Calendrier");
  await input.press("Control+Enter");
  await card(files[0]).waitFor();
  await input.press("Control+Shift+o");
  await card(files[0]).waitFor({state:"detached"});
  await input.fill("Rapport");
  await input.press("Control+Enter");
  await card(files[0]).locator(".file-actions button").click();
  const id = await current();
  await text.fill("Nouvelle version");
  await input.fill("Une consigne à conserver");
  const blocked = async n => {
    assert.deepEqual(prompts,Array(n).fill("Fermer sans enregistrer vos modifications ?"));
    assert.equal(await current(),id);
    assert.equal(await text.textContent(),"Nouvelle version");
    assert.equal(await input.inputValue(),"Une consigne à conserver");
    assert.ok(await protectsReload());
  };
  await input.press("Control+Shift+o");
  await blocked(1);
  await panel.locator(".dr-size").click();
  await page.locator("dialog.dr:modal").waitFor();
  await page.goBack({waitUntil:"commit"});
  await page.waitForFunction(() => history.state?.birdLayer === "canvas");
  await blocked(2);
  await panel.locator(".dr-size").click();
  await sidebar();
  await report.click();
  await blocked(2); // Clicking the already active conversation never discards edits.
  await other.click();
  await blocked(3);
  await page.locator("#btn-new").click();
  await blocked(4);
  await text.press("Control+z");
  assert.equal(await text.textContent(),"Original");
  assert.equal(await protectsReload(),false);
  await text.press("Control+y");
  await blocked(4);
  assert.equal(changes.length,0);
  const write = page.waitForRequest(r => new URL(r.url()).pathname === "/api/office/native" && r.postDataJSON().edits.length);
  await page.locator(".ne-save").click();
  await write;
  assert.ok(await panel.locator(".ne-close").isDisabled());
  await other.click();
  await input.press("Control+Shift+o");
  await blocked(4); // Never offer to discard while saving.
  release();
  await card(revision).waitFor({state:"attached"});
  await panel.locator(".ne-save:disabled").waitFor();
  assert.equal(await protectsReload(),false);
  assert.deepEqual(changes,[{name:files[0].name,original:true,edits:[{id:"p1",text:"Nouvelle version"}],sha256:digest(files[0].data)}]);
  const stored = await page.evaluate(() => {
    const id = localStorage.getItem("bird.current");
    const turn = JSON.parse(localStorage.getItem("bird.conv." + id)).turns.at(-1);
    return turn.files.map(f=>[f.name,f.data===null,f.localRevision]);
  });
  assert.deepEqual(stored.map(x=>x[0]),[revision,...files].map(f=>f.name));
  assert.ok(stored.every(([,empty,key])=>empty && key));
  assert.equal(new Set(stored.map(x=>x[2])).size,3);
  await sidebar();
  await other.click();
  await panel.waitFor({state:"detached"});
  await report.click();
  await card(revision).locator(".file-actions button").click();
  assert.equal(await text.textContent(),"Nouvelle version");
  await text.fill("Brouillon abandonné");
  discard = true;
  await input.press("Control+Shift+o");
  discard = false;
  await panel.waitFor({state:"detached"});
  assert.equal(prompts.length,5);
  assert.equal(changes.length,1);
  assert.equal(await protectsReload(),false);
  await sidebar();
  if (process.env.SHOTS) await page.screenshot({path:process.env.SHOTS + "/return-to-sidebar.png"});
  await report.click();
  await card(revision).locator(".file-actions button").click();
  assert.equal(await text.textContent(),"Nouvelle version");
  await panel.locator(".ne-close").click();
  await page.reload();
  // Revisions share one card. Verify the latest is selected after reload,
  // then use the same version picker as a person retrieving the original.
  await card(revision).locator(".deck-versions").waitFor();
  assert.equal(await page.locator("#conversation .file-card").count(), 2);
  for (const f of [revision,...files]) {
    if (f === files[0]) await card(revision).locator(".deck-versions").selectOption({index:0});
    const [download] = await Promise.all([page.waitForEvent("download"),card(f).locator(".card-dl").click()]);
    assert.equal(download.suggestedFilename(),f.name);
    assert.ok(fs.readFileSync(await download.path()).toString("base64")===f.data,f.name);
  }
  assert.deepEqual(errors,[]);
  console.log("Office edits survived cancelled keyboard and sidebar navigation, pending save and reload. Discard confirmed.");
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try { await run(browser); } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
