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
  let factory = !changed;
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
    sent.push({ notice: req.headers()["x-bird-factory-notice"], body: req.postDataJSON() });
    if (!factory) {
      factory = true;
      return r.fulfill({ status: 409, json: { detail: { code: "factory_notice_required" } } });
    }
    const events = [{type:"answer", content:"OK"}, {type:"done"}];
    return r.fulfill({ contentType: "text/event-stream", body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  const input = page.locator("#composer-input"), button = page.locator("#btn-send"), notice = page.locator("#factory-notice");
  const send = () => phone ? button.tap() : input.press("Control+Enter");
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, [name,lang,width,colorScheme].join("-")+".png")});
  };
  try {
    await page.goto(root.href);
    await page.waitForSelector("#md-button");
    const text = lang === "fr" ? "Résume la note." : "Summarize the note.";
    await input.fill(text);
    await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("Budget 125") });
    await page.locator("#attachments").getByText("note.txt").first().waitFor();
    await page.waitForSelector("#btn-send:enabled");
    if (changed) {
      assert.equal(await notice.isVisible(), false);
      await send();
      await notice.waitFor();
      await page.waitForFunction(text => document.querySelector("#composer-input").value === text, text);
      assert.equal(sent.length, 1);
      assert.equal(sent[0].notice, undefined);
      await page.locator("#factory-held").waitFor();
      await page.locator("#attachments").getByText("note.txt").first().waitFor();
      await shot("changed");
    }
    await notice.waitFor();
    assert.match(await notice.innerText(), /Bird35 Factory/);
    assert.match(await notice.innerText(), /Hugging Face Inference Providers/);
    assert.match(await notice.innerText(), lang === "fr" ? /messages et les fichiers de contexte/ : /messages and context files/);
    for (const el of [input, button]) assert.match(await el.getAttribute("aria-describedby"), /factory-notice/);
    assert.equal(await page.locator("dialog.bp-sheet[open]").count(), 0);
    assert.equal(await notice.evaluate(el => {
      const {x, y, width, height} = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(x + width / 2, y + height / 2));
    }), true, "the notice must not be hidden by a toast");
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await shot("ready");
    assert.equal(sent.length, changed ? 1 : 0);
    await send();
    await page.waitForSelector("#conversation:not(.is-busy) .turn-bird .md");
    assert.equal(sent.length, changed ? 2 : 1);
    const last = sent.at(-1);
    assert.equal(last.notice, id);
    assert.equal(last.body.model, undefined);
    assert.equal(last.body.messages.at(-1).content, text);
    assert.equal(last.body.attachments[0].content, "Budget 125");
    assert.deepEqual(errors, []);
    console.log("PASS", lang, width, colorScheme, "HTTP 409 before manual retry", changed);
  } catch (e) { await shot("error"); throw e; }
  finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch({ args: ["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"] });
  try {
    await check(browser, "fr", 360, true);
    await check(browser, "en", 1280, false);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
