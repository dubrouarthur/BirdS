// Hosted accounts sync new chats, settings and projects without adopting guest data.
// Simulate failure timing first. Then run the real local API with in-memory stores.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { createServer } = require("node:net");
const { once } = require("node:events");
const { setTimeout: sleep } = require("node:timers/promises");
const { navTo, settingsSection } = require("./nav-ui");
const path = require("node:path");
const fs = require("node:fs");
const root = path.resolve(__dirname, "../../birds/web/static");
const origin = "https://bird.test";
const html = fs.readFileSync(path.join(root, "index.html"), "utf8").replace("<html ", "<html data-account-history ");
async function shot(locator, name) {
  if (!process.env.SHOTS) return;
  fs.mkdirSync(process.env.SHOTS, { recursive: true });
  await locator.screenshot({ path: path.join(process.env.SHOTS, name + ".png") });
}

// A session cookie does not accept the terms on a new browser.
// Exercise the actual welcome, without answering any sync prompt.
async function firstWelcome(page, phone = false) {
  const start = page.locator('#welcome[open][data-accept="due"] #welcome-start');
  await start.waitFor();
  assert.equal(await page.locator("#ws-consent[open]").count(), 0);
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs"))?.welcomed === true), false);
  if (phone) await start.tap(); else await start.press("Enter");
  await page.waitForFunction(() => JSON.parse(localStorage.getItem("bird.prefs"))?.welcomed === true);
}

