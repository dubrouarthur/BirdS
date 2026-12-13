// Exercise old chat deliveries through the actual SSE reader and Excel engine.
// Only the two assistant answers and the historic saved "active sheet" flag are simulated.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9716/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const data = fs.readFileSync(path.resolve(__dirname, "../fixtures/data/classeur_ventes.xlsx"), "base64");

async function exercise(browser, mobile) {
  const lang = mobile ? "en" : "fr";
  const page = await browser.newPage({ viewport: mobile ? {width:390,height:844} : {width:1440,height:900},
    isMobile:mobile, hasTouch:mobile, colorScheme:mobile ? "dark" : "light", serviceWorkers:"block" });
  const name = mobile ? "Sales-v2.xlsx" : "Ventes-v2.xlsx";
  const reason = mobile ? "The change history is incomplete. Please attach the latest version."
    : "L’historique est incomplet. Joignez la dernière version pour reprendre la modification.";
  const content = mobile ? "I could not edit population.xlsx. " + reason + " The sales are in a separate workbook."
    : "Je n’ai pas pu modifier population.xlsx. " + reason + " Les ventes sont dans un classeur distinct.";
  const title = mobile ? "Monthly sales" : "Suivi mensuel des ventes";
  const widgets = [
    {id:"refused", type:"workbook", lang, name:"population.xlsx", version:2, text_note:"refused", error:reason, next:[]},
    {id:"report", type:"workbook", lang, name, made:{file:name,title}, stats:{sheets:2}, sheets:[{name:"Ventes"}]},
  ];
  const canvas = {aid:"sheet1", version:1, open:true, kind:"sheet", files:[name],
    doc:{kind:"sheet", title:"Tableau", sheet:{columns:["Article","Prix"], rows:[["Alpha","20"]]}}};
  const sent = [], errors = [];
  page.setDefaultTimeout(15000);
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed:true}));
    // Catch even a short flash before the lazy workbook opens.
    window.legacyShown = false;
    new MutationObserver(() => {
      if (document.querySelector(".cv-card-sheet,.cv-fx")) window.legacyShown = true;
    }).observe(document, {childList:true, subtree:true});
  }, lang);
  await page.route("**/*", route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== root.origin) return route.abort();
    if (url.pathname !== "/api/chat") return route.continue();
    sent.push(request.postDataJSON());
    const answer = sent.length === 1 ? {content, widgets, canvas, files:[{name,data}]} : {content:"179"};
    const frames = [{type:"answer", stop_reason:"answer", ...answer}, {type:"final"}, {type:"done"}];
    return route.fulfill({ contentType:"text/event-stream",
      body:frames.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  const send = async text => {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
  };
  const check = async step => {
    await page.locator("#conversation:not(.is-busy) .turn-bird .md").filter({hasText:content}).waitFor();
    await page.locator(".wb-card .wb-name").filter({hasText:title}).waitFor();
    assert.equal(await page.locator(".wb-card").count(), 1);
    assert.equal(await page.locator(".wb-error").count(), 0);
    assert.equal(await page.locator(".wb-card .wb-open").count(), 1);
    assert.equal(await page.locator(".wb-card .wb-dl").count(), 1);
    assert.equal(await page.locator(".cv-card-sheet,.cv-fx,.file-card[data-file='" + name + "']").count(), 0);
    assert.equal(await page.evaluate(() => window.legacyShown), false);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (process.env.SHOTS) await page.screenshot({ animations:"disabled",
      path:path.join(process.env.SHOTS, lang + "-" + step + ".png") });
  };
  await page.goto(root.href, {waitUntil:"domcontentloaded"});
  await page.locator("#starters .starter").first().waitFor();
  await send(mobile ? "Update my Excel workbook." : "Mets à jour mon classeur Excel.");
  if (!mobile) await page.locator("#wbc-4-4").waitFor();
  await check("answer");
  await page.waitForFunction(() => {
    const saved = JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current")));
    return saved?.turns.at(-1)?.status === "done" && saved.canvas?.list?.sheet1;
  });
  await page.addInitScript(() => {
    const key = "bird.conv." + localStorage.getItem("bird.current");
    const saved = JSON.parse(localStorage.getItem(key));
    saved.canvas.active = "sheet1";
    localStorage.setItem(key, JSON.stringify(saved));
  });
  await page.reload({waitUntil:"networkidle"});
  await check("reload");
  const cell = page.locator("#wbc-4-4");
  if (!await cell.isVisible()) await page.locator(".wb-card .wb-open").click();
  await cell.click();
  await page.locator(".wb-fbar").fill("179");
  await page.locator(".wb-fbar").press("Enter");
  await page.waitForFunction(() => document.querySelector("#wbc-4-4")?.textContent === "179");
  assert.equal(await page.locator(".wb-viewer").count(), 1);
  await page.locator(".wb-close").click();
  await page.locator(".wb-viewer").waitFor({state:"detached"});
  const next = page.waitForRequest(r => r.url().endsWith("/api/chat"));
  await send(mobile ? "What is in D4 now?" : "Quelle est la nouvelle valeur de D4 ?");
  const body = (await next).postDataJSON();
  assert.ok(!body.canvas && !body.made?.length);
  assert.equal(body.attachments.length, 1);
  assert.equal(body.attachments[0].name, name);
  assert.ok(body.attachments[0].content === data);
  assert.equal(body.attachments[0].patches.length, 1);
  assert.equal(await page.evaluate(() => window.legacyShown), false);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, "one native workbook, visible refusal, legacy sheet suppressed, manual change carried to next turn");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const mobile of [false,true]) await exercise(browser,mobile); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
