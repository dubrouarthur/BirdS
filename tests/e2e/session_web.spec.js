// BIRD_URL=... node tests/e2e/session_web.spec.js — local demo, scripted turns, synthetic project API.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../birds/web/static");
const id = "cp_" + "a".repeat(32);
const noWeb = "cp_" + "c".repeat(32);
const html = `<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="stylesheet" href="/static/app.css">
  <div class="app"><div class="main"><header class="top"></header><div id="conversation"></div></div></div>
  <div id="live" class="sr-only" role="status" aria-live="polite"></div>
  <div id="toasts"></div><span id="md-slot"><button id="md-button"></button></span>`;

async function scenario(browser, width, height, lang, theme, capacity = "", cloud = null) {
  const page = await browser.newPage({ viewport: { width, height }, isMobile: width < 600, hasTouch: width < 600 });
  const errors = [], sent = [], settings = new Set(), models = [];
  let reject = true, packages = true, chatReads = 0, account = "", created = 0;
  page.setDefaultTimeout(15000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", async (route) => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== "http://bird.test") return route.abort();
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html", body: html });
    if (url.pathname.startsWith("/static/")) {
      if (url.pathname.includes("env-settings.")) settings.add(path.extname(url.pathname));
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      if (file.startsWith(root + path.sep) && fs.existsSync(file)) return route.fulfill({ path: file });
    }
    if (url.pathname === "/api/session/state") {
      for (const key of ["x-bird-token", "x-bird-endpoint", "x-bird-model"]) assert.ok(!(key in req.headers()));
      const project = req.postDataJSON().project;
      if (project === "cp_" + "d".repeat(32)) return route.fulfill({status:404, json:{}});
      if (!project) {
        chatReads++;
        if (account === "error") return route.fulfill({status:503, json:{}});
        if (account) return route.fulfill({json:{v:1,environment:{etag:account, mode:"online",
          kind:"dedicated",state:"unavailable",issue:account,can_configure_project:true}}});
        return route.fulfill({json:{v:1,environment:{etag:"account",id:"atelier",name:"Atelier",kind:"dedicated",
          mode:"online",place:lang === "fr" ? "Ordinateur isolé réservé à votre compte" : "Isolated computer reserved for your account",
          state:"ready",tools:["browser"],network:{level:"none",declared:"none"}}}});
      }
      const web = req.postDataJSON().project === id ? { mode: "ask", hosts: [], max_hosts: 8 } : null;
      const { model } = req.postDataJSON();
      models.push(model);
      if (model !== "bird-35b") return route.fulfill({ json: { v: 1, environment: {
        etag:"e2", name:"Atelier", kind:"dedicated", mode:"online", public_web:web, package_access:web ? packages : undefined, state:"unavailable", issue:"model",
      } } });
      return route.fulfill({ json: { v: 1, environment: { etag: "e1", name: "Atelier", kind: "dedicated", mode: "online",
        place: "Atelier", state: cloud?.idle ? "none" : "ready", network: { level: "none", declared: "none",
          registries: lang === "en" ? ["npm", "pypi"] : [] }, public_web: web,
          package_access:web ? packages : req.postDataJSON().project === noWeb ? false : undefined } } });
    }
    if (url.pathname === "/api/code/project/new") {
      assert.equal(req.postDataJSON().files[0].path, "README.md");
      created++;
      return route.fulfill({json:{project:id, name:"Loire", branch:"main"}});
    }
    if (url.pathname === "/api/session/environment") {
      assert.equal(req.method(), "POST");
      assert.equal(req.headers()["x-session-test"], "1");
      for (const key of ["x-bird-token", "x-bird-endpoint", "x-bird-model"]) assert.ok(!(key in req.headers()));
      const body = req.postDataJSON();
      if (!cloud) {
        assert.deepEqual(body, { project: body.project });
        return route.fulfill({ status:404, json:{} });
      }
      if (!body.revision) {
        assert.deepEqual(body, { project:id });
        return route.fulfill({ json:cloud.data });
      }
      sent.push(body);
      if (cloud.reject) return route.fulfill({status:cloud.reject, json:{ detail: { code:"invalid_secret", trace:cloud.key } }});
      return route.fulfill({ json:cloud.data });
    }
    if (url.pathname === "/api/session/public-web") {
      assert.equal(cloud, null);
      assert.equal(req.method(), "POST");
      assert.equal(req.headers()["x-session-test"], "1");
      const body = req.postDataJSON();
      sent.push(body);
      if (reject === "mismatch") return route.fulfill({ json: { public_web: { mode: "ask", hosts: [], max_hosts: 8 } } });
      if (reject) return route.fulfill({ status: 400, json: { detail: { code: "invalid_web_policy" } } });
      if (body.project === noWeb) return route.fulfill({json:{package_access:body.packages}});
      if ("packages" in body) packages = body.packages;
      return route.fulfill({ json: { public_web: { mode: body.mode || "auto", hosts: body.hosts || [], max_hosts: 8 }, package_access:packages } });
    }
    return route.fulfill({ json: {} });
  });
  const shot = async (label) => {
    if (process.env.SHOTS) await page.screenshot({ animations: "disabled", caret: "hide",
      path: path.join(process.env.SHOTS, width + "-" + label + ".png") });
  };
  await page.goto("http://bird.test");
  await page.evaluate(async ({ id, theme, lang, capacity, idle }) => {
    const { state } = await import("/static/core.js");
    const { mountSessionPanel } = await import("/static/session-panel.js");
    document.documentElement.dataset.theme = theme;
    document.documentElement.lang = lang;
    state.prefs.lang = lang;
    state.health = { session_panel: "1", modes: { server:true }, model_choice:true, model_state:"ready",
      models:[{id:"bird-35b", label:"Bird35B", available:true, default:true},
        {id:"ext-test", label:"Alternative", available:true}] };
    state.view = "chat";
    const info = capacity ? { studio: { project: true, atelier_fallback: capacity, atelier_limit: 2 } }
      : lang === "en" ? { engine: true } : { studio: { project: true, atelier_fallback: "confirmation" } };
    const turns = idle ? [] : [{ role: "assistant", status: "done", steps: [{ info }] }];
    state.conv = { id: "c1", turns, repo: { id, name: "Châteaux de la Loire", branch: "main" } };
    mountSessionPanel({ headers: () => ({ "Content-Type":"application/json", "X-Session-Test":"1",
      "X-Bird-Token":"private", "X-Bird-Endpoint":"https://private.invalid", "X-Bird-Model":"local-test" }) });
  }, { id, theme, lang, capacity, idle:cloud?.idle });
  const btn = page.locator('[data-key="env-web"]'), dialog = page.locator(".sp-web-modal");
  await page.locator("#btn-session").click();
  await btn.waitFor();
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".sp-web-link")).display === "flex");
  const block = page.locator('[data-block="environment"]');
  if (cloud) {
    await privateSettings({ page, width, btn, dialog, sent, shot, cloud });
    assert.deepEqual(errors, []);
    await page.close();
    return console.log("OK private workshop", width, lang);
  }
  assert.match(await block.innerText(), lang === "fr" ? /Sandbox privée prête/ : /Private sandbox ready/);
  const reason = { cap: /compte atteinte \(2\).*agent classique a pris le relais/, fleet: /All Workshops were busy.*classic agent took over/ };
  assert.match(await block.innerText(), reason[capacity] || (lang === "fr" ? /Agent classique avec confirmation/ : /Workshop agent/));
  assert.ok(await block.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  await shot(capacity || "panel");
  if (capacity) {
    assert.deepEqual(errors, []);
    await page.close();
    console.log("OK", width, lang, capacity);
    return;
  }
  // A changed model must invalidate the snapshot even if no turn was sent.
  assert.equal(models.at(-1), "bird-35b");
  await page.evaluate(async () => {
    const { state, savePrefs } = await import("/static/core.js");
    state.prefs.hostedModel = "ext-test";
    savePrefs();
  });
  await block.getByText(/modèle sélectionné|selected model/).waitFor();
  assert.equal(models.at(-1), "ext-test");
  assert.doesNotMatch(await block.innerText(), /Sandbox privée prête|Private sandbox ready|npm|ext-test|Factory/);
  assert.ok(await btn.isVisible());
  const automatic = page.waitForResponse(r => r.url().endsWith("/api/session/state") &&
    r.request().postDataJSON().model === "bird-35b-factory");
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.health.models = [{id:"bird-35b-factory", label:"Bird35B", default:true, available:true}];
    state.health.model_choice = false;
    state.prefs.hostedModel = "bird-35b";
    document.getElementById("md-button").dataset.model = "bird-35b-factory";
  });
  await automatic;
  assert.equal(models.at(-1), "bird-35b-factory", "automatic routing ignores an older saved selection");
  await page.evaluate(async () => {
    const { state, savePrefs } = await import("/static/core.js");
    state.health.models[0].id = "bird-35b";
    savePrefs();
  });
  await block.getByText(/Sandbox privée prête|Private sandbox ready/).waitFor();
  assert.equal(models.at(-1), "bird-35b");
  // The chosen repository owns the setting, even with an older canvas and a collapsed Environment section.
  await block.locator("h3 button").click();
  await page.locator(".sp-close").click();
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    const project = { id: "cp_" + "b".repeat(32), name: "Other", branch: "old" };
    state.conv.canvas = { active: "other", list: { other: { aid: "other", project } } };
    document.dispatchEvent(new CustomEvent("bird:project-environment"));
  });
  await btn.waitFor();
  assert.match(await block.innerText(), /Châteaux de la Loire/);
  assert.doesNotMatch(await block.innerText(), /Other/);
  assert.equal(settings.size, 0);
  await btn.click();
  assert.match(await dialog.locator("header").innerText(), /Châteaux de la Loire · main/);
  assert.deepEqual(settings, new Set([".js", ".css"]));
  const sw = dialog.getByRole("switch");
  const toggle = () => width < 600 ? sw.tap() : sw.press("Space");
  assert.equal(await sw.getAttribute("aria-checked"), "true");
  assert.match(await dialog.locator(".sp-web-terminal").innerText(),
    lang === "fr" ? /Sans accès direct au Web/ : /Downloads via npm and PyPI/);
  await shot("ask");
  await dialog.locator('[value="hosts"]').check();
  const input = dialog.locator("textarea"), submit = dialog.locator('[type="submit"]');
  await input.fill("https://docs.python.org/path");
  await submit.click();
  await dialog.locator('[role="alert"]').waitFor();
  assert.equal(sent.length, 0);
  await input.fill("docs.python.org\nFR.WIKIPEDIA.ORG");
  await submit.click();
  await dialog.locator('[role="alert"]').waitFor();
  assert.equal(sent.length, 1);
  assert.equal(await input.inputValue(), "docs.python.org\nFR.WIKIPEDIA.ORG");
  reject = false;
  await input.fill("docs.python.org\nfr.wikipedia.org");
  await shot("hosts");
  assert.ok(await dialog.evaluate((e) => e.scrollWidth <= e.clientWidth + 1));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await submit.click();
  await dialog.waitFor({ state: "hidden" });
  assert.deepEqual(sent[1], { project: id, mode: "hosts", hosts: ["docs.python.org", "fr.wikipedia.org"] });
  assert.match(await btn.innerText(), /2 /);
  await btn.click();
  assert.equal(await input.inputValue(), "docs.python.org\nfr.wikipedia.org");
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await page.waitForFunction(() => document.activeElement.matches(".sp-web-link"));
  await btn.click();
  await toggle();
  assert.equal(await sw.getAttribute("aria-checked"), "false");
  assert.equal(await dialog.locator("fieldset").isVisible(), false);
  await shot("off");
  await submit.click();
  await dialog.waitFor({ state: "hidden" });
  assert.deepEqual(sent[2], { project: id, mode: "off", hosts: [] });
  assert.match(await btn.innerText(), /Désactivé|Off/);
  await btn.click();
  await toggle();
  assert.equal(await dialog.locator('[value="ask"]').isChecked(), true);
  const auto = dialog.locator('[value="auto"]');
  if (width < 600) await auto.tap();
  else await dialog.locator('[value="ask"]').press("ArrowDown");
  assert.equal(await auto.isChecked(), true);
  assert.equal(sent.length, 3);
  await shot("auto");
  reject = "mismatch";
  await submit.click();
  await dialog.locator('[role="alert"]').waitFor();
  assert.match(await btn.innerText(), /Désactivé|Off/);
  reject = false;
  await submit.click();
  await dialog.waitFor({state:"hidden"});
  assert.deepEqual(sent[4], {project:id, mode:"auto", hosts:[]});
  assert.match(await btn.innerText(), /Automatique|Automatic/);
  await btn.click();
  await auto.waitFor();
  assert.equal(await auto.isChecked(), true);
  const registry = dialog.getByRole("checkbox");
  assert.equal(await registry.isChecked(), true);
  if (width < 600) await registry.tap();
  else await registry.press("Space");
  await shot("packages");
  await submit.click();
  await dialog.waitFor({state:"hidden"});
  assert.deepEqual(sent[5], {project:id, packages:false});
  await btn.click();
  assert.equal(await registry.isChecked(), false);
  assert.equal(await auto.isChecked(), true);
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv = { id: "c2", turns: [], repo: { id: "cp_" + "b".repeat(32), name: "Second", branch: "main" } };
    document.dispatchEvent(new CustomEvent("bird:turn"));
  });
  await dialog.waitFor({ state: "hidden" });
  await btn.waitFor({ state: "hidden" });
  await page.locator('[data-block="environment"]').getByText("Second").waitFor();
  assert.equal(sent.length, 6);
  // If the public reader is disabled by the operator the registry grant still belongs to the project.
  await page.evaluate(async (id) => {
    const { state } = await import("/static/core.js");
    state.conv = { id:"c3", turns:[], repo:{ id, name:"NPM", branch:"main" } };
    document.dispatchEvent(new CustomEvent("bird:turn"));
  }, noWeb);
  await btn.click();
  await dialog.waitFor();
  assert.equal(await sw.count(), 0);
  assert.equal(await registry.isChecked(), false);
  await registry.check();
  await submit.click();
  await dialog.waitFor({state:"hidden"});
  assert.deepEqual(sent[6], {project:noWeb, packages:true});
  // Losing the project must not borrow the account machine. A restored standalone
  // page check, on the other hand, may already have an attested private VM.
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv = {id:"c4", turns:[], repo:{id:"cp_"+"d".repeat(32), name:"Absent"}};
    document.dispatchEvent(new CustomEvent("bird:turn"));
  });
  await page.locator(".sp-status [data-key=env-retry]").waitFor({timeout:4000});
  assert.equal(chatReads,0);
  assert.equal(await block.count(),0);
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv = {id:"c5", turns:[{id:"t",role:"assistant",status:"running",
      steps:[{tool:"check_page",status:"running"}]}]};
    document.dispatchEvent(new CustomEvent("bird:turn"));
  });
  await block.getByText(lang === "fr" ? "Sandbox privée prête" : "Private sandbox ready").waitFor();
  assert.ok(chatReads > 0);
  assert.equal(await btn.count(),0);
  assert.doesNotMatch(await block.innerText(), /partagé|shared|Absent/i);
  await shot("account");
  // Discovery, a streamed file and a failed VM start all precede the first saved project.
  const configure = page.locator(".sp-settings");
  assert.equal(await configure.isVisible(),false);
  account = "idle";
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    const { mountRepoPicker } = await import("/static/repo-picker.js");
    const bar = document.body.appendChild(document.createElement("div"));
    bar.style.cssText = "position:fixed;bottom:8px;left:8px";
    state.online = true;
    state.conv = {id:"loire",turns:[{role:"assistant",status:"running",id:"site",
      workStep:{n:11},steps:[{tool:"lookup_entity",status:"done"}]}]};
    mountRepoPicker(bar.appendChild(document.createElement("span")));
    document.dispatchEvent(new Event("bird:turn"));
  });
  const choose = block.locator('[data-key="env-project"]');
  await choose.waitFor();
  assert.match(await block.innerText(), /À la demande|On demand/);
  assert.doesNotMatch(await block.innerText(), /inconnu|unknown|partagé|shared|privée prête|private sandbox ready|publique prête|public sandbox ready/i);
  assert.match(await choose.innerText(), /Web.*API|web.*API/);
  assert.match(await configure.getAttribute("aria-label"), /Paramètres de la sandbox|Sandbox settings/);
  assert.ok(await configure.isVisible());
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv.turns[0].canvasLive = {aid:"site",phase:"stream"};
    state.conv.canvas = {active:"site",list:{site:{aid:"site",kind:"code",versions:[],
      draft:{kind:"code",code:{files:[{name:"index.html",text:"<main>".repeat(127)}]}}}}};
    document.dispatchEvent(new Event("bird:turn"));
  });
  await block.getByText(/rédige le code|writing the code/).waitFor();
  await shot("before-project");
  const refresh = block.locator('[data-key="env-refresh"]');
  account = "starting";
  await refresh.click();
  await block.getByText(/Démarrage en cours|^Starting$/).waitFor();
  account = "error";
  await refresh.click();
  const retry = page.locator('.sp-status [data-key="env-retry"]');
  await retry.waitFor();
  assert.equal(await configure.isVisible(),false);
  account = "cap";
  await retry.click();
  await block.getByText(/Limite d’environnements|Private environment limit/).waitFor();
  assert.ok(await choose.isVisible());
  assert.ok(await block.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await shot("before-project-limit");
  // Without a project « Configurer » opens the account's VM settings (Réglages › Sandbox) in a dialog, never the Git
  // menu (seen in production on 17/12/2026). Signed out here: the dialog says how to reach them.
  await configure.click();
  const vm = page.locator(".sbx-dialog");
  await vm.waitFor();
  assert.match(await vm.locator("h2").innerText(), /Paramètres de la sandbox|Sandbox settings/);
  await vm.getByRole("button", { name: /Se connecter|Sign in/ }).waitFor();
  assert.equal(await page.locator("#rp-menu:not([hidden])").count(), 0);
  assert.equal(created,0);
  assert.equal(sent.length,7);
  await page.keyboard.press("Escape");
  await vm.waitFor({state:"hidden"});
  assert.ok(await configure.evaluate(el => el === document.activeElement));
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", width, lang, theme);
}

