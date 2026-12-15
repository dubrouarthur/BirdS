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
  let release;
  const delayed = new Promise(resolve => { release = resolve; });
  const project = "cp_"+"c".repeat(32);
  let policy = {mode:"auto",hosts:[],max_hosts:8};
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
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/") return route.fulfill({ path:path.join(root, "index.html") });
    if (url.pathname.startsWith("/static/")) {
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      return file.startsWith(root + path.sep) && fs.existsSync(file) ? route.fulfill({path:file}) : route.abort();
    }
    if (url.pathname === "/api/health") return route.fulfill({ json:{
      default_mode:"server", modes:{server:true}, model_state:"ready", limits:{}, session_panel:"1",
    } });
    if (url.pathname === "/api/session/state") {
      await delayed;
      const offered = route.request().postDataJSON().project === project;
      return route.fulfill({ json:{v:1,environment:{etag:"e1",kind:"shared",mode:"online",state:"ready",
        public_web:offered ? policy : null,
        name:"Calcul",place:"Ordinateur partagé sans réseau",network:{level:"none"},tools:["python"]}} });
    }
    if (url.pathname === "/api/session/public-web") {
      assert.deepEqual(route.request().postDataJSON(), {project,mode:"off",hosts:[]});
      policy = {...policy,mode:"off"};
      return route.fulfill({json:{public_web:policy}});
    }
    return route.fulfill({ json:{} });
  });
  const input = page.locator("#composer-input"), badge = page.locator("#conversation .badge.vm");
  const panel = page.locator("#session-panel"), chip = page.locator("#btn-session");
  const env = panel.locator('[data-block="environment"]');
  const showSession = async () => {
    if (!await panel.isVisible()) await chip.click();
    await env.waitFor();
    if (await env.locator(".sp-body").isHidden()) await env.locator(".sp-head-btn").click();
  };
  const checkSession = async () => {
    const text = await badge.innerText();
    await env.locator(".sp-head-sum").filter({hasText:text}).waitFor();
    assert.equal(await env.locator(".sp-head-sum").innerText(),text);
    assert.ok((await chip.getAttribute("aria-label")).includes(text));
    assert.doesNotMatch(await env.innerText(),/Calcul|Ordinateur partagé|[Ss]ans réseau|[Nn]o network|Python/);
    assert.ok(await env.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  };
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
    if (await panel.isVisible()) await checkSession();
    if (label && process.env.SHOTS) await page.screenshot({ animations:"disabled", caret:"hide",
      path:path.join(process.env.SHOTS, "workspace-" + label + "-" + lang + "-" + width + ".png") });
  };
  try {
    await page.goto(origin, {waitUntil:"networkidle"});
    await send(en ? "Alpilles · Build a website." : "Alpilles · Crée un site.", 1);
    await expect(workspace("private","preparing"), en ? "Preparing private sandbox…" : "Préparation de la sandbox privée…");
    await showSession();
    await checkSession();
    const ready = {...workspace("private","ready"),web_mode:"ask",packages:true};
    await expect(ready, en ? "Private sandbox active" : "Sandbox privée active", "private");
    release();
    await page.waitForFunction(async () => (await import("/static/session-panel.js")).sessionPanelState().snapshot === "ok");
    await checkSession();
    assert.match(await env.innerText(), /npm.*PyPI/);
    assert.match(await env.innerText(), en ? /No direct web access/ : /Sans accès direct au Web/);
    assert.doesNotMatch(await env.innerText(), /non confirmé|unconfirmed/);
    assert.match(await env.innerText(), en ? /On request/ : /Sur demande/);
    assert.equal(await env.locator("[data-key=env-web]").count(),0);
    await page.evaluate(async id=>{
      const {state} = await import("/static/core.js");
      state.conv.repo = {id,name:"Alpilles",branch:"main"};
      document.dispatchEvent(new Event("bird:project-environment"));
    },project);
    const settings = env.locator("[data-key=env-web]");
    await settings.waitFor();
    assert.match(await settings.innerText(),en ? /Automatic.*Next time/s : /Automatique.*prochain/s);
    assert.match(await env.innerText(),en ? /On request/ : /Sur demande/);
    await settings.click();
    const dialog = panel.locator("dialog[open]");
    await dialog.getByRole("switch").click();
    await dialog.locator('[type="submit"]').click();
    await dialog.waitFor({state:"detached"});
    assert.equal(policy.mode,"off");
    assert.match(await settings.innerText(),en ? /Off.*Next time/s : /Désactivé.*prochain/s);
    assert.match(await env.innerText(),en ? /On request/ : /Sur demande/);
    if (process.env.SHOTS) await page.screenshot({ animations:"disabled", caret:"hide",
      path:path.join(process.env.SHOTS, "session-live-" + lang + "-" + width + ".png") });
    await panel.locator(".sp-close").click();
    await emit(ready, {type:"delta", content:"Alpilles"});
    await page.locator(".turn-bird .md", {hasText:"Alpilles"}).waitFor();
    assert.equal(await badge.count(),1);
    await page.click(phone ? "#btn-new-top" : "#btn-new");
    await badge.waitFor({state:"detached"});
    await send(en ? "Bretagne · Create an app." : "Bretagne · Crée une application.", 2);
    assert.ok(await chip.isHidden());
    await page.evaluate(() => window.feeds[0]([{type:"workspace", kind:"private", state:"unavailable"}]));
    await expect(workspace("shared","ready"), en ? "Public sandbox active" : "Sandbox publique active", "shared");
    await showSession();
    await checkSession();
    await emit(workspace("other","ready"));
    await badge.waitFor({state:"detached"});
    await expect(workspace("shared","unavailable"), en ? "Public sandbox unavailable" : "Sandbox publique indisponible");
    await expect({...workspace("private","unavailable"),reason:"cap"}, en ? "Private sandbox unavailable" : "Sandbox privée indisponible");
    await showSession();
    assert.match(await env.innerText(), en ? /Private environment limit reached for this account/ : /Limite d’environnements privés du compte atteinte/);
    await expect({...workspace("shared","ready",true),reason:"fleet"}, en ? "Private sandbox unavailable · public sandbox active"
      : "Sandbox privée indisponible · sandbox publique active", "fallback");
    assert.match(await env.innerText(), en ? /All private environments are busy/ : /Tous les environnements privés/);
    await emit({type:"answer", content:"OK", files:[], stop_reason:"answer"}, {type:"final"}, {type:"done"});
    await page.locator("#conversation:not(.is-busy) .turn-bird", {hasText:"OK"}).waitFor();
    assert.equal(await badge.count(),0);
    await panel.waitFor({state:"hidden"});
    if (phone) await page.click("#btn-menu");
    await page.locator("#conv-list [data-conv]", {hasText:"Alpilles"}).locator(".conv-open").click();
    await badge.filter({hasText:en ? "Private sandbox unavailable" : "Sandbox privée indisponible"}).waitFor();
    await showSession();
    await checkSession();
    await settings.waitFor();
    assert.doesNotMatch(await env.innerText(),/npm|PyPI|Sur demande|On request/);
    await panel.locator(".sp-close").click();
    await page.click("#btn-stop");
    await badge.waitFor({state:"detached"});
    assert.doesNotMatch(await chip.getAttribute("aria-label"),/sandbox (privée |publique )?(active|indisponible|unavailable)/i);
    // A live workspace can serve a preview. Only a command's result confirms its own sandbox.
    await page.click(phone ? "#btn-new-top" : "#btn-new");
    await send(en ? "Check three commands." : "Vérifie trois commandes.", 3);
    const step = (index, status) => ({type:"step", tool:"run_command", index, status,
      arguments:{command:"echo " + index}, info:{runner:{remote:true}}});
    const card = (run, extra = {}) => ({type:"terminal", v:1, run, lang:"sh", code:"echo " + run,
      stdout:String(run), stderr:"", exit_code:0, files:[], isolated:true, ...extra});
    const widgets = [card(0), card(1, {runner_kind:"private"}), card(2, {
      runner_kind:"shared", packages:true, egress:[{host:"example.org",denied:1}],
    })];
    const end = index => ({...step(index,"done"), info:{runner:{remote:true}, widget:widgets[index]}});
    await emit(ready, step(0,"running"), end(0), step(1,"running"),
      workspace("shared","ready"), end(1), ready, step(2,"running"), end(2),
      {type:"widget", index:2, widgets:[widgets[2]]},
      {type:"answer", content:"OK", widgets, files:[], stop_reason:"answer"}, {type:"final"}, {type:"done"});
    const reply = page.locator("#conversation:not(.is-busy) .turn-bird").last();
    await reply.waitFor();
    assert.equal(await badge.count(), 0);
    if (await panel.isVisible()) await panel.locator(".sp-close").click();
    const activate = el => phone ? el.tap() : el.press("Enter");
    await activate(reply.locator("details.steps > summary").first());
    const rows = reply.locator(".step-box");
    const names = en ? ["Sandbox unconfirmed","Private sandbox","Public sandbox"]
      : ["Sandbox non confirmée","Sandbox privée","Sandbox publique"];
    assert.deepEqual(await rows.locator(".step-sandbox").allTextContents(), names);
    for (const [i, name] of names.entries()) {
      const row = rows.nth(i), toggle = row.locator("summary"), terminal = row.locator(".widget-terminal");
      await activate(toggle);
      await terminal.waitFor();
      assert.equal(await terminal.locator(".term-by").innerText(), name);
      assert.ok(await terminal.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
        el.querySelector(".term-by").getBoundingClientRect().right <= innerWidth));
      if (i === 1) assert.match(await terminal.innerText(), /\(VM\)/);
      if (i === 2) {
        assert.match(await terminal.innerText(), /exécution isolée|isolated execution/);
        assert.match(await terminal.innerText(), /Accès réseau refusé|Network access denied/);
        assert.equal(await terminal.locator(".term-rerun").count(),0);
        await terminal.scrollIntoViewIfNeeded();
        if (process.env.SHOTS) await page.screenshot({ animations:"disabled", caret:"hide",
          path:path.join(process.env.SHOTS, "console-" + lang + "-" + width + ".png") });
      }
      await activate(toggle);
      await terminal.waitFor({state:"detached"});
    }
    await showSession();
    await env.getByText((en ? "Latest command" : "Dernière commande") + " · " + names[2]).waitFor();
    await panel.locator(".sp-close").click();
    await page.reload({waitUntil:"networkidle"});
    assert.equal(await badge.count(),0);
    assert.deepEqual(errors,[]);
    console.log("OK workspace states, chat switch, completion, stop and reload",lang,width);
  } catch (e) {
    console.error(lang, width, errors, (await page.locator("#conversation").innerText()).slice(0,350));
    throw e;
  } finally { release(); await page.close(); }
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
  try { for (const pair of [["fr",1366],["en",360],["fr",320],["en",1200]]) await check(browser,...pair); }
  finally {await browser.close();}
})().catch(err=>{console.error(err); process.exitCode=1;});
