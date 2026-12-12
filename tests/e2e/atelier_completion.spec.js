// The Atelier stream may end before a save or a question is resolved. No real request to an agent.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

const url = process.env.BIRD_URL || "http://127.0.0.1:9413/";
const id = "u".repeat(22);
const packet = (route, events) => route.fulfill({
  headers: { "Content-Type": "text/event-stream", "X-Bird-Turn": id },
  body: events.map(event => "data: " + JSON.stringify(event) + "\n\n").join(""),
});

async function check(browser, scenario) {
  const page = await browser.newPage({ locale: "fr-FR", viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true });
  const errors = [], posts = [], reads = [], history = [];
  const question = scenario === "question";
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" })));
  if (question) {
    await page.route("**/api/health", async route => {
      const health = await (await route.fetch()).json();
      await route.fulfill({ json: { ...health, accounts: true, default_mode: "server", modes: { server: true }, session_panel: "1" } });
    });
    await page.route("**/api/auth/me", route => route.fulfill({
      json: { enabled: true, account: { email: "member@example.test", tier: "free" } },
    }));
    await page.route("**/api/session/state", route => route.fulfill({
      json: { v: 1, environment: { etag: "e1", name: "Partagé", kind: "shared", mode: "online", state: "ready" } },
    }));
  }
  let release;
  const wait = new Promise(resolve => { release = resolve; });
  const finish = [
    { type: "answer", content: "Version confirmée.", stop_reason: "answer" }, { type: "final" }, { type: "done" },
  ];
  await page.route("**/api/chat", async route => {
    posts.push(route.request().method());
    history.push(route.request().postDataJSON().messages);
    if (posts.length > 1) return packet(route, finish);
    await wait;
    return packet(route, [
      { type: "step", tool: "write_file", index: 0, info: { engine: true }, arguments: { file_path: "index.html" }, status: "done" },
      ...(question ? [
        { type: "agent_start", recipe: "deck_research", lanes: [] },
        { type: "agent_done", ok: true, caveats: [] },
        { type: "answer", content: "Quelle page ajouter ?", stop_reason: "answer", awaiting_input: true },
      ] : [{ type: "answer", content: "Version à contrôler.", stop_reason: scenario === "cut" ? "interrupted" : "answer" }]),
      { type: "final", atelier_pending: scenario === "pending" }, { type: "done" },
    ]);
  });
  await page.route("**/api/chat/resume?*", route => {
    const q = new URL(route.request().url()).searchParams;
    reads.push([route.request().method(), q.get("turn"), q.get("after"), q.get("project")]);
    return packet(route, finish);
  });
  await page.goto(url, { waitUntil: "networkidle", timeout: 40000 });
  if (question) assert.equal(await page.locator("#nav-account.is-member").getAttribute("title"), "member@example.test");
  const send = async text => {
    await page.fill("#composer-input", text);
    await page.press("#composer-input", "Control+Enter");
  };
  await send("Corrige mon site.");
  await page.waitForSelector("#conversation.is-busy");
  await send("Ajoute une page avec les horaires.");
  await page.waitForSelector("#queue .qu-item");
  if (question) await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    window.alerts = [];
    window.Notification = class {
      static permission = "granted";
      constructor(title) { window.alerts.push(title); }
    };
  });
  release();
  await page.waitForSelector("#conversation:not(.is-busy) .turn-bird");
  if (scenario !== "complete") {
    assert.deepEqual(posts, ["POST"], scenario + " must keep the queue paused");
    assert.equal(await page.locator('#queue [data-act="qu-resume"]').count(), 1);
    if (question) {
      assert.deepEqual(await page.evaluate(() => { delete document.hidden; return window.alerts; }), []);
      assert.equal(await page.locator('#conversation [data-act="resume-turn"]').count(), 0);
      await page.tap("#btn-session");
      await page.locator('[data-block="environment"]', { hasText: "Agent de l’Atelier" }).waitFor();
      await page.reload({ waitUntil: "networkidle", timeout: 40000 });
      await page.locator("#conversation .turn-bird", { hasText: "Quelle page ajouter" }).waitFor();
      assert.deepEqual(posts, ["POST"], "a reload is not a reply");
      assert.deepEqual(reads, []);
      await page.tap('#queue [data-act="qu-resume"]');
    }
    if (scenario === "pending") {
      const resume = page.locator('#conversation [data-act="resume-turn"]');
      await resume.waitFor();
      assert.deepEqual(reads, []);
      await resume.tap();
      await page.locator("#conversation .turn-bird", { hasText: "Version confirmée." }).waitFor();
      assert.deepEqual(reads, [["GET", id, "0", "1"]]);
      assert.equal(await resume.count(), 0);
      assert.deepEqual(posts, ["POST"]);
      await page.tap('#queue [data-act="qu-resume"]');
    }
  }
  if (scenario !== "cut") await page.locator("#conversation .turn-bird", { hasText: "Version confirmée." })
    .nth(scenario === "pending" ? 1 : 0).waitFor();
  assert.equal(posts.length, scenario === "cut" ? 1 : 2);
  if (question) {
    const reply = history[1].find(m => m.role === "assistant");
    assert.equal(reply.content, "Quelle page ajouter ?");
    assert.equal(reply.interrupted, undefined);
  }
  assert.deepEqual(errors, []);
  console.log("Atelier queue", scenario, "OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scenario of ["question", "pending", "cut", "complete"]) await check(browser, scenario);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
