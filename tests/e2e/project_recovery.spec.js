// Local demo, native project storage, real PPTX files and a scripted chat response.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { chromium } = require("playwright");

const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9477/");
assert.ok(["localhost","127.0.0.1","[::1]"].includes(base.hostname));
const decks = JSON.parse(execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-c", `
import base64, io, json
from pptx import Presentation
def make(name):
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = name
    b = io.BytesIO()
    p.save(b)
    return base64.b64encode(b.getvalue()).decode()
print(json.dumps([make(s) for s in ("Project", "Revision", "New upload")]))
`], {encoding:"utf8"}));

async function check(browser, lang, width, colorScheme) {
  const mobile = width < 600, fr = lang === "fr", errors = [], sent = [];
  const page = await browser.newPage({locale:lang, viewport:{width,height:mobile ? 780 : 900},
    isMobile:mobile, hasTouch:mobile, colorScheme, serviceWorkers:"block"});
  page.setDefaultTimeout(12000);
  const shot = async label => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,[label,lang,width,colorScheme].join("-")+".png")});
  };
  const act = async sel => mobile ? page.tap(sel) : page.click(sel);
  const project = () => page.evaluate(() => JSON.parse(localStorage.getItem("bird.projects"))[0]);
  const file = i => ({name:"Plan.pptx", buffer:Buffer.from(decks[i],"base64"),
    mimeType:"application/vnd.openxmlformats-officedocument.presentationml.presentation"});
  const checkThat = (ok, text) => { if (!ok) errors.push(text); };
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
    localStorage.setItem("bird.projects.open","1");
    if (!localStorage.getItem("bird.projects"))
      localStorage.setItem("bird.projects",JSON.stringify([{id:"pTest01",name:"Orion",instructions:"V1",files:[]}]));
    const put = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key,value) {
      if (window.noRoom && key === "bird.projects") throw new DOMException("Storage full","QuotaExceededError");
      return put.call(this,key,value);
    };
  },lang);
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === base.origin || ["data:", "blob:"].includes(url.protocol)) return route.continue();
    errors.push("external request");
    return route.abort();
  });
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const answer = {type:"answer",content:"OK",stop_reason:"answer"};
    if (sent.length === 1) answer.files = [{name:"Plan-v2.pptx",data:decks[1],mime:file(1).mimeType,size:file(1).buffer.length}];
    return route.fulfill({contentType:"text/event-stream",
      body:[answer,{type:"done"}].map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
  });
  await page.goto(base.href);
  await page.waitForSelector("#starters .starter");
  if (mobile) await act("#btn-menu");
  await act('[data-project="pTest01"] .prj-open');
  const input = page.locator("#prj-instr"), save = page.locator('[data-act="prj-instr-save"]');
  const draft = fr ? "Conserver les chiffres du rapport." : "Keep the figures from the report.";
  await input.fill(draft);
  await input.evaluate(el => el.setSelectionRange(3,8));
  await page.setInputFiles("#prj-file-input",file(0));
  await page.waitForSelector('.prj-files [data-att="Plan.pptx"]');
  await page.waitForFunction(() => document.querySelector(".prj-file")?.textContent.includes("Plan.pptx"));
  await shot("attachment");
  checkThat(await input.inputValue() === draft, "file import replaced unsaved instructions");
  checkThat(await input.evaluate(el => el.selectionStart===3 && el.selectionEnd===8), "lost selection");
  assert.equal((await project()).instructions, "V1");
  await input.fill(draft);
  await page.evaluate(() => window.noRoom=true);
  await input.press("Control+Enter");
  await shot("quota");
  checkThat(await save.isEnabled(), "save is disabled after a refused write");
  checkThat(await input.inputValue() === draft && await input.evaluate(e => document.activeElement === e), "quota discarded draft or focus");
  checkThat(/impossible|couldn.t save/i.test(await page.innerText("#prj-instr-said")), "missing failure notice");
  await act(".prj-file .att-x");
  assert.equal((await project()).files.length,1);
  assert.equal(await page.locator(".prj-file").count(),1);
  await act('[data-act="prj-edit"]');
  await page.fill("#prj-name","Orion 2");
  await act('[data-act="prj-save"]');
  assert.ok(await page.isVisible(".prj-form[open] #prj-name-err"));
  assert.equal(await page.inputValue("#prj-name"),"Orion 2");
  await page.keyboard.press("Escape");
  assert.equal((await project()).name,"Orion");
  checkThat(!/consignes enregistrées|instructions saved/i.test(await page.innerText("#prj-instr-said")), "false success");
  assert.equal((await project()).instructions,"V1");
  await page.evaluate(() => window.noRoom=false);
  if (await save.isEnabled()) await save.click();
  checkThat((await project()).instructions === draft, "cannot retry");
  // Two separate file pickers can race, including when both files have the same name.
  if (width === 360) {
    await page.evaluate(() => {
      const read = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = async function() {
        if (this.name === "Notes.txt" && !window.releaseFile)
          await new Promise(resolve => window.releaseFile = resolve);
        return read.call(this);
      };
    });
    const add = text => page.setInputFiles("#prj-file-input", {name:"Notes.txt", mimeType:"text/plain", buffer:Buffer.from(text)});
    await add("Premier");
    await page.waitForFunction(() => !!window.releaseFile);
    await add("Deux");
    await page.evaluate(() => window.releaseFile());
    await page.waitForSelector('.prj-files [data-att="Notes-2.txt"]');
    assert.deepEqual((await project()).files.slice(1).map(f => [f.name, f.size]), [["Notes.txt",7],["Notes-2.txt",4]]);
    for (const name of ["Notes.txt","Notes-2.txt"]) await act('.prj-file [data-att="'+name+'"] .att-x');
  }
  await act('[data-act="prj-chat"]');
  async function send(text) {
    const n = sent.length+1;
    await page.fill("#composer-input",text);
    await page.press("#composer-input","Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length===n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), n);
    assert.equal(sent.length,n);
    return sent.at(-1);
  }
  const first = await send(fr ? "Corrige le titre" : "Edit the title");
  assert.equal(first.attachments[0].content === decks[0],true);
  assert.deepEqual(first.project.files,["Plan.pptx"]);
  assert.equal(first.project.instructions,draft);
  const second = await send(fr ? "Fais une version en français" : "Make an English version");
  checkThat(second.attachments.length===0 && second.project.files.length===0, "project original shadows revision");
  checkThat(second.made?.length===1 && second.made[0].content===decks[1], "wrong revision");
  const compare = await send(fr ? "Compare les versions" : "Compare versions");
  checkThat(compare.attachments[0]?.content===decks[0] && compare.made?.[0].content===decks[1], "comparison lost original");
  await page.setInputFiles("#file-input",file(2));
  await page.locator('.att-tray [data-att="Plan.pptx"]').waitFor();
  const fresh = await send(fr ? "Traduis ce fichier" : "Translate this upload");
  checkThat(fresh.attachments.length===1 && fresh.attachments[0].fresh &&
    fresh.attachments[0].content===decks[2] && !fresh.project.files.length, "wrong homonymous upload");
  await shot("chat");
  const long = "Plan".repeat(20) + "-v3.pptx";
  await page.setInputFiles("#file-input",{...file(2),name:long});
  const item = page.locator('.att-tray [data-att$="-v3.pptx"]');
  await item.waitFor({timeout:3000});
  assert.ok((await item.getAttribute("data-att")).length <= 60);
  await page.close();
  assert.deepEqual(errors,[]);
  console.log(lang,width,colorScheme,"draft, quota, retry, revision, comparison and new upload OK");
}
(async () => {
  const browser = await chromium.launch();
  try {
    for (const args of [["fr",360,"light"],["en",1280,"dark"],["en",320,"dark"],["fr",1280,"light"]])
      await check(browser,...args);
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
