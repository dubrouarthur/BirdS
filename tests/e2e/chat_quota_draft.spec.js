// Local demo only. Hold the 429 until a person has had time to type a different draft.
// BIRD_URL=http://127.0.0.1:9624/ node tests/e2e/chat_quota_draft.spec.js
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9624/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), "Use a local demo server");
const passage = "En mars, les librairies ont reçu plus de commandes que le mois précédent.";
const refused = "Compare ce passage à la note et à la photo.";
const draft = "Autre brouillon à conserver, même si le message précédent est refusé.";

async function scenario(browser, mobile, occupied, switchAccount = false) {
  const page = await browser.newPage({
    locale: "fr-FR", viewport: mobile ? { width: 360, height: 800 } : { width: 1280, height: 860 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "dark" : "light",
  });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({ lang: "fr", welcomed: true })));
  await page.route("**/*", route => new URL(route.request().url()).origin === url.origin ?
    route.continue() : route.abort());
  await page.route(new URL("/api/health", url).href, async route => {
    const health = await (await route.fetch({ maxRedirects: 0 })).json();
    return route.fulfill({ json: { ...health, accounts: switchAccount, default_mode: "server", modes: { server: true },
      images_modes: { server: true } } });
  });
  let user = "first@example.test";
  await page.route(new URL("/api/auth/me", url).href, route => route.fulfill({
    json: { enabled: true, account: { email: user, tier: "free" } },
  }));
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(new URL("/api/chat", url).href, async route => {
    sent.push(route.request().postDataJSON());
    if (sent.length !== 2) {
      const events = [{ type: "answer", content: passage, stop_reason: "answer" }, { type: "final" }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
    }
    await held;
    return route.fulfill({
      status: 429, headers: { "retry-after": "3600" },
      json: { detail: { code: "quota_reached", message: "daily limit reached",
        quota: { scope: "messages", messages: { limit: 6, remaining: 0 }, reset_in: 3600 } } },
    });
  });

  try {
    await page.goto(url.href, { waitUntil: "networkidle", timeout: 30000 });
    const input = page.locator("#composer-input");
    const send = async text => {
      await input.fill(text);
      await page.locator("#btn-send").click();
    };
    await send("Résume les résultats du mois.");
    const source = page.locator("#conversation:not(.is-busy) .turn-bird .md p").filter({ hasText: passage });
    await source.waitFor();
    await source.evaluate(p => {
      const range = document.createRange();
      range.selectNodeContents(p);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    });
    await page.locator('.am-bubble [data-act="quote-ask"]').click();
    const quote = page.locator("#quotes .am-quote");
    await quote.waitFor();
    const png = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 800;
      canvas.height = 600;
      canvas.getContext("2d").fillRect(5, 10, 70, 120);
      return canvas.toDataURL().split(",")[1];
    });
    await page.setInputFiles("#file-input", [
      { name: "ventes.txt", mimeType: "text/plain", buffer: Buffer.from("Mars : 405 commandes") },
      { name: "photo.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") },
    ]);
    const pending = page.locator("#attachments .att-tray .att-card");
    await page.locator("#attachments .att-tray .att-img:not(.is-error) img").waitFor();
    await pending.nth(1).waitFor();
    const request = page.waitForRequest(r => r.url() === new URL("/api/chat", url).href);
    await send(refused);
    await request;
    await page.locator("#conversation.is-busy").waitFor();
    assert.equal(await input.inputValue(), "");
    if (occupied) await input.fill(draft);
    if (switchAccount) {
      user = "second@example.test";
      await page.evaluate(async () => {
        const app = document.querySelector('script[src$="/app.js"]').src;
        await (await import(new URL("./account.js", app).href)).loadAccount(true);
      });
      assert.equal(await page.locator("#nav-account.is-member").getAttribute("title"), user);
    }
    release();
    if (!switchAccount) await page.locator('#quota-card[data-error="quota_reached"]').waitFor();
    await page.locator("#conversation:not(.is-busy)").waitFor();
    assert.equal(sent.length, 2);
    assert.ok(sent[1].messages.at(-1).content.includes(passage));
    assert.equal(sent[1].attachments[0].content, "Mars : 405 commandes");
    assert.equal(sent[1].images.length, 1);
    const original = page.locator(".turn-user").filter({ hasText: refused });
    if (switchAccount) {
      assert.equal(await input.inputValue(), "");
      assert.equal(await pending.count(), 0);
      assert.equal(await quote.count(), 0);
      assert.equal(await page.locator("#quota-card").isVisible(), false);
      assert.deepEqual(errors, []);
      console.log("OK old account cannot refill composer or block new account");
      return;
    } else if (occupied) {
      assert.equal(await input.inputValue(), draft);
      assert.equal(await original.count(), 1);
      assert.ok(await original.isVisible());
      assert.equal(await original.locator("blockquote.am-quoted").count(), 1);
      assert.equal(await original.locator(".att-card").count(), 2);
      assert.equal(await quote.count(), 0);
      assert.equal(await pending.count(), 0);
    } else {
      assert.equal(await input.inputValue(), refused);
      assert.equal(await original.count(), 0);
      assert.equal(await quote.count(), 1);
      assert.ok((await quote.textContent()).includes(passage));
      assert.equal(await pending.count(), 2);
      assert.equal(await page.locator("#attachments .att-tray .att-doc").count(), 1);
      assert.equal(await page.locator("#attachments .att-tray .att-img").count(), 1);
      // Simulate the next period. Only a manual send may submit the restored text, quote and files.
      const refresh = page.waitForResponse(r => r.url().includes("/api/health"));
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await refresh;
      await page.locator("#quota-card").waitFor({ state: "hidden" });
      assert.equal(sent.length, 2);
      await page.locator("#btn-send").click();
      await original.waitFor();
      await page.locator("#conversation:not(.is-busy)").waitFor();
      assert.equal(sent.length, 3);
      for (const key of ["messages", "images", "attachments", "conversation_id"])
        assert.deepEqual(sent[2][key], sent[1][key], key);
    }
    assert.deepEqual(errors, []);
    console.log(mobile ? "mobile" : "desktop", occupied ? "new draft preserved" : "message, quote and files restored", "OK");
  } finally {
    release();
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    await scenario(browser, false, false, true);
    for (const mobile of [false, true])
      for (const occupied of [true, false]) await scenario(browser, mobile, occupied);
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