async function test(browser, { background = false, handoff = false, phone = false } = {}) {
  const context = await browser.newContext(phone
    ? { locale:"en-US", viewport:{width:360,height:780}, isMobile:true,hasTouch:true,colorScheme:"dark" }
    : { locale: "fr-FR", viewport: { width: 1400, height: 900 } });
  let firstVisit = true;
  context.setDefaultTimeout(7500); // below the fallback poll interval
  const errors = [], forbidden = [], docs = new Map(), resumed = [];
  const user = "alpha@example.test";
  let email = user, rev = 0, failedQuota = false;
  let slowRead;
  let holdSave, finalWrites = 0;
  // An existing explicit history-only choice must never upgrade to full sync.
  const info = { epoch: 0, sync: { available: true, history_available: true, history: true, on: false, decided: true },
    memory: { available: true, on: false, decided: false }, ask: false, quota: { convs: 0, max_convs: 100 } };
  context.on("page", page => page.on("pageerror", e => errors.push(e.message)));
  await context.addInitScript(() => {
    if (window !== window.top || location.origin !== "https://bird.test") return;
    const original = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      if (new URL(input, location.href).pathname !== "/api/chat") return original(input, init);
      const live = init.body.includes("Cobalt 2") ? "resume-lost" : "resume-cobalt";
      window.sentCanvas = JSON.parse(init.body).canvas;
      (window.sentWork ||= []).push(JSON.parse(init.body).approved || []);
      return new Response(new ReadableStream({
        start(c) {
          window.finish = frames => {
            const pdf = lang => ({ name: "brochure-" + lang + ".pdf", mime: "application/pdf", size: 765000,
              data: "JVBERi0x" + btoa(lang + "!").repeat(254998) });
            const files = init.body.includes("Cobalt limite") ? [pdf("xx")] :
              init.body.includes("Cobalt duo") ? [pdf("fr"), pdf("es")] :
              init.body.includes("Cobalt anglais") ? [pdf("en")] : [];
            const result = frames || [{ type: "answer", content: "Fichier Cobalt", files }];
            for (const event of [...result, { type: "final" }, { type: "done" }])
              c.enqueue(new TextEncoder().encode("data: " + JSON.stringify(event) + "\n\n"));
            c.close();
            delete window.finish;
          };
          init.signal.addEventListener("abort", () => c.error(init.signal.reason), { once: true });
        },
      }), { headers: { "Content-Type": "text/event-stream", "X-Bird-Turn": live } });
    };
  });
  await context.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname;
    if (url.origin !== origin) return route.abort();
    const send = (json, status = 200) => route.fulfill({ json, status });
    if (p === "/") return route.fulfill({ body: html, contentType: "text/html" });
    if (p.startsWith("/static/")) {
      const file = path.resolve(root, p.slice(8));
      return file.startsWith(root + path.sep) && fs.existsSync(file) ? route.fulfill({ path: file }) : route.abort();
    }
    if (p === "/api/health") return send({ default_mode: "server", modes: { server: true }, accounts: true,
      model_state: "ready", workspace: { sync: true }, limits: {} });
    if (p === "/api/auth/me") return send({ enabled: true, account: email && { email, tier: "premium" },
      workspace: email && info });
    if (p === "/api/auth/logout") { email = null; return send({ ok: true }); }
    if (p === "/api/chat/resume") {
      const key = url.searchParams.get("turn");
      resumed.push(key);
      if (key === "resume-lost") return send({ detail: { code: "turn_gone" } }, 404);
      if (handoff) {
        const frames = Array.from({length:23}, (_,index) => ({type:"step",index,status:"done",tool:"project_read"}));
        frames.push({type:"work_continue",token:"test-handoff",step:23,max:40}, {type:"done"});
        return route.fulfill({contentType:"text/event-stream", headers:{"X-Bird-Turn":key},
          body:frames.map(e => "data: " + JSON.stringify(e) + "\n\n").join("")});
      }
      return route.fulfill({ contentType: "text/event-stream", headers: { "X-Bird-Turn": key },
        body: 'data: {"type":"answer","content":"Fichier Cobalt"}\n\ndata: {"type":"final"}\n\ndata: {"type":"done"}\n\n' });
    }
    if (p === "/api/workspace/changes") {
      const items = email === user ? [...docs.values()].filter(row => row.rev > Number(url.searchParams.get("since"))) : [];
      return send({ epoch: 0, cursor: rev, items: items.map(({ conv, ...meta }) => meta) });
    }
    if (p === "/api/workspace") {
      if (!failedQuota) { failedQuota = true; return send({}, 503); }
      return send(info);
    }
    if (p.startsWith("/api/workspace/convs/")) {
      if (!req.headers()["x-bird-workspace"] || email !== user) return send({}, 412);
      const id = p.split("/").at(-1);
      if (req.method() === "GET") {
        if (slowRead?.page === req.frame().page() && slowRead.id === id) await slowRead.loading;
        return send(docs.get(id));
      }
      const body = req.postDataJSON();
      if (background && body.conv?.turns?.at(-1)?.status === "done" && holdSave) {
        finalWrites++;
        if (finalWrites === 1) await holdSave;
      }
      if (body.meta.title.includes("Cobalt limite")) return send({ detail: { code: "too_large" } }, 413);
      if (body.base_rev !== (docs.get(id)?.rev || 0)) return send({ detail: { rev: docs.get(id)?.rev } }, 409);
      docs.set(id, { ...body, id, rev: ++rev });
      return send({ rev });
    }
    if (p.startsWith("/api/workspace/")) forbidden.push(p);
    return send({});
  });
  async function tab() {
    const page = await context.newPage();
    await page.goto(origin);
    await page.waitForFunction(async () => (await import("/static/workspace.js")).historyOn());
    await page.locator("#history-settings").waitFor({ state:"attached" });
    await page.locator("body.ready").waitFor();
    if (firstVisit) {
      await firstWelcome(page, phone);
      firstVisit = false;
    }
    assert.equal(await page.evaluate(async () => (await import("/static/core.js")).state.prefs.welcomed), true);
    assert.equal(await page.locator("#ws-consent[open], #welcome[open]").count(), 0);
    return page;
  }
  async function send(page, prompt) {
    await page.fill("#composer-input", prompt);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForFunction(() => !!window.finish);
  }
  const row = (page, word) => page.locator("#conv-list .conv-open").filter({ hasText: word }).first();
  if (handoff) {
    const a = await tab();
    const stored = a.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
      r.url().includes("/api/workspace/convs/") && r.request().postDataJSON().conv.turns.at(-1)?.resume?.id);
    await send(a, "Site Cobalt");
    await stored;
    await a.close();
    const b = await tab();
    const following = b.waitForResponse(r => r.url().includes("/api/chat/resume?turn=") && r.ok());
    if (phone) await b.locator("#btn-menu").tap();
    await row(b,"Site Cobalt").click();
    const card = b.locator("#conversation:not(.is-busy) [data-error]");
    await following;
    await card.waitFor();
    assert.match(await card.innerText(), phone ? /23 steps completed/ : /23 étapes terminées/);
    assert.doesNotMatch(await card.innerText(), /interrompue|réessayer|erreur|interrupted|try again|error/i);
    assert.equal(await b.evaluate(() => !!window.sentWork), false);
    assert.ok(await card.evaluate(el => el.scrollWidth <= el.clientWidth));
    await shot(card, phone ? "history-next-step-en" : "history-next-step");
    const resume = card.locator('[data-act="resume-turn"]');
    if (phone) await resume.tap();
    else await resume.press("Enter");
    await b.waitForFunction(() => !!window.finish);
    assert.deepEqual(await b.evaluate(() => window.sentWork), [["test-handoff"]]);
    await b.evaluate(() => window.finish());
    await b.locator("#conversation:not(.is-busy)").getByText("Fichier Cobalt",{exact:true}).first().waitFor();
    assert.equal(await b.locator("#conversation .turn-bird").count(), 1);
    assert.ok(!JSON.stringify([...docs.values()]).includes("test-handoff"));
    assert.deepEqual(errors, []);
    await context.close();
    console.log("Account handoff: 23 completed steps, one signed continuation and no duplicate question");
    return;
  }
  if (background) {
    const first = await tab();
    await send(first, "Budget trimestriel");
    await first.click("#btn-new");
    await first.fill("#composer-input", "Autre brouillon");
    const aid = "ab123456789ab", project = { id: "cp_" + "1".repeat(32), head: "a".repeat(40) };
    const doc = { v: 1, title: "Budget", kind: "code", lang: "fr",
      code: { lang: "html", text: "<h1>Budget par région</h1>" } };
    const saved = first.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
      r.url().includes("/api/workspace/convs/") && r.request().postDataJSON().conv.turns.at(-1)?.status === "done");
    // Regaining focus refreshes the account. An acknowledged revision must
    // still belong to the original request even if the refresh wins the race.
    let acknowledge;
    holdSave = new Promise(resolve => { acknowledge = resolve; });
    const saving = first.waitForRequest(r => r.method() === "PUT" && r.url().includes("/api/workspace/convs/") &&
      r.postDataJSON().conv.turns.at(-1)?.status === "done");
    await first.evaluate(frames => window.finish(frames), [
      { type: "canvas", phase: "final", aid, kind: "code", open: true, project, doc },
      { type: "answer", content: "Budget prêt", canvas: { aid, version: 1, kind: "code" } },
    ]);
    await saving;
    await first.evaluate(async () => (await import("/static/account.js")).loadAccount(true));
    acknowledge();
    await saved;
    await first.locator("#history-settings").filter({ hasText: "Historique enregistré" }).waitFor();
    assert.equal(finalWrites, 1, "a focus refresh did not duplicate the final save");
    holdSave = null;
    assert.equal(await first.inputValue("#composer-input"), "Autre brouillon");
    assert.equal(await first.locator("#canvas:visible").count(), 0);
    const peer = await tab();
    await row(peer, "Budget trimestriel").click();
    await peer.locator("#conversation .cv-card-open").first().waitFor();
    await send(peer, "Ajoute un filtre par région.");
    const canvas = await peer.evaluate(() => window.sentCanvas);
    assert.equal(canvas?.aid, aid);
    assert.equal(canvas.open, false);
    assert.deepEqual(canvas.project, project);
    assert.deepEqual(canvas.doc, doc);
    await peer.evaluate(() => window.finish());
    await peer.locator("#conversation").getByText("Fichier Cobalt", { exact: true }).first().waitFor();
    assert.deepEqual(errors, []);
    await context.close();
    console.log("Account-only history: background code delivery and follow-up in another tab OK");
    return;
  }
  const a = await tab(), b = await tab();
  await send(a, "Dossier Cobalt");
  await row(b, "Dossier Cobalt").click();
  await b.locator("#conversation").getByText("Dossier Cobalt", { exact: true }).waitFor();
  assert.equal(await a.locator("#conversation.is-busy").count(), 1);
  await b.locator("#conversation").getByText("Fichier Cobalt", { exact: true }).first().waitFor();
  assert.deepEqual(resumed, ["resume-cobalt"]);
  await a.evaluate(() => window.finish());
  assert.ok(failedQuota);
  assert.equal(docs.size, 1);
  await a.click("#btn-new");
  await send(a, "Cobalt 2");
  await a.click("#btn-new");
  await row(b, "Cobalt 2").waitFor();
  assert.equal([...docs.values()].find(d => d.meta.title.includes("Cobalt 2")).conv.turns.at(-1).resume.id, "resume-lost");
  await a.close();
  await b.reload();
  await b.locator("#conversation").getByText("Cobalt 2", { exact: true }).waitFor();
  await b.locator('#conversation [data-error="dropped"]').waitFor({ timeout: 22000 });
  await b.waitForFunction(() => performance.getEntriesByType("resource")
    .filter(r => r.name.includes("/api/chat/resume?turn=resume-lost")).length === 4,
    null, {timeout: 25000});
  await b.locator("#conversation:not(.is-busy)").waitFor();
  const interrupted = b.locator('#conversation [data-error="dropped"]');
  assert.equal(await interrupted.getAttribute("role"), "status");
  assert.match(await interrupted.innerText(), /sans renvoyer votre message/);
  await shot(interrupted, "history-same-request");
  await b.locator('#conversation [data-act="resume-turn"]').waitFor();
  await row(b, "Dossier Cobalt").click();
  await row(b, "Cobalt 2").click();
  assert.equal(await b.locator("#conversation.is-busy").count(), 0);
  assert.deepEqual(resumed, ["resume-cobalt", ...Array(4).fill("resume-lost")]);
  const c = await tab();
  // Hold the explicit selection open. A fast submit must not start a new
  // conversation while this tab waits for the selected chat's body.
  const cobalt = [...docs.values()].find(d => d.meta.title.includes("Dossier Cobalt")).id;
  const url = origin + "/api/workspace/convs/" + cobalt;
  let release;
  const loading = new Promise(resolve => { release = resolve; });
  slowRead = { page: c, id: cobalt, loading };
  const started = c.waitForRequest(url);
  await row(c, "Dossier Cobalt").click();
  await started;
  assert.equal(await c.locator("#composer-input").isEditable(), false);
  assert.ok(await c.locator("#btn-send").isDisabled());
  const sending = send(c, "Cobalt anglais");
  release();
  slowRead = null;
  await sending;
  assert.equal(await row(c, "Dossier Cobalt").getAttribute("aria-current"), "page");
  assert.ok(await c.locator("#conversation").getByText("Dossier Cobalt", { exact: true }).isVisible());
  // Only the two latest 765 kB files fit once base64 and the messages are counted.
  const cards = c.locator("#conversation .file-card");
  await c.evaluate(() => window.finish());
  await cards.locator(".card-dl").waitFor();
  await c.locator("#history-settings").filter({hasText:"Historique enregistré"}).waitFor();
  assert.equal(docs.size, 2);
  assert.equal(docs.get(cobalt).conv.turns.at(-2).content, "Cobalt anglais");
  assert.equal(await cards.locator("[data-local-only]").count(), 0);
  await send(c, "Cobalt duo");
  await c.evaluate(() => window.finish());
  await cards.nth(2).locator(".card-dl").waitFor();
  await cards.first().locator("[data-local-only]").waitFor();
  assert.match(await cards.first().innerText(), /brochure-en.pdf/);
  assert.equal(await cards.locator("[data-local-only]").count(), 1);
  assert.equal(await cards.locator(".card-dl:enabled").count(), 3);
  await shot(c.locator("#conversation"), "history-pdf-fr");
  await c.reload();
  await cards.nth(1).locator(".card-dl").waitFor();
  assert.deepEqual(await cards.locator(".card-name").allTextContents(), ["brochure-fr.pdf", "brochure-es.pdf"]);
  assert.equal(await cards.locator("[data-local-only]").count(), 0);
  assert.equal(await cards.locator(".card-dl:enabled").count(), 2);
  await c.fill("#composer-input", "Cobalt brouillon");
  for (const page of [b, c]) {
    const p = await page.evaluate(async () => {
      const ws = await import("/static/workspace.js");
      const panel = ws.syncPanel();
      return { disk: JSON.stringify([localStorage, sessionStorage]), sync: ws.syncing(),
        active: panel.querySelector("#sync-on")?.checked, extra: panel.querySelector("#ws-sync-extra")?.checked };
    });
    assert.ok(!p.disk.includes("Cobalt") && p.active && p.extra === false && !p.sync);
  }
  // An older successful save must not make a different chat look synced after a rejection.
  await b.click("#btn-new");
  await send(b, "Cobalt limite");
  await b.evaluate(() => window.finish());
  await b.locator("#history-settings").filter({hasText: "Cet onglet uniquement"}).waitFor();
  await b.locator(".toast").filter({hasText:"ne sont pas enregistrées"}).waitFor();
  await b.locator(".file-card [data-local-only]").filter({hasText:"pas enregistré dans l’historique"}).waitFor();
  assert.ok(await b.locator(".file-card .card-dl").isEnabled());
  assert.equal(docs.size, 2);
  await row(b, "Dossier Cobalt").click();
  await b.locator("#history-settings").filter({hasText:"Historique enregistré"}).waitFor();
  // Leaving the rejected edit behind requires confirmation. Cancelling
  // keeps the tab and the account open, a second attempt accepts the loss.
  let warnings = 0;
  b.on("dialog", async d => {
    assert.equal(d.type(), "confirm");
    if (++warnings === 1) await d.dismiss(); else await d.accept();
  });
  await b.evaluate(async () => (await import("/static/account.js")).signOutNow());
  assert.equal(warnings, 1);
  assert.equal(email, user);
  const navigated = Promise.all([b, c].map(page => page.waitForEvent("framenavigated", frame => frame === page.mainFrame())));
  await b.evaluate(async () => { void (await import("/static/account.js")).signOutNow(); });
  await navigated;
  assert.equal(warnings, 2);
  for (const page of [b, c]) {
    await page.locator("#composer-input").waitFor();
    assert.ok(!(await page.locator("body").innerText()).includes("Cobalt"));
    assert.equal(await page.inputValue("#composer-input"), "");
  }
  email = "beta@example.test";
  await b.reload();
  await b.waitForFunction(async () => (await import("/static/workspace.js")).historyOn());
  assert.equal(await row(b, "Cobalt").count(), 0);
  assert.deepEqual(errors, []);
  assert.deepEqual(forbidden, []);
  assert.equal(docs.size, 2);
  await context.close();
  console.log("Account-only history: two tabs, live recovery, quota outage, reload, logout, next account OK");
}

