// Local administration fixtures only. A stalled count query must not block a section or lose a draft.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const web = path.resolve(__dirname, "../../birds/web");

async function check(browser, lang, width) {
  const phone = width <= 480, fr = lang === "fr";
  const page = await browser.newPage({ viewport: {width, height:phone ? 790 : 910}, isMobile:phone, hasTouch:phone,
    colorScheme:fr ? "light" : "dark" });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const counts = {users:3280,new_7d:67,pro:143,active_7d:1353,active_today:457,beta:22,beta_pending:4,
    api:{available:true,beta:24,keys:41,pending:3},messages_unread:12,webinar:138};
  const rows = ["lucie","celine","farid","alex"].map((id,i)=>({
    id,email:id+"@example.org",created_at:"2026-11-18",last_day:"2026-12-14",
    tier:i===2?"pro":"free",today_m:3+i,today_a:i,beta:i===1,api:i===2,keys:1,
  }));
  let countCalls=0, release, users=0, badSession=phone, badRows=phone, badCounts=phone;
  const held = new Promise(resolve=>{ release=resolve; });
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  await page.route("**/*", async r => {
    const req=r.request(), url=new URL(req.url()), file=url.pathname;
    if (url.origin!=="http://127.0.0.1" || req.method() !== "GET") { errors.push(file); return r.abort(); }
    if(file==="/admin") return r.fulfill({path:path.join(web,"admin/index.html")});
    if(file.startsWith("/admin/assets/")) return r.fulfill({path:path.join(web,"admin",path.basename(file))});
    if(file==="/static/theme.js" || file.startsWith("/static/type/")) return r.fulfill({path:path.join(web,file)});
    if(file==="/api/admin/session") {
      if(badSession){ badSession=false; return r.fulfill({contentType:"text/html", body:"upstream unavailable"}); }
      return r.fulfill({json:{signed_in:true,doors:{code:true}}});
    }
    if(file==="/api/admin/overview"){
      if(badCounts){ badCounts=false; return r.fulfill({json:{counts:null}}); }
      countCalls++;
      if(countCalls===1) await held;
      if(countCalls===2) return r.fulfill({status:503,json:{detail:{code:"unavailable"}}});
      if(countCalls===4) return r.fulfill({status:401,json:{detail:{code:"admin_signed_out"}}});
      return r.fulfill({json:{counts:{...counts, messages_unread:countCalls===3?1:12}}});
    }
    if(file==="/api/admin/users") {
      if(badRows){ badRows=false; return r.fulfill({json:{rows:null}}); }
      users++;
      return r.fulfill({json:{rows,total:4,page:1,api:true}});
    }
    if(file==="/api/admin/messages") return r.fulfill({json:{available:true,rows:[],total:0,page:1}});
    return r.abort();
  });
  const locate=s=>page.locator(s);
  const press=s=>phone ? locate(s).tap() : locate(s).click();
  const shot=async label=>{
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, "overview-"+lang+"-"+width+"-"+label+".png")});
  };
  await page.goto("http://127.0.0.1/admin");
  if(phone) {
    await press("#main > .state-box button");
    await press("#panel .state-box button");
    await locate("#q-users").waitFor();
    assert.equal(await locate("#metrics").count(),0);
    await press("#overview-retry");
  }
  await locate("#q-users").waitFor();
  await locate("#overview-refresh[aria-disabled=true]").waitFor();
  release();
  await locate("#overview-contact").waitFor();
  assert.equal(await locate("#tab-requests .badge").textContent(),"7");
  assert.equal(await locate(".stat").count(),5);
  assert.equal(await locate("#overview .stat-value").first().innerText().then(s=>s.replace(/\D/g,"")),"3280");
  if(phone) assert.ok((await locate(".stats").boundingBox()).height<=64);
  await shot("home");
  assert.ok(await locate("#btn-sections").getAttribute("aria-label"));
  if(phone) {
    await press("#overview-details");
    await locate("#overview-details[aria-expanded=true]").waitFor();
    assert.ok(await locate("#metrics .stat-sub").first().isVisible());
    await shot("details");
    await press("#overview-details");
  }
  const query=page.waitForRequest(r=>r.url().includes("q=lucie"));
  await locate("#q-users").fill("lucie");
  await query;
  await locate("#panel:not([aria-busy]) #q-users").waitFor();
  if(phone) await press("#btn-sections");
  else await page.keyboard.press("Control+k");
  const field=locate(".sections input");
  await field.waitFor();
  assert.equal(await locate(".section-item").count(),13); // 12 sections + Incidents (18/12/2026)
  await shot("sections");
  await field.fill("----");
  await locate(".section-results [role=status]").waitFor();
  await field.fill(fr?"tarifs":"pricing");
  assert.equal(await locate(".section-item").count(),1);
  assert.equal(await locate(".section-item").getAttribute("id"),"section-subscriptions");
  await field.press("Escape");
  await locate(".sections").waitFor({state:"detached"});
  if(!phone) assert.equal(await page.evaluate(()=>document.activeElement.id),"q-users");
  assert.equal(await locate("#q-users").inputValue(),"lucie");
  await press("#overview-refresh");
  await locate("#overview-retry").waitFor();
  assert.equal(await locate(".stat").count(),5);
  await shot("offline");
  await press("#overview-retry");
  await locate("#overview-retry").waitFor({state:"detached"});
  assert.equal(await locate("#tab-contact .badge").textContent(),"1");
  assert.equal(await locate("#q-users").inputValue(),"lucie");
  assert.equal(users,2);
  await press("#overview-contact");
  await locate("#req-messages").waitFor();
  await press("#tab-users");
  await locate("#q-users").waitFor();
  assert.equal(await locate("#q-users").inputValue(),"lucie");
  await press("#btn-sections");
  await field.fill(fr?"reception":"inbox");
  if (phone) await press("#section-contact");
  else {
    await field.press("ArrowDown");
    await page.keyboard.press("Enter");
  }
  await locate("#req-messages").waitFor();
  assert.equal(await page.evaluate(()=>document.activeElement.id),"tab-contact");
  await press("#overview-refresh");
  await locate("#admin-code").waitFor();
  assert.ok(await locate("#btn-sections").isHidden());
  assert.equal(await locate("#overview, #panel, .tabs, .sections").count(),0);
  assert.equal(countCalls,4);
  assert.deepEqual(errors,[]);
  console.log("OK",lang,width,"async overview, stale counters, shortcuts, keyboard, search and expiry");
  await page.close();
}

(async()=>{
  const browser=await chromium.launch();
  try {
    for(const [lang,width] of [["fr",1440],["fr",360],["en",320],["en",1024]]) await check(browser,lang,width);
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
