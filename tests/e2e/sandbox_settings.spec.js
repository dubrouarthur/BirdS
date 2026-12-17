// « Paramètres de la sandbox »: every entry a person can click opens the private VM's settings, every time — Session's
// header button and Environment row, in a chat without a project and with one, panel as a popup, a rail beside the
// canvas or a sheet on a phone (asserted for every entry), while the snapshot is still on its way, on a slow or failed
// answer (« Réessayer » with the keyboard keeps the focus in the dialog and opens what the VM has now, read again
// first), from the Git menu's « Environnement » and from Réglages › Sandbox. Another tab going on with the open chat (a
// newer copy of it) leaves the dialog working: saving (after a failed save the focus is back on « Enregistrer », on
// « Annuler » when the settings changed elsewhere), the npm + PyPI switch (the focus stays on it), the repositories, a
// dialog still opening, a project changed meanwhile. A person without a private VM is told what they can do.
// The real page (index.html), a synthetic signed-in Premium account, no traffic to any other origin.
//   node tests/e2e/sandbox_settings.spec.js            (SHOTS=dir keeps the screenshots)
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "../../birds/web/static");
const PID = "cp_" + "a".repeat(32);
const PID2 = "cp_" + "b".repeat(32); // the project another tab attached to the same chat
const NOW = Date.now();
const TITLE = /^(Paramètres de la sandbox|Sandbox settings)$/;
const PAGE = "<!doctype html><html lang=\"fr\"><title>Châteaux</title><h1>Châteaux de la Loire</h1><p>Chambord, Chenonceau.</p></html>";

const run = (i) => ({ type: "step", index: i, tool: "run_python", status: "done", at: NOW - 60_000, seconds: 1,
  arguments: { code: "print(sum(range(10)))" }, summary: "", info: { runner: true } });
const turn = (id, text, steps, extra = {}) => ({ role: "assistant", id, status: "done", ts: NOW - 50_000, started: NOW - 70_000,
  text: "", reasoning: "", error: null, mode: "server", model: "bird-35b", steps, bg: {}, files: [],
  answer: { content: text, sources: [], files: [], widgets: [], ...extra } });

function conversations(lang) {
  const fr = lang === "fr";
  const chat = { id: "c-chat", title: fr ? "Nombres premiers" : "Prime numbers", created: NOW - 90_000, updated: NOW - 50_000,
    attachments: [], turns: [{ role: "user", id: "u1", content: fr ? "Calcule la somme de 0 à 9 en Python." : "Sum 0 to 9 in Python." },
      turn("t1", fr ? "La somme vaut **45**." : "The sum is **45**.", [run(0)])] };
  const doc = { kind: "code", title: "Châteaux", code: { lang: "html", entry: "index.html", text: PAGE, files: [{ name: "index.html", text: PAGE }] }, media: {} };
  const project = { ...chat, id: "c-project", title: fr ? "Site des châteaux" : "Castles website",
    repo: { id: PID, name: "Châteaux de la Loire", branch: "main" },
    canvas: { active: "a1", list: { a1: { aid: "a1", kind: "code", cur: 0, draft: null,
      project: { id: PID, name: "Châteaux de la Loire", branch: "main", head: "c85a0fa" },
      versions: [{ n: 1, at: NOW - 55_000, doc, label: "v1" }] } } },
    turns: [chat.turns[0], turn("t1", fr ? "Le site est prêt." : "The site is ready.", [run(0)], { canvas: { aid: "a1", version: 1 } })] };
  return [chat, project];
}