// A shared computer may contain personal data from a visitor or an older release.
// Neither the initial pull nor the first explicit edit may adopt any of it.
async function extendedDefaults(browser, url) {
  const options = { locale: "fr-FR", viewport: { width: 1360, height: 900 } };
  const ctx = await browser.newContext(options);
  ctx.setDefaultTimeout(12000);
  const writes = [], decisions = [], errors = [];
  const marker = "AmbreVisiteur";
  const name = "Projet Rubis";
  const about = "Rubis comptabilité";
  const inspect = c => {
    c.on("request", req => {
      const path = new URL(req.url()).pathname;
      if (req.method() === "GET") return;
      if (path === "/api/workspace/consent") decisions.push(req.postDataJSON());
      if (path.startsWith("/api/workspace/") || path === "/api/chat") writes.push([path, req.postData()]);
    });
    c.on("page", p => p.on("pageerror", e => errors.push(e.message)));
  };
  inspect(ctx);
  try {
    const a = await ctx.newPage();
    await a.addInitScript(m => {
      if (window !== window.top || location.hostname !== "127.0.0.1" || localStorage.getItem("bird.prefs")) return;
      localStorage.setItem("bird.prefs", JSON.stringify({ welcomed:true, lang:"fr", custom:{on:true, about:m, style:m} }));
      localStorage.setItem("bird.brief.city", m);
      localStorage.setItem("bird.ledger", JSON.stringify([{conv:m, ts:1, prompt_tokens:98765432}]));
      localStorage.setItem("bird.footprint.totals", JSON.stringify({v:1, real:{n:1, tokensIn:98765432}}));
      localStorage.setItem("bird.requests", JSON.stringify([{id:"rvisitor1", name:m, cmd:"ambre", text:m, at:1, used:1}]));
      localStorage.setItem("bird.projects", JSON.stringify([{id:"pvisitor", name:m, instructions:m, created:1, updated:1, files:[]}]));
    }, marker);
    await a.goto(url);
    await navTo(a, "#nav-account");
    await a.fill("#acct-email-panel", "rubis@example.test");
    await a.click("#account-panel .acct-go");
    const preferences = a.waitForResponse(r => r.url().endsWith("/api/workspace/prefs") && r.request().method()==="GET");
    await a.fill("#acct-code-panel", "123456");
    assert.ok((await preferences).ok());
    await a.locator("#account-panel").waitFor({state:"hidden"});
    assert.equal(await a.locator("#ws-consent[open]").count(), 0);
    assert.deepEqual(writes.map(([p])=>p), [], "No first-login upload");
    await a.fill("#composer-input", "Question Rubis");
    await a.click("#btn-send");
    await a.locator("#conversation").getByText(/bien reçu/).first().waitFor();
    await a.locator("#history-settings").filter({hasText:"Historique enregistré"}).waitFor();
    assert.equal(await a.locator("#ws-consent[open]").count(), 0);
    assert.deepEqual(decisions, []);
    const chat = writes.filter(([path]) => path === "/api/chat");
    assert.equal(chat.length, 1);
    assert.ok(!JSON.parse(chat[0][1]).home, "A new account must not send a previous visitor’s town");
    // A reply may update this account's usage counters, never a guest ledger.
    for (const [path, body] of writes) {
      if (path === "/api/chat" || path.startsWith("/api/workspace/convs/")) continue;
      assert.equal(path, "/api/workspace/prefs");
      const { prefs } = JSON.parse(body);
      assert.deepEqual(Object.keys(prefs), ["footprint"]);
      assert.ok(!prefs.footprint.ledger);
    }
    await a.click("#history-settings");
    await settingsSection(a, "#ws-sync");
    assert.ok(await a.isChecked("#sync-on") && await a.isChecked("#ws-sync-extra"));
    assert.ok(await a.isChecked("#ws-footprint"));
    await settingsSection(a, "#pz-on");
    assert.equal(await a.inputValue("#pz-about"), "");
    assert.equal(await a.inputValue("#pz-style"), "");
    const edited = a.waitForResponse(r => r.url().endsWith("/api/workspace/prefs") &&
      r.request().method()==="PUT" && r.request().postDataJSON().prefs.custom?.about===about);
    if (!await a.isChecked("#pz-on")) await a.click("#pz-on");
    await a.fill("#pz-style", "Réponses courtes.");
    await a.fill("#pz-about", about);
    const result = await edited;
    assert.ok(result.ok());
    assert.equal(result.request().postDataJSON().prefs.custom.style, "Réponses courtes.");
    assert.doesNotMatch(JSON.stringify(result.request().postDataJSON().prefs), /AmbreVisiteur|98765432/);
    await a.click("#btn-new");
    await a.click('.prj-side [data-act="prj-new"]');
    await a.fill("#prj-name", name);
    const created = a.waitForResponse(r => r.url().includes("/api/workspace/projects/") && r.request().method()==="PUT");
    await a.click('[data-act="prj-save"]');
    const saved = await created;
    assert.ok(saved.ok() && saved.request().postData().includes(name));
    assert.deepEqual(decisions, []);
    // Fresh browser storage: the second device must get both values from the account.
    const device = await browser.newContext({...options, storageState:{cookies:await ctx.cookies(), origins:[]}});
    device.setDefaultTimeout(12000);
    inspect(device);
    try {
      const b = await device.newPage();
      await b.goto(url);
      await firstWelcome(b);
      assert.deepEqual(decisions, []);
      await b.locator("#prj-side-list").getByText(name,{exact:true}).waitFor();
      await b.locator("#conv-list .conv-open").filter({hasText:"Question Rubis"}).first().waitFor();
      await b.click("#history-settings");
      await settingsSection(b, "#pz-on");
      await b.waitForFunction(t => document.getElementById("pz-about")?.value===t, about);
      assert.equal(await b.inputValue("#pz-style"), "Réponses courtes.");
      assert.equal(await b.locator("#ws-consent[open]").count(), 0);
      assert.doesNotMatch(await b.locator("body").innerText(), /AmbreVisiteur/);
    } finally { await device.close(); }
    await a.click("#history-settings");
    await settingsSection(a, "#ws-sync");
    for (const full of [false,true]) {
      const changed = a.waitForResponse(r => r.url().endsWith("/api/workspace/consent"));
      await a.locator("#ws-sync-extra").press("Space");
      const response = await changed;
      assert.ok(response.ok());
      const profile = await response.json();
      assert.equal(profile.sync.on, full);
      assert.equal(!!profile.sync.history, !full);
      assert.ok(!profile.memory.on && profile.sync.decided);
      assert.ok(full ? decisions.at(-1).sync : decisions.at(-1).history);
      await a.locator("#ws-sync-extra:enabled" + (full?":checked":":not(:checked)")).waitFor();
      assert.ok(await a.isChecked("#sync-on"));
      await a.reload();
      await settingsSection(a, "#ws-sync");
      await a.locator("#ws-sync-extra:enabled").waitFor();
      assert.equal(await a.isChecked("#ws-sync-extra"), full);
      if (full) assert.ok(await a.isChecked("#ws-footprint"));
      else assert.equal(await a.locator("#ws-footprint").count(), 0);
      await a.locator("#conv-list .conv-open").filter({hasText:"Question Rubis"}).first().waitFor({state:"attached"});
    }
    assert.equal(decisions.length,2);
    await a.locator("#prj-side-list").getByText(name,{exact:true}).waitFor({state:"attached"});
    const logout = a.waitForEvent("framenavigated", frame => frame===a.mainFrame());
    await a.evaluate(async () => { void (await import("/static/account.js")).signOutNow(); });
    await logout;
    await a.locator("#composer-input").waitFor();
    assert.doesNotMatch(await a.locator("body").innerText(), /Rubis/);
    assert.equal(await a.evaluate(() => JSON.stringify([localStorage,sessionStorage]).includes("Rubis")), false);
    assert.ok(!writes.some(([,body]) => /AmbreVisiteur|98765432/.test(body)),
      "No guest content in settings, projects, footprint or signed-in chat");
    assert.ok(!writes.some(([p]) => p.includes("/memory/")));
    assert.deepEqual(errors, []);
    console.log("New account: isolated guest data, project and preference restore, explicit history-only and full sync OK");
  } finally { await ctx.close(); }
}

