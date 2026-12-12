// Local demo server only. Model status and all chat turns are synthetic.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const base = process.env.BIRD_URL || "http://127.0.0.1:9471/";
const ok = [{ type: "answer", content: "RESULT", stop_reason: "answer", sources: [] }, { type: "done" }];

async function setup(browser, lang, status) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    viewport: phone ? { width: 360, height: 740 } : { width: 1280, height: 800 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light",
  });
  page.setDefaultTimeout(7500);
  const ctx = { page, posts: [], errors: [], status, probes: 0 };
  page.on("pageerror", e => ctx.errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/api/health*", async route => {
    ctx.probes++;
    const r = await route.fetch();
    const h = await r.json();
    const hold = ctx.hold;
    if (hold) await hold;
    const ready = ctx.status === "ready";
    await route.fulfill({ response: r, json: {
      ...h, modes: { demo: true, server: true }, default_mode: "server", images_modes: { server: true },
      model_label: "Bird 35B Fast", model_state: ctx.status, model_choice: false,
      models: [
        { id: "bird-s-4b", label: "Bird S 4B", available: false, reason: "disabled" },
        { id: "bird-35b-fast", label: "Bird 35B Fast", default: true, available: ready, reason: ready ? null : "down" },
      ],
    } });
  });
  await page.route("**/api/chat", route => {
    ctx.posts.push(route.request().postDataJSON());
    if (ctx.error) return route.fulfill({ status: 503, json: { detail: { code: ctx.error } } });
    return route.fulfill({ contentType: "text/event-stream", body: ok.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base);
  await page.waitForSelector("#composer-input");
  await page.waitForFunction(() => document.getElementById("btn-model").classList.contains("is-pending") === false);
  return ctx;
}

async function maintenance(browser, lang) {
  const c = await setup(browser, lang, "down"), { page } = c;
  const check = page.locator("[data-check-model]");
  await check.waitFor();
  await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("Budget 125") });
  await page.locator(".att-tray .att-card").first().waitFor();
  await page.fill("#composer-input", "Analyse");
  assert.equal(await page.isDisabled("#btn-send"), true);
  assert.match(await page.locator("#model-name").textContent(), /35B Fast/);
  await page.keyboard.press("Control+Enter");
  await page.locator("#composer-input").blur();
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".att-card")).display === "flex");
  await page.evaluate(() => document.fonts.ready);
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "draft-" + lang + ".png") });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  const n = c.probes;
  await check.evaluate(b => { b.click(); b.click(); });
  await page.waitForSelector("[data-check-model]:enabled");
  assert.match(await page.locator("#model-status").innerText(), /encore indisponible|still unavailable/i);
  assert.equal(c.probes, n + 1);
  assert.equal(await page.inputValue("#composer-input"), "Analyse");
  assert.equal(c.posts.length, 0);
  c.status = "ready";
  await check.click();
  await check.waitFor({ state: "hidden" });
  assert.equal(c.posts.length, 0, "checking never submits the draft");
  await page.click("#btn-send");
  await page.locator(".turn-bird").filter({ hasText: "RESULT" }).waitFor();
  assert.equal(c.posts.length, 1);
  assert.equal(c.posts[0].messages.at(-1).content, "Analyse");
  assert.equal(c.posts[0].attachments[0].content, "Budget 125");
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log(lang, "paused Fast, original draft and file, manual recovery OK");
}

async function pending(browser, cancel) {
  const c = await setup(browser, "fr", "ready"), { page } = c;
  await page.clock.install();
  c.error = "endpoint_down";
  await page.fill("#composer-input", "En attente");
  await page.click("#btn-send");
  await page.locator("[data-act=notify]").click();
  const stop = page.locator("[data-act=stop-wait]");
  await stop.waitFor();
  let release;
  c.hold = new Promise(resolve => { release = resolve; });
  c.error = null;
  const poll = page.waitForRequest("**/api/health");
  await page.clock.fastForward(31000);
  await poll;
  if (cancel) await stop.click();
  const ready = page.waitForResponse("**/api/health");
  release();
  await (await ready).finished();
  if (cancel) {
    await page.locator("[data-act=notify]").waitFor();
    await page.clock.fastForward(31000);
    assert.equal(c.posts.length, 1, "late health after cancel must not submit or rearm");
  } else {
    await page.locator(".turn-bird").filter({ hasText: "RESULT" }).waitFor();
    assert.equal(c.posts.length, 2);
    assert.deepEqual(c.posts[0].messages, c.posts[1].messages);
  }
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("in-flight status check", cancel ? "cancelled safely" : "sent once");
}

async function lostPhoto(browser) {
  const c = await setup(browser, "en", "ready"), { page } = c;
  c.error = "endpoint_down";
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 512;
    canvas.getContext("2d").fillRect(5, 5, 160, 280);
    return canvas.toDataURL().split(",")[1];
  });
  await page.setInputFiles("#file-input", { name: "photo.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
  await page.locator(".att-tray .att-card").first().waitFor();
  await page.fill("#composer-input", "Edit this image");
  await page.click("#btn-send");
  const retry = page.locator(".notice [data-act=retry]").last();
  await retry.waitFor();
  await page.reload();
  await retry.click();
  assert.equal(await page.inputValue("#composer-input"), "Edit this image");
  await page.fill("#composer-input", "Another draft");
  await page.locator("[data-act=notify]").click();
  assert.equal(await page.locator("[data-act=stop-wait]").count(), 0);
  assert.equal(await page.inputValue("#composer-input"), "Another draft");
  assert.equal(c.posts.length, 1);
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("HTTP 503 with absent photo never silently turns into a text request");
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) await maintenance(browser, lang);
    await pending(browser, true);
    await pending(browser, false);
    await lostPhoto(browser);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
