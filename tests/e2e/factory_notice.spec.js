// Local demo, simulated health and chat. No request goes to an inference provider.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9707/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const id = "bird-35b-factory", label = "Bird35 Factory";

async function check(browser, lang, width, changed) {
  const phone = width < 600, colorScheme = phone ? "dark" : "light";
  const page = await browser.newPage({ viewport: { width, height: 800 }, isMobile: phone, hasTouch: phone, locale: lang, colorScheme });
  page.setDefaultTimeout(20000);
  const errors = [], sent = [];
  let factory = !changed, resume;
  const checkQueue = !phone && !changed;
  const firstReply = new Promise(resolve => { resume = resolve; });
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, mode: "server", welcomed: true })), lang);
  await page.route("**/*", async r => {
    const req = r.request(), url = new URL(req.url());
    if (url.origin !== root.origin) return r.abort();
    if (url.pathname === "/api/health") {
      const response = await r.fetch(), body = await response.json();
      const model = factory ? { id, label } : { id: "bird-35b", label: "Bird 35B" };
      return r.fulfill({ response, json: { ...body, modes: { server: true }, default_mode: "server",
        model_choice: false, models_off: false, model_state: "ready", model_label: model.label,
        models: [{ ...model, default: true, available: true, local: false }] } });
    }
    if (url.pathname !== "/api/chat") return r.continue();
    sent.push({ model: req.headers()["x-bird-displayed-model"], body: req.postDataJSON() });
    if (!factory) {
      factory = true;
      return r.fulfill({ status: 409, json: { detail: { code: "factory_notice_required" } } });
    }
    if (checkQueue && sent.length === 1) await firstReply;
    const events = [{type:"answer", content:"OK"}, {type:"done"}];
    return r.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  const input = page.locator("#composer-input"), button = page.locator("#btn-send"), picker = page.locator("#md-button");
  const send = () => phone ? button.tap() : input.press("Control+Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, [name,lang,width,colorScheme].join("-")+".png")});
  };
  try {
    await page.goto(root.href);
    await page.waitForSelector("#md-button");
    const clean = async () => {
      assert.equal(await page.locator("#factory-notice").count(), 0);
      assert.doesNotMatch(await page.locator("body").innerText(), /Hugging Face Inference Providers|Modèle de secours|Backup model/i);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    };
    await clean();
    await shot("home");
    const text = lang === "fr" ? "Résume la note." : "Summarize the note.";
    await input.fill(text);
    await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("Budget 125") });
    await page.locator("#attachments").getByText("note.txt").first().waitFor();
    await page.waitForSelector("#btn-send:enabled");
    if (changed) {
      await send();
      await page.locator("#factory-held").waitFor();
      await page.waitForFunction(text => document.querySelector("#composer-input").value === text, text);
      assert.equal(sent.length, 1);
      assert.equal(sent[0].model, undefined);
      await page.locator("#attachments").getByText("note.txt").first().waitFor();
      await shot("changed");
    }
    await clean();
    assert.match(await picker.getAttribute("aria-label"), /Bird35 Factory/);
    assert.equal(await page.locator("dialog.bp-sheet[open]").count(), 0);
    await shot("ready");
    if (phone) await picker.tap();
    else await picker.press("Enter");
    const details = page.locator("#model-menu #factory-info");
    await details.waitFor();
    assert.match(await details.innerText(), /Hugging Face Inference Providers/);
    assert.match(await details.innerText(), lang === "fr" ? /messages et les fichiers de contexte/ : /messages and context files/);
    assert.equal(await details.evaluate(el => el.getBoundingClientRect().right <= innerWidth), true);
    await shot("details");
    await page.keyboard.press("Escape");
    await page.waitForSelector("#model-menu", {state:"hidden"});
    await clean();
    assert.equal(await input.inputValue(), text);
    assert.equal(sent.length, changed ? 1 : 0);
    const next = "Now write a title.";
    const posted = page.waitForRequest(req => new URL(req.url()).pathname === "/api/chat");
    await send();
    await posted;
    if (checkQueue) {
      await input.fill(next);
      await send();
      await page.locator("#queue .qu-item").waitFor();
      // Simulate another tab being active at the instant the first answer ends.
      await page.evaluate(() => Object.defineProperty(document, "hidden", { configurable: true, value: true }));
      resume();
    }
    await page.waitForSelector("#conversation:not(.is-busy) .turn-bird .md");
    assert.equal(sent.length, changed ? 2 : 1);
    const last = sent.at(-1);
    assert.equal(last.model, id);
    assert.equal(last.body.model, undefined);
    assert.equal(last.body.messages.at(-1).content, text);
    assert.equal(last.body.attachments[0].content, "Budget 125");
    if (checkQueue) {
      await page.evaluate(() => { delete document.hidden; });
      assert.equal(await page.locator("#queue .qu-text").textContent(), next);
      assert.match(await page.locator("#queue").innerText(), /Sending paused/);
      await shot("paused");
      await page.locator('#queue [data-act="qu-resume"]').click();
      await page.locator("#conversation:not(.is-busy) .turn-bird .md").nth(1).waitFor();
      assert.equal(sent.length, 2);
      assert.equal(sent[1].model, id);
      assert.equal(sent[1].body.messages.at(-1).content, next);
      assert.equal(await page.locator("#queue .qu-item").count(), 0);
    }
    assert.deepEqual(errors, []);
    console.log("PASS", lang, width, colorScheme, "HTTP 409 before manual retry", changed);
  } catch (e) { await shot("error"); throw e; }
  finally { resume(); await page.close(); }
}

(async () => {
  const browser = await chromium.launch({ args: ["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"] });
  try {
    await check(browser, "fr", 360, true);
    await check(browser, "en", 1280, false);
    await check(browser, "fr", 1280, true);
    await check(browser, "en", 320, false);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
