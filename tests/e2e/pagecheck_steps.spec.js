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
const internal = "Page index.html checked in a browser: it renders and fits at 360 and 1280 px, no JavaScript error.\n" +
  "Acceptance checks unverified: the browser request timed out. Actions may have started. Do not replay them or infer a page defect from this.\n" +
  "Failed checks not replayed: Espace mord et le score affiche 0 au lancement. A different check cannot prove a fix. " +
  "Run check_page without arguments to replay the original checks. If the requirement changed or the check was wrong, report the gap. Do not undo a requested change.";
const project = {server:"Projet",tool:"check_page",project:true,title:"Vérification de la page",view:{kind:"text",text:internal}};
const checks = [
  timeout,
  {...base, render_only:true},
  {...timeout, errors:1, items:[{text:"ReferenceError: game is not defined", file:"game.js",line:42}]},
  {...base, status:"verified", scenarios:{total:2,passed:2,pending:0}},
  {...base, scenarios:{total:1,passed:0,pending:1,omitted:1,reason:"timeout"}},
  {...base, scenarios:{total:1,passed:0,pending:1}},
  undefined,
  ...["unavailable", "skipped"].map(review_state => ({ ...base, status:"verified", review_state, scenarios:{total:2,passed:2,pending:0} })),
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
      const i = index++;
      const events = [
        {type:"step",tool:"check_page",index:0,status:i===6?"error":"done",seconds:i>=4?44:2,arguments:{},
          summary:i>=4?internal:"Page index.html checked in a browser.",preview:i>=4?internal:"Acceptance checks: 0/0 passed. (not_rendered)",
          info:{pagecheck:checks[i],studio:i>=4?project:undefined}},
        {type:"answer",content:"OK",stop_reason:"answer"},{type:"final"},{type:"done"},
      ];
      return route.fulfill({contentType:"text/event-stream",body:events.map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
    }
    return route.fulfill({json:{}});
  });
  const expected = lang === "fr" ? [/Vérification incomplète/, /parcours non vérifiés/, /ReferenceError/, /Vérifié dans le navigateur/]
    : [/Incomplete check/, /user flows not verified/, /ReferenceError/, /Verified in the browser/];
  expected.push(expected[0],expected[0],lang==="fr"?/Non vérifié dans le navigateur/:/Not verified in the browser/);
  const neutral = lang === "fr" ? /Tests navigateur réussis.*Sans analyse visuelle/ : /Browser tests passed.*No visual review/;
  expected.push(neutral,neutral);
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
      await turn.locator(".pc-detail").filter({hasText:i===6?re:/JavaScript|délai|timed out/}).waitFor();
      assert.doesNotMatch(await turn.textContent(),/Page index.html checked|not_rendered|0\/0|Acceptance checks|Espace mord|A different check|Do not replay|Run check_page|Do not undo/);
      assert.equal(await turn.locator(".step-status .status-done").count(),Number(i===3));
      if (i!==3) assert.equal(await turn.locator(".wk-check .is-good,.wk-end .is-good,.step-done").count(),0);
      if (i>=7) {
        const receipt = await turn.locator(".pc-detail").innerText();
        assert.match(receipt, lang === "fr" ? /Parcours réussis.*2\/2/ : /User flows passed 2\/2/);
        assert.match(receipt, lang === "fr" ? /indisponible|non analysées/ : /unavailable|not reviewed/);
      }
      if (i===0) assert.doesNotMatch(await turn.innerText(),/à revoir|to review|JavaScript|0\/2|problèmes à régler/);
      if (i===2) assert.match(await turn.locator(".pc-detail").innerText(),/game.js.*42.*ReferenceError/);
      if (i===4 || i===5) {
        const detail = await turn.locator(".pc-detail").innerText();
        assert.match(detail, lang==="fr"?/360 et 1280 px.*0 erreur JavaScript.*1 parcours sans résultat/s:/360 and 1280 px.*0 JavaScript errors.*1 flow without a result/s);
        const timeoutNote = lang==="fr"?/Délai dépassé.*sans résultat confirmé.*n’a pas été retesté/s:/timed out.*without a confirmed result.*was not retested/s;
        if (i===4) assert.match(detail,timeoutNote);
        else assert.doesNotMatch(detail,timeoutNote);
      }
      assert.ok(await turn.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
      if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"check-"+lang+"-"+width+"-"+i+".png"),animations:"disabled"});
    }
    // Studio's "Test" view has its own timeline. It must use the same receipt.
    index = 4;
    if (width < 960) await page.click("#btn-menu");
    await page.click("#nav-studio");
    await page.click('.sd-tpl-btn[data-template="minutes"]');
    await page.locator("#sd-pane-edit").waitFor();
    if (width < 960) {
      await page.keyboard.press("Control+Enter");
      await page.locator("#sd-test-input:focus").waitFor();
      assert.equal(index,4,"Opening a hidden test panel must not send a starter");
    }
    await page.fill("#sd-test-input","Test browser");
    await page.click("#sd-test-send");
    const studio = page.locator("#sd-test-log .sd-step");
    await studio.locator("summary").click();
    await studio.locator(".pc-detail").filter({hasText:/Délai dépassé|timed out/}).waitFor();
    assert.equal(index,5);
    assert.match(await studio.locator("summary").innerText(),expected[0]);
    assert.equal(await studio.evaluate(e=>e.classList.contains("is-done")),false);
    assert.doesNotMatch(await studio.textContent(),/Page index.html checked|Acceptance checks|Run check_page|Do not undo/);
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
