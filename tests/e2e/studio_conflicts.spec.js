// Real browser storage and Studio UI. The account API is simulated and local only.
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9477/");
assert.ok(["localhost","127.0.0.1","[::1]"].includes(base.hostname));

async function run(browser, lang, width, colorScheme, account) {
  const fr = lang === "fr", mobile = width < 600;
  const page = await browser.newPage({locale:lang, viewport:{width,height:mobile ? 780 : 920},
    isMobile:mobile, hasTouch:mobile, colorScheme, serviceWorkers:"block"});
  page.setDefaultTimeout(10000);
  const errors = [], writes = [];
  page.on("pageerror", e => errors.push(e.message));
  const act = s => mobile ? page.tap(s) : page.click(s);
  const shot = async label => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (process.env.SHOTS) await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,
      [label,lang,width,colorScheme].join("-")+".png")});
  };
  const original = {id:"agent-0001", name:fr ? "Compte rendu" : "Meeting notes",
    instructions:fr ? "Résume la réunion." : "Summarize the meeting.", version:1,
    tools:[], skills:[], starters:[], mcp:[], knowledge:[], description:"", reflexion:"auto", color:"cobalt"};
  const local = fr ? "Indique les échéances." : "Include deadlines.";
  const remote = fr ? "Indique les décisions." : "List decisions.";
  let saved = original;
  await page.addInitScript(({original,lang,account}) => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang, welcomed:true}));
    if (!account && !localStorage["bird.studio.v1"])
      localStorage.setItem("bird.studio.v1",JSON.stringify({v:1, agents:[original], skills:[], servers:[]}));
  },{original,lang,account});
  await page.route("**/*", r => {
    const url = new URL(r.request().url());
    if (url.origin === base.origin || ["data:","blob:"].includes(url.protocol)) return r.continue();
    errors.push("external request");
    return r.abort();
  });
  if (account) {
    await page.route("**/api/studio?library=1", async r => {
      const info = await (await r.fetch()).json();
      await r.fulfill({json:{...info, storage:"account", library:{agents:saved ? [saved] : [], skills:[], servers:[]}}});
    });
    await page.route("**/api/studio/agents/agent-0001", r => {
      const body = r.request().postDataJSON();
      writes.push(body);
      if (body.expected_version !== (saved?.version || 0))
        return r.fulfill({status:409, json:{detail:{code:"version_conflict", version:saved?.version || 0}}});
      saved = {...body.agent, version:body.expected_version + 1};
      return r.fulfill({json:{agent:body.agent,version:saved.version}});
    });
  }
  await page.goto(base.href);
  await page.waitForSelector("#composer-input");
  if (mobile) await act("#btn-menu");
  await act("#nav-studio");
  const open = '[data-agent="agent-0001"] .sd-card-link';
  await act(open);
  await page.fill("#sd-instructions", local);
  saved = {...original, version:2, instructions:remote};
  // A second tab writes after the editor opened, before this one saves.
  if (!account) await page.evaluate(saved => {
    const lib = JSON.parse(localStorage["bird.studio.v1"]);
    lib.agents = [saved, {...saved, id:"agent-0002", name:"Annex"}];
    localStorage.setItem("bird.studio.v1", JSON.stringify(lib));
  }, saved);
  await page.press("#sd-instructions","Control+s");
  await page.waitForSelector("#sd-stale-diff");
  await shot("conflict");
  await act(".sd-back");
  await act(open);
  assert.equal(await page.inputValue("#sd-instructions"),local);
  assert.ok(await page.isVisible("#sd-stale-diff"),"reopening a draft must not silently accept another version");
  await act("#sd-stale-diff");
  const comparison = page.locator("dialog[open]");
  await comparison.waitFor();
  const shown = await comparison.innerText();
  assert.ok(shown.includes(local) && shown.includes(remote), "both versions must be readable before choosing");
  await shot("compare");
  await page.keyboard.press("Escape");
  await comparison.waitFor({state:"hidden"});
  await act("#sd-stale-mine");
  await page.locator("#sd-instructions").evaluate(e => {if (document.activeElement !== e) throw Error("lost focus");});
  await act("#sd-save");
  await page.waitForFunction(() => /v3\b/i.test(document.querySelector("#sd-status").innerText));
  if (account) {
    assert.deepEqual(writes.map(w => w.expected_version),[1,2]);
    assert.equal(saved.instructions,local);
    saved = null;
    await page.fill("#sd-instructions",local + " 2027");
    await act("#sd-save");
    await page.waitForSelector("#sd-stale-mine");
    assert.equal(await page.inputValue("#sd-instructions"),local + " 2027");
    assert.equal(await page.locator("#sd-stale-take").count(),0);
    assert.match(await page.innerText("#sd-banner"),fr ? /supprimé ailleurs/ : /deleted elsewhere/);
    await shot("removed");
    await act("#sd-stale-mine");
    assert.equal(saved,null);
    await act("#sd-save");
    await page.waitForFunction(() => /v1\b/i.test(document.querySelector("#sd-status").innerText));
    assert.deepEqual(writes.map(w => w.expected_version),[1,2,3,0]);
    assert.equal(saved.instructions,local + " 2027");
  } else {
    const lib = await page.evaluate(() => JSON.parse(localStorage["bird.studio.v1"]));
    assert.equal(lib.agents.find(a => a.id === original.id).instructions,local);
    assert.equal(lib.agents.find(a => a.id === "agent-0002").name,"Annex");
    // An undo during the ten-second window must not discard newly typed text.
    await page.evaluate(original => {
      const key = "bird.studio.v1.hist";
      const hist = JSON.parse(localStorage[key]);
      hist[original.id].unshift({version:1, at:Date.now()-5000, spec:original});
      localStorage.setItem(key,JSON.stringify(hist));
    },original);
    if (mobile) {
      await act("#sd-more");
      await act('.sd-pop-item[data-act="versions"]');
    } else await act("#sd-history");
    await act('[data-restore="1"]');
    await page.waitForFunction(text => document.querySelector("#sd-instructions").value === text, original.instructions);
    await page.fill("#sd-instructions",local+" 2028");
    await act('#toasts [data-scope="studio"] .toast-action');
    await page.waitForFunction(() => JSON.parse(localStorage["bird.studio.v1"]).agents.find(a => a.id === "agent-0001").version === 5);
    assert.equal(await page.inputValue("#sd-instructions"),local+" 2028","undo must keep later edits");
    await act(".sd-back");
    await act(open);
    assert.equal(await page.inputValue("#sd-instructions"),local+" 2028");
    assert.equal(await page.locator("#sd-stale-mine").count(),0);
  }
  assert.deepEqual(errors,[]);
  console.log(lang,width,colorScheme,account ? "account" : "browser","conflict, reopen, compare and explicit choice OK");
  await page.close();
}

