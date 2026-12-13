// Exercise Chromium's real localStorage limit and isolated failures of either
// key. No remote accounts. A save retry must never retry the model or a tool.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));

async function check(browser, lang, width, mode) {
  const mobile = width < 600, fr = lang === "fr";
  const p = await browser.newPage({viewport:{width,height:780},hasTouch:mobile,isMobile:mobile,
    colorScheme:fr === mobile ? "light" : "dark", serviceWorkers:"block"});
  p.setDefaultTimeout(9000);
  const errors = [];
  let posts = 0;
  p.on("pageerror", e => errors.push(e.message));
  await p.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
    const put = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key,value) {
      if ((window.refuse === "body" && key.startsWith("bird.conv.")) ||
          (window.refuse === "index" && key === "bird.convs"))
        throw new DOMException("Test","QuotaExceededError");
      return put.call(this,key,value);
    };
  },lang);
  const first = fr ? "Rapport de Lyon" : "Lyon report";
  const second = fr ? "Rapport de Paris" : "Paris report";
  const draft = fr ? "Note de travail" : "Working notes";
  const reply = fr ? "Les deux étapes sont validées." : "Both steps were approved.";
  await p.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname !== "/api/chat") return route.continue();
    posts++;
    const answer = {type:"answer",content:posts === 1 ? "OK" : reply,
      files:posts === 1 ? [] : [{name:"Paris.txt",mime:"text/plain",size:5,data:"UGFyaXM="}]};
    return route.fulfill({contentType:"text/event-stream",
      body:[answer,{type:"done"}].map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
  });
  const input = p.locator("#composer-input");
  const send = async text => {
    await input.fill(text);
    await input.press("Control+Enter");
    await p.locator("#conversation:not(.is-busy) .turn-bird .md").last().waitFor();
  };
  const press = async target => mobile ? target.tap() : target.press("Enter");
  const fresh = async () => {
    await press(p.locator(await p.isVisible("#btn-new-top") ? "#btn-new-top" : "#btn-new"));
    await p.locator("#empty").waitFor();
  };
  const openChat = async title => {
    if (mobile) await p.tap("#btn-menu");
    await press(p.locator("#conv-list .conv-open").filter({hasText:title}).first());
    await p.locator("#conversation .turn-bird").first().waitFor();
  };
  await p.goto(base.href);
  await p.waitForSelector("#starters .starter");
  await send(first);
  await input.fill(draft);
  await fresh();
  const previous = () => p.evaluate(() => [
    localStorage.getItem("bird.conv."+window.original),localStorage.getItem("bird.draft."+window.original)
  ]);
  await p.evaluate(() => { window.original = JSON.parse(localStorage.getItem("bird.convs"))[0].id; });
  const old = await previous();
  assert.ok(old[0] && old[1] === draft);
  await p.evaluate(mode => {
    window.refuse = mode;
    if (mode !== "full") return;
    // Stop at the browser limit. Keys only ever exist in this ephemeral test origin.
    for (let n = 262144; n >= 16; n /= 4) {
      for (let i=0; i<32; i++) {
        try {localStorage.setItem("filler-"+n+"-"+i,"x".repeat(n));}
        catch(e){if(e.name !== "QuotaExceededError")throw e;break;}
      }
    }
  },mode);
  await send(second);
  const file = p.locator('.file-card[data-file="Paris.txt"]');
  await file.waitFor();
  const preserved = await previous();
  assert.ok(preserved[0] === old[0] && preserved[1] === draft,"a failed save erased another chat or draft");
  const warning = p.locator("#chat-unsaved");
  const protectedTab = () => p.evaluate(() => !dispatchEvent(new Event("beforeunload",{cancelable:true})));
  const retry = warning.getByRole("button");
  await retry.waitFor();
  assert.match(await warning.innerText(), fr ? /enregistr/i : /saved/i);
  assert.ok(await warning.evaluate(x=>x.scrollWidth<=x.clientWidth && x.getBoundingClientRect().bottom <=
    document.getElementById("composer-input").getBoundingClientRect().top));
  if (process.env.SHOTS) await p.screenshot({path:path.join(process.env.SHOTS,[lang,width,mode].join("-")+".png")});
  await press(retry);
  await p.locator(".toast").filter({hasText:fr ? /stockage/ : /storage/}).last().waitFor();
  assert.ok(await protectedTab());
  assert.ok(await retry.isVisible());
  await openChat(first);
  assert.equal(await input.inputValue(),draft);
  assert.ok(!await warning.isVisible());
  await openChat(second);
  await file.waitFor();
  await retry.waitFor();
  // Undo must restore even an unsaved chat while writes are still refused.
  const note = fr ? "Vérifier le rapport" : "Review the report";
  await input.fill(note);
  if (mobile) await p.tap("#btn-menu");
  await press(p.locator(".conv.is-current .conv-more"));
  await press(p.locator('[data-conv-act="delete"]'));
  await p.locator("#empty").waitFor();
  await press(p.locator(".toast .toast-action").last());
  await file.waitFor({timeout:3000});
  assert.ok(await retry.isVisible());
  assert.equal(await input.inputValue(),note);
  await p.evaluate(() => {
    window.refuse = null;
    for (const k of Object.keys(localStorage)) if(k.startsWith("filler-"))localStorage.removeItem(k);
  });
  await press(retry);
  await warning.waitFor({state:"hidden"});
  assert.ok(!await protectedTab());
  assert.ok(await input.evaluate(x=>x===document.activeElement));
  await p.reload();
  await file.waitFor();
  assert.equal(await input.inputValue(),note);
  assert.ok((await p.innerText("#conversation")).includes(reply));
  assert.equal(posts,2);
  assert.ok(!await warning.isVisible());
  await openChat(first);
  assert.equal(await input.inputValue(),draft);
  assert.deepEqual(errors,[]);
  console.log(lang,width,mode,"previous chat and draft, undo, unsaved file, local retry, reload OK");
  await p.close();
}

(async()=>{
  const browser=await chromium.launch();
  try {
    await check(browser,"fr",320,"full");
    await check(browser,"en",1280,"full");
    await check(browser,"en",360,"body");
    await check(browser,"fr",1280,"index");
  } finally { await browser.close(); }
})().catch(e=>{ console.error(e); process.exitCode=1; });
