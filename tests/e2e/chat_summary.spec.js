const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));

async function check(browser, lang, width) {
  const mobile = width < 600, fr = lang === "fr";
  const p = await browser.newPage({viewport:{width,height:780},hasTouch:mobile,isMobile:mobile,
    colorScheme:fr === mobile ? "light" : "dark", serviceWorkers:"block"});
  p.setDefaultTimeout(6500);
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  await p.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
  },lang);
  const history = {turns:29, dropped_turns:24, budget:8000, full_tokens_est:17389,
    history_tokens_est:3000, summary_tokens_est:1089, summary:"extractive"};
  await p.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname !== "/api/chat") return route.continue();
    const answer = {type:"answer", content:"Atlas · ventes-v28.xlsx"};
    return route.fulfill({contentType:"text/event-stream",
      body:[answer,{type:"usage", history, prompt_tokens:300, completion_tokens:10},{type:"done"}]
        .map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
  });
  await p.goto(base.href);
  await p.waitForSelector("#starters .starter");
  const input = p.locator("#composer-input");
  await input.fill("Projet Atlas");
  await input.press("Control+Enter");
  const note = p.locator(".cn-badge").last();
  await note.waitFor();
  if (mobile) await note.tap(); else await note.press("Enter");
  const panel = p.locator(".cn-pop").last();
  await panel.waitFor();
  assert.equal(await panel.locator(".pz-why-title").innerText(),fr ? "Contexte résumé" : "Context summarised");
  const text = (await panel.innerText()).replace(/[^0-9]/g,"");
  assert.ok(text.includes("24") && text.includes("13300"),text);
  const box = await panel.boundingBox();
  assert.ok(box.x >= -1 && box.x+box.width <= width+1 && box.y>=0 && box.y+box.height<=780,JSON.stringify(box));
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,"summary-"+lang+"-"+width+".png")});
  if (!mobile) {
    await p.setViewportSize({width:360,height:710});
    await p.waitForFunction(() => {
      const r = document.querySelector(".cn-wrap .cn-pop")?.getBoundingClientRect();
      return r && r.x >= 0 && r.right <= innerWidth && r.y >= 0 && r.bottom <= innerHeight;
    });
  }
  if (mobile) await note.tap(); else await note.press("Escape");
  await panel.waitFor({state:"hidden"});
  if (!mobile) assert.ok(await note.evaluate(b=>document.activeElement===b));
  assert.deepEqual(errors,[]);
  console.log("OK",lang,width, "summary, net reduction, panel bounds and dismissal");
  await p.close();
}
(async()=>{
  const browser = await chromium.launch();
  try {
    for(const lang of ["fr","en"]) for(const w of [320,1280]) await check(browser,lang,w);
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
