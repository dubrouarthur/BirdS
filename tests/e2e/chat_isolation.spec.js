// Delay the repository module that runTurn needs before /api/chat. All origins, including the API, are mocked.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../birds/web/static");
async function check(browser, change) {
  const page = await browser.newPage({ locale: "fr-FR", viewport: { width: 1360, height: 900 } });
  page.setDefaultTimeout(10000);
  const posts = [], errors = [];
  let release, user = "first@example.test";
  const wait = new Promise(resolve => { release = resolve; });
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" })));
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== "http://bird.test") return route.abort();
    if (url.pathname === "/") return route.fulfill({ path: path.join(root, "index.html") });
    if (url.pathname.startsWith("/static/")) {
      if (url.pathname === "/static/repo-picker-data.js") await wait;
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      if (file.startsWith(root + path.sep) && fs.existsSync(file)) return route.fulfill({ path: file });
      return route.abort();
    }
    if (url.pathname === "/api/health") return route.fulfill({
      json: { default_mode: "server", modes: { server: true, user: true }, accounts: true, model_state: "ready", limits: {} },
    });
    if (url.pathname === "/api/auth/me") return route.fulfill({
      json: { enabled: true, account: { email: user, tier: "free" } },
    });
    if (url.pathname === "/api/chat") {
      posts.push(req.postDataJSON());
      const events = [{ type: "answer", content: "OK" }, { type: "final" }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    return route.fulfill({ json: {} });
  });
  await page.goto("http://bird.test", { waitUntil: "domcontentloaded" });
  await page.locator("#nav-account.is-member").waitFor({ state: "attached" });
  if (change === "endpoint") await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    Object.assign(state.prefs, { mode: "user", endpoint: "https://first.example.test" });
  });
  async function send(tag) {
    const cid = await page.evaluate(async tag => {
      const { state } = await import("/static/core.js");
      state.conv.attachments.push({ name: tag + ".txt", content: "Fichier " + tag, encoding: "text" });
      return state.conv.cid;
    }, tag);
    await page.fill("#composer-input", "Question " + tag);
    await page.press("#composer-input", "Control+Enter");
    await page.waitForSelector("#conversation.is-busy");
    return cid;
  }
  const ids = { A: await send("A") };
  if (change === "chat") {
    await page.click("#btn-new");
    await page.evaluate(async () => { (await import("/static/core.js")).state.agent = "off"; });
    ids.B = await send("B");
  } else if (change === "account") {
    user = "second@example.test";
    await page.evaluate(async () => (await import("/static/account.js")).loadAccount(true));
    assert.equal(await page.locator("#nav-account.is-member").getAttribute("title"), user);
  } else if (change === "endpoint") {
    await page.evaluate(async () => { (await import("/static/core.js")).state.prefs.endpoint = "https://second.example.test"; });
  } else {
    await page.evaluate(async () => { (await import("/static/core.js")).state.prefs.mode = "user"; });
  }
  assert.equal(posts.length, 0);
  release();
  await page.waitForSelector("#conversation:not(.is-busy)");
  if (change === "chat") {
    await page.waitForLoadState("networkidle");
    assert.equal(posts.length, 2);
    for (const [tag, cid] of Object.entries(ids)) {
      const body = posts.find(p => p.conversation_id === cid);
      assert.deepEqual(body.messages, [{ role: "user", content: "Question " + tag }]);
      assert.deepEqual(body.attachments.map(a => a.content), ["Fichier " + tag]);
      assert.equal(body.agent, tag === "A" ? "auto" : "off");
    }
  } else {
    assert.equal(posts.length, 0, "a different " + change + " cannot receive this request");
    // the turn is stopped, never sent elsewhere: the stopped notice, or (an account change stops the running
    // turn itself) the interrupted answer with its « Relancer »
    await page.locator('.notice[data-error="stopped"] [data-act="retry"], .turn-bird [data-act="restart"]').first().waitFor();
    assert.match(await page.locator("#conversation").innerText(), /Question A/);
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", change);
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const change of ["chat", "account", "mode", "endpoint"]) await check(browser, change);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
