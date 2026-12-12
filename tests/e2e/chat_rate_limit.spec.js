// Test on a local demo server with BIRD_URL=http://127.0.0.1:PORT/ node tests/e2e/chat_rate_limit.spec.js.
// One server rejection, then one *manual* retry. A reload must not send a request without its photo.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");

async function scenario(browser, lang) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    viewport: phone ? { width: 360, height: 780 } : { width: 1280, height: 860 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "light" : "dark",
  });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true })), lang);
  await page.route("**/api/chat", async route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 2) {
      const events = [{ type: "answer", content: "OK", stop_reason: "answer", sources: [] }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(e => `data: ${JSON.stringify(e)}\n\n`).join("") });
    }
    return route.fulfill({
      status: 429, headers: phone ? { "retry-after": "2" } : {},
      json: { detail: { code: "rate_limited", message: "too many requests, wait a minute", retry_after: phone ? 45 : 2 } },
    });
  });
  const health = page.waitForResponse(r => r.url().includes("/api/health"));
  await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9471/");
  await health;
  await page.waitForSelector("#composer-input");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 480;
    canvas.height = 720;
    canvas.getContext("2d").fillRect(50, 20, 200, 320);
    return canvas.toDataURL().split(",")[1];
  });
  const photo = { name: "photo.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") };
  const doc = { name: "notice.txt", mimeType: "text/plain", buffer: Buffer.from("Bird Academy") };
  const card = page.locator('.notice[data-error="rate_limited"]').last();
  const retry = card.locator('[data-act="retry"]');
  async function ask(prompt, files) {
    await page.setInputFiles("#file-input", files);
    await page.locator(".att-tray .att-card").nth(files.length - 1).waitFor();
    await page.fill("#composer-input", prompt);
    await page.locator("#btn-send").click();
    await card.locator("[data-until]").waitFor();
    assert.equal(await retry.isDisabled(), true);
    assert.match(await card.innerText(), phone ? /réessayer dans [12] s/ : /try again in [12] s/);
    assert.doesNotMatch(await card.textContent(), /HTTP 429|too many requests|wait a minute|automati/i);
    assert.equal(await card.locator("details").count(), 0);
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("wait a minute")), false);
  }
  const prompt = phone ? "Compare la photo et la notice." : "Compare the photo and the notes.";
  await ask(prompt, [doc, photo]);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].images.length, 1);
  assert.equal(sent[0].attachments[0].content, "Bird Academy");
  assert.equal(sent[0].messages.at(-1).content, prompt);
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, `429-${lang}.png`) });
  await page.fill("#composer-input", "Autre brouillon");
  await card.locator("[data-until]").waitFor({ state: "detached", timeout: 3500 });
  assert.equal(sent.length, 1);
  assert.equal(await retry.isEnabled(), true);
  await retry.evaluate(b => { b.click(); b.click(); });
  await page.locator(".turn-bird").filter({ hasText: "OK" }).last().waitFor();
  assert.equal(sent.length, 2);
  for (const key of ["messages", "images", "attachments", "conversation_id"])
    assert.deepEqual(sent[1][key], sent[0][key], key);
  assert.equal(await page.inputValue("#composer-input"), "Autre brouillon");
  assert.equal(await page.locator(".turn-user").count(), 1);
  await ask("Portrait", [photo]);
  await page.reload();
  await card.waitFor();
  await card.locator("[data-until]").waitFor({ state: "detached", timeout: 3500 });
  await retry.click();
  assert.equal(await page.inputValue("#composer-input"), "Portrait");
  assert.equal(sent.length, 3, "a reload cannot trigger a retry or send text without the original image");
  assert.deepEqual(errors, []);
  console.log(lang, "rate limit, manual retry with photo + file, double click, draft and reload OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) await scenario(browser, lang);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
