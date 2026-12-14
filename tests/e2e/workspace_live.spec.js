// Real chat and streaming parser. A controlled in-browser SSE stream holds each state until verified.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const root = path.resolve(__dirname, "../../birds/web/static"), origin = "http://bird.test";

async function check(browser, lang, width) {
  const phone = width < 600, en = lang === "en";
  const page = await browser.newPage({ viewport:{ width, height:phone ? 760 : 900 }, locale:lang,
    isMobile:phone, hasTouch:phone, colorScheme:en ? "dark" : "light", serviceWorkers:"block" });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed:true }));
    const fetch = window.fetch.bind(window);
    window.feeds = [];
    window.fetch = async (input, init) => {
      if (new URL(input, location.href).pathname !== "/api/chat") return fetch(input, init);
      return new Response(new ReadableStream({
        start(c) {
          window.feeds.push(events => {
            for (const event of events)
              c.enqueue(new TextEncoder().encode("data: " + JSON.stringify(event) + "\n\n"));
          });
          init.signal.addEventListener("abort", () => c.error(init.signal.reason), { once:true });
        },
      }), { headers:{ "Content-Type":"text/event-stream" } });
    };
  }, lang);
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/") return route.fulfill({ path:path.join(root, "index.html") });
    if (url.pathname.startsWith("/static/")) {
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      return file.startsWith(root + path.sep) && fs.existsSync(file) ? route.fulfill({path:file}) : route.abort();
    }
    if (url.pathname === "/api/health") return route.fulfill({ json:{
      default_mode:"server", modes:{server:true}, model_state:"ready", limits:{},
    } });
    return route.fulfill({ json:{} });
  });
  const input = page.locator("#composer-input"), badge = page.locator("#conversation .badge.vm");
  const send = async (prompt, n) => {
    await input.fill(prompt);
    await input.press("Control+Enter");
    await page.waitForFunction(n => window.feeds.length === n, n);
    assert.equal(await badge.count(), 0, "no status before workspace event");
  };
  const emit = (...events) => page.evaluate(events => window.feeds.at(-1)(events), events);
  const workspace = (kind, state, fallback) => ({ type:"workspace", kind, state, fallback });
  const expect = async (event, text, label) => {
    await emit(event);
    await badge.filter({hasText:text}).waitFor();
    assert.equal(await badge.count(), 1);
    assert.equal(await badge.innerText(), text);
    assert.ok(await badge.evaluate(e => e.scrollWidth <= e.clientWidth+1 && e.getBoundingClientRect().right <= innerWidth));
    if (label && process.env.SHOTS) await page.screenshot({ animations:"disabled", caret:"hide",
      path:path.join(process.env.SHOTS, "workspace-" + label + "-" + lang + "-" + width + ".png") });
  };
  try {
    await page.goto(origin, {waitUntil:"networkidle"});
    await send(en ? "Alpilles · Build a website." : "Alpilles · Crée un site.", 1);
    await expect(workspace("private","preparing"), en ? "Preparing private sandbox…" : "Préparation de la sandbox privée…");
    await expect(workspace("private","ready"), en ? "Private sandbox active" : "Sandbox privée active", "private");
    await emit(workspace("private","ready"), {type:"delta", content:"Alpilles"});
    await page.locator(".turn-bird .md", {hasText:"Alpilles"}).waitFor();
    assert.equal(await badge.count(),1);
    await page.click(phone ? "#btn-new-top" : "#btn-new");
    await badge.waitFor({state:"detached"});
    await send(en ? "Bretagne · Create an app." : "Bretagne · Crée une application.", 2);
    await page.evaluate(() => window.feeds[0]([{type:"workspace", kind:"private", state:"unavailable"}]));
    await expect(workspace("shared","ready"), en ? "Shared environment active" : "Environnement partagé actif", "shared");
    await emit(workspace("other","ready"));
    await badge.waitFor({state:"detached"});
    await expect(workspace("shared","unavailable"), en ? "Shared environment unavailable" : "Environnement partagé indisponible");
    await expect(workspace("private","unavailable"), en ? "Private sandbox unavailable" : "Sandbox privée indisponible");
    await expect(workspace("shared","ready",true), en ? "Sandbox unavailable · shared environment active"
      : "Sandbox indisponible · environnement partagé actif", "fallback");
    await emit({type:"answer", content:"OK", files:[], stop_reason:"answer"}, {type:"final"}, {type:"done"});
    await page.locator("#conversation:not(.is-busy) .turn-bird", {hasText:"OK"}).waitFor();
    assert.equal(await badge.count(),0);
    if (phone) await page.click("#btn-menu");
    await page.locator("#conv-list [data-conv]", {hasText:"Alpilles"}).locator(".conv-open").click();
    await badge.filter({hasText:en ? "Private sandbox unavailable" : "Sandbox privée indisponible"}).waitFor();
    await page.click("#btn-stop");
    await badge.waitFor({state:"detached"});
    await page.reload({waitUntil:"networkidle"});
    assert.equal(await badge.count(),0);
    assert.deepEqual(errors,[]);
    console.log("OK workspace states, chat switch, completion, stop and reload",lang,width);
  } catch (e) {
    console.error(lang, width, errors, (await page.locator("#conversation").innerText()).slice(0,350));
    throw e;
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try { for (const pair of [["fr",1366],["en",360],["fr",320],["en",1200]]) await check(browser,...pair); }
  finally {await browser.close();}
})().catch(err=>{console.error(err); process.exitCode=1;});
