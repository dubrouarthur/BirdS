// Local demo, synthetic streams. A reconnect must never resubmit a prompt.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.equal(root.hostname, "127.0.0.1");

function intercept(lang) {
  localStorage.setItem("bird.prefs", JSON.stringify({lang,welcomed:true}));
  let online = true, current;
  Object.defineProperty(navigator, "onLine", { get: () => online });
  window.network = up => {
    online = up;
    window.dispatchEvent(new Event(up ? "online" : "offline"));
  };
  const enc = new TextEncoder();
  const original = window.fetch.bind(window);
  const calls = window.calls = { sends:0, cancels:0, reads:[], timedOut:0 };
  const stream = signal => new Response(new ReadableStream({
    start(c) {
      current = c;
      window.streamSignal = signal;
      signal.addEventListener("abort", () => c.error(signal.reason));
    },
  }), {headers: {"Content-Type":"text/event-stream","X-Bird-Turn":"a".repeat(22)}});
  window.emit = event => current.enqueue(enc.encode(event ? "data: " + JSON.stringify(event) + "\n\n" : ": ping\n\n"));
  window.end = () => current.close();
  window.fetch = async (input, init) => {
    const url = new URL(input, location.href);
    if (url.pathname === "/api/chat") {
      calls.sends++;
      if (window.noHeaders) return new Promise((resolve, reject) => {
        init.signal.addEventListener("abort", () => reject(init.signal.reason));
      });
      return stream(init.signal);
    }
    if (url.pathname === "/api/chat/cancel") {
      calls.cancels++;
      return Response.json({});
    }
    if (url.pathname !== "/api/chat/resume") return original(input,init);
    calls.reads.push([init.method || "GET", url.searchParams.get("after")]);
    if (window.missOnce) {
      window.missOnce = false;
      return new Response("{}", {status:404});
    }
    return new Promise((resolve,reject) => {
      const timeout = () => {
        calls.timedOut++;
        reject(init.signal.reason);
      };
      init.signal.addEventListener("abort",timeout);
      window.respond = events => {
        init.signal.removeEventListener("abort",timeout);
        resolve(stream(init.signal));
        events.forEach(window.emit);
        window.end();
      };
    });
  };
}

