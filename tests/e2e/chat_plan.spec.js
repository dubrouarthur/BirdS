// Local demo, mocked hosted plan. No model or account needed.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9624/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), "Use a local demo server");
const quota = access => ({
  tier: "anon", reset_in: 3600, plan: { id: "anon", tier: "anon", access },
  messages: { limit: 0, remaining: null, used: 2 }, agent: { limit: 0, remaining: null, used: 0 },
});

async function scenario(browser, lang) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    locale: lang, viewport: phone ? {width: 360, height: 800} : {width: 1280, height: 840},
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light",
  });
  const errors = [], sent = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(45000);
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    localStorage.setItem("bird.reflexion", "albatros");
    localStorage.setItem("bird.agent", "on");
    localStorage.setItem("bird.agent.v", "2");
  }, lang);
  const api = name => new URL("/api/" + name, url).href;
  const initial = { agent: false, max_reflexion: "faucon" };
  let access = initial;
  await page.route("**/*", route => new URL(route.request().url()).origin === url.origin ?
    route.continue() : route.abort());
  const health = await (await page.request.get(api("health"), {maxRedirects: 0})).json();
  await page.route(api("health"), async route => {
    return route.fulfill({ json: { ...health, accounts: false, default_mode: "server", modes: { server: true },
      model_state: "ready", quota: quota(access) } });
  });
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(api("chat"), async route => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 2) await held;
    access = { ...initial, files: false, max_reflexion: "colibri" };
    return route.fulfill({ status: 403, json: { detail: {
      code: "plan_restricted", feature: "files", message: "do not show", quota: quota(access),
    } } });
  });
  const setAccess = async next => {
    access = next;
    await page.evaluate(async data => {
      const app = document.querySelector('script[src$="/app.js"]').src;
      (await import(new URL("./quota.js", app).href)).setQuota(data);
    }, quota(next));
  };
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, name+"-"+lang+".png")});
  };
  try {
    await page.goto(url.href, { waitUntil: "domcontentloaded" });
    await page.locator('#rf-button[data-level="auto"]').waitFor();
    const input = page.locator("#composer-input"), button = page.locator("#rf-button");
    const link = async id => page.evaluate(id => document.getElementById(id).click(), id);
    const range = page.locator("#rf-range");
    assert.equal(await button.getAttribute("data-level"), "auto");
    await button.click();
    await range.waitFor();
    assert.equal(await range.getAttribute("max"), "3");
    assert.match(await page.locator("#rf-local-note").innerText(), phone ? /offre.*Précis/ : /plan.*Precise/);
    await shot("levels");
    await range.press("Escape");
    await link("nav-settings");
    const agent = page.locator("#agent-mode"), slider = page.locator("#set-reflexion");
    await agent.waitFor({state: "attached"});
    assert.equal(await agent.isDisabled(), true);
    assert.equal(await agent.inputValue(), "off");
    assert.equal(await slider.locator("option").count(), 4);
    await setAccess({});
    assert.equal(await slider.inputValue(), "albatros");
    assert.equal(await agent.inputValue(), "on");
    assert.equal(await agent.isEnabled(), true);
    await setAccess(initial);
    await link("btn-back");
    await input.waitFor();
    const text = "Examine cette note.";
    await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("123") });
    const file = page.locator("#attachments .att-tray .att-card");
    await file.waitFor();
    await input.fill(text);
    const send = page.locator("#btn-send");
    await send.click();
    const reason = phone ? /offre.*pièces jointes/ : /plan.*attachments/;
    await page.locator("#send-why").filter({hasText: reason}).waitFor();
    assert.equal(await send.getAttribute("aria-disabled"), "true");
    assert.equal(await page.locator("#attachments .att-note").isVisible(), false);
    assert.equal(await input.inputValue(), text);
    assert.equal(await file.count(), 1);
    assert.equal(sent[0].agent, "off");
    assert.equal(sent[0].agent_flow, undefined);
    assert.equal(sent[0].reflexion, "auto");
    assert.equal(sent[0].attachments[0].name, "note.txt");
    await shot("draft");
    await button.click();
    assert.equal(await range.getAttribute("max"), "1", "403 updates the plan immediately");
    await range.press("Escape");
    const refresh = page.waitForResponse(r => r.url() === api("health"));
    await input.press("Control+Enter");
    await refresh;
    await page.waitForFunction(text => document.querySelector("#composer-input").value === text, text);
    assert.equal(sent.length, 1, "no second upload when attachments are known to be unavailable");
    await setAccess({ chat: false });
    await page.locator("#send-why").filter({hasText: phone ? /chat en ligne/ : /hosted chat/}).waitFor();
    await setAccess({});
    assert.equal(await page.locator("#attachments .att-note").evaluate(el => el.hidden), false);
    assert.equal(await button.getAttribute("data-level"), "albatros");
    const request = page.waitForRequest(r => r.url() === api("chat"));
    await send.click();
    await request;
    await input.fill("Conserver ce nouveau brouillon.");
    release();
    await page.locator("#conversation:not(.is-busy) .notice-text").filter({hasText: reason}).waitFor();
    assert.equal(await input.inputValue(), "Conserver ce nouveau brouillon.");
    assert.equal(sent.length, 2);
    assert.equal(sent[1].agent, "on");
    assert.equal(sent[1].reflexion, "albatros");
    assert.equal(await page.locator("#conversation [data-act=retry]").count(), 0);
    assert.equal(await page.locator("body").textContent().then(s => s.includes("do not show")), false);
    assert.deepEqual(await page.evaluate(() => ["bird.reflexion", "bird.agent"].map(k => localStorage.getItem(k))), ["albatros", "on"]);
    assert.deepEqual(errors, []);
  } catch (e) { console.error({lang,errors,sent:sent.length}); throw e; }
  finally { release(); await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try { for (const lang of ["fr", "en"]) await scenario(browser, lang); }
  finally { await browser.close(); }
  console.log("Hosted plan checks passed (FR, EN)");
})().catch(err => { console.error(err); process.exitCode = 1; });
