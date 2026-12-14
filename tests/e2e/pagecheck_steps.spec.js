// Exercise the real chat timeline with recorded step shapes, no runner or provider.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const root = path.resolve(__dirname, "../../birds/web/static");
const base = { type:"pagecheck", status:"issues", rendered:true, errors:0, fits_360:true,
  widths:[360,1280], seconds:2, items:[] };
const timeout = { ...base, timed_out:true, rendered:false, fits_360:null, widths:[],
  scenarios:{total:2,passed:0,pending:2} };
const checks = [
  timeout,
  {...base, render_only:true},
  {...timeout, errors:1, items:[{text:"ReferenceError: game is not defined", file:"game.js",line:42}]},
  {...base, status:"verified", scenarios:{total:2,passed:2,pending:0}},
];

async function check(browser,lang,width) {
  const page = await browser.newPage({viewport:{width,height:800},locale:lang,serviceWorkers:"block"});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(lang=>localStorage.setItem("bird.prefs",JSON.stringify({lang,welcomed:true})),lang);
  let index = 0;
  await page.route("**/*",route=>{
    const url = new URL(route.request().url());
    if (url.origin !== "http://bird.test") return route.abort();
    if (url.pathname === "/") return route.fulfill({path:path.join(root,"index.html")});
    if (url.pathname.startsWith("/static/")) {
      const file = path.resolve(root,url.pathname.slice(8));
      return file.startsWith(root+path.sep) && fs.existsSync(file) ? route.fulfill({path:file}) : route.abort();
    }
    if (url.pathname === "/api/health") return route.fulfill({json:{default_mode:"server",modes:{server:true},model_state:"ready",limits:{}}});
    if (url.pathname === "/api/chat") {
      const events = [
        {type:"step",tool:"check_page",index:0,status:"done",seconds:2,arguments:{},
          summary:"Page index.html checked in a browser.",preview:"Acceptance checks: 0/0 passed. (not_rendered)",
          info:{pagecheck:checks[index++]}},
        {type:"answer",content:"OK",stop_reason:"answer"},{type:"final"},{type:"done"},
      ];
      return route.fulfill({contentType:"text/event-stream",body:events.map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
    }
    return route.fulfill({json:{}});
  });
  const expected = lang === "fr" ? [/Vérification incomplète/, /parcours non vérifiés/, /ReferenceError/, /Vérifié dans le navigateur/]
    : [/Incomplete check/, /user flows not verified/, /ReferenceError/, /Verified in the browser/];
  try {
    await page.goto("http://bird.test/",{waitUntil:"networkidle"});
    for (const [i,re] of expected.entries()) {
      await page.fill("#composer-input","Test "+i);
      await page.press("#composer-input","Control+Enter");
      const turn = page.locator("#conversation:not(.is-busy) .turn-bird").nth(i);
      await turn.locator(".wk-end").waitFor();
      assert.match(await turn.locator(".wk-end").innerText(),re);
      await turn.locator("details.steps > summary").first().click();
      await turn.locator(".wk-check summary").first().click();
      await turn.locator(".step-box > summary").click();
      await turn.locator(".pc-detail").filter({hasText:/JavaScript|délai|timed out/}).waitFor();
      assert.doesNotMatch(await turn.innerText(),/Page index.html checked|not_rendered|0\/0|Acceptance checks/);
      assert.equal(await turn.locator(".step-status .status-done").count(),Number(i===3));
      if (i===0) assert.doesNotMatch(await turn.innerText(),/à revoir|to review|JavaScript|0\/2|problèmes à régler/);
      if (i===2) assert.match(await turn.locator(".pc-detail").innerText(),/game.js.*42.*ReferenceError/);
      assert.ok(await turn.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
      if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"check-"+lang+"-"+width+"-"+i+".png"),animations:"disabled"});
    }
    assert.deepEqual(errors,[]);
    console.log("OK browser status",lang,width);
  } catch(e) {
    console.error(lang,width,index,errors,(await page.locator("#conversation").innerText()).slice(-400));
    throw e;
  } finally {await page.close();}
}
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try { for (const pair of [["fr",1366],["en",360],["fr",320]]) await check(browser,...pair); }
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