// Let the real server issue the receipt and retain the SSE frames. Only this
// page loses its reader, immediately after the chat headers arrive.
async function loseReader(page) {
  await page.evaluate(() => {
    const original = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      const reply = await original(input, init);
      if (new URL(input, location.href).pathname !== "/api/chat") return reply;
      window.issued = reply.headers.get("X-Bird-Turn");
      return new Response(new ReadableStream({ start(c) {
        init.signal.addEventListener("abort", () => c.error(init.signal.reason), { once: true });
      } }), { headers: reply.headers });
    };
  });
}

async function coldReopen(browser, url) {
  const prompt = "Dossier Topaze", posts = [], reads = [], errors = [];
  let cookies = [], receipt, chat;
  for (const phase of ["send", "recover", "reopen"]) {
    // Nothing crosses the restart except the session cookie. No peer tab,
    // navigation marker, app cache, saved context or IndexedDB.
    const mobile = phase === "recover";
    const ctx = await browser.newContext({locale:"fr-FR", viewport:{width:mobile ? 360 : 1280,height:840},
      isMobile:mobile, hasTouch:mobile, colorScheme:mobile ? "dark" : "light",
      storageState:{cookies, origins:[]}});
    try {
      const page = await ctx.newPage();
      page.setDefaultTimeout(20000);
      page.on("pageerror", e => errors.push(e.message));
      page.on("request", r => {
        if (new URL(r.url()).pathname === "/api/chat") posts.push(r.postDataJSON());
      });
      await page.addInitScript(() => {
        if (window === window.top && location.hostname === "127.0.0.1")
          localStorage.setItem("bird.prefs", JSON.stringify({welcomed:true,lang:"fr"}));
      });
      await page.route(u => u.pathname === "/api/chat/resume", route => {
        const req = route.request(), params = new URL(req.url()).searchParams;
        reads.push([phase, req.method(), params.get("turn"), params.get("after")]);
        if (reads.length <= 2) return route.fulfill({status:404,json:{detail:{code:"turn_gone"}}});
        return route.continue();
      });
      await page.goto(url);
      if (phase === "send") {
        await navTo(page, "#nav-account");
        await page.fill("#acct-email-panel", "topaze@example.test");
        await page.click("#account-panel .acct-go");
        const ready = page.waitForResponse(r => r.ok() && r.url().endsWith("/api/workspace/prefs"));
        await page.fill("#acct-code-panel", "123456");
        await ready;
        await page.locator("#account-panel").waitFor({state:"hidden"});
        await loseReader(page);
        const checkpoint = page.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
          r.url().includes("/api/workspace/convs/") && r.request().postDataJSON().conv.turns.at(-1)?.resume?.id);
        await page.fill("#composer-input", prompt);
        await page.click("#btn-send");
        const put = await checkpoint;
        chat = put.url();
        receipt = await page.evaluate(() => window.issued);
        assert.ok(receipt);
        assert.equal(put.request().postDataJSON().conv.turns.at(-1).resume.id, receipt);
        assert.equal(posts[0].sync_history, true);
        assert.equal(posts[0].history_id, new URL(chat).pathname.split("/").at(-1));
      } else {
        if (mobile) await page.locator("#btn-menu").tap();
        const row = page.locator("#conv-list .conv-open").filter({hasText:prompt});
        await row.waitFor();
        assert.equal(await page.locator("#conversation .turn-bird").count(), 0);
        const persisted = phase === "recover" && page.waitForResponse(r => r.ok() && r.url() === chat &&
          r.request().method() === "PUT" && r.request().postDataJSON().conv.turns.at(-1)?.status === "done");
        if (mobile) await row.tap();
        else await row.press("Enter");
        const reply = page.locator("#conversation:not(.is-busy) .turn-bird");
        await reply.getByText(/bien reçu/).waitFor();
        assert.equal(await reply.count(), 1);
        assert.equal(await page.locator("#conversation .turn-user").count(), 1);
        if (persisted) {
          const turns = (await persisted).request().postDataJSON().conv.turns;
          assert.equal(turns.length, 2);
          assert.ok(!turns[1].resume?.id);
        }
        assert.deepEqual(reads, Array(3).fill(["recover","GET",receipt,"0"]));
        await shot(reply, "history-cold-" + phase);
      }
      const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]));
      assert.ok(!storage.includes(prompt) && !storage.includes(receipt));
      cookies = (await ctx.cookies()).filter(c => c.name === "bird_s");
      assert.equal(cookies.length, 1);
      assert.equal(posts.length, 1);
    } finally { await ctx.close(); }
  }
  assert.deepEqual(errors, []);
  console.log("Account restart: two transient misses, original stream recovered and saved, one chat POST");
}