async function exercise(browser,lang) {
  const mobile = lang === "fr", errors = [];
  const page = await browser.newPage({viewport:{width:mobile ? 360 : 1280,height:800},
    hasTouch:mobile, isMobile:mobile, colorScheme:mobile ? "dark" : "light"});
  page.setDefaultTimeout(10000);
  await page.clock.install();
  await page.addInitScript(intercept,lang);
  await page.route("**/*",route=>new URL(route.request().url()).origin === root.origin ? route.continue() : route.abort());
  page.on("pageerror",err=>errors.push(err.message));
  await page.goto(root.href);
  const input = page.locator("#composer-input"), turn = page.locator("#conversation .turn-bird").last();
  const send = async n => {
    await input.fill((mobile ? "Prépare le rapport " : "Prepare report ") + n);
    await input.press("Control+Enter");
    await page.waitForFunction(n => window.calls.sends === n,n);
  };
  const shot = async name => {
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1));
    if (process.env.SHOTS) await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,lang+"-"+name+".png")});
  };
  const read = n => page.waitForFunction(n => window.calls.reads.length === n,n);
  const activate = loc => mobile ? loc.tap() : loc.press("Enter");
  await send(1);
  await page.evaluate(()=>{
    for (let index=0; index<4; index++)
      window.emit({type:"step",index,tool:"search_images",status:"done",arguments:{query:"Test " + index}});
  });
  const now = turn.locator(".act-now");
  await now.filter({hasText:mobile ? "lit les résultats" : "reading the results"}).waitFor();
  // Heartbeats keep the connection open. They do not prove that the model made progress.
  for (let i=0;i<8;i++) {
    await page.clock.fastForward(10000);
    await page.evaluate(()=>window.emit());
  }
  await now.filter({hasText:mobile ? "une minute" : "a minute"}).waitFor();
  assert.equal(await turn.locator(".act-slow:visible").count(),0);
  assert.deepEqual(await page.evaluate(()=>window.calls.reads),[]);
  await shot("waiting");
  if (mobile) {
    // A suspended phone may have silently lost its TCP connection. Do not start
    // a second 35 s timeout on return, or abort a stream that still has data.
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", {configurable:true, value:true});
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await page.clock.fastForward(60000);
    assert.deepEqual(await page.evaluate(()=>window.calls.reads),[]);
    await page.evaluate(() => {
      delete document.hidden;
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await page.clock.fastForward(2200);
    assert.deepEqual(await page.evaluate(()=>window.calls.reads),[]);
    await page.clock.fastForward(8000);
  } else await page.clock.fastForward(41000);
  await read(1);
  await now.filter({hasText:mobile ? "Connexion perdue" : "Connection lost"}).waitFor();
  await page.clock.fastForward(9000);
  assert.equal(await page.evaluate(()=>window.calls.timedOut),0,"the old stream timer killed a fresh read");
  await shot("recovering");
  await page.evaluate(()=>window.respond([{type:"answer",content:"Recovered result"},{type:"done"}]));
  await turn.getByText("Recovered result").waitFor();
  assert.deepEqual(await page.evaluate(()=>window.calls),{sends:1,cancels:0,reads:[["GET","4"]],timedOut:0});

  await send(2);
  await page.evaluate(()=>{
    window.emit({type:"plan",source:"model",items:Array.from({length:12},(_,i)=>({
      kind:"todo",label:"Task "+(i+1),status:i<8?"done":i===8?"running":"todo"}))});
    window.emit({type:"delta",content:"Partial result"});
  });
  const checkPlan = async (active=true) => {
    const box = turn.locator(".tplan-wrap");
    await box.waitFor();
    assert.match(await box.locator(".tplan-count").innerText(), /8\s*\/\s*12/);
    const ninth = box.locator(".tplan-item").nth(8);
    assert.equal(await ninth.locator(".tplan-label").textContent(),"Task 9");
    assert.equal(await box.locator('.tplan-item.is-running,[aria-busy="true"]').count(),active?1:0);
    assert.ok(await ninth.evaluate((e,live)=>e.classList.contains(live?"is-running":"is-todo"),active));
    assert.equal(await box.locator(".tplan-item").count(),12);
    assert(await box.evaluate(node=>node.scrollWidth<=node.clientWidth+1));
  };
  await turn.getByText("Partial result").waitFor();
  await checkPlan();
  await input.fill("Unsent draft");
  await page.evaluate(()=>{window.network(false);window.end()});
  await now.filter({hasText:mobile ? "Connexion perdue" : "Connection lost"}).waitFor();
  await page.clock.fastForward(1000);
  await page.clock.fastForward(31000);
  const retry = turn.locator('[data-act="retry"]'), resume = turn.locator('[data-act="resume-turn"]');
  await retry.waitFor();
  assert(await retry.isDisabled());
  await page.evaluate(()=>window.network(true));
  await resume.waitFor();
  assert.equal(await input.inputValue(),"Unsent draft");
  await shot("resume");
  await activate(resume);
  await read(2);
  await checkPlan(); // Reattachment must retain the last checklist while waiting for the stream.
  // A manual replay needs a timer even before the first response headers.
  await page.clock.fastForward(41000);
  await read(3);
  assert.equal(await page.evaluate(()=>window.calls.timedOut),1);
  await page.evaluate(()=>{
    const live = document.getElementById("live");
    window.speech = [];
    new MutationObserver(()=>window.speech.push(live.textContent)).observe(live,{childList:true});
  });
  await page.evaluate(()=>window.respond([{type:"error",code:"turn_gone"},{type:"done"}]));
  await turn.getByText(mobile ? /plus disponible/ : /no longer available/).waitFor();
  await page.clock.fastForward(100);
  assert.doesNotMatch(await page.evaluate(()=>window.speech.join(" ")),/Réponse reprise là|Answer picked up/);
  await turn.locator('[data-act="continue"]').waitFor();
  assert.equal(await resume.count(),0);
  assert.match(await turn.innerText(),/Partial result/);
  await checkPlan(false); // An expired stream keeps the list, but cannot still be working.
  assert.equal(await input.inputValue(),"Unsent draft");
  assert.deepEqual(await page.evaluate(()=>window.calls.reads),[["GET","4"],["GET","0"],["GET","0"]]);
  await shot("expired");

  await send(3);
  // Stop during the retry delay on mobile, during the pending GET on desktop.
  await page.evaluate(miss=>{window.missOnce=miss;window.end()},mobile);
  await read(4);
  await activate(page.locator("#btn-stop"));
  await page.clock.fastForward(60000);
  const calls = await page.evaluate(()=>window.calls);
  assert.equal(calls.cancels,1);
  assert.equal(calls.reads.length,4);
  assert.equal(calls.sends,3);
  // The POST can stall before a turn id exists. No silent repeat or made-up receipt.
  await page.evaluate(()=>window.noHeaders=true);
  await send(4);
  await input.fill("Draft while waiting");
  await page.clock.fastForward(65000);
  await now.filter({hasText:mobile ? /serveur/ : /server/}).waitFor({timeout:3000});
  await page.clock.fastForward(360000);
  await turn.locator('[data-error="unconfirmed"]').waitFor({timeout:3000});
  assert.equal(await input.inputValue(),"Draft while waiting");
  assert.equal(await resume.count(),0);
  assert.equal(await page.evaluate(()=>window.calls.sends),4);
  assert.equal(await page.evaluate(()=>window.calls.reads.length),4);
  await shot("unconfirmed");

  // Proxy heartbeats alone cannot indefinitely extend the server budget.
  await page.evaluate(()=>{window.noHeaders=false;window.missOnce=true});
  await send(5);
  await page.evaluate(()=>window.emit({type:"delta",content:"Saved part"}));
  await turn.getByText("Saved part").waitFor();
  for (let i=0;i<38;i++) {
    await page.evaluate(()=>window.emit());
    await page.clock.fastForward(10000);
    if (await page.evaluate(()=>window.streamSignal.aborted)) break;
  }
  // A worker without the live turn may answer 404. Read the same cursor again, never replay the POST.
  await read(6);
  assert.deepEqual(await page.evaluate(()=>window.calls.reads.slice(4)),[["GET","1"],["GET","1"]]);
  await page.evaluate(()=>window.respond([{type:"answer",content:"Saved part and end"},{type:"done"}]));
  await turn.getByText("Saved part and end").waitFor();
  assert.equal(await page.evaluate(()=>window.calls.sends),5);
  // A slow health check must not steal focus or submit a different control after reload.
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route("**/api/health*", async route => {
    const r = await route.fetch();
    await held;
    await route.fulfill({response:r});
  });
  await page.reload();
  const edit = page.locator('.turn-user [data-act="edit"]').last();
  try {
    await edit.focus();
    assert.equal(await page.locator("body.ready").count(),0);
  } finally { release(); }
  await page.waitForSelector("body.ready");
  assert.equal(await edit.evaluate(el=>el === document.activeElement),true, "focus stayed on the saved question");
  await page.keyboard.press("Enter");
  const field = page.locator(".cx-edit-input");
  await field.waitFor();
  assert.match(await field.inputValue(),/5$/);
  await shot("edit");
  assert.equal(await page.evaluate(()=>window.calls.sends),0);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Chat resume",lang,"heartbeat, silence, offline, lost stream, Stop, unconfirmed POST and heartbeat deadline passed");
}

(async()=>{
  const browser = await chromium.launch();
  try {
    await exercise(browser,"fr");
    await exercise(browser,"en");
  } finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