async function concurrentTabs(browser) {
  const ctx = await browser.newContext({locale:"en", colorScheme:"light", serviceWorkers:"block"});
  ctx.setDefaultTimeout(10000);
  const errors = [], edits = ["List decisions.", "Include deadlines."];
  const card = '[data-agent="agent-0001"] .sd-card-link';
  const open = async page => {
    await page.goto(base.href);
    await page.click("#nav-studio");
    await page.click(card);
    await page.waitForSelector("#sd-instructions");
  };
  try {
    await ctx.route("**/*", r => new URL(r.request().url()).origin === base.origin ? r.continue() : r.abort());
    await ctx.addInitScript(() => {
      localStorage["bird.prefs"] = JSON.stringify({lang:"en",welcomed:true});
      localStorage["bird.studio.v1"] ||= JSON.stringify({v:1, skills:[], servers:[], agents:[
        {id:"agent-0001", name:"Meeting notes", version:1, instructions:"Summarize the meeting."}]});
    });
    const pages = await Promise.all([ctx.newPage(),ctx.newPage()]);
    for (const p of pages) p.on("pageerror", e => errors.push(e.message));
    await Promise.all(pages.map(open));
    await Promise.all(pages.map((p,i) => p.fill("#sd-instructions",edits[i])));
    // Hold the real browser lock until both Ctrl+S requests are queued against version 1.
    await pages[0].evaluate(() => new Promise(ready => {
      navigator.locks.request("bird.studio.v1", () => new Promise(release => {window.releaseWrites = release; ready(true);}));
    }));
    await Promise.all(pages.map(p => p.press("#sd-instructions","Control+s")));
    await pages[0].waitForFunction(async () => (await navigator.locks.query()).pending.filter(l => l.name === "bird.studio.v1").length === 2);
    await pages[0].evaluate(() => window.releaseWrites());
    await Promise.all(pages.map(p => p.waitForFunction(() => !document.querySelector("#sd-save").hasAttribute("data-busy"))));
    const saved = await pages[0].evaluate(() => JSON.parse(localStorage["bird.studio.v1"]).agents[0]);
    assert.equal(saved.version,2);
    const winner = edits.indexOf(saved.instructions);
    assert.ok(winner >= 0);
    const other = pages[1-winner];
    await other.waitForSelector("#sd-stale-diff");
    for (const p of [other, pages[winner]]) {
      await p.click(".sd-back");
      await p.waitForSelector(card);
    }
    await open(other);
    assert.equal(await other.inputValue("#sd-instructions"),edits[1-winner],"closing the published editor must preserve the other draft");
    assert.ok(await other.isVisible("#sd-stale-diff"));
    await other.click("#sd-stale-take");
    assert.equal(await other.inputValue("#sd-instructions"),saved.instructions);
    assert.equal(await other.locator("#sd-stale-diff").count(),0);
    assert.equal(await other.evaluate(() => document.activeElement.id),"sd-instructions");
    assert.equal(await other.evaluate(() => JSON.parse(localStorage["bird.studio.v1"]).agents[0].version),2);
    // Deterministically replay a stale renderer. Chromium can release a Web Lock
    // before the new value of localStorage reaches the second tab.
    const late = await other.evaluate(async () => {
      const L = await import("/static/studio-lib.js");
      L.loadQuick();
      const key = "bird.studio.v1", before = localStorage[key];
      const stale = JSON.parse(before);
      delete stale.revision;
      stale.agents[0].version = 1;
      const get = Storage.prototype.getItem;
      Storage.prototype.getItem = function (k) { return k === key ? JSON.stringify(stale) : get.call(this,k); };
      let error;
      try { await L.saveAgent({...stale.agents[0],instructions:"Out of date"},1); }
      catch (e) { error = e.code; }
      finally { Storage.prototype.getItem = get; }
      return [error,before === localStorage[key]];
    });
    assert.deepEqual(late, ["version_conflict",true]);
    assert.deepEqual(errors,[]);
    console.log("Studio concurrent tabs and draft recovery OK");
  } finally {await ctx.close();}
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const args of [["fr",360,"light",true],["en",1280,"dark",true],["en",320,"dark",false],["fr",1280,"light",false]])
      await run(browser,...args);
    await concurrentTabs(browser);
  } finally {await browser.close();}
})().catch(e => { console.error(e); process.exitCode=1; });
