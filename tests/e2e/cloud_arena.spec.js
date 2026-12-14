// Local, synthetic Cloud offer. Recovery never sends the draft. Arena never saves the comparison in chat.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9707/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));

async function check(browser, lang, width, colorScheme, tracking = false) {
  const phone = width === 320;
  const page = await browser.newPage({ viewport: { width, height: phone ? 720 : 840 }, locale: lang,
    colorScheme, hasTouch: phone, isMobile: phone, serviceWorkers: "block" });
  let ready = false, changed = false;
  const models = [
    { id: "bird-35b-factory", label: "Bird Factory", default: true, available: true, local: false },
    { id: "gpt-oss-120b", label: "GPT-OSS 120B", available: true, local: false, intensity: "higher" },
  ];
  if (tracking) models[1] = { ...models[1], id: "ext-atlas", label: "Atlas" };
  const sent = [], errors = [];
  const draft = lang === "fr" ? "Conserver ce brouillon." : "Keep this draft.";
  const question = lang === "fr" ? "Question temporaire 731" : "Temporary question 731";
  const activate = el => phone ? el.tap() : el.press("Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ animations: "disabled",
      path: path.join(process.env.SHOTS, [name, lang, width, colorScheme].join("-") + ".png") });
  };
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({ lang, theme }) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, mode: "server", welcomed: true }));
  }, { lang, theme: colorScheme });
  await page.route("**/*", async r => {
    const req = r.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return r.abort();
    if (url.pathname === "/api/auth/me") return r.fulfill({ json: {
      enabled: true, account: { email: "bird@example.test", tier: "free" },
    } });
    if (url.pathname === "/api/health") return r.fulfill({ json: {
      modes: { server: true }, default_mode: "server", model_choice: true, bird_local: false, accounts: true,
      models_off: false, model_state: "ready", models: ready ? [
        ...models, { id: "bird-35b", label: "Bird Full", available: true },
      ] : [],
      ...(ready && tracking ? { monthly_tracking: true, catalog_version: 4 } : {
        cloud_usage: ready ? { month: "2026-12", percent: 42, version: 2, simulation: true } : { unavailable: true },
      }),
    } });
    if (url.pathname !== "/api/chat") return url.pathname.startsWith("/api/") ? r.fulfill({ json: {} }) : r.continue();
    const body = req.postDataJSON();
    sent.push({ body, headers: req.headers() });
    if (changed && body.model === models[0].id) return r.fulfill({
      status: 409, json: { detail: { code: "cloud_price_changed" } },
    });
    const events = [{ type: "answer", content: "OK" },
      { type: "usage", model_id: changed ? models[0].id : body.model,
        prompt_tokens: 10, completion_tokens: 1, seconds: 1 }, { type: "done" }];
    return r.fulfill({ contentType: "text/event-stream",
      body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  try {
    await page.goto(root.href);
    const retry = page.locator("#model-status [data-check-model]"), input = page.locator("#composer-input");
    await retry.waitFor();
    await input.fill(draft);
    await shot("unavailable");
    await activate(retry);
    await page.locator("#model-status [data-check-model]:enabled").waitFor();
    ready = true;
    await activate(retry);
    const picker = page.locator('#md-button[data-model="bird-35b-factory"]');
    await picker.waitFor();
    assert.equal(await input.inputValue(), draft);
    assert.equal(sent.length, 0);
    await activate(picker);
    await activate(page.locator('#model-menu [data-act="arena"]'));
    const arena = page.locator(".arena"), choices = arena.locator("select");
    await arena.waitFor();
    assert.deepEqual(await choices.evaluateAll(els => els.map(el => el.value)), ["", ""]);
    for (const select of await choices.all()) {
      assert.deepEqual(await select.locator('option:not([value=""])').allTextContents(), ["Bird35B", models[1].label]);
    }
    await arena.locator("textarea").fill(question);
    await activate(arena.locator(".arena-go"));
    await arena.locator("#arena-hint").waitFor();
    assert.equal(sent.length, 0);
    for (const [i, m] of models.entries()) await choices.nth(i).selectOption(m.id);
    await activate(arena.locator(".arena-go"));
    await arena.locator('[data-status="done"]').nth(1).waitFor();
    assert.equal(sent.length, 2);
    assert.deepEqual(sent.map(s => s.body.model).sort(), models.map(m => m.id).sort());
    for (const { body, headers } of sent) {
      const version = body.model === models[1].id ? "4" : undefined;
      assert.equal(headers["x-bird-price-version"], tracking ? version : "2");
      assert.equal(headers["x-bird-displayed-model"], body.model);
      assert.equal(body.temporary, true);
      assert.deepEqual(body.messages, [{ role: "user", content: question }]);
    }
    assert.ok(await arena.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    await shot("arena");
    // Neither a changed offer nor a mismatched model may trigger a fallback or show a false success.
    changed = true;
    await activate(arena.locator(".arena-go"));
    await arena.locator('[data-status="error"]').nth(1).waitFor();
    assert.equal(sent.length, 4);
    assert.deepEqual(await arena.locator(".arena-answer").allTextContents(), ["", ""]);
    assert.equal(await arena.locator("textarea").inputValue(), question);
    await page.keyboard.press("Escape");
    await arena.waitFor({ state: "detached" });
    assert.equal(await input.inputValue(), draft);
    assert.equal(await page.locator(".turn-bird").count(), 0);
    assert.ok(await page.evaluate(text => ![localStorage, sessionStorage].some(s =>
      Object.values(s).some(value => value.includes(text))), question));
    assert.deepEqual(errors, []);
    console.log("Cloud arena", lang, width, colorScheme, "OK");
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || undefined });
  try {
    await check(browser, "fr", 320, "light", true);
    for (const [lang, width, color] of [["fr", 320, "dark"], ["en", 1280, "light"],
      ["en", 320, "light"], ["fr", 1280, "dark"]]) await check(browser, lang, width, color);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
