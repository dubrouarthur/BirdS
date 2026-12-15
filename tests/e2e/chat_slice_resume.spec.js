// node tests/e2e/chat_slice_resume.spec.js — real chat UI, local assets, synthetic SSE only.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../birds/web/static");
const origin = "http://bird.test";
const first = "Alpilles · Termine le dossier.";
const second = "Bretagne · Relis la note.";
const draft = "Brouillon privé, ne pas envoyer";
const start = { type: "agent_start", recipe: "deck_research",
  lanes: [{ id: "chercheur", role: "chercheur", label: "Recherche", group: "research" }] };

async function check(browser, scenario) {
  const crew = scenario.startsWith("agent_slice"), stop = scenario === "stop";
  const stalled = scenario === "stalled-tail", timeout = scenario.endsWith("timeout-tail");
  const cycle = scenario.endsWith("-cycle");
  const noToken = scenario === "timeout-alone", denied = scenario === "denied";
  const switched = scenario.startsWith("switch-"), refused = scenario === "refused";
  const expired = scenario === "expired", removed = scenario === "removed";
  const auto = scenario === "factory", factory = "bird-35b-factory";
  const external = stalled || timeout || noToken || denied || switched || refused || expired || removed;
  const model = "ext-qwen35-397b";
  const cut = scenario === "cut" || scenario === "read-error" || external;
  const phone = crew || stop;
  const page = await browser.newPage({ locale: "fr-FR", serviceWorkers: "block", isMobile: phone, hasTouch: phone,
    viewport: phone ? { width: 360, height: 780 } : { width: 1300, height: 860 } });
  page.setDefaultTimeout(12000);
  const posts = [], headers = [], errors = [], cancels = [];
  const resumedId = "r".repeat(22);
  const token = crew ? "synthetic-crew-token" : "synthetic-work-token";
  const slice = crew ? [start, { type: "agent_slice", auto: true, token }]
    : [{ type: "work_continue", step: 1, max: 3, token }];
  if (noToken) slice.length = 0;
  if (external) slice.unshift(...["index.html", "style.css", "script.js"].map((path, index) =>
    ({ type: "step", tool: "project_write", status: "done", index, arguments: { path } })));
  if (refused || expired || removed) slice.splice(3, 0, ...Array.from({ length: 20 }, (_, i) =>
    ({ type: "step", index: i + 3, status: "done", tool: "project_read", arguments: { path: "index.html" } })));
  if (timeout || noToken || denied) slice.push({ type: "error", code: denied ? "confirm_invalid" : "timeout" }, { type: "done" });
  const reply = content => ({ type: "answer", content, files: [], stop_reason: "answer" });
  let finishFirst, finishLast;
  const firstGate = new Promise(resolve => { finishFirst = resolve; });
  const lastGate = new Promise(resolve => { finishLast = resolve; });
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(hostedModel => localStorage.setItem("bird.prefs",
    JSON.stringify({ lang: "fr", welcomed: true, hostedModel })), external ? model : "");
  if (scenario === "read-error" || stop || stalled) await page.addInitScript(({ stop, stalled }) => {
    const fetch = window.fetch.bind(window);
    let posts = 0;
    window.fetch = async (input, init) => {
      if (new URL(input, location.href).pathname !== "/api/chat" || ++posts !== (stop ? 3 : 1)) return fetch(input, init);
      const response = await fetch(input, init), chunk = new Uint8Array(await response.arrayBuffer());
      return new Response(new ReadableStream({
        start(c) {
          c.enqueue(chunk);
          if (stop || stalled) init.signal.addEventListener("abort", () => c.error(init.signal.reason), { once:true });
        },
        pull(c) { if (!stop && !stalled) c.error(new TypeError("Synthetic network interruption")); },
      }), { headers: response.headers });
    };
  }, { stop, stalled });
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/") return route.fulfill({ path: path.join(root, "index.html") });
    if (url.pathname.startsWith("/static/")) {
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      if (file.startsWith(root + path.sep) && fs.existsSync(file)) return route.fulfill({ path: file });
      return route.abort();
    }
    if (url.pathname === "/api/health") return route.fulfill({
      json: { default_mode: "server", modes: { server: true }, model_state: "ready", limits: {},
        ...((expired || refused || scenario === "switch-usage") &&
          { cloud_usage: { month: "2026-12", percent: 5, version: 7, simulation: true } }),
        ...(auto && { model_choice: false, models: [
          { id: factory, label: "Bird35B", available: true, default: true },
        ] }),
        ...(external ? { model_choice: true, models: [
          { id: "bird-35b", label: "Bird35B", available: true, default: true },
          { id: model, label: "Qwen3.5 397B", available: true, capabilities: { tools: true } },
        ] } : {}) },
    });
    if (url.pathname === "/api/chat") {
      const n = posts.push(req.postDataJSON());
      headers.push(req.headers());
      if (n === 1) await firstGate;
      if (n === 2 && refused) return route.fulfill({ status: 409, json: { detail: { code: "factory_notice_required" } } });
      if (n === 3 && stop) return route.fulfill({
        headers: { "Content-Type":"text/event-stream", "X-Bird-Turn":resumedId },
        body: 'data: {"type":"delta","content":"Suite en cours."}\n\n',
      });
      if (n === 3) await lastGate;
      const events = n === 1 ? [...slice] : cycle && n <= 3 ? [
        ...(crew ? [{ ...start, slice: n - 1 }] : []),
        { ...slice.at(-1), token: n === 2 ? token + "-b" : token },
      ] : n === 2 ? [reply("Note relue.")] : [
        ...(crew ? [{ ...start, slice: 1 }, { type: "agent_done", ok: true, caveats: [] }] : []),
        reply("Dossier terminé."),
      ];
      if (n !== 1 || !cut) events.push({ type: "final" }, { type: "done" });
      return route.fulfill({ contentType: "text/event-stream",
        body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    if (url.pathname === "/api/chat/cancel") cancels.push(req.postDataJSON().turn);
    else if (url.pathname.startsWith("/api/chat/")) errors.push(url.pathname);
    return route.fulfill({ json: {} });
  });
  const input = page.locator("#composer-input");
  const row = name => page.locator("#conv-list [data-conv]", { hasText: name });
  const open = async name => {
    if (phone) await page.click("#btn-menu");
    await row(name).locator(".conv-open").click();
  };
  const send = async (text, city) => {
    await page.setInputFiles("#file-input", { name: city + ".txt", mimeType: "text/plain", buffer: Buffer.from(city) });
    await page.locator("#attachments .att-tray .att-card:not(.is-error)").waitFor();
    const sent = page.waitForRequest(r => r.url() === origin + "/api/chat");
    await input.fill(text);
    await input.press("Control+Enter");
    await sent;
  };
  try {
    await page.goto(origin, { waitUntil: "networkidle" });
    await send(first, "Alpilles");
    await row("Alpilles").locator(".cx-live").waitFor({ state: "attached" });
    if (cycle) {
      finishFirst();
      finishLast();
      await page.locator("#conversation:not(.is-busy) .turn-bird").waitFor();
      assert.deepEqual(posts.map(p => crew ? p.agent_slice : p.approved?.[0]), [undefined, token, token + "-b"]);
      assert.deepEqual(await page.evaluate(async () => {
        const turn = (await import("/static/core.js")).state.conv.turns.at(-1);
        return [turn.status, turn.error?.code, Boolean(turn.crew?.checkpoint)];
      }), ["error", "dropped", false]);
      assert.deepEqual(errors, []);
      console.log("OK", scenario, "repeated checkpoint refused");
      return;
    }
    if (refused || expired || removed) {
      if (!refused) await page.evaluate(async expired => {
        const { state } = await import("/static/core.js");
        if (expired) state.health.cloud_usage.version++;
        else state.health.models = state.health.models.slice(0, 1);
      }, expired);
      finishFirst();
      await page.locator("#conversation:not(.is-busy)").waitFor();
      assert.equal(posts.length, refused ? 2 : 1);
      assert.deepEqual(await page.evaluate(async () => {
        const { turns } = (await import("/static/core.js")).state.conv;
        return [turns.length, turns.at(-1)?.status, turns.at(-1)?.steps?.length];
      }), [2, "error", 23]);
      assert.equal(await input.inputValue(), "");
      assert.deepEqual(errors, []);
      console.log("OK", scenario, "preserved 23 steps");
      return;
    }
    if (noToken || denied) {
      finishFirst();
      await page.locator("#conversation:not(.is-busy) .turn-bird").waitFor();
      assert.deepEqual(await page.evaluate(async () => {
        const turn = (await import("/static/core.js")).state.conv.turns.at(-1);
        return [turn.status, turn.error?.code, turn.steps.length];
      }), ["error", denied ? "confirm_invalid" : "timeout", 3]);
      assert.equal(posts.length, 1, "no automatic replay after an error");
      assert.deepEqual(errors, []);
      console.log("OK", scenario, "no replay");
      return;
    }
    await page.click(phone ? "#btn-new-top" : "#btn-new");
    if (switched) {
      await page.click("#md-button");
      await page.click('#model-menu .md-opt[data-model="bird-35b"]');
    }
    await page.evaluate(async () => { (await import("/static/core.js")).state.agent = "off"; });
    await send(second, "Bretagne");
    await page.locator("#conversation:not(.is-busy) .turn-bird", { hasText: "Note relue." }).waitFor();
    await input.fill(draft);
    // The automatic continuation arrives while a different conversation owns the composer.
    if (auto) await page.locator("#md-button").evaluate(el => { el.hidden = true; });
    const resumed = page.waitForRequest(r => r.url() === origin + "/api/chat");
    finishFirst();
    await resumed;
    assert.equal(await input.inputValue(), draft);
    assert.equal(await page.locator("#conversation.is-busy").count(), 0);
    assert.match(await page.locator("#conversation").innerText(), /Note relue/);
    await open("Alpilles");
    await page.locator("#conversation.is-busy").waitFor();
    assert.equal(await input.inputValue(), "");
    // Leave and re-open once more before the continuation returns.
    await open("Bretagne");
    assert.equal(await input.inputValue(), draft);
    await open("Alpilles");
    if (stop) {
      await page.locator("#conversation .turn-bird", { hasText: "Suite en cours." }).waitFor();
      await page.click("#btn-stop");
      await page.locator("#conversation:not(.is-busy)").waitFor();
    }
    finishLast();
    if (!stop) {
      await page.locator("#conversation:not(.is-busy) .turn-bird", { hasText: "Dossier terminé." }).waitFor();
      assert.equal(await page.locator("#conversation [data-error]").count(), 0);
      if (external) assert.equal(await page.evaluate(async () =>
        (await import("/static/core.js")).state.conv.turns.at(-1).steps.length), 3);
    }
    assert.equal(await page.locator("#conversation .turn-bird").count(), 1);
    await open("Bretagne");
    assert.equal(await input.inputValue(), draft);
    await open("Alpilles");
    await page.waitForLoadState("networkidle");
    if (stop) assert.doesNotMatch(await page.locator("#conversation").innerText(), /Dossier terminé/);
    assert.deepEqual(cancels, stop ? [resumedId] : []);
    assert.equal(posts.length, 3, "two questions and exactly one continuation");
    const [a, b, continuation] = posts;
    assert.notEqual(a.conversation_id, b.conversation_id);
    assert.notEqual(a.agent, b.agent);
    assert.deepEqual(a.attachments.map(f => f.name), ["Alpilles.txt"]);
    assert.deepEqual(b.attachments.map(f => f.name), ["Bretagne.txt"]);
    assert.equal(continuation.conversation_id, a.conversation_id);
    assert.deepEqual(continuation.messages, a.messages);
    assert.deepEqual(continuation.attachments.map(f => [f.name, f.content]), a.attachments.map(f => [f.name, f.content]));
    assert.doesNotMatch(JSON.stringify(continuation), /Bretagne/);
    assert.equal(continuation.agent, a.agent);
    assert.equal(continuation.model, a.model);
    if (external) assert.equal(a.model, model);
    if (auto) {
      assert.equal(a.model, undefined);
      assert.equal(headers[0]["x-bird-displayed-model"], factory);
      assert.equal(headers[2]["x-bird-displayed-model"], factory);
    }
    if (switched) {
      assert.notEqual(a.model, b.model);
      assert.equal(headers[0]["x-bird-displayed-model"], model);
      assert.equal(headers[2]["x-bird-displayed-model"], model);
      assert.equal(headers[2]["x-bird-price-version"], scenario === "switch-usage" ? "7" : undefined);
      assert.equal(headers[1]["x-bird-displayed-model"], undefined);
    }
    if (crew) assert.equal(continuation.agent_slice, token);
    else assert.deepEqual(continuation.approved, [token]);
    assert.ok(!JSON.stringify(posts).includes(draft));
    assert.deepEqual(errors, []);
    console.log("OK", scenario, "after switching chats");
  } catch (error) {
    console.error(scenario, "requests:", posts.map(p => ({ question:p.messages.at(-1)?.content,
      approved:p.approved, agent_slice:p.agent_slice })), "page errors:", errors);
    throw error;
  } finally {
    finishFirst();
    finishLast();
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scenario of ["factory", "switch-model", "switch-usage", "refused", "removed", "expired",
      "timeout-alone", "denied", "timeout-tail", "agent_slice-timeout-tail", "stalled-tail",
      "work_continue-cycle", "agent_slice-cycle",
      "work_continue", "agent_slice", "cut", "read-error", "stop"])
      await check(browser, scenario);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
