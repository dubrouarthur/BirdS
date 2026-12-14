// A reload can reach a different server after the browser already saved part of the answer.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function savedGame(browser, active) {
  const page = await browser.newPage({ viewport: { width: active ? 1280 : 360, height: 800 }, locale: "fr-FR" });
  const aid = "a0123456789ab", project = { id: "cp_" + "1".repeat(32), head: "a".repeat(40) };
  const doc = { kind: "code", title: "Le chat et la souris", code: { lang: "html", text: "<canvas></canvas>" } };
  const first = "Fais un jeu du chat et de la souris", next = "il faut qu'on vois le chat de derriere c trop dur de le piloter la";
  const stored = {
    id: "c123456789", title: doc.title, created: Date.now(), updated: Date.now(), attachments: [],
    turns: [
      { role: "user", id: "u123456789", content: first, ts: Date.now() },
      { role: "assistant", id: "a123456789", mode: "demo", ts: Date.now(),
        status: "error", error: { code: "factory_notice_required" }, canvasMade: { aid, n: 2, base: 1 } },
    ],
    canvas: { active: active ? aid : null, list: { [aid]: { aid, project, cur: 1, kind: "code", fresh: false,
      versions: [{ n: 1, doc: { ...doc, title: "Ancien" } }, { n: 2, doc, bird: true }] } } },
  };
  await page.addInitScript(c => {
    localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
    localStorage.setItem("bird.current", c.id);
    localStorage.setItem("bird.convs", JSON.stringify([{ id: c.id, title: c.title, updated: c.updated }]));
    localStorage.setItem("bird.conv." + c.id, JSON.stringify(c));
  }, stored);
  const posts = [];
  await page.route("**/api/chat", route => {
    posts.push(route.request().postDataJSON());
    return route.fulfill({ contentType: "text/event-stream",
      body: [{ type: "answer", content: "Ok" }, { type: "final" }, { type: "done" }].map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9414/");
  await page.locator("#conversation .turn-bird").first().waitFor();
  await page.waitForSelector("#md-button[data-mode='demo']");
  assert.deepEqual(errors, []);
  assert.equal(posts.length, 0);
  assert.equal(await page.locator("#canvas:visible").count(), 0);
  await page.fill("#composer-input", next);
  await page.waitForSelector("#btn-send:not([hidden]):enabled");
  const posted = page.waitForRequest(r => r.url().endsWith("/api/chat"));
  await page.press("#composer-input", "Control+Enter");
  await posted;
  await page.waitForSelector("#conversation:not(.is-busy)");
  assert.equal(posts.length, 1);
  const { canvas, messages } = posts[0];
  assert.deepEqual(canvas.doc, doc);
  assert.deepEqual(canvas.project, project);
  assert.equal(canvas.version, 2);
  assert.equal(canvas.fresh, true);
  assert.equal(canvas.open, false);
  assert.deepEqual(messages.map(m => m.role), ["user", "assistant", "user"]);
  assert.equal(messages[0].content, first);
  assert.equal(messages[1].interrupted, true);
  assert.ok(!JSON.stringify(messages).includes(project.id));
  assert.equal(messages[2].content, next);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const active of [false, true]) await savedGame(browser, active);
    for (const replay of [false, true]) {
      const page = await browser.newPage({ viewport: { width: replay ? 360 : 1280, height: 800 }, locale: "fr-FR" });
      const errors = [];
      const aid = "a0123456789ab";
      const doc = { kind: "code", title: "Test", code: { html: "<h1>Test</h1>" } };
      const stored = {
        id: "c123456789", title: "Test", created: Date.now(), updated: Date.now(), attachments: [],
        turns: [
          { role: "user", id: "u123456789", content: "Fais une page", ts: Date.now() },
          { role: "assistant", id: "a123456789", mode: "demo", ts: Date.now(),
            status: "error", error: { code: "dropped" },
            answer: { content: "Début déjà reçu", stop_reason: "interrupted", sources: [] },
            resume: { id: "ab".repeat(11), n: 9, at: Date.now() },
            canvasMade: { aid, n: 1, base: null }, canvasLive: { aid, phase: "final", version: 1 } },
        ],
        canvas: { active: null, list: { [aid]: { aid, cur: 0, kind: "code", versions: [{ n: 1, doc, bird: true }] } } },
      };
      await page.addInitScript((c) => {
        localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
        localStorage.setItem("bird.current", c.id);
        localStorage.setItem("bird.convs", JSON.stringify([{ id: c.id, title: c.title, updated: c.updated }]));
        localStorage.setItem("bird.conv." + c.id, JSON.stringify(c));
      }, stored);
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("request", (r) => {
        if (r.method() === "POST" && /\/api\/(?:chat$|code\/)/.test(r.url())) errors.push("unexpected write");
      });
      const answer = replay ? [
        { type: "canvas", aid, kind: "code", phase: "final", doc },
        { type: "answer", content: "Version reçue", stop_reason: "answer" }, { type: "final" }, { type: "done" },
      ] : [{ type: "error", code: "turn_gone" }, { type: "done" }];
      await page.route("**/api/chat/resume**", (route) => route.fulfill({
        contentType: "text/event-stream", body: answer.map(e => "data: " + JSON.stringify(e) + "\n\n").join(""),
      }));
      const response = page.waitForResponse(r => r.url().includes("/api/chat/resume?"));
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9414/");
      await response;
      await page.waitForFunction(id => !JSON.parse(localStorage.getItem("bird.conv." + id)).turns[1].resume, stored.id);
      const c = await page.evaluate(id => JSON.parse(localStorage.getItem("bird.conv." + id)), stored.id);
      assert.equal(c.turns[1].answer.content, replay ? "Version reçue" : "Début déjà reçu");
      assert.equal(c.canvas.list[aid].versions.length, 1);
      assert.equal(c.turns[1].canvasMade.n, 1);
      assert.deepEqual(errors, []);
      await page.close();
    }
    console.log("ok: saved partial answer and deduplicated canvas replay");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
