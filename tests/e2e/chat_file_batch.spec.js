// A scripted chat stream, with real files from the local demo's /api/tool.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9411/";
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(base).hostname));
const shots = process.env.SHOTS;

function intercept(lang) {
  if (location.protocol === "about:") return;
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(input, location.href);
    if (url.pathname === "/api/chat") {
      localStorage.setItem("posts", Number(localStorage.getItem("posts")) + 1);
      const stream = window.events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("");
      return new Response(stream, {headers: {"content-type":"text/event-stream"}});
    }
    if (url.pathname === "/api/tool") {
      window.calls.push(JSON.parse(init.body));
      await new Promise(resolve => { window.finish = resolve; });
    }
    return real(input, init);
  };
}

async function check(browser, lang, width, colorScheme) {
  const fr = lang === "fr", mobile = width < 600;
  const context = await browser.newContext({viewport:{width, height:820}, colorScheme, isMobile:mobile, hasTouch:mobile});
  await context.addInitScript(intercept, lang);
  const p = await context.newPage(), errors = [];
  p.setDefaultTimeout(15000);
  p.on("pageerror", e => errors.push(e.message));
  const health = p.waitForResponse(r => r.url().includes("/api/health"));
  await p.goto(base);
  await health;
  const word = title => ({tool:"make_document", arguments:{title, sections:[
    {heading:fr ? "Suivi" : "Review", content:fr ? "Le planning a été validé sur place." : "The schedule was approved on site."},
  ]}});
  const paris = word(fr ? "Paris · Rapport de visite" : "Paris site report");
  const lyon = word(fr ? "Lyon · Rapport de visite" : "Lyon site report");
  const costs = {tool:"make_sheet", arguments:{title:"Budget", columns:["Site", "EUR"], rows:[["Paris",120],["Lyon",80]]}};
  async function make(body) {
    const response = await context.request.post(new URL("/api/tool", base).href,
      {data:{...body,lang}, headers:{origin:new URL(base).origin}});
    const result = await response.json();
    assert.ok(result.ok && result.files[0].data, JSON.stringify(result).slice(0,180));
    return result.files[0];
  }
  const good = [await make(lyon),await make(costs)];
  const step = (index, body, status) => ({type:"step", index, ...body, status});
  const events = [
    step(0, paris, "error"), step(1, lyon, "done"),
    step(2, {...costs, arguments:{...costs.arguments,title:"  BUDGET "}}, "error"), step(3, costs, "done"),
    {type:"plan", final:true, partial:true, missing:["document"], items:[
      {kind:"document",label:"document",status:"failed"},
      {kind:"sheet",label:fr ? "tableur" : "spreadsheet",status:"done"},
    ]},
    {type:"answer",content:fr ? "Le rapport de Lyon et le budget sont prêts." : "The Lyon report and budget are ready.", files:good},
    {type:"done"},
  ];
  await p.evaluate(events => { window.events = events; window.calls = []; }, events);
  await p.fill("#composer-input", fr ? "Prépare les deux rapports de visite et le budget." : "Prepare both site reports and the budget.");
  await p.press("#composer-input", "Control+Enter");
  await p.waitForSelector("#conversation:not(.is-busy) .file-card");
  const retry = p.locator("[data-retry]");
  assert.equal(await p.locator(".tplan-partial").count(),1);
  assert.equal(await p.locator(".tplan-missing").count(),0,"only one alert for the same missing file");
  assert.doesNotMatch(await p.locator(".file-card").first().innerText(), /1 sections/);
  assert.equal(await retry.count(), 1, "an unrelated delivery cannot hide the missing Word file");
  const notice = p.locator(".turn-bird .notice").filter({has:retry});
  assert.match(await notice.innerText(), /Paris/);
  assert.doesNotMatch(await notice.innerText(), /Lyon|Budget/);
  assert.ok(await notice.evaluate(n => n.scrollWidth <= n.clientWidth));
  if (shots) await p.screenshot({path:path.join(shots,lang+width+"-partial.png")});
  await p.evaluate(() => document.querySelectorAll(".turn-bird details").forEach(d => d.open = true));
  assert.equal(await p.locator('[data-retry-step="2"]').count(), 0, "the budget was already repaired");
  if (mobile) await retry.tap(); else await retry.press("Enter");
  await p.waitForFunction(() => !!window.finish);
  await p.evaluate(() => {
    document.querySelector("[data-retry]")?.click();
    document.querySelector('[data-retry-step="0"]')?.click();
  });
  assert.deepEqual(await p.evaluate(() => window.calls), [{...paris,lang}]);
  await p.evaluate(() => window.finish());
  await p.locator(".file-card [data-recovered]").waitFor();
  await p.reload();
  const recovered = p.locator(".file-card").filter({has:p.locator("[data-recovered]")});
  await recovered.waitFor();
  assert.equal(await p.locator(".file-card").count(), 3);
  assert.equal(await p.locator(".tplan-partial").count(),0,"retry also reconciles the matching plan item");
  assert.equal(await p.locator(".tplan-item.is-done").count(),2);
  assert.equal(await retry.count(), 0);
  assert.match(await recovered.innerText(), /Paris/i);
  const files = await p.evaluate(() => JSON.parse(localStorage.getItem("bird.conv."+localStorage.getItem("bird.current"))).turns.at(-1).files);
  assert.deepEqual(files.slice(0,2).map(f => f.data), good.map(f => f.data));
  assert.equal(new Set(files.map(f => f.name)).size, 3);
  assert.equal(await p.evaluate(() => localStorage.getItem("posts")), "1");
  if (shots) {
    await recovered.evaluate(card => card.scrollIntoView({block:"center"}));
    await p.screenshot({path:path.join(shots,lang+width+"-complete.png")});
    for (const f of files) await fs.writeFile(path.join(shots,lang+width+"-"+path.basename(f.name)),Buffer.from(f.data,"base64"));
  }
  // A declined retry cannot be offered via the timeline. The long title belongs to a different file.
  const long = word("B".repeat(135));
  const other = [
    step(0, costs, "error"), step(1, costs, "denied"), step(2, long, "error"), step(3, long, "error"),
    {type:"answer",content:fr ? "Il reste un rapport à créer." : "One report is still missing."}, {type:"done"},
  ];
  await p.evaluate(events => { window.events = events; window.calls = []; }, other);
  await p.fill("#composer-input", fr ? "Prépare un autre rapport." : "Prepare another report.");
  await p.press("#composer-input","Control+Enter");
  await p.waitForSelector("#conversation:not(.is-busy) [data-retry]");
  assert.equal(await retry.count(),1);
  assert.match(await retry.getAttribute("aria-label"),/B{135}/);
  assert.ok(await notice.evaluate(n => n.scrollWidth <= n.clientWidth));
  await p.evaluate(() => document.querySelectorAll(".turn-bird details").forEach(d => d.open = true));
  assert.equal(await p.locator('[data-retry-step="0"],[data-retry-step="2"]').count(),0);
  assert.deepEqual(await p.evaluate(() => window.calls), []);
  // A newer empty draft supersedes the broken arguments. Fixing a different
  // report must not tick the whole document group as delivered.
  const draft = [
    step(0, {...paris, arguments:{title:paris.arguments.title}}, "error"),
    {...step(1, {tool:"make_document", arguments:{title:paris.arguments.title, sections:[]}}, "empty"),
      summary:fr ? "Brouillon Word sans contenu écarté" : "Word draft with no content set aside"},
    step(2, lyon, "error"), step(3, costs, "done"),
    {type:"plan",final:true,partial:true,missing:["document"],items:[
      {kind:"document",label:"document",status:"failed"},
      {kind:"sheet",label:fr ? "tableur" : "spreadsheet",status:"done"},
    ]},
    {type:"answer",content:fr ? "Seul le budget est prêt." : "Only the budget is ready.",files:[good[1]]}, {type:"done"},
  ];
  await p.evaluate(events => { window.events = events; window.calls = []; window.finish = null; }, draft);
  await p.fill("#composer-input", fr ? "Reprends les deux rapports et le budget." : "Revise both reports and the budget.");
  await p.press("#composer-input","Control+Enter");
  const last = p.locator("#conversation:not(.is-busy) .turn-bird").last();
  await last.locator(".tplan-partial").waitFor();
  const repair = last.locator("[data-retry]");
  assert.equal(await repair.count(), 1, "do not replay an obsolete draft");
  assert.match(await last.locator(".tplan-missing").innerText(), /Paris/);
  assert.match(await repair.getAttribute("aria-label"), /Lyon/);
  if (mobile) await repair.tap(); else await repair.press("Enter");
  await p.waitForFunction(() => !!window.finish);
  assert.deepEqual(await p.evaluate(() => window.calls), [{...lyon, lang}]);
  await p.evaluate(() => window.finish());
  await last.locator(".file-card [data-recovered]").waitFor();
  await p.reload();
  await last.locator(".file-card [data-recovered]").waitFor();
  assert.equal(await last.locator(".tplan-partial").count(),1,"the Paris report is still missing");
  assert.match(await last.locator(".tplan-missing").innerText(), /Paris/);
  assert.ok(await last.locator(".tplan-missing").evaluate(n => n.scrollWidth <= n.clientWidth));
  assert.equal(await last.locator(".file-card").count(),2);
  assert.equal(await last.locator("[data-retry], [data-retry-step]").count(),0);
  const toggle = last.locator(".tplan-partial > summary");
  // Let Chromium restore the scroll position after reload before tapping the summary.
  await toggle.scrollIntoViewIfNeeded();
  const initial = await toggle.evaluate(t => t.parentElement.open);
  for (const open of [!initial, initial]) {
    if (mobile) await toggle.tap(); else await toggle.press("Enter");
    await last.locator(open ? ".tplan-partial[open]" : ".tplan-partial:not([open])").waitFor();
  }
  assert.match(await last.locator(".tplan-missing").innerText(), fr ? /reste à compléter/ : /still needs content/);
  if (shots) {
    await last.locator(".tplan-partial").evaluate(plan => plan.scrollIntoView({block:"start", behavior:"instant"}));
    await p.waitForFunction(() => {
      const rect = Array.from(document.querySelectorAll(".tplan-missing")).at(-1)?.getBoundingClientRect();
      return rect?.top >= 0 && rect.bottom <= document.querySelector("#composer-input").getBoundingClientRect().top;
    });
    await p.screenshot({path:path.join(shots,lang+width+"-draft.png")});
  }
  assert.deepEqual(errors, []);
  console.log(lang,width,colorScheme,"two Word files, one workbook, one targeted retry, reload intact");
  await context.close();
}

