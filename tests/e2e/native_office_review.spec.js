// Run against the local demo. The chat uses scripted SSE answers and synthetic page
// renders. No Office conversion, account, model request or upload is required.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9241/";

function fixture(slides) {
  const name = slides ? "Rapport.pptx" : "Rapport.docx";
  const kind = slides ? "slides" : "document";
  const canvas = document.createElement("canvas");
  canvas.width = slides ? 1280 : 640;
  canvas.height = slides ? 720 : 900;
  const ctx = canvas.getContext("2d");
  const file = (version) => {
    const media = {};
    const pages = [1,2,3,4].map(n => {
      const img = "page" + n; // deliberately reused by v2
      ctx.fillStyle = n === 1 ? version === 1 ? "#13345b" : "#227078" : "#ffffff";
      ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.fillStyle = n === 1 ? "#ffffff" : "#13345b";
      ctx.font = "bold 40px sans-serif";
      const alt = "CSRD " + (2023 + version) + " · " + n;
      ctx.fillText(alt,48,100);
      media[img] = canvas.toDataURL("image/jpeg").split(",")[1];
      return slides ? {n,shapes:[{img,alt,x:0,y:0,w:1280,h:720}]} : {img,alt};
    });
    return {name,data:btoa(name + version),preview:{kind,title:"Rapport CSRD",v:2,rendered:true,
      media,total:4,plan:{},[slides ? "slides" : "pages"]:pages}};
  };
  return [file(1),file(2),{name:"Archive." + (slides ? "pptx" : "docx"),data:btoa("archive")}];
}

