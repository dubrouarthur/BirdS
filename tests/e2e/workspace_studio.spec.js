// Real local account_server.py, fake identity, in-memory stores. Two extra cases simulate the legacy shell.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const { backToChat, navTo, settingsSection } = require("./nav-ui");
const base = new URL(process.env.BIRD_URL);
assert.equal(base.hostname, "127.0.0.1");

const seed = {
  v:1, agents:[{ id:"agent-0001", name:"Notes", instructions:"List deadlines.", color:"cobalt", reflexion:"auto",
    tools:[], starters:[], description:"", version:7, skills:["skill-0001"],
    versions:[{note:"private-history"}], knowledge:[{id:"local",name:"private-source"}],
    mcp:[{server:"server-0001",tools:["private-tool"]}] }],
  skills:[{id:"skill-0001",name:"agenda",description:"Plan a meeting",license:"MIT",body:"List the agenda."},
    {id:"skill-0002",name:"unused",description:"Other",body:"private-skill"}],
  servers:[{id:"server-0001",label:"Private",url:"https://private-mcp.invalid/endpoint",
    auth:{kind:"bearer",sealed:"private-sealed"},token_sealed:"private-token",tools:[]}],
};
const choice = act => '[data-act="ws-' + act + '"]';
const sync = page => page.evaluate(async () => {
  const {store} = await import(new URL("core.js", document.querySelector('script[src*="/app.js"]').src));
  return JSON.parse(store.get("bird.sync") || "{}");
});
const library = page => page.evaluate(() => fetch("/api/studio/library").then(r => r.json()));

