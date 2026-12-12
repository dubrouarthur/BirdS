// BIRD_URL=http://127.0.0.1:9624/ node tests/e2e/chat_pending_files.spec.js
// Switch conversations with an unsent image or while File.arrayBuffer() is pending. No real chat calls.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9624/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), "Use a local demo server");

async function check(browser, mobile, photo) {
  const page = await browser.newPage({ locale: "fr-FR", isMobile: mobile, hasTouch: mobile,
    viewport: mobile ? { width: 360, height: 800 } : { width: 1280, height: 860 } });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  await page.addInitScript(() => {
    localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
    const read = File.prototype.arrayBuffer;
    File.prototype.arrayBuffer = async function () {
      const bytes = await read.call(this);
      if (this.name === "attente.txt") await new Promise(resolve => { window.releaseFile = resolve; });
      return bytes;
    };
  });
  await page.route("**/*", route => new URL(route.request().url()).origin === url.origin ? route.continue() : route.abort());
  await page.route(new URL("/api/health", url).href, async route => {
    const health = await (await route.fetch({ maxRedirects: 0 })).json();
    return route.fulfill({ json: { ...health, accounts: false, default_mode: "server",
      modes: { server: true }, images_modes: { server: true } } });
  });
  await page.route(new URL("/api/chat", url).href, route => {
    sent.push(route.request().postDataJSON());
    const events = [{ type: "answer", content: "Réponse " + sent.length }, { type: "final" }, { type: "done" }];
    return route.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  try {
    await page.goto(url.href, { waitUntil: "networkidle", timeout: 30000 });
    const input = page.locator("#composer-input");
    const tray = page.locator("#attachments .att-tray .att-card");
    const pending = page.locator("#attachments .att-tray .att-img:not(.is-error) img");
    async function send(text, n) {
      await input.fill(text);
      await page.locator("#btn-send").click();
      await page.locator("#conversation:not(.is-busy) .turn-bird", { hasText: "Réponse " + n }).waitFor();
      assert.equal(sent.length, n);
      return sent[n - 1];
    }
    const first = await send("Dossier Alpilles", 1);
    if (photo) {
      const png = await page.evaluate(() => {
        const c = document.createElement("canvas");
        c.width = 800;
        c.height = 600;
        c.getContext("2d").fillRect(5, 10, 70, 120);
        return c.toDataURL().split(",")[1];
      });
      await page.setInputFiles("#file-input", { name: "alpilles.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
      await pending.waitFor();
    } else {
      await page.setInputFiles("#file-input", { name: "attente.txt", mimeType: "text/plain", buffer: Buffer.from("Note des Alpilles") });
      await page.waitForFunction(() => !!window.releaseFile);
    }
    await page.click(mobile ? "#btn-new-top" : "#btn-new");
    await page.locator("#conversation .turn-bird").waitFor({ state: "detached" });
    if (!photo) await page.evaluate(() => new Promise(resolve => {
      window.releaseFile();
      setTimeout(resolve, 0); // flush the readDocument and onFiles continuations
    }));
    const leakedCards = await tray.count();
    const second = await send("Dossier Bretagne", 2);
    assert.notEqual(second.conversation_id, first.conversation_id);
    assert.equal(leakedCards, 0, "an attachment from A appeared in B");
    assert.equal(second.images?.length || 0, 0);
    assert.equal(second.attachments?.length || 0, 0);
    if (mobile) await page.click("#btn-menu");
    await page.locator("#conv-list .conv-open", { hasText: "Alpilles" }).click();
    await page.locator("#conversation .turn-bird", { hasText: "Réponse 1" }).waitFor();
    assert.equal(sent.length, 2, "opening A should never send the draft");
    if (photo) {
      await pending.waitFor();
      assert.equal(await tray.count(), 1);
      const third = await send("Analyse cette photo.", 3);
      assert.equal(third.conversation_id, first.conversation_id);
      assert.deepEqual(third.images.map(i => i.name), ["alpilles.png"]);
      assert.match(third.images[0].url, /^data:image\/jpeg;base64,/);
      assert.equal(await tray.count(), 0);
    } else assert.equal(await tray.count(), 0, "the cancelled file read must stay cancelled");
    assert.deepEqual(errors, []);
    console.log("OK", mobile ? "mobile" : "desktop", photo ? "pending photo" : "cancelled text");
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const mobile of [false, true])
      for (const photo of [true, false]) await check(browser, mobile, photo);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