async function localServer(browser) {
  const project = path.resolve(__dirname, "../..");
  const socket = createServer().listen(Number(process.env.HISTORY_PORT || 0), "127.0.0.1");
  await once(socket, "listening");
  const port = socket.address().port, url = "http://127.0.0.1:" + port;
  await new Promise(resolve => socket.close(resolve));
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([name]) => ["PATH", "HOME", "LANG", "TMPDIR", "SystemRoot"].includes(name)));
  const server = spawn(process.env.PYTHON || path.join(project, ".venv/bin/python"),
    ["-IB", "tests/fixtures/account_server.py", "--port", String(port), "--account-history", "--personalize", "--messages", "100"],
    { cwd: project, env, stdio: ["ignore", "ignore", "inherit"] });
  const context = await browser.newContext({ locale: "fr-FR", viewport: { width: 1400, height: 900 } });
  context.setDefaultTimeout(10000);
  const errors = [], sent = [], choices = [];
  try {
    for (let i = 0; i < 100; ++i) {
      if (server.exitCode !== null) throw Error("Account fixture did not start");
      if (await fetch(url + "/api/health").then(r => r.ok, () => false)) break;
      await sleep(150);
    }
    await coldReopen(browser, url);
    await context.addInitScript(() => {
      if (window === window.top && location.hostname === "127.0.0.1")
        localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
    });
    context.on("request", r => {
      if (r.method() === "PUT" && r.url().includes("/api/workspace/")) sent.push(r.postData());
      if (r.url().endsWith("/api/workspace/consent")) choices.push(r.postDataJSON());
    });
    context.on("page", p => p.on("pageerror", e => errors.push(e.message)));
    const a = await context.newPage(), b = await context.newPage();
    await Promise.all([a.goto(url), b.goto(url)]);
    await b.locator("#composer-input").waitFor();
    const guest = a.waitForRequest(r => r.url().endsWith("/api/chat") && r.method() === "POST");
    await a.fill("#composer-input", "Question avant connexion");
    await a.click("#btn-send");
    await a.locator("#conversation").getByText(/bien reçu/).first().waitFor();
    const body = (await guest).postDataJSON();
    assert.ok(!("sync_history" in body) && !("history_id" in body));
    await a.click("#btn-new");
    await a.fill("#composer-input", "Premier dossier Platine");
    await navTo(a, "#nav-account");
    await a.fill("#acct-email-panel", "platinum@example.test");
    await a.click("#account-panel .acct-go");
    await a.fill("#acct-code-panel", "123456");
    await a.locator("#conversation").getByText(/bien reçu/).first().waitFor();
    const notice = a.locator(".toast").filter({ hasText: "Bird enregistre désormais" });
    await notice.waitFor();
    assert.equal(await notice.locator(".toast-action").count(), 1);
    assert.deepEqual(choices, []);
    const initial = await b.request.get(url + "/api/workspace", { headers: { Origin: url } });
    assert.ok(initial.ok());
    const profile = await initial.json();
    assert.ok(profile.sync.on && profile.sync.default_on && !profile.sync.history && !profile.sync.decided);
    assert.ok(profile.sync.footprint && !profile.perso.recall);
    assert.ok(!profile.memory.on && !profile.memory.decided && !profile.ask);
    for (const page of [a, b]) assert.equal(await page.locator("#ws-consent[open]").count(), 0);
    await b.locator("#conv-list .conv-open").filter({ hasText: "Platine" }).first().click();
    await b.locator("#conversation").getByText(/bien reçu/).first().waitFor();
    await b.locator("#history-settings").filter({ hasText: "Historique enregistré" }).waitFor();
    await shot(b.locator("#conv-list"), "history-sidebar-fr");
    assert.ok(sent.length && !sent.some(text => text.includes("Question avant connexion")));
    for (const body of sent.map(text => JSON.parse(text))) {
      if (body.conv?.turns?.length) continue;
      assert.deepEqual(Object.keys(body.prefs || {}), ["footprint"]);
      assert.ok(!body.prefs.footprint.ledger);
    }
    assert.deepEqual(choices, []);
    assert.equal(await b.locator("#conv-list .conv-open").count(), 1);
    // Memory stays off by default. Even explicitly enabled it must not read guest turns.
    await a.click("#history-settings");
    await settingsSection(a, "#settings-memory");
    await a.click("#mem-on");
    const extraction = a.waitForRequest(r => r.url().endsWith("/api/workspace/memory/refresh"));
    await a.click('[data-act="mem-now"]');
    assert.deepEqual((await extraction).postDataJSON().excerpt.map(item => item.t), ["Premier dossier Platine"]);
    assert.deepEqual(choices, [{ memory:true, v:1 }]);
    // Drop the reader just after a real POST has returned its headers.
    // The local API still generates and retains the actual SSE frames.
    const calls = [];
    context.on("request", r => {
      if (new URL(r.url()).pathname === "/api/chat") calls.push(r.method());
    });
    await a.click("#btn-new");
    await loseReader(a);
    const saved = a.waitForResponse(r => r.ok() && r.request().method() === "PUT" &&
      r.url().includes("/api/workspace/convs/") && r.request().postDataJSON().conv.turns.at(-1).resume?.id);
    await a.fill("#composer-input", "Question avant coupure");
    await a.click("#btn-send");
    const checkpoint = await saved;
    const token = await a.evaluate(() => window.issued);
    assert.ok(token);
    const copy = await b.request.get(checkpoint.url(), { headers: { Origin: url } });
    assert.equal(copy.status(), 200);
    const turn = (await copy.json()).conv.turns.at(-1);
    assert.equal(turn.resume.id, token);
    assert.equal(turn.error.code, "dropped");
    assert.ok(!await a.evaluate(key => JSON.stringify([localStorage, sessionStorage]).includes(key), token));
    await context.setOffline(true);
    await a.close();
    await context.setOffline(false);
    const found = b.waitForResponse(r => r.ok() && r.url().includes("/api/chat/resume?turn=" + token));
    await b.reload();
    await found;
    await b.locator("#conversation").getByText("Question avant coupure", { exact: true }).waitFor();
    await b.locator("#conversation").getByText(/bien reçu/).first().waitFor();
    assert.deepEqual(calls, ["POST"]);
    await b.goto(url + "/#reglages-donnees");
    await settingsSection(b, "#ws-sync");
    assert.ok(await b.isChecked("#sync-on"));
    assert.ok(await b.isChecked("#ws-sync-extra") && await b.isChecked("#ws-footprint"));
    assert.equal(await b.locator(".toast").filter({ hasText: "Bird enregistre désormais" }).count(), 0);
    await shot(b.locator("#ws-sync"), "history-account-fr");
    const mobile = await browser.newContext({
      storageState: { cookies: await context.cookies(), origins: [] }, locale: "en-GB",
      isMobile: true, hasTouch: true, viewport: { width: 360, height: 780 }, colorScheme: "dark",
    });
    try {
      const phone = await mobile.newPage();
      phone.setDefaultTimeout(10000);
      phone.on("pageerror", e => errors.push(e.message));
      await phone.addInitScript(() => {
        if (window === window.top && location.hostname === "127.0.0.1")
          localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "en", theme: "dark" }));
      });
      await phone.goto(url + "/#reglages-donnees");
      await settingsSection(phone, "#ws-sync");
      await phone.locator("#ws-sync-extra").waitFor();
      assert.ok(await phone.isChecked("#ws-sync-extra"));
      assert.ok(await phone.isChecked("#sync-on") && await phone.isChecked("#ws-footprint"));
      assert.equal(await phone.locator(".toast").filter({ hasText: "Bird now saves" }).count(), 0);
      assert.ok(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await shot(phone.locator("#ws-sync"), "history-account-en-mobile");
      await phone.tap("#sync-on");
      await phone.locator("#ws-sync button").filter({ hasText: "Cancel" }).tap();
      assert.ok(await phone.isChecked("#sync-on"));
    } finally { await mobile.close(); }
    const peer = await context.newPage();
    await peer.goto(url);
    await peer.locator("#conv-list .conv-open").filter({ hasText: "Platine" }).first().waitFor();
    await b.locator("#sync-on").press("Space");
    assert.ok(await b.locator("#ws-off-keep").evaluate(el => el === document.activeElement));
    await b.locator("#ws-sync button").filter({ hasText: "Désactiver seulement" }).click();
    await b.locator("#sync-on:not(:checked)").waitFor({ state: "attached" });
    await peer.locator("#history-settings").filter({ hasText: "Activer la sauvegarde" }).waitFor();
    await b.goto(url);
    await b.click("#history-settings");
    assert.ok(!await b.isChecked("#sync-on"));
    assert.equal(await b.locator("#ws-sync-extra").count(), 0);
    await b.click("#sync-on");
    await b.locator("#conv-list .conv-open").filter({ hasText: "Platine" }).first().waitFor({ state: "attached" });
    await peer.locator("#conv-list .conv-open").filter({ hasText: "Platine" }).first().waitFor();
    assert.ok(choices.at(-1).history && choices.at(-1).history_after && !choices.at(-1).sync);
    await b.locator("#ws-sync-extra:enabled:not(:checked)").waitFor();
    assert.equal(await peer.evaluate(async () => (await import("/static/workspace.js")).syncing()), false);
    const signedOut = Promise.all([b, peer].map(page => page.waitForEvent("framenavigated", frame => frame === page.mainFrame())));
    await b.evaluate(async () => { void (await import("/static/account.js")).signOutNow(); });
    await signedOut;
    for (const page of [b, peer]) {
      await page.locator("#composer-input").waitFor();
      assert.equal(await page.locator("#conv-list .conv-open").count(), 0);
    }
    await navTo(b, "#nav-account");
    await b.fill("#acct-email-panel", "platinum@example.test");
    await b.click("#account-panel .acct-go");
    await b.fill("#acct-code-panel", "123456");
    for (const page of [b, peer]) {
      await page.locator("#conv-list .conv-open").filter({ hasText: "Platine" }).first().click();
      await page.locator("#conversation").getByText(/bien reçu/).first().waitFor();
      assert.equal(await page.locator("#ws-consent[open]").count(), 0);
      assert.ok(!await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]).includes("Platine")));
    }
    assert.ok(!sent.some(text => text.includes("Question avant connexion")));
    assert.deepEqual(errors, []);
    console.log("Account server: default sync, guest isolation, sign-in with draft, opt-out, restore and re-login in two tabs OK");
    await extendedDefaults(browser, url);
    for (const later of [false, true]) {
      const phone = await browser.newPage({ locale: "en-GB", viewport: { width: 360, height: 780 },
        isMobile: true, hasTouch: true, colorScheme: "dark" });
      phone.setDefaultTimeout(12000);
      const decisions = [], transfers = [];
      phone.on("request", r => {
        if (r.method() === "PUT" && r.url().includes("/api/workspace/")) transfers.push(r.url());
        if (r.url().endsWith("/api/workspace/consent")) decisions.push(r.postDataJSON());
      });
      await phone.addInitScript(() => {
        if (window === window.top && location.hostname === "127.0.0.1")
          localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "en", theme: "dark" }));
      });
      await phone.goto(url);
      await navTo(phone, "#nav-account");
      await phone.fill("#acct-email-panel", (later ? "later" : "no") + "@example.test");
      await phone.tap("#account-panel .acct-go");
      await phone.fill("#acct-code-panel", "123456");
      const notice = phone.locator(".toast").filter({ hasText: "Bird now saves" });
      await notice.waitFor();
      assert.equal(await phone.locator("#ws-consent[open]").count(), 0);
      assert.deepEqual(decisions, []);
      await shot(notice, "history-notice-mobile-en");
      await notice.locator(".toast-action").tap();
      await phone.locator("#ws-sync-extra").waitFor();
      assert.ok(await phone.isChecked("#sync-on"));
      // Reproduce a decision recorded by an earlier release of the account UI.
      const prior = later ? { sync: "later", v: 1 } : { history: false, v: 1 };
      const previous = await phone.evaluate(async body => {
        const { ownerHeaders } = await import(new URL("workspace.js", document.querySelector('script[src*="/app.js"]').src));
        const response = await fetch("/api/workspace/consent", { method:"POST",
          headers: { ...ownerHeaders(), "Content-Type":"application/json" }, body: JSON.stringify(body) });
        return response.json();
      }, prior);
      assert.ok(previous.sync && !previous.sync.on && !previous.sync.history);
      assert.deepEqual(decisions, [prior]);
      await phone.goto(url);
      await phone.locator("#history-settings").waitFor({ state: "attached" });
      assert.equal(await phone.locator("#ws-consent[open]").count(), 0);
      assert.deepEqual(transfers, []);
      await phone.fill("#composer-input", "Private draft");
      await phone.tap("#btn-send");
      await phone.locator("#conversation").getByText(/bien reçu/).first().waitFor();
      if (!await phone.locator("#history-settings").isVisible()) await phone.tap("#btn-menu");
      if (!later) await shot(phone.locator("#history-settings"), "history-setting-mobile-en");
      await phone.tap("#history-settings");
      await phone.locator("#sync-on").waitFor();
      assert.equal(await phone.locator("#ws-sync-extra").count(), 0);
      await phone.tap("#sync-on");
      await phone.locator("#ws-sync-extra:enabled:not(:checked)").waitFor();
      assert.deepEqual(decisions.at(-1), { history: true, v: 1 });
      assert.deepEqual(transfers, []);
      await phone.reload();
      await phone.locator("body.ready").waitFor();
      assert.equal(await phone.locator("#conv-list .conv-open").count(), 0);
      assert.deepEqual(transfers, []);
      assert.deepEqual(decisions, [prior, { history: true, v: 1 }]);
      if (!later) {
        await settingsSection(phone, "#ws-sync");
        await phone.tap("#sync-on");
        await phone.tap("#ws-off-wipe");
        await phone.locator("#ws-wipe-go").waitFor();
        assert.ok(await phone.isChecked("#sync-on"));
        assert.ok(await phone.locator("#ws-wipe-cancel").evaluate(el => el === document.activeElement));
        const receipt = phone.waitForResponse(r => r.url().endsWith("/api/workspace") && r.request().method() === "GET");
        await phone.tap("#ws-wipe-go");
        const cleared = await (await receipt).json();
        assert.ok(cleared.sync.history_after && !cleared.sync.history && !cleared.sync.on);
        await phone.tap("#sync-on");
        await phone.locator("#ws-sync-extra:enabled:not(:checked)").waitFor();
        assert.deepEqual(decisions.at(-1), { history: true, history_after: cleared.sync.history_after, v: 1 });
        assert.deepEqual(transfers, []);
      }
      await phone.close();
    }
    console.log("Mobile: explicit history refusal and deferral, no chat or preference upload OK");
  } finally {
    await context.close();
    server.kill();
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || process.env.BROWSER_PATH || undefined });
  try {
    await test(browser, { handoff:true });
    await test(browser, { handoff:true, phone:true });
    await test(browser, { background: true });
    await test(browser);
    await localServer(browser);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