async function run(browser,lang,width,colorScheme,mode,legacy=false) {
  const mobile = width < 600, guest = mode === "retry" || mode === "skip", combined = legacy && guest;
  const page = await browser.newPage({locale:lang,viewport:{width,height:mobile ? 735 : 900},colorScheme,
    isMobile:mobile, hasTouch:mobile,serviceWorkers:"block"});
  page.setDefaultTimeout(12000);
  const errors = [], writes = [], chatWrites = [];
  page.on("request", req => {
    if (req.method() !== "GET" && new URL(req.url()).pathname.startsWith("/api/workspace/convs"))
      chatWrites.push(req.postData());
  });
  const local = structuredClone(seed);
  if (mode === "conflict") local.agents.unshift({...seed.agents[0],id:"agent-0002",name:"A".repeat(60)});
  if (mode === "only") local.agents[0].name = "Z".repeat(60);
  const act = selector => mobile ? page.tap(selector) : page.click(selector);
  const shot = async label => {
    if (process.env.SHOTS) await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,[legacy?"legacy":"hosted",mode,label,lang,width,colorScheme].join("-")+".png")});
    assert.ok(await page.evaluate(() => [document.documentElement, document.getElementById("ws-consent")].every(el =>
      !el || el.scrollWidth <= el.clientWidth + 1)));
  };
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", r => {
    const u = new URL(r.request().url());
    if (u.origin === base.origin || ["data:","blob:"].includes(u.protocol)) return r.continue();
    errors.push("external request");
    return r.abort();
  });
  if (legacy) await page.route(base.href, async route => {
    // Older clients offered joint chat and Studio adoption. Keep this branch
    // separate from the real account page, which never adopts guest chats.
    const response = await route.fetch();
    const body = (await response.text()).replace("<html data-account-history ", "<html ");
    await route.fulfill({response,body});
  });
  await page.route("**/api/studio/**", async r => {
    const req = r.request();
    if (req.method() === "GET") return r.continue();
    writes.push({url:new URL(req.url()).pathname, body:req.postDataJSON()});
    if (mode === "retry") {
      if (writes.length === 1) return r.fulfill({status:503,json:{}});
      if (writes.length === 2) return r.fulfill({json:{ok:true, agents:["agent-0001"], skills:[]}});
      if (writes.length === 3) {
        const success = await r.fetch();
        assert.equal(success.status(),200);
        return r.abort(); // server committed, device missed the response
      }
    }
    return r.continue();
  });
  await page.addInitScript(({seed,lang,seedStale}) => {
    if (sessionStorage.seeded) return;
    sessionStorage.seeded = "1";
    localStorage["bird.prefs"] = JSON.stringify({lang,welcomed:true});
    localStorage["bird.studio.v1"] = JSON.stringify(seed);
    if (seedStale) {
      const old = {id:"cold1",title:"Budget",created:1,updated:Date.now()-360000,n:2,att:""};
      localStorage["bird.convs"] = JSON.stringify([old]);
      localStorage["bird.conv.cold1"] = JSON.stringify({...old,attachments:[],turns:[
        {role:"user",id:"u1",content:"Budget"},{role:"assistant",id:"a1",mode:"server",status:"done",
          answer:{content:"Done",sources:[]},steps:[],files:[]}]});
    }
  },{seed:local,lang,seedStale:guest && !legacy});
  await page.goto(base.href);
  await page.waitForSelector("#composer-input");
  assert.equal(await page.locator("html[data-account-history]").count(),legacy ? 0 : 1);
  if (guest) {
    assert.doesNotMatch(await page.locator("#conv-list").innerText(), /Budget/);
    await page.fill("#composer-input", "Agenda local");
    await act("#btn-send");
    await page.locator("#conversation:not(.is-busy) .turn-bird .md").first().waitFor();
  }
  if (mobile) await act("#btn-menu");
  await navTo(page,"#nav-account");
  await page.fill("#acct-email-panel","studio-"+(legacy?"legacy-":"")+mode+"-"+width+"@example.org");
  await act("#account-panel .acct-go");
  await page.fill("#acct-code-panel","123456");
  const dialog = page.locator("#ws-consent[open]");
  await dialog.waitFor();
  if (mode === "cancel") {
    await page.route("**/api/workspace/consent", r => r.fulfill({status:503,json:{}}),{times:1});
    await act(choice("sync-yes"));
    await dialog.locator('[role="alert"]').waitFor();
    assert.equal(await dialog.locator(".ws-chosen-yes").count(),0);
    await shot("consent");
    // Let the first pull finish while the answer to the second question is in flight.
    let release;
    const gate = new Promise(resolve => {release = resolve;});
    await page.route("**/api/workspace/prefs", async r => {
      if (r.request().method() === "GET") await gate;
      await r.continue();
    });
    await page.route("**/api/workspace/consent",async r => {
      if (r.request().postDataJSON().memory === false) {
        const prefs = page.waitForResponse(res => res.url().endsWith("/api/workspace/prefs") && res.request().method()==="GET");
        release();
        await prefs;
        await page.waitForTimeout(200);
      }
      await r.continue();
    });
  }
  await act(choice("sync-yes"));
  await dialog.locator(".ws-chosen-yes").waitFor();
  await act(choice("memory-no"));
  if (!legacy) {
    await act(choice("done"));
    await dialog.waitFor({state:"hidden"});
    assert.equal(writes.length,0);
    assert.deepEqual(chatWrites,[]);
    if (mobile) await act("#btn-menu");
    await navTo(page,"#nav-settings");
    await settingsSection(page,"#ws-sync");
    await act("#ws-studio-import");
    assert.equal(await page.locator("#ws-studio-add").count(),0);
  }
  await page.waitForSelector(choice("adopt"));
  await shot("offer");
  assert.equal(writes.length,0);
  const pick = page.locator("#ws-studio-add");
  if (mode === "conflict") {
    await dialog.locator(".ws-more summary").press("Enter");
    assert.equal(await dialog.locator(".ws-examples li").count(),2);
    const remote = await page.request.put(new URL("/api/studio/agents/agent-0001",base).href,{
      headers:{Origin:base.origin},data:{agent:{id:"agent-0001",name:"Notes",instructions:"Newer account edit."},expected_version:0}});
    assert.equal(remote.status(),200);
    const refused = page.waitForResponse(r=>r.url().endsWith("/api/studio/import"));
    await dialog.locator(choice("adopt")).press("Enter");
    assert.equal((await refused).status(),409);
    await dialog.getByRole("alert").waitFor();
    assert.match(await dialog.getByRole("alert").innerText(),/Nothing was overwritten/);
    assert.equal(writes.length,1);
    assert.ok(!(await sync(page)).studioMoved);
    const account = await library(page);
    assert.deepEqual(account.agents.map(a=>a.instructions),["Newer account edit."]);
    assert.deepEqual(account.skills,[]);
    assert.equal(await dialog.locator(choice("adopt")).count(),0);
    await shot("conflict");
    await dialog.getByRole("button",{name:"Open Studio"}).press("Enter");
    await page.waitForSelector('[data-agent="agent-0001"] .sd-card-link');
    assert.equal(writes.length,1);
  } else if (mode === "skip") {
    if (combined) assert.equal(await pick.isChecked(),false);
    await act(choice(combined ? "adopt" : "keep"));
    await dialog.waitFor({state:"hidden"});
    assert.equal(writes.length,0);
    assert.equal((await library(page)).agents.length,0);
  } else if (mode === "cancel") {
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
    assert.equal(writes.length,0);
    await page.waitForSelector("#ws-studio-import:focus");
    await backToChat(page);
    await page.reload();
    await page.waitForSelector("#composer-input");
    if (mobile) await act("#btn-menu");
    await navTo(page,"#nav-settings");
    await settingsSection(page,"#ws-sync");
    await act("#ws-studio-import");
    await dialog.waitFor();
    await act(choice("keep"));
    await page.waitForSelector("#ws-studio-import:focus");
    assert.equal(writes.length,0);
  } else {
    if (combined) {
      assert.equal(await pick.isChecked(),false);
      if (mobile) await act("#ws-studio-add");
      else await pick.press("Space");
    }
    if (mode === "retry") {
      for (let i=1;i<=3;i++) {
        const sent = page.waitForRequest(r=>r.url().includes("/api/studio/") && r.method()!=="GET");
        await act(choice("adopt"));
        await sent;
        await page.waitForFunction(() => !document.querySelector("#ws-consent[open]") ||
          !!document.querySelector('#ws-consent [role="alert"]:not([hidden])'));
        const status = await sync(page);
        assert.ok(!status.studioMoved,"a failed import must remain retryable");
        assert.equal(writes.length,i);
        assert.equal(writes[0].url,"/api/studio/import");
        assert.doesNotMatch(JSON.stringify(writes),/private-|server-0001|skill-0002/i);
        assert.equal(await dialog.isVisible(),true);
        if (combined) assert.equal(await pick.isChecked(),true);
        if (i===1) await shot("retry");
      }
    }
    await act(choice("adopt"));
    await dialog.waitFor({state:"hidden"});
    assert.equal((await sync(page)).studioMoved,true);
    const got = await library(page);
    assert.deepEqual(got.agents.map(a=>[a.id,a.version]),[["agent-0001",1]]);
    assert.deepEqual(got.agents[0].mcp,[]);
    assert.deepEqual(got.agents[0].knowledge,[]);
    assert.deepEqual(got.skills.map(s=>s.id),["skill-0001"]);
    assert.deepEqual(got.servers,[]);
    assert.equal(got.skills[0].license,"MIT");
    assert.equal(writes.length,mode === "retry" ? 4 : 1);
    assert.doesNotMatch(JSON.stringify(writes),/private-|server-0001|skill-0002/i);
    if (!legacy) await backToChat(page);
    await page.reload();
    await page.waitForSelector("#composer-input");
    if (mobile) await act("#btn-menu");
    await act("#nav-studio");
    await page.waitForSelector('[data-agent="agent-0001"] .sd-card-link');
    assert.equal(await dialog.count(),0);
  }
  assert.equal(await page.evaluate(()=>JSON.parse(localStorage["bird.studio.v1"]).agents[0].version),7);
  if (!legacy) {
    assert.equal(await page.evaluate(() => localStorage.getItem("bird.sync")), null);
    assert.deepEqual(chatWrites,[]);
    assert.doesNotMatch(JSON.stringify(writes),/Budget|Agenda local/);
  }
  assert.doesNotMatch(await page.locator("#conv-list").innerText(), /Budget/);
  assert.deepEqual(errors,[]);
  console.log("Studio import",legacy?"legacy":"hosted",mode,lang,width,colorScheme,"OK");
  await page.close();
}
(async()=>{
  const browser = await chromium.launch();
  try {
    for (const args of [["fr",360,"light","retry"],["en",1280,"dark","retry"],["en",320,"dark","only"],
      ["fr",1280,"light","skip"],["fr",390,"dark","cancel"],["en",360,"light","conflict"],
      ["en",1280,"dark","retry",true],["fr",360,"light","skip",true]]) await run(browser,...args);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
