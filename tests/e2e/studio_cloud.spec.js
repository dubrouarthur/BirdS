// Local demo only. All hosted routes, price changes and chat responses are fixtures.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9721/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const factory = { id: "bird-35b-factory", label: "Bird Factory", available: true, default: true };
const full = { id: "bird-35b", label: "Bird Full", available: true };
const other = { id: "gpt-oss-120b", label: "GPT-OSS 120B", available: true, local: false };

async function check(browser, lang, width, target, colorScheme) {
  const phone = width < 960, fr = lang === "fr";
  const page = await browser.newPage({ locale: lang, viewport: { width, height: phone ? 720 : 900 },
    isMobile: phone, hasTouch: phone, colorScheme, serviceWorkers: "block" });
  const errors = [], sent = [], act = control => phone ? control.tap() : control.press("Enter");
  const prompt = fr ? "  Vérifie les totaux.\nMerci !  " : "  Check the totals.\nThanks!  ";
  const next = fr ? "Un autre message" : "Another message";
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(({ lang, hostedModel }) => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, mode: "server", welcomed: true, hostedModel }));
  }, { lang, hostedModel: target.id });
  // Legacy catalogues may contain both ids. Only the server's preferred route is shown.
  const preferred = target === full ? full : factory;
  const legacy = [
    { ...factory, default: preferred === factory }, { ...full, default: preferred === full }, other,
  ];
  let version = 2, resolve;
  const wait = new Promise(done => { resolve = done; });
  await page.route("**/*", async r => {
    const req = r.request(), url = new URL(req.url());
    if (url.origin !== base.origin) return r.abort();
    if (url.pathname === "/api/health") return r.fulfill({ json: {
      modes: { server: true }, default_mode: "server", model_state: "ready", model_label: version >= 4 ? "Bird35B" : preferred.label,
      model_choice: true, models: version > 4 ? [] : version === 4 ? [{ ...factory, label: "Bird35B" }] : legacy,
      cloud_usage: { month: "2026-12", percent: version > 4 ? 100 : 42, version, simulation: true },
    } });
    if (url.pathname !== "/api/chat") {
      if (url.pathname.startsWith("/api/") && url.pathname !== "/api/studio") return r.fulfill({ json: {} });
      return r.continue();
    }
    sent.push({ body: req.postDataJSON(), headers: req.headers() });
    if (sent.length === 2 && target === full) return r.fulfill({ contentType: "text/event-stream",
      body: 'data: {"type":"confirm","tool":"update","token":"fake-approval","label":"Update"}\n\n' });
    if (sent.length === 1 || sent.length === 3 || sent.length === 5) {
      if (sent.length === 3) await wait;
      version++;
      if (sent.length === 5 && phone) return r.fulfill({ status: 429, json: { detail: {
        code: "monthly_limit_reached", cloud_usage: { month: "2026-12", percent: 100, version },
      } } });
      return r.fulfill({ status: 409, json: { detail: {
        code: version === 4 ? "factory_notice_required" : "cloud_price_changed",
      } } });
    }
    return r.fulfill({ contentType: "text/event-stream",
      body: 'data: {"type":"answer","content":"OK"}\n\ndata: {"type":"done"}\n\n' });
  });
  try {
    await page.goto(base.href);
    await page.locator("#md-button").waitFor();
    if (phone) await act(page.locator("#btn-menu"));
    await act(page.locator("#nav-studio"));
    await act(page.locator('.sd-tpl-btn[data-template="minutes"]'));
    await page.locator("#sd-pane-edit").waitFor();
    if (phone) {
      await page.keyboard.press("Control+Enter");
      assert.equal(sent.length, 0, "Opening a hidden test panel must not send a starter to a hosted model");
    }
    const input = page.locator("#sd-test-input"), model = page.locator("#sd-test-model");
    const send = () => phone ? page.tap("#sd-test-send") : input.press("Enter");
    const idle = () => page.locator("#sd-test-send:not(.is-stop)").waitFor();
    const checkPost = (idx, expected, price) => {
      const { body, headers } = sent[idx];
      assert.equal(body.model, expected.id);
      assert.equal(headers["x-bird-price-version"], String(price));
      assert.equal(headers["x-bird-displayed-model"], expected.id);
      assert.equal(body.temporary, true);
    };
    assert.ok(await model.isVisible());
    const options = () => model.locator('option:not([value=""])').evaluateAll(nodes =>
      nodes.map(node => [node.value, node.textContent]));
    assert.deepEqual(await options(), [[preferred.id, "Bird35B"], [other.id, other.label]]);
    assert.equal(await model.inputValue(), target.id);
    assert.equal(await model.locator(":checked").textContent(), target === other ? target.label : "Bird35B");
    await input.fill(prompt);
    await send();
    await idle();
    checkPost(0, target, 2);
    const status = page.locator("#sd-test-status");
    assert.match(await status.innerText(), fr ? /Vérifiez votre offre/ : /Review your plan/);
    assert.equal(await input.inputValue(), prompt);
    assert.equal(sent.length, 1, "No automatic retry");
    if (process.env.SHOTS) await page.screenshot({ animations: "disabled",
      path: path.join(process.env.SHOTS, "studio-cloud-" + lang + "-" + width + ".png") });
    await send();
    await idle();
    checkPost(1, target, 3);
    assert.deepEqual(sent[1].body.messages, [{ role: "user", content: prompt.trim() }]);
    assert.equal(await page.locator(".sd-msg-user").count(), 1);
    await model.selectOption(other.id);
    if (target === full) {
      await act(page.locator("[data-sd-allow]"));
      await idle();
      assert.equal(sent.length, 2, "A confirmation must not cross models");
      assert.match(await page.locator(".sd-msg-fail").innerText(), /Review your plan/);
      // The next 409 changes the technical route while preserving the visible name.
      await model.selectOption(full.id);
      assert.equal(await model.locator(":checked").textContent(), "Bird35B");
    }
    await input.fill("XYZ");
    const posting = page.waitForRequest("**/api/chat");
    await send();
    await posting;
    await input.fill(next);
    resolve();
    await idle();
    checkPost(2, target === full ? full : other, 3);
    assert.equal(await input.inputValue(), next, "A new draft wins");
    assert.equal(await model.inputValue(), "", "No silent fallback");
    assert.deepEqual(await options(), [[factory.id, "Bird35B"]]);
    await send();
    await idle();
    assert.equal(sent.length, 3);
    assert.equal(await input.inputValue(), next);
    await model.selectOption(factory.id);
    await send();
    await idle();
    checkPost(3, factory, 4);
    assert.deepEqual(sent[3].body.messages.map(m => m.content),
      target === full ? [prompt.trim(), next] : [prompt.trim(), "OK", next]);
    await input.fill(prompt);
    await send();
    await idle();
    assert.match(await status.innerText(), fr ? /limite mensuelle/ : /monthly limit/);
    await send();
    assert.equal(sent.length, 5);
    assert.equal(await input.inputValue(), prompt);
    assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("bird.prefs")).hostedModel), target.id);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    assert.deepEqual(errors, []);
    console.log("OK Studio", lang, width, target.id, colorScheme);
  } finally {
    resolve();
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    await check(browser, "fr", 1280, factory, "light");
    await check(browser, "en", 1280, full, "dark");
    await check(browser, "fr", 320, other, "dark");
    await check(browser, "en", 360, factory, "light");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
