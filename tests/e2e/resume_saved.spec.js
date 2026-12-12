// A reload can reach a different server after the browser already saved part of the answer.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch();
  try {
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