// A user can switch to a new answer while the old answer's file is being rebuilt.
async function inactiveVersion(browser, lang, width) {
  const mobile = width < 600, fr = lang === "fr";
  const p = await browser.newPage({viewport:{width,height:800},hasTouch:mobile,isMobile:mobile,
    colorScheme:fr ? "light" : "dark"});
  await p.addInitScript(intercept, lang);
  const errors = [], press = node => mobile ? node.tap() : node.press("Enter");
  p.on("pageerror", e => errors.push(e.message));
  p.setDefaultTimeout(10000);
  await p.goto(base);
  await p.waitForSelector("#starters .starter");
  const body = {tool:"make_document", arguments:{title:"Orion", sections:[
    {heading:fr ? "Suivi" : "Review", content:fr ? "Livraison lundi." : "Delivery on Monday."},
  ]}};
  const setReply = (content,steps=[]) => p.evaluate(({content,steps}) => {
    window.calls ??= [];
    window.events = [...steps,{type:"answer",content},{type:"done"}];
  },{content,steps});
  await setReply(fr ? "Le rapport reste à créer." : "The report is still missing.",
    [{...body,type:"step",index:0,status:"error"}]);
  await p.fill("#composer-input",fr ? "Crée le rapport Orion." : "Create the Orion report.");
  await p.press("#composer-input","Control+Enter");
  const turn = p.locator(".turn-bird").last();
  await press(turn.locator("[data-retry]"));
  await p.waitForFunction(() => !!window.finish);
  const revised = fr ? "La livraison est prévue lundi." : "Delivery is due on Monday.";
  await setReply(revised);
  await press(turn.locator('[data-act="regenerate"]'));
  await turn.locator('.cx-pager[data-versions="2/2"]').waitFor();
  await turn.getByText(revised,{exact:true}).waitFor();
  const result = p.waitForResponse(r => new URL(r.url()).pathname === "/api/tool");
  await p.evaluate(() => window.finish());
  assert.equal((await result).status(),200);
  await p.waitForFunction(() => {
    const answer = JSON.parse(localStorage.getItem("bird.conv."+localStorage.getItem("bird.current"))).turns.at(-1);
    return answer.alts?.list[0][0]?.files?.[0]?.recoveredByRetry;
  });
  assert.deepEqual(await p.evaluate(() => window.calls),[{...body,lang}]);
  assert.equal(await turn.locator(".file-card").count(),0);
  await p.reload();
  await press(turn.locator('[data-act="ver-prev"]'));
  const card = turn.locator(".file-card").filter({has:p.locator("[data-recovered]")});
  await card.waitFor();
  assert.match(await card.innerText(),/Orion/i);
  assert.equal(await turn.locator("[data-retry]").count(),0);
  if (shots) {
    await card.scrollIntoViewIfNeeded();
    await p.screenshot({path:path.join(shots,lang+width+"-version.png")});
  }
  await press(turn.locator('[data-act="ver-next"]'));
  await turn.getByText(revised,{exact:true}).waitFor();
  assert.equal(await turn.locator(".file-card").count(),0);
  assert.equal(await p.evaluate(()=>localStorage.getItem("posts")),"2");
  assert.deepEqual(errors,[]);
  await p.close();
  console.log(lang,width,"file retained in the original answer only, reload OK");
}

(async () => {
  const browser = await chromium.launch();
  try {
    await inactiveVersion(browser, "fr", 360);
    await inactiveVersion(browser, "en", 1280);
    await check(browser, "fr", 360, "light");
    await check(browser, "en", 1280, "dark");
    await check(browser, "en", 320, "dark");
    await check(browser, "fr", 1280, "light");
  } finally { await browser.close(); }
})().catch(e => {console.error(e);process.exitCode=1;});