async function privateSettings({ page, width, btn, dialog, sent, shot, cloud }) {
  const activate = el => width < 600 ? el.tap() : el.press("Enter");
  const save = dialog.locator('[type="submit"]');
  const alerts = dialog.locator('[role="alert"]');
  const group = name => dialog.locator("#ec-" + name);
  const open = async name => {
    const section = group(name);
    if (!await section.evaluate(el => el.open)) await activate(section.locator("summary"));
    await section.locator(".ec-edit").waitFor();
    return section;
  };
  const noLeak = async () => assert.equal(await page.evaluate(key =>
    [document.body.innerText, document.documentElement.outerHTML, JSON.stringify(localStorage),
      JSON.stringify(sessionStorage)].some(s => s.includes(key)), cloud.key), false);
  const fits = async () => {
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
      [...el.querySelectorAll(".ec-body,summary,.ec-edit")].every(e => e.scrollWidth <= e.clientWidth + 1)));
    assert.ok(await save.evaluate(el => el.getBoundingClientRect().bottom <= innerHeight));
  };
  const project = {
    revision:"version-1", ports:[3000], variables:["LOCALE"], secrets:[], secret_storage:true,
    public_web:{mode:"auto", hosts:[], max_hosts:8}, package_access:true
  };
  cloud.data = project;
  const refreshed = page.waitForRequest(r => r.url().endsWith("/api/session/state"));
  await page.evaluate(() => document.dispatchEvent(new Event("bird:cloud-settings")));
  assert.equal((await refreshed).postDataJSON().project, id);
  await btn.waitFor();
  await activate(page.locator(".sp-settings"));
  await dialog.locator("#ec-network").waitFor();
  await fits();
  await shot("private");
  const net = await open("network");
  assert.ok(await net.locator('[value="auto"]').isChecked(), "load latest policy before editing");
  assert.match(await net.innerText(), /SSH/);
  await fits();
  await shot("private-network");
  await net.locator('[value="ask"]').check();
  await net.getByRole("checkbox").uncheck();
  const ports = (await open("ports")).locator("input");
  assert.equal(await ports.inputValue(), "3000");
  for (const invalid of ["8080", "3000,3000", "65e3", "3000, 4000, 5000, 6000, 7000, 8000"]) {
    await ports.fill(invalid);
    await activate(save);
    await alerts.waitFor();
    assert.equal(sent.length, 0);
    assert.ok(await ports.evaluate(el => el === document.activeElement));
  }
  await ports.fill("5173, 3000");
  const vars = await open("variables");
  await activate(vars.getByRole("button", {name:/Remplacer|Replace/}));
  await vars.locator("input").fill("fr");
  await activate(vars.locator(".ec-add"));
  const addVar = vars.locator(".ec-row").last();
  await addVar.locator("input").first().fill("AUTH_TOKEN");
  await activate(save);
  await alerts.waitFor();
  assert.equal(sent.length, 0);
  await addVar.locator("input").first().fill("REGION");
  await addVar.locator("input").last().fill("Paris");
  const secrets = await open("secrets");
  assert.match(await secrets.innerText(), /avec la clé d’API du projet|with the project API key/);
  await activate(secrets.locator(".ec-add"));
  await secrets.locator('[type="text"]').fill("METEO");
  const url = secrets.locator('[type="url"]'), secret = secrets.locator('[type="password"]');
  await url.fill("https://example.org/v1/data?token=invalid");
  await secrets.locator("select").selectOption("x-api-key");
  await activate(save);
  await alerts.waitFor();
  assert.equal(sent.length, 0);
  const row = {name:"METEO", url:"https://example.org/v1/data", auth:"x-api-key"};
  await url.fill(row.url);
  await fits();
  await shot("secret-entry");
  cloud.key = "NOT-A-REAL-KEY.123";
  await secret.fill(cloud.key);
  cloud.reject = 400;
  await activate(save);
  await alerts.waitFor();
  assert.match(await alerts.innerText(), /HTTPS/);
  await noLeak();
  await secret.fill(cloud.key);
  cloud.reject = false;
  cloud.data = { ...project, revision:"version-2", ports:[5173,3000], variables:["LOCALE","REGION"],
    secrets:[row], package_access:false, public_web:{...project.public_web, mode:"ask"} };
  const ref = await secret.elementHandle();
  await activate(save);
  await dialog.waitFor({state:"detached"});
  assert.equal(await ref.evaluate(el => el.value), "");
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[1], {project:id, revision:"version-1", ports:[5173,3000], variables:{LOCALE:"fr", REGION:"Paris"},
    secrets:{METEO:{url:row.url, auth:row.auth, value:cloud.key}}, mode:"ask", hosts:[], packages:false});
  await noLeak();
  await activate(btn);
  await dialog.waitFor();
  await open("secrets");
  assert.equal(await secret.count(), 0);
  assert.match(await secrets.innerText(), /https:\/\/example.org\/v1\/data/);
  const copyRequest = secrets.locator(".ec-copy-request");
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard",
    {configurable:true, value:{async writeText(text) { window.copiedRequest = text; }}}));
  assert.ok(await copyRequest.isEnabled());
  await fits();
  await shot("copy-request");
  await activate(copyRequest);
  const [language, copied] = await page.evaluate(() => [document.documentElement.lang, window.copiedRequest]);
  assert.equal(copied, language === "fr" ? `Lis ${row.url} avec la clé d’API du projet` :
    `Read ${row.url} with the project API key`);
  assert.equal(sent.length, 2);
  await open("network");
  const modeSummary = net.locator("summary");
  const before = await modeSummary.innerText();
  await activate(net.getByRole("switch"));
  assert.notEqual(await modeSummary.innerText(), before);
  await open("secrets");
  assert.ok(await copyRequest.isDisabled());
  await open("network");
  await activate(net.getByRole("switch"));
  assert.equal(await modeSummary.innerText(), before);
  await open("secrets");
  assert.ok(await copyRequest.isEnabled());
  await noLeak();
  await fits();
  await shot("saved-secret");
  await activate(secrets.getByRole("button", {name:/Supprimer|Remove/}));
  assert.equal(await copyRequest.count(), 0);
  cloud.reject = 409;
  await activate(save);
  await alerts.waitFor();
  assert.match(await alerts.innerText(), /ailleurs|elsewhere/);
  assert.ok(await save.isDisabled());
  await noLeak();
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  cloud.reject = false;
  cloud.data.secret_storage = false;
  await activate(btn);
  await dialog.waitFor();
  await open("secrets");
  assert.equal(await secrets.locator(".ec-add").count(), 0);
  assert.equal(await secrets.getByRole("button", {name:/Remplacer|Replace/}).count(), 0);
  await activate(secrets.getByRole("button", {name:/Supprimer|Remove/}));
  await open("variables");
  await activate(vars.getByRole("button", {name:/REGION/}).last());
  cloud.data = {...cloud.data, revision:"version-3", secrets:[], variables:["LOCALE"]};
  await activate(save);
  await dialog.waitFor({state:"detached"});
  assert.deepEqual(sent.at(-1), {project:id, revision:"version-2", secrets:{METEO:null}, variables:{REGION:null}});
  // The operator may disable the public reader independently of private settings.
  delete cloud.data.public_web;
  cloud.data.secret_storage = true;
  await activate(btn);
  await dialog.waitFor();
  await open("network");
  assert.equal(await dialog.getByRole("switch").count(), 0);
  await open("secrets");
  await activate(secrets.locator(".ec-add"));
  await secret.fill(cloud.key);
  const pending = await secret.elementHandle();
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv = {id:"c-next", turns:[]};
    document.dispatchEvent(new Event("bird:turn"));
  });
  await dialog.waitFor({state:"detached"});
  assert.equal(await pending.evaluate(el => el.value), "");
  assert.equal(sent.length, 4);
  await noLeak();
}