async function check(browser, width, slides) {
  const mobile = width < 600;
  const lang = mobile ? "fr" : "en";
  const page = await browser.newPage({viewport:{width,height:mobile ? 740 : 900},
    locale:lang,colorScheme:mobile ? "light":"dark",isMobile:mobile,hasTouch:mobile});
  page.setDefaultTimeout(7500);
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", req => {
    if (/\/api\/(canvas|office|files|render)/.test(req.url())) errors.push(req.url());
  });
  const [v1,v2,archive] = await page.evaluate(fixture, slides);
  const expired = {...v1,name:"Lost." + (slides ? "pptx" : "docx"),data:null};
  const answers = [[v1], [v2,archive,expired], []];
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true})), lang);
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const answer = {type:"answer",content:"OK",stop_reason:"answer",files:answers.shift()};
    return route.fulfill({contentType:"text/event-stream",
      body:[answer,{type:"done"}].map(e=>"data: " + JSON.stringify(e) + "\n\n").join("")});
  });
  await page.goto(base);
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  for (const n of [1,2]) {
    await input.fill("Rapport " + n);
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), n);
  }
  const cards = page.locator(".file-card");
  assert.equal(await page.locator('link[href$="doc-review.css"]').count(), 0);
  assert.equal(await cards.count(),4);
  assert.equal(await cards.locator(".office-edit-btn").count(),0);
  const open = async i => {
    const actions = cards.nth(i).locator(".file-actions button");
    assert.equal(await actions.count(),1);
    assert.equal(await actions.innerText(),mobile ? "Modifier dans Bird" : "Edit in Bird");
    await actions.click();
    await page.locator("dialog.dr[open]").waitFor();
  };
  const editor = page.locator("dialog.dr[open]");
  const shot = async label => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, [width,slides,label].join("-")+".png")});
    assert.ok(await editor.evaluate(el=>[el,el.querySelector("aside")].every(e=>e.scrollWidth<=e.clientWidth+1)));
  };
  // The browser may have retained only thumbnails. Do not promise editing or download.
  await cards.nth(3).locator(".file-actions button").click();
  await editor.waitFor();
  assert.equal(await editor.locator("textarea,.btn-primary").count(),0);
  assert.equal(await editor.locator("header button").count(),1);
  await page.keyboard.press("Escape");
  await open(2);
  assert.ok(await editor.locator(".dr-empty").isVisible());
  assert.equal(await editor.locator("img").count(),0);
  await shot("archive");
  await editor.locator("textarea").fill("Corrige le titre.");
  await editor.locator(".btn-primary").click();
  assert.match(await input.inputValue(),/Archive\.(?:docx|pptx) ».\nCorrige le titre\./);
  await open(0);
  const image = editor.locator(".dr-stage img");
  const original = await cards.first().locator(slides ? ".deck-stage img" : ".a4-page img").first().getAttribute("src");
  assert.equal(await image.getAttribute("src"),original);
  assert.equal(await editor.locator("nav button").count(),4);
  await shot("native");
  const [download] = await Promise.all([page.waitForEvent("download"),
    editor.getByRole("button",{name:mobile?"Télécharger":"Download"}).click()]);
  assert.equal(download.suggestedFilename(),v1.name);
  assert.equal(fs.readFileSync(await download.path()).toString("base64"),v1.data);
  const instruction = "Remplace « 2024 » par « 2026 » dans le titre.";
  await editor.locator("textarea").fill(instruction);
  // Do not silently overwrite an unsent review for another file or lose this draft.
  await editor.locator(".btn-primary").click();
  assert.ok(await editor.isVisible());
  assert.match(await input.inputValue(),/Archive\./);
  await page.keyboard.press("Escape");
  await input.fill("");
  await open(0);
  assert.equal(await editor.locator("textarea").inputValue(),instruction);
  await editor.locator('button[title="Zoom"]').click();
  await editor.locator(".dr-stage").evaluate(el=>el.scrollTo(68, 0));
  await editor.locator("textarea").evaluate(el=>el.setSelectionRange(8,14));
  await editor.locator("aside .btn-icon").last().click();
  await editor.locator("textarea").fill("Relis le sommaire.");
  await editor.locator(".dr-stage").evaluate(el=>el.scrollTo(97, 0));
  await page.keyboard.press("Escape");
  await open(1);
  assert.notEqual(await image.getAttribute("src"),original);
  assert.equal(await editor.locator("textarea").inputValue(),"");
  await page.keyboard.press("Escape");
  await page.locator("#btn-deliverables").click();
  await page.locator('#deliverables [data-deliv="open"]').last().click();
  assert.equal(await editor.locator("textarea").inputValue(),"Relis le sommaire.");
  await page.waitForFunction(()=>document.querySelector(".dr-zoom")?.scrollLeft >= 95);
  assert.equal(await editor.locator(".dr-page").inputValue(), "1");
  await editor.locator(".dr-page").selectOption("3");
  await editor.locator("textarea").fill("Corrige le dernier paragraphe.");
  const jump = editor.locator(".dr-browse");
  await jump.click();
  const links = editor.locator(".dr-index button");
  assert.equal(await links.count(), 3);
  assert.deepEqual(await links.locator("strong").evaluateAll(nodes=>nodes.map(el=>el.textContent.slice(-1))), ["1","2","4"]);
  assert.equal(await links.last().getAttribute("aria-current"), "true");
  await shot("index");
  await links.first().click();
  assert.equal(await editor.locator("textarea").inputValue(),instruction);
  assert.deepEqual(await editor.locator("textarea").evaluate(el=>[el.selectionStart,el.selectionEnd]),[8,14]);
  await page.waitForFunction(()=>document.querySelector(".dr-zoom")?.scrollLeft >= 66);
  await jump.click();
  await page.keyboard.press("Escape");
  assert.equal(await editor.isVisible(), true);
  assert.equal(await jump.getAttribute("aria-expanded"), "false");
  await editor.locator(".btn-primary").click();
  const prepared = await input.inputValue();
  assert.equal(sent.length,2);
  await input.fill("Intro\n"+prepared+"\nFin");
  await open(0);
  assert.equal(await editor.locator("textarea").inputValue(), instruction);
  await jump.click();
  await links.last().click();
  await editor.locator("textarea").fill("Corrige le titre final.");
  await editor.locator(".btn-primary").click();
  const request = await input.inputValue();
  assert.equal(request, "Intro\n"+prepared.replace("Corrige le dernier paragraphe.", "Corrige le titre final.")+"\nFin");
  assert.equal(await page.locator('link[href$="doc-review.css"]').count(), 1);
  const unit = slides ? (mobile ? "Diapositive" : "Slide") : "Page";
  assert.ok(request.includes(unit+" 1 — "+instruction+"\n"+unit+" 2 — Relis le sommaire."));
  assert.equal(sent.length,2, "the user reviews instructions before sending");
  await input.press("Control+Enter");
  await page.waitForFunction(()=>document.querySelectorAll(".turn-bird").length===3 &&
    !document.querySelector('.turn-bird[aria-busy="true"]'));
  const source = sent[2].made.find(f=>f.content === v1.data);
  assert.ok(source && request.includes(source.name), "the request must name the exact file selected");
  await page.locator("#btn-deliverables").click();
  await page.locator('#deliverables [data-deliv="open"]').last().click();
  assert.equal(await editor.locator("textarea").inputValue(), "", "a sent request does not reappear");
  await page.keyboard.press("Escape");
  assert.deepEqual(errors,[]);
  console.log(lang, width, v1.name, "OK");
  await page.close();
}

(async()=>{
  const browser = await chromium.launch();
  try {
    for (const width of [360,1280]) for (const slides of [false,true]) await check(browser,width,slides);
  } finally { await browser.close(); }
})();