async function scenario(browser, { width, theme, lang, plan = "private", shots = "", extra = false, tabs = false }) {
  const phone = width < 640;
  // a context of its own: the other tab of the same browser shares its storage
  const context = await browser.newContext({ viewport: { width, height: phone ? 780 : 900 }, deviceScaleFactor: 1,
    colorScheme: theme, isMobile: phone, hasTouch: phone, locale: lang === "fr" ? "fr-FR" : "en-US" });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  const errors = [], writes = [];
  page.on("pageerror", (e) => errors.push("pageerror " + e.message));
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push("console " + m.text()));
  const env = { revision: "v1", ports: [3000], variables: ["REGION"], secrets: [], secret_storage: true, setup: "", instructions: "",
    public_web: { mode: "ask", hosts: [], max_hosts: 8 }, package_access: true };
  // shared: the plan changed meanwhile, no private VM behind the project any more; cloudDelay: the switch's save;
  // envStatus: how the next envFail answers are refused (409: settings changed elsewhere)
  const net = { stateDelay: 0, envDelay: 0, envFail: 0, envStatus: 503, shared: false, cloudDelay: 0 };
  await page.addInitScript(([lang, theme, convs]) => {
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, welcomed: true }));
    localStorage.setItem("bird.convs", JSON.stringify(convs.map((c) => ({ id: c.id, title: c.title, created: c.created, updated: c.updated, n: c.turns.length }))));
    for (const c of convs) localStorage.setItem("bird.conv." + c.id, JSON.stringify(c));
  }, [lang, theme, conversations(lang)]);
  await page.route("**/*", async (r) => {
    const req = r.request(), url = new URL(req.url()), p = url.pathname;
    if (url.origin !== "http://bird.test") return r.abort();
    if (p === "/") return r.fulfill({ path: path.join(root, "index.html") });
    if (p === "/canvas/frame") return r.fulfill({ contentType: "text/html", body: "<!doctype html><title>frame</title>" });
    if (p.startsWith("/static/")) {
      const file = path.resolve(root, p.slice(8));
      if (file.startsWith(root + path.sep) && fs.existsSync(file)) return r.fulfill({ path: file });
      return r.abort();
    }
    const ok = (json, status = 200) => r.fulfill({ status, json });
    const wait = (ms) => new Promise((res) => setTimeout(res, ms));
    if (p === "/api/health") return ok({ modes: { server: true }, default_mode: "server", model_state: "ready", accounts: true,
      session_panel: "1", limits: {}, monthly_tracking: plan === "public", models: [{ id: "bird-35b", label: "Bird35B", default: true, available: true }] });
    if (p === "/api/auth/me") return ok({ enabled: true, account: { email: "ada@example.test", name: "Ada", tier: "pro" } });
    if (p === "/api/session/state") {
      const body = req.postDataJSON();
      if (net.stateDelay) await wait(net.stateDelay);
      if (!body.project) return ok({ v: 1, environment: { etag: "a1", id: "atelier", name: "Atelier", kind: "dedicated", mode: "online",
        place: "Ordinateur isolé réservé à votre compte", state: "unavailable", issue: "idle", project: null, can_configure_project: true,
        network: { level: "none", declared: null } } });
      if (net.shared) return ok({ v: 1, environment: { etag: "s1", id: "shared", name: "Sandbox", kind: "shared", mode: "online", state: "ready" } });
      return ok({ v: 1, environment: { etag: "p1", id: "atelier", name: "Atelier", kind: "dedicated", mode: "online", place: "Atelier",
        state: "ready", network: { level: "none", declared: "none" }, public_web: env.public_web, package_access: env.package_access } });
    }
    // plan « public »: the account lost its private VM (another plan) while the chat still showed the machine
    if (p === "/api/session/cloud") {
      const body = req.postDataJSON() || {};
      if ("packages" in body) {
        writes.push({ cloud: body });
        await wait(net.cloudDelay);
        return ok({ private_chat: true, projects: true, packages: body.packages });
      }
      return ok(plan === "private" && !net.shared ? { private_chat: true, projects: true, packages: true } : { private_chat: false, projects: false });
    }
    if (p === "/api/session/environment") {
      if (net.envDelay) await wait(net.envDelay);
      const body = req.postDataJSON();
      assert.ok([PID, PID2].includes(body.project), "a project of the chat");
      if (net.envFail) return net.envFail--, ok({ detail: { code: net.envStatus === 409 ? "conflict" : "unavailable" } }, net.envStatus);
      if (Object.keys(body).join() === "project") return ok(env);
      writes.push(body); // a save: the answer carries what was asked
      return ok({ ...env, public_web: { ...env.public_web, mode: body.mode || env.public_web.mode, hosts: body.hosts || [] } });
    }
    if (p === "/api/code/project/list") return ok({ projects: [{ project: PID, name: "Châteaux de la Loire", branch: "main" }] });
    if (["/api/session/public-web", "/api/code/project/new"].includes(p)) writes.push(p);
    return ok({});
  });
  await page.goto("http://bird.test/");
  await page.waitForSelector("#composer-input");
  const press = (loc) => (phone ? loc.tap() : loc.click());
  const dialog = page.locator("dialog[open]").last();
  const tag = (name) => `${width}-${theme}-${lang}-${name}`;
  const shot = async (name) => {
    if (!shots) return;
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(400); // the tap highlight of the trigger fades
    await page.screenshot({ path: path.join(shots, tag(name) + ".png"), animations: "disabled", caret: "hide" });
  };
  const closePanel = async () => { if (await page.$("#session-panel:not([hidden])")) await press(page.locator("#session-panel .sp-close")); };
  async function openConv(id) {
    await page.waitForSelector(`[data-conv="${id}"]`, { state: "attached" });
    await closePanel();
    if (!(await page.locator(`[data-conv="${id}"] .conv-open`).isVisible())) await press(page.locator("#btn-menu"));
    await press(page.locator(`[data-conv="${id}"] .conv-open`));
    await page.waitForSelector('[data-turn="t1"]');
    await page.waitForSelector("#btn-session:not([hidden])");
  }
  async function openPanel() {
    if (!(await page.$("#session-panel:not([hidden])"))) await press(page.locator("#btn-session"));
    await page.waitForSelector('#session-panel:not([hidden]) [data-block="environment"]');
    if (await page.$('[data-key="head-environment"][aria-expanded="false"]')) await press(page.locator('[data-key="head-environment"]'));
  }
  const settled = (expect) => dialog.getByText(expect).first().waitFor({ timeout: 8000 });
  // what the dialog shows instead of the settings expected (left on « Ouverture… », closed…)
  const stuck = (name) => async () => assert.fail(`${tag(name)}: the settings never opened, the dialog shows ` +
    JSON.stringify(await page.evaluate(() => document.querySelector("dialog[open]")?.innerText.replace(/\s+/g, " ").slice(0, 90) ?? "nothing")));
  const until = (fn, arg, what) => page.waitForFunction(fn, arg, { timeout: 6000 }).catch(() => assert.fail(what));
  // the focused element, described: inside the open dialog (never <body>) and what it is
  const focus = () => page.evaluate(() => {
    const a = document.activeElement, d = [...document.querySelectorAll("dialog[open]")].at(-1);
    return { inside: !!d && d.contains(a) && a !== d, tag: a.tagName.toLowerCase(), role: a.getAttribute("role") || "",
      text: (a.innerText || "").trim().slice(0, 60) };
  });
  // A dialog's `open` goes at once, its close event (which gives the focus back) a task later: wait for the focus.
  const focusOn = (selector, what) => page.waitForFunction((s) => document.activeElement?.matches(s), selector, { timeout: 2000 })
    .catch(async () => assert.fail(`${what}: focus on ${await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 80))}`));
  async function closes(name, key) {
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => !document.querySelector("dialog[open]"));
    if (key) await focusOn(`[data-key="${key}"]`, `${tag(name)}: focus back on the trigger`);
  }
  // One entry of Session: the panel in the mode expected, the dialog on screen right after the click, focus inside,
  // then the settings expected.
  async function entry(selector, expect, name, { mode, also } = {}) {
    await openPanel();
    const trigger = page.locator(selector).first();
    await trigger.waitFor();
    const key = await trigger.getAttribute("data-key");
    const was = await page.$eval("#session-panel", (el) => el.dataset.mode);
    assert.equal(was, mode, `${tag(name)}: panel mode`);
    await press(trigger);
    await dialog.waitFor({ timeout: 2000 }).catch(async () => {
      await shot(name + "-missing");
      const menu = await page.locator("#rp-menu:not([hidden])").count();
      throw new Error(`${tag(name)}: no dialog after a click on ${selector}${menu ? " (the Git repository menu opened instead)" : ""}`);
    });
    assert.match((await dialog.locator("h2").first().innerText()).trim(), TITLE, `${tag(name)}: dialog title`);
    assert.ok(await dialog.evaluate((d) => d.contains(document.activeElement)), `${tag(name)}: focus inside the dialog`);
    await settled(expect);
    if (also) assert.match(await dialog.innerText(), also, `${tag(name)}: dialog text`);
    assert.ok(await dialog.evaluate((d) => d.contains(document.activeElement)), `${tag(name)}: focus still inside`);
    assert.ok(await dialog.evaluate((d) => d.scrollWidth <= d.clientWidth + 1), `${tag(name)}: nothing overflows sideways`);
    await shot(name);
    await closes(name, key);
    return was;
  }
  // Another tab of this browser goes on with the chat open here: a newer copy with one more exchange (app.js
  // otherTabSoon shows it here, the same chat in a new object). ``change`` edits that copy (another project).
  let other;
  const attach = (id, name, head) => (c) => {
    c.repo = { id, name, branch: "main" };
    c.canvas.list.a1.project = { id, name, branch: "main", head };
    return c;
  };
  async function elsewhere(id, n, change = (c) => c) {
    if (!other) {
      other = await context.newPage();
      await other.route("**/*", (r) => r.fulfill({ contentType: "text/html", body: "<!doctype html><title>Bird</title>" }));
      await other.goto("http://bird.test/autre-onglet");
    }
    const c = JSON.parse(await page.evaluate((id) => localStorage.getItem("bird.conv." + id), id));
    c.turns.push({ role: "user", id: "u" + n, content: lang === "fr" ? "Et la moyenne ?" : "And the mean?" },
      { ...turn("t" + n, lang === "fr" ? "La moyenne vaut **4,5**." : "The mean is **4.5**.", []), ts: Date.now() });
    c.updated = Date.now();
    await other.evaluate(([k, v]) => localStorage.setItem(k, v), ["bird.conv." + id, JSON.stringify(change(c))]);
    await page.waitForSelector(`[data-turn="t${n}"]`, { state: "attached", timeout: 6000 });
  }

  const vm = lang === "fr" ? /Sandbox privée/ : /Private sandbox/;
  const network = lang === "fr" ? /Accès au réseau/ : /Network access/;
  const retry = { name: /Réessayer|Retry/ };
  const popup = phone ? "sheet" : "drawer";
  const modes = [];
  // 1. A chat without a code project, after Python ran on the private VM: the account's VM, never the Git menu.
  await openConv("c-chat");
  if (plan === "public") {
    await entry('#session-panel [data-key="env-settings"]', lang === "fr" ? /dépend de votre offre/ : /depends on your plan/, "public",
      { mode: popup, also: /Sandbox publique[^]*Mettre à niveau|Public sandbox[^]*Upgrade/ });
    assert.deepEqual(errors, [], errors.join("\n"));
    await context.close();
    return console.log("OK no private VM: the dialog says what to do", width, theme, lang);
  }
  modes.push(await entry('#session-panel [data-key="env-settings"]', vm, "chat-header", { mode: popup }));
  modes.push(await entry('#session-panel [data-key="env-project"]', vm, "chat-row", { mode: popup }));
  if (extra) {
    // 1b. From that dialog, « Configurer » for a project opens its VM settings on top; Escape goes back one level.
    await openPanel();
    await press(page.locator('#session-panel [data-key="env-settings"]'));
    await settled(vm);
    const inner = dialog.locator("#cl-project + button");
    await press(inner);
    await page.locator(".ec-dialog[open]").getByText(network).first().waitFor({ timeout: 8000 });
    assert.equal(await page.locator("dialog[open]").count(), 2, "the project's settings open above the account's");
    await shot("chat-nested");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.querySelectorAll("dialog[open]").length === 1);
    await focusOn("dialog[open] #cl-project + button", "back on « Configurer » in the dialog");
    await closes("chat-nested", "env-settings");
  }
  if (tabs) {
    // 1c. The account's dialog open while another tab goes on with this chat: the npm + PyPI switch still saves (the
    // focus stays on it while it saves) and « Gérer mes dépôts Bird » still opens.
    await openPanel();
    await press(page.locator('#session-panel [data-key="env-settings"]'));
    await settled(vm);
    await elsewhere("c-chat", 2);
    const toggle = dialog.locator('[role="switch"]');
    assert.equal(await toggle.getAttribute("aria-checked"), "true");
    net.cloudDelay = 800;
    await toggle.focus();
    await page.keyboard.press("Space");
    for (let i = 0; i < 40 && !writes.length; i++) await page.waitForTimeout(100);
    assert.equal(writes.length, 1, "the switch saves once another tab went on with the chat");
    await page.waitForTimeout(300); // the answer is held: a disabled control would have dropped the focus by now
    assert.ok(await toggle.evaluate((b) => b === document.activeElement), `${tag("tab-account")}: focus on the switch while it saves`);
    await until(() => document.querySelector('dialog[open] [role="switch"]')?.getAttribute("aria-checked") === "false", null,
      "the switch's save is confirmed");
    net.cloudDelay = 0;
    assert.deepEqual(writes.splice(0), [{ cloud: { packages: false, previous: true } }], "the switch saved");
    assert.ok(await toggle.evaluate((b) => b === document.activeElement && !b.hasAttribute("aria-disabled")),
      `${tag("tab-account")}: focus still on the switch once saved, the switch usable again`);
    await shot("tab-account");
    await press(dialog.getByRole("button", { name: /Gérer mes dépôts Bird|Manage Bird repositories/ }));
    await page.locator("#repo-manager[open]").waitFor({ timeout: 6000 });
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.querySelectorAll("dialog[open]").length === 1);
    await closes("tab-account", "env-settings");
  }
  // 2. A chat with a code project: the project's VM controls (network, scripts, previews, keys, variables).
  await openConv("c-project");
  modes.push(await entry('#session-panel [data-key="env-settings"]', network, "project-header", { mode: popup }));
  modes.push(await entry('#session-panel [data-key="env-web"]', network, "project-row", { mode: popup }));
  if (extra) {
    // 3. A slow answer: the dialog is there at once and says it is opening; Escape during the wait leaves nothing behind.
    net.envDelay = 2500;
    await openPanel();
    await press(page.locator('#session-panel [data-key="env-settings"]'));
    await dialog.locator('[role="status"]').filter({ hasText: /Ouverture|Opening/ }).waitFor({ timeout: 600 });
    assert.equal(await dialog.getAttribute("aria-busy"), "true");
    await shot("loading");
    await settled(network);
    await closes("loading", "env-settings");
    await press(page.locator('#session-panel [data-key="env-settings"]'));
    await dialog.waitFor({ timeout: 600 });
    await closes("loading-escape", "env-settings");
    await page.waitForTimeout(3000);
    assert.equal(await page.locator("dialog[open]").count(), 0, "a dialog closed while loading stays closed");
    net.envDelay = 0;
    // 4. A failed answer, twice, with the keyboard only: said in the dialog; « Réessayer » keeps the focus inside (the
    //    waiting line, then the next « Réessayer »), and the full settings open (never fewer than the VM has).
    net.envFail = 2;
    await page.locator('#session-panel [data-key="env-settings"]').focus();
    await page.keyboard.press("Enter");
    await dialog.locator('[role="alert"]').waitFor();
    await shot("failed");
    net.envDelay = 1500;
    await dialog.getByRole("button", retry).focus();
    await page.keyboard.press("Enter");
    await dialog.locator('[role="status"]').filter({ hasText: /Ouverture|Opening/ }).waitFor({ timeout: 600 });
    let at = await focus();
    assert.ok(at.inside && at.role === "status", `${tag("retry")}: focus on the waiting line, not ${at.tag}`);
    await shot("retry-waiting");
    await dialog.locator('[role="alert"]').waitFor();
    at = await focus();
    assert.ok(at.inside && retry.name.test(at.text), `${tag("retry")}: focus on the next « Réessayer », not ${at.tag}`);
    net.envDelay = 0;
    await page.keyboard.press("Enter");
    await settled(network);
    at = await focus();
    assert.ok(at.inside, `${tag("retry")}: focus inside the settings once open, not ${at.tag}`);
    await closes("failed", "env-settings");
    // 4b. Failed, then the plan changed (no private VM behind the project): « Réessayer » reads the VM again and waits
    //     for it (slower than the settings' answer here), then ends on the account's page, which says what to do, the
    //     focus inside the dialog. Never the earlier settings flashing, then the dialog closing by itself.
    net.envFail = 1;
    await page.locator('#session-panel [data-key="env-settings"]').focus();
    await page.keyboard.press("Enter");
    await dialog.locator('[role="alert"]').waitFor();
    Object.assign(net, { shared: true, stateDelay: 600 });
    await dialog.getByRole("button", retry).focus();
    await page.keyboard.press("Enter");
    await settled(lang === "fr" ? /dépend de votre offre/ : /depends on your plan/).catch(async () =>
      assert.fail(`${tag("retry-account")}: ${await page.locator("dialog[open]").count() ? "the dialog shows something else" : "the dialog closed by itself"}`));
    at = await focus();
    assert.ok(at.inside, `${tag("retry-account")}: focus inside the account's settings, not ${at.tag}`);
    await shot("retry-account");
    await closes("retry-account");
    Object.assign(net, { shared: false, stateDelay: 0 });
    await page.evaluate(() => document.dispatchEvent(new Event("bird:cloud-settings"))); // read the VM again
    await page.waitForSelector('#session-panel [data-key="env-settings"]:not([hidden])');
    // 5. Clicked while the snapshot is being read again (a setting saved elsewhere resets it): the dialog waits for it.
    net.stateDelay = 1500;
    await page.evaluate(() => {
      document.querySelector('#session-panel [data-key="env-settings"]').click();
      document.dispatchEvent(new Event("bird:cloud-settings"));
    });
    await dialog.locator('[role="status"]').waitFor({ timeout: 600 });
    await settled(network);
    await closes("wait");
    net.stateDelay = 0;
    if (tabs) {
      // 5b. The project's dialog open while another tab goes on with this chat: « Enregistrer » still saves and closes.
      //     A failed save first, with the keyboard: said in the dialog, the focus back on « Enregistrer » (never <body>).
      await openPanel();
      await press(page.locator('#session-panel [data-key="env-settings"]'));
      await settled(network);
      await elsewhere("c-project", 2);
      const section = dialog.locator("#ec-network"); // folded on a phone (env-cloud.js)
      if (!(await section.evaluate((d) => d.open))) await press(section.locator("summary"));
      await press(dialog.getByText(lang === "fr" ? "Automatique" : "Automatic").first());
      Object.assign(net, { envFail: 1, envDelay: 600 });
      await dialog.locator('button[type="submit"]').focus();
      await page.keyboard.press("Enter");
      await dialog.locator(".sp-web-error:not([hidden])").waitFor({ timeout: 6000 }).catch(() =>
        assert.fail("« Enregistrer » saves once another tab went on with the chat"));
      net.envDelay = 0;
      await focusOn('dialog[open] button[type="submit"]', `${tag("save-failed")}: focus back on « Enregistrer » after a failed save`);
      await shot("save-failed");
      await page.keyboard.press("Enter");
      await until(() => !document.querySelector("dialog[open]"), null, "« Enregistrer » saves once another tab went on with the chat");
      assert.deepEqual(writes.splice(0).map((w) => [w.project, w.mode]), [[PID, "auto"]], "the save went through");
      //     Refused because the settings changed elsewhere (409): « Enregistrer » stays off, the dialog says to close
      //     and reopen it, the focus goes to « Annuler ».
      await openPanel();
      await press(page.locator('#session-panel [data-key="env-settings"]'));
      await settled(network);
      if (!(await section.evaluate((d) => d.open))) await press(section.locator("summary"));
      await press(dialog.getByText(lang === "fr" ? "Automatique" : "Automatic").first());
      Object.assign(net, { envFail: 1, envStatus: 409 });
      await dialog.locator('button[type="submit"]').focus();
      await page.keyboard.press("Enter");
      await dialog.locator(".sp-web-error:not([hidden])").waitFor({ timeout: 6000 });
      net.envStatus = 503;
      assert.ok(await dialog.locator('button[type="submit"]').isDisabled(), `${tag("save-conflict")}: « Enregistrer » stays off`);
      await focusOn("dialog[open] .sp-web-actions .btn-quiet", `${tag("save-conflict")}: focus on « Annuler » once « Enregistrer » is off`);
      await shot("save-conflict");
      await closes("save-conflict", "env-settings");
      // 5c. Still opening when the newer copy arrives: the settings open all the same (never left on « Ouverture… »).
      net.envDelay = 2500;
      await press(page.locator('#session-panel [data-key="env-settings"]'));
      await dialog.locator('[role="status"]').waitFor({ timeout: 600 });
      await elsewhere("c-project", 3);
      await settled(network).catch(stuck("tab-loading"));
      assert.equal(await dialog.getAttribute("aria-busy"), null);
      await closes("tab-loading", "env-settings");
      // 5d. Still opening when the other tab attaches another project to the chat: that project's settings open.
      await press(page.locator('#session-panel [data-key="env-settings"]'));
      await dialog.locator('[role="status"]').waitFor({ timeout: 600 });
      await elsewhere("c-project", 4, attach(PID2, "Château de Chambord", "d00d"));
      await settled(/Château de Chambord/).catch(stuck("tab-project"));
      await settled(network);
      assert.equal(await dialog.getAttribute("aria-busy"), null);
      await shot("tab-project");
      await closes("tab-project", "env-settings");
      net.envDelay = 0;
      // the other tab puts the first project back: the rest goes on as in the other runs
      await elsewhere("c-project", 5, attach(PID, "Châteaux de la Loire", "c85a0fa"));
    }
    // 6. The canvas open beside: Session becomes a rail at this width; both entries still open the settings.
    if (!phone) {
      await closePanel();
      await press(page.locator('[data-act="cv-open-a1"]').first());
      await page.waitForFunction(() => document.documentElement.classList.contains("cv-open"));
      modes.push(await entry('#session-panel [data-key="env-settings"]', network, "canvas-header", { mode: "rail" }));
      modes.push(await entry('#session-panel [data-key="env-web"]', network, "canvas-row", { mode: "rail" }));
      await page.keyboard.press("Escape");
    }
    // 7. From the Git menu's « Environnement » (Session closed): the Environment block, then the settings.
    await closePanel();
    await press(page.locator("#rp-button"));
    await press(page.locator('[data-act="rp-environment"]'));
    await page.waitForSelector('#session-panel:not([hidden]) [data-key="env-web"]');
    await entry('#session-panel [data-key="env-web"]', network, "git-menu", { mode: phone ? "sheet" : "rail" });
    // 8. Réglages › Sandbox › Configurer (the same dialog as Session's, from the settings page).
    await closePanel();
    await page.goto("http://bird.test/#reglages-environnement");
    await page.locator("#cl-project + button").waitFor();
    await press(page.locator("#cl-project + button"));
    await settled(network);
    assert.ok(await dialog.evaluate((d) => d.contains(document.activeElement)), "settings page: focus inside the dialog");
    await shot("settings-page");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => document.activeElement?.matches("#cl-project + button"));
  }
  assert.deepEqual(writes, [], "opening the settings never writes");
  assert.deepEqual(errors, [], errors.join("\n"));
  await context.close();
  console.log("OK", width, theme, lang, "panel modes", [...new Set(modes)].join(" "));
}

(async () => {
  const shots = process.env.SHOTS || "";
  if (shots) fs.mkdirSync(shots, { recursive: true });
  const browser = await chromium.launch();
  try {
    for (const [width, theme, lang, extra, tabs] of [[1280, "light", "fr", true, true], [360, "dark", "fr", true, true],
      [1280, "dark", "en", true], [360, "light", "en"]])
      await scenario(browser, { width, theme, lang, shots, extra, tabs });
    await scenario(browser, { width: 1280, theme: "light", lang: "fr", plan: "public", shots });
    await scenario(browser, { width: 360, theme: "dark", lang: "en", plan: "public", shots });
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
