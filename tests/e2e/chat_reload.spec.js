// The network ordering here is deliberate. No sleep or machine-speed threshold.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "../../birds/web/static");
const origin = "https://bird.test";
const html = fs.readFileSync(path.join(root, "index.html"), "utf8").replace("<html ", "<html data-account-history ");
const health = { default_mode: "server", modes: { server: true }, accounts: true, model_state: "ready",
  workspace: { sync: true }, limits: {} };
const workspace = { epoch: 0, sync: { available: true, history_available: true, history: true, on: false, decided: true },
  memory: { available: true, on: false, decided: true }, ask: false, quota: { convs: 2, max_convs: 300 } };
function hold() {
  let release;
  const wait = new Promise(resolve => { release = resolve; });
  return { release, wait };
}
async function run(browser, mobile) {
  const width = mobile ? 360 : 1360, lang = mobile ? "en" : "fr";
  const page = await browser.newPage({ viewport: { width, height: 840 }, locale: lang, hasTouch: mobile,
    isMobile: mobile, colorScheme: mobile ? "dark" : "light", serviceWorkers: "block" });
  page.setDefaultTimeout(12000);
  const errors = [], reads = [], boots = [], changes = [];
  const first = hold(), slow = hold(), second = hold(), failed = hold(), canceled = hold(), draft = hold();
  const probe = hold();
  const sent = [];
  let email = "test@example.test", phase = "first", healthCalls = 0;
  const repairs = [];
  const rows = ["Sauge", "Lilas"].map((title, i) => {
    const id = "ctest00000" + i, updated = Date.now() - 60000 - i;
    const meta = { title, n: 2, created: updated - 100 };
    return { id, updated, meta, rev: 2 - i, conv: { id, updated, title, created: meta.created, turns: [
      { id: "u", role: "user", content: "Question " + title },
      { id: "a", role: "assistant", mode: "server", status: "done", answer: { content: "Texte " + title }, steps: [] },
    ] } };
  });
  const index = rows.map(({ conv, ...entry }) => entry).reverse();
  const body = "/api/workspace/convs/";
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    if (window === top) localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang,
      theme: lang === "en" ? "dark" : "light" }));
  }, lang);
  await page.route("**/*", async route => {
    const r = route.request(), url = new URL(r.url()), p = url.pathname;
    if (p === "/api/chat") sent.push(r.postData());
    if (url.origin !== origin || r.method() !== "GET") return route.abort();
    if (p === "/") return route.fulfill({ contentType: "text/html", body: html });
    if (p.startsWith("/static/")) {
      const file = path.resolve(root, p.slice(8));
      return file.startsWith(root + path.sep) && fs.existsSync(file) ? route.fulfill({ path: file }) : route.abort();
    }
    const send = (json, status = 200) => route.fulfill({ json, status });
    if (p === "/api/auth/me") {
      const boot = r.headers()["x-bird-boot"] === "chat";
      boots.push(boot);
      if (phase === "probing" || phase === "restoring")
        return send({ enabled: true, account: null, ...(boot ? { health: { ...health, model_state: "probing" } } : {}) });
      if (phase === "first") await first.wait;
      const auth = { enabled: true, account: { email, tier: "premium" }, ...(boot ? { health } : {}) };
      if (["down", "intermittent", "declined"].includes(phase)) return send({ ...auth, historyUnavailable: true });
      const partial = phase === "partial";
      const history = { epoch: 0, items: partial ? index.slice(0, 1) : index, cursor: partial ? 1 : 2, more: partial };
      return send({ ...auth, workspace, ...(boot ? { history } : {}) });
    }
    if (p === "/api/health") {
      healthCalls++;
      if (phase === "probing") {
        phase = "restoring";
        await probe.wait;
        return send({ ...health, model_state: "off", models_off: true, models_paused: true });
      }
      if (phase === "restoring") return send({ ...health, model_label: "Bird35B" });
      return send(health);
    }
    if (p === "/api/workspace") {
      if (["down", "intermittent", "declined"].includes(phase)) {
        assert.ok(r.headers()["x-bird-workspace"]);
        repairs.push(phase);
        if (phase === "down") return send({}, 503);
        if (phase === "declined") return send({ ...workspace, sync: { ...workspace.sync, history: false } });
      }
      return send(workspace);
    }
    if (p === "/api/workspace/changes") {
      const since = Number(url.searchParams.get("since"));
      changes.push(since);
      if (phase === "partial") return send({}, 503);
      return send({ epoch: 0, items: index.filter(e => e.rev > since), cursor: 2 });
    }
    if (p.startsWith(body)) {
      const row = rows.find(e => p === body + e.id);
      reads.push(row.meta.title);
      if (phase === "first" && row === rows[0]) await slow.wait;
      if (phase === "first" && row === rows[1]) await second.wait;
      if (phase === "fail-open") { await failed.wait; return send({}, 503); }
      if (phase === "cancel-open") await canceled.wait;
      if (phase === "draft") await draft.wait;
      return send(row);
    }
    return send({});
  });
  const shot = async label => {
    if (!process.env.SHOTS) return;
    fs.mkdirSync(process.env.SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(process.env.SHOTS, "reload-" + width + "-" + label + ".png"), animations: "disabled" });
  };
  const nav = { waitUntil: "domcontentloaded" };
  const list = page.locator("#conv-list"), input = page.locator("#composer-input");
  const inList = title => list.locator(".conv-open").filter({ hasText: title });
  const menu = async () => { if (mobile) await page.locator("#btn-menu").tap(); };
  const choose = loc => mobile ? loc.tap() : loc.press("Enter");
  const answer = page.locator("#conversation").getByText("Texte Lilas", { exact: true }).first();
  const settled = () => page.waitForFunction(() => !document.querySelector("#opening-chat") &&
    document.querySelector("#conv-list")?.getAttribute("aria-busy") === "false");
  const marked = () => page.waitForFunction(() => !!history.state?.birdRead?.tag);
  await page.goto(origin, nav);
  await menu();
  await page.locator("#history-phase[role=status]").waitFor();
  assert.equal(await list.getAttribute("aria-busy"), "true");
  await shot("loading");
  first.release();
  await inList("Lilas").waitFor();
  assert.deepEqual(boots, [true]);
  assert.deepEqual([changes, reads, healthCalls], [[], [], 0]);
  const start = page.waitForRequest(r => r.url().endsWith(body + rows[0].id));
  const finished = page.waitForResponse(r => r.url().endsWith(body + rows[0].id));
  await choose(inList("Sauge"));
  await start;
  await choose(inList("Sauge"));
  const next = page.waitForRequest(r => r.url().endsWith(body + rows[1].id));
  await choose(inList("Lilas"));
  await next;
  slow.release();
  await (await finished).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  assert.equal(await input.isEditable(), false, "an older response must not unlock the newer selection");
  second.release();
  await answer.waitFor();
  await marked();
  assert.ok(await input.isEditable());
  assert.deepEqual(reads, ["Sauge", "Lilas"]);
  assert.equal(await list.locator('[aria-current="page"]').textContent(), "Lilas");
  assert.doesNotMatch(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, history.state])),
    /Sauge|Lilas|ctest00000|test@example/);
  phase = "reload";
  await page.reload(nav);
  await answer.waitFor();
  await marked();
  assert.deepEqual(reads, ["Sauge", "Lilas", "Lilas"]);
  assert.deepEqual(boots, [true, true]);
  await shot("restored");
  // Keep the open chat's draft on a failed explicit selection, even if a
  // keyboard shortcut or a form submission bypasses the disabled button.
  phase = "fail-open";
  await input.fill("Brouillon de Lilas");
  await menu();
  const opening = page.waitForRequest(r => r.url().endsWith(body + rows[0].id));
  await choose(inList("Sauge"));
  await opening;
  if (mobile) await page.locator("#btn-side-close").tap();
  assert.equal(await input.isEditable(), false);
  assert.ok(await page.locator("#btn-send").isDisabled());
  assert.match(await page.locator("#send-why.send-why").innerText(), /Chargement|Loading/);
  await input.press("Control+Enter");
  await page.locator("#composer").evaluate(form => form.requestSubmit());
  await shot("switching");
  failed.release();
  await page.locator(".toast").filter({ hasText: /pas pu être chargée|could not be loaded/ }).waitFor();
  assert.deepEqual(sent, []);
  assert.ok(await input.isEditable());
  assert.ok(await page.locator("#btn-send").isEnabled());
  assert.equal(await input.inputValue(), "Brouillon de Lilas");
  assert.equal(await list.locator('[aria-current="page"]').textContent(), "Lilas");
  assert.ok(await answer.isVisible());
  // Returning to the current chat cancels a pending selection immediately.
  // Its late response must not replace the draft or reopen the old choice.
  phase = "cancel-open";
  await menu();
  const retrying = page.waitForRequest(r => r.url().endsWith(body + rows[0].id));
  const late = page.waitForResponse(r => r.url().endsWith(body + rows[0].id));
  await choose(inList("Sauge"));
  await retrying;
  await choose(inList("Lilas"));
  assert.ok(await input.isEditable());
  await input.fill("Lilas, suite");
  canceled.release();
  await (await late).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.ok(await answer.isVisible());
  assert.equal(await input.inputValue(), "Lilas, suite");
  await menu();
  await choose(inList("Sauge"));
  await page.locator("#conversation").getByText("Texte Sauge", { exact: true }).first().waitFor();
  assert.equal(await input.inputValue(), "");
  await menu();
  await choose(inList("Lilas"));
  await answer.waitFor();
  await marked();
  assert.equal(await input.inputValue(), "Lilas, suite");
  phase = "draft";
  const loading = page.waitForRequest(r => r.url().endsWith(body + rows[1].id));
  await page.reload(nav);
  await loading;
  await page.locator("#opening-chat").waitFor();
  assert.equal(await page.locator("#empty").isVisible(), false);
  await shot("opening");
  assert.ok(await input.isEditable(), "initial restoration still yields to typing");
  await input.fill("Mon brouillon");
  draft.release();
  await settled();
  assert.equal(await input.inputValue(), "Mon brouillon");
  assert.equal(await answer.count(), 0);
  assert.equal(await page.evaluate(() => history.state?.birdRead), undefined);
  await input.fill("");
  await menu();
  await choose(inList("Lilas"));
  await marked();
  email = "other@example.test";
  phase = "other";
  const before = reads.length;
  await page.reload(nav);
  await settled();
  assert.equal(reads.length, before, "same IDs under another account must not restore a chat");
  assert.equal(await page.evaluate(() => history.state?.birdRead), undefined);
  for (const fail of ["partial", "down"]) {
    phase = fail;
    await page.reload(nav);
    await menu();
    const retry = list.locator("#history-phase button");
    await retry.waitFor();
    assert.equal(await list.getAttribute("aria-busy"), "false");
    assert.equal(await list.locator(".conv-open").count(), fail === "partial" ? 1 : 0);
    if (fail === "partial") assert.match(await list.innerText(), /Il manque|Some conversations/);
    await shot(fail);
    phase = "retry";
    await choose(retry);
    await inList("Sauge").waitFor();
    await settled();
    assert.equal(await list.locator(".conv-open").count(), 2);
    assert.equal(await retry.count(), 0);
  }
  assert.deepEqual(changes.slice(-3), [1, 1, 0]);
  // The account may be signed in even if the bundled workspace lookup failed.
  // Restore once from the authenticated state without assuming a choice.
  phase = "intermittent";
  await page.reload(nav);
  await settled();
  assert.equal(await list.locator(".conv-open").count(), 2);
  assert.deepEqual(repairs, ["down", "intermittent"]);
  const count = changes.length;
  phase = "declined";
  await page.reload(nav);
  await settled();
  assert.equal(await list.locator(".conv-open").count(), 0);
  assert.equal(changes.length, count);
  assert.deepEqual(repairs, ["down", "intermittent", "declined"]);
  if (mobile) {
    // Guest pages can be restored in place. Signed-in tabs reload on BFCache restore.
    // Hold the original probe until the restored page has displayed its newer catalogue.
    phase = "probing";
    const bootCount = boots.length;
    const started = page.waitForRequest("**/api/health");
    await page.goto(origin, nav);
    const old = await started;
    assert.equal(boots[bootCount], true, "guest boot must include its initial health");
    await input.fill("Keep my draft after Back");
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    await page.locator("#model-name").filter({ hasText: "Bird35B" }).waitFor({ state: "attached" });
    const stale = page.waitForResponse(r => r.request() === old);
    probe.release();
    await (await stale).finished();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await page.locator("#model-name").textContent(), "Bird35B");
    assert.ok(await page.locator("#model-status").isHidden());
    assert.equal(await page.locator("dialog.bp-sheet[open]").count(), 0);
    assert.equal(await input.inputValue(), "Keep my draft after Back");
    assert.ok(await page.locator("#btn-send").isEnabled());
    assert.deepEqual(sent, []);
    await shot("late-probe");
    console.log("OK mobile restore ignores an older off response after ready");
  }
  // Reopen a completed project with the canvas module held back. The button must
  // be usable immediately. A switch of conversation cancels a queued opening.
  phase = "code";
  const aid = "ac123456789ab";
  const doc = { kind: "code", title: mobile ? "Castles in the Loire Valley" : "Les châteaux de la Loire",
    code: { lang: "python", text: "print(4)" } };
  const chat = rows[1].conv;
  chat.turns[1].answer.canvas = { aid, version: 1, kind: "code" };
  chat.canvas = { active: aid, list: { [aid]: { aid, kind: "code", cur: 0, versions: [{ n: 1, doc }] } } };
  const open = page.locator("#conversation .cv-card-open");
  for (const leave of [true, false]) {
    const editor = hold();
    await page.route("**/canvas.js", async route => {
      await editor.wait;
      await route.fallback();
    }, { times: 1 });
    await page.goto(origin, nav);
    await menu();
    await choose(inList("Lilas"));
    await open.waitFor();
    assert.equal(await open.innerText(), mobile ? "Open" : "Ouvrir");
    assert.ok(await page.getByText(doc.title, { exact: true }).isVisible());
    if (mobile) assert.ok(await open.evaluate(b => b.offsetHeight >= 44 && b.offsetWidth >= 44));
    await choose(open);
    assert.equal(await open.getAttribute("aria-busy"), "true");
    assert.match(await page.locator(".cv-card-meta").innerText(), mobile ? /Opening/ : /Ouverture/);
    assert.equal(await page.locator("#canvas:visible").count(), 0);
    if (leave) {
      await menu();
      await choose(inList("Sauge"));
      await page.getByText("Texte Sauge", { exact: true }).waitFor();
    } else await shot("code-loading");
    editor.release();
    await page.evaluate(async () => { await (await import("/static/lazy.js")).load(); });
    if (leave) {
      assert.equal(await page.locator("#canvas:visible").count(), 0);
      assert.equal(await open.count(), 0);
      continue;
    }
    await page.locator("#canvas:visible").waitFor();
    assert.equal(await page.locator("#cv-title").innerText(), doc.title);
    assert.equal(await open.count(), 1);
    assert.equal(await page.locator(".cv-card").count(), 1);
    await choose(page.locator('#canvas [data-k="close"]'));
    await page.locator("#conversation .cv-card-open:focus").waitFor();
    await shot("code-ready");
  }
  assert.deepEqual(sent, []);
  console.log("OK", width, lang, "open saved code before the editor loads, switch safely, restore focus");
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", width, lang, "single boot, last selection, reload, draft, account switch, retry and pagination");
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || undefined });
  try { for (const mobile of [false, true]) await run(browser, mobile); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