async function summary(browser, width, lang, theme, sourcesOnly = false) {
  const root = new URL(process.env.BIRD_URL);
  assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
  const phone = width < 600;
  const page = await browser.newPage({ viewport:{width,height:phone?780:860}, isMobile:phone, hasTouch:phone,
    locale:lang, colorScheme:theme, serviceWorkers:"block" });
  page.setDefaultTimeout(10000);
  const errors = [], sent = [], snapshots = [];
  let delayedStyle;
  page.on("pageerror", e=>errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed:true,lang })),lang);
  await page.route("**/*", async r=>{
    const url = new URL(r.request().url());
    if (url.origin !== root.origin) return r.abort();
    // The first chat request must go through even if a widget stylesheet never loads.
    if (sourcesOnly && url.pathname.endsWith("/finance.css")) { delayedStyle = r; return; }
    if (url.pathname === "/api/health") {
      const health = await (await r.fetch()).json();
      return r.fulfill({ json:{...health,session_panel:"1"} });
    }
    if (url.pathname === "/api/session/state") {
      snapshots.push(url.pathname);
      return r.fulfill({ json:{v:1,environment:{etag:"env",state:"ready"}} });
    }
    if (url.pathname !== "/api/chat") return r.continue();
    sent.push(url.pathname);
    const fr = lang==="fr";
    const titles = fr ? ["Le château de Chambord", "Le Val de Loire, patrimoine mondial de longue date",
      "Château royal de Blois", "Jardins de Villandry"] : ["Chambord Castle","The Loire Valley and its UNESCO World Heritage sites",
      "The Royal Château of Blois", "Gardens of Villandry"];
    const hosts = ["chambord.test","unesco.test","blois.test","villandry.test"];
    const sources = titles.map((title,i)=>({n:i+1,title,url:"https://"+hosts[i]+"/"}));
    const lanes = [{id:"a",role:"chercheur",label:fr?"Recherche":"Research"}, {id:"b",role:"redacteur",label:fr?"Rédaction":"Writing"}];
    const events = [
      ...(sourcesOnly ? [] : [
        {type:"step",tool:"write_file",index:0,info:{engine:true},status:"done"},
        {type:"agent_start",recipe:"deck_research",lanes},
        ...lanes.map(l=>({type:"agent_step",id:l.id,status:"done"})),
        {type:"agent_done",ok:true,caveats:[]},
      ]),
      {type:"answer",content:fr?"Le Val de Loire [1]":"The Loire Valley [1]",stop_reason:"answer",sources,
        files:sourcesOnly?[]:[{name:fr?"Itinéraire.txt":"Itinerary.txt",data:"b2s="}]},
      {type:"final"},{type:"done"},
    ];
    return r.fulfill({contentType:"text/event-stream",body:events.map(e=>"data: "+JSON.stringify(e)+"\n\n").join("")});
  });
  await page.goto(root.href,{waitUntil:"domcontentloaded",timeout:40000});
  await page.waitForSelector("body.ready", {timeout: 30000});
  const input = page.locator("#composer-input"), chip = page.locator("#btn-session"), panel = page.locator("#session-panel");
  await input.fill(lang==="fr"?"Visiter la Loire":"Visit the Loire");
  // Loading the chat modules on first send and consuming the response are separate checkpoints.
  await Promise.all([
    page.waitForRequest(r => r.method() === "POST" && new URL(r.url()).pathname === "/api/chat", {timeout: 30000}),
    input.press("Control+Enter"),
  ]);
  await page.waitForSelector("#conversation:not(.is-busy) .turn-bird");
  if (sourcesOnly) {
    assert.ok(delayedStyle, "the delayed style must be requested");
    await delayedStyle.continue();
  }
  if (!sourcesOnly) assert.equal(await page.locator(".file-card .card-name").innerText(),lang==="fr"?"Itinéraire.txt":"Itinerary.txt");
  // Session refresh follows the answer. Enter on a hidden button stays in the composer.
  await chip.waitFor({state:"visible"});
  await input.fill("Draft");
  if (phone) await chip.tap(); else await chip.press("Enter");
  const links = panel.locator("#sp-sources a");
  await links.first().waitFor();
  assert.equal(await links.count(),3);
  assert.equal(await links.first().getAttribute("href"),"https://chambord.test/");
  assert.equal(await links.first().getAttribute("rel"),"noopener noreferrer");
  if (sourcesOnly) {
    assert.deepEqual(snapshots,[]);
    assert.equal(await panel.locator(".sp-status,[data-block=agents],[data-block=environment]").count(),0);
  } else {
    await panel.locator("[data-block=environment]").waitFor();
    assert.match(await panel.locator("[data-block=agents]").innerText(),/2 agents/);
    assert.deepEqual(await panel.locator(".sp-block").evaluateAll(all=>all.slice(0,4).map(el=>el.dataset.block)),
      ["outputs","agents","sources","environment"]);
  }
  await page.evaluate(()=>document.fonts.ready);
  assert.ok(await panel.evaluate(el=>{
    const r=el.getBoundingClientRect(),scroll=el.querySelector(".sp-scroll");
    return r.left>=0 && r.right<=innerWidth+1 && r.bottom<=innerHeight+1 && scroll.scrollWidth<=scroll.clientWidth+1;
  }));
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"summary-"+width+"-"+lang+".png")});
  const all=panel.locator('[data-key="sources-all"]');
  await all.click();
  assert.equal(await links.count(),4);
  assert.equal(await all.getAttribute("aria-expanded"),"true");
  assert.ok(await links.nth(3).evaluate(el=>el===document.activeElement));
  await page.keyboard.press("Escape");
  await panel.waitFor({state:"hidden"});
  if (!phone) assert.ok(await chip.evaluate(el=>el===document.activeElement));
  await chip.click();
  assert.equal(await links.count(),3);
  if (!sourcesOnly) {
    await panel.locator('[data-key^="out-f:"]').click();
    await panel.waitFor({state:"hidden"});
    assert.ok(await page.locator(".file-card .card-dl").evaluate(el=>el===document.activeElement));
    await chip.click();
  }
  await panel.locator('[data-key="out-create"]').click();
  await panel.waitFor({state:"hidden"});
  await page.locator("#slash-menu").waitFor();
  assert.equal(await input.inputValue(),"Draft");
  assert.equal(sent.length,1);
  assert.deepEqual(errors,[]);
  await page.close();
  console.log("Session summary", width, lang, theme);
}

(async () => {
  const executablePath = process.env.BROWSER_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser = await chromium.launch({ executablePath });
  try {
    await scenario(browser, 1440, 900, "fr", "light", "", {});
    await scenario(browser, 360, 720, "en", "dark", "", {idle:true});
    if (process.env.BIRD_URL) {
      await summary(browser,1440,"fr","light");
      await summary(browser,360,"en","dark");
      await summary(browser,320,"fr","light",true);
    }
    await scenario(browser, 1440, 900, "fr", "light");
    await scenario(browser, 768, 900, "en", "light");
    await scenario(browser, 360, 720, "fr", "dark");
    await scenario(browser, 360, 720, "fr", "dark", "cap");
    await scenario(browser, 360, 720, "en", "light", "fleet");
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exitCode = 1; });
