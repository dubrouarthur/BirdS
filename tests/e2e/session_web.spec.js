// node tests/e2e/session_web.spec.js — real Session components, static app styles and a synthetic project API.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../birds/web/static");
const id = "cp_" + "a".repeat(32);
const html = `<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="stylesheet" href="/static/app.css">
  <div class="app"><div class="main"><header class="top"></header><div id="conversation"></div></div></div>
  <div id="toasts"></div>`;

async function scenario(browser, width, height, lang, theme, capacity = "") {
  const page = await browser.newPage({ viewport: { width, height }, isMobile: width < 600 });
  const errors = [], sent = [];
  let reject = true;
  page.setDefaultTimeout(7500);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", async (route) => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== "http://bird.test") return route.abort();
    if (url.pathname === "/") return route.fulfill({ contentType: "text/html", body: html });
    if (url.pathname.startsWith("/static/")) {
      const file = path.resolve(root, url.pathname.slice("/static/".length));
      if (file.startsWith(root + path.sep) && fs.existsSync(file)) return route.fulfill({ path: file });
    }
    if (url.pathname === "/api/session/state") {
      const web = req.postDataJSON().project === id ? { mode: "ask", hosts: [], max_hosts: 8 } : null;
      return route.fulfill({ json: { v: 1, environment: { etag: "e1", name: "Atelier", kind: "dedicated", mode: "online",
        place: "Atelier", state: "ready", network: { level: "none", declared: "none" }, public_web: web } } });
    }
    if (url.pathname === "/api/session/public-web") {
      assert.equal(req.method(), "POST");
      assert.equal(req.headers()["x-session-test"], "1");
      const body = req.postDataJSON();
      sent.push(body);
      if (reject) return route.fulfill({ status: 400, json: { detail: { code: "invalid_web_policy" } } });
      return route.fulfill({ json: { public_web: { mode: body.mode, hosts: body.hosts, max_hosts: 8 } } });
    }
    return route.fulfill({ json: {} });
  });
  const shot = async (label) => {
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, width + "-" + label + ".png") });
  };
  await page.goto("http://bird.test");
  await page.evaluate(async ({ id, theme, lang, capacity }) => {
    const { state } = await import("/static/core.js");
    const { mountSessionPanel } = await import("/static/session-panel.js");
    document.documentElement.dataset.theme = theme;
    document.documentElement.lang = lang;
    state.prefs.lang = lang;
    state.health = { session_panel: "1" };
    state.view = "chat";
    const info = capacity ? { studio: { project: true, atelier_fallback: capacity, atelier_limit: 2 } }
      : lang === "en" ? { engine: true } : { studio: { project: true, atelier_fallback: "confirmation" } };
    const turns = [{ role: "assistant", status: "done", steps: [{ info }] }];
    state.conv = { id: "c1", turns, repo: { id, name: "Châteaux de la Loire", branch: "main" } };
    mountSessionPanel({ headers: () => ({ "Content-Type": "application/json", "X-Session-Test": "1" }) });
  }, { id, theme, lang, capacity });
  const btn = page.locator('[data-key="env-web"]'), dialog = page.locator(".sp-web-modal");
  await page.locator("#btn-session").click();
  await btn.waitFor();
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".sp-web-link")).display === "flex");
  const block = page.locator('[data-block="environment"]');
  assert.match(await block.innerText(), lang === "fr" ? /Atelier · En ligne/ : /Atelier · Online/);
  const reason = { cap: /compte atteinte \(2\).*agent classique a pris le relais/, fleet: /All Workshops were busy.*classic agent took over/ };
  assert.match(await block.innerText(), reason[capacity] || (lang === "fr" ? /Agent classique avec confirmation/ : /Workshop agent/));
  assert.ok(await block.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  await shot(capacity || "panel");
  if (capacity) {
    assert.deepEqual(errors, []);
    await page.close();
    console.log("OK", width, lang, capacity);
    return;
  }
  // The chosen repository owns the setting, even with an older canvas and a collapsed Environment section.
  await block.locator("h3 button").click();
  await page.locator(".sp-close").click();
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    const project = { id: "cp_" + "b".repeat(32), name: "Other", branch: "old" };
    state.conv.canvas = { active: "other", list: { other: { aid: "other", project } } };
    document.dispatchEvent(new CustomEvent("bird:project-environment"));
  });
  await btn.waitFor();
  assert.match(await block.innerText(), /Châteaux de la Loire/);
  assert.doesNotMatch(await block.innerText(), /Other/);
  await btn.click();
  assert.match(await dialog.locator("header").innerText(), /Châteaux de la Loire · main/);
  await dialog.locator('[value="hosts"]').check();
  const input = dialog.locator("textarea"), submit = dialog.locator('[type="submit"]');
  await input.fill("https://docs.python.org/path");
  await submit.click();
  await dialog.locator('[role="alert"]').waitFor();
  assert.equal(sent.length, 0);
  await input.fill("docs.python.org\nFR.WIKIPEDIA.ORG");
  await submit.click();
  await dialog.locator('[role="alert"]').waitFor();
  assert.equal(sent.length, 1);
  assert.equal(await input.inputValue(), "docs.python.org\nFR.WIKIPEDIA.ORG");
  reject = false;
  await input.fill("docs.python.org\nfr.wikipedia.org");
  await shot("hosts");
  assert.ok(await dialog.evaluate((e) => e.scrollWidth <= e.clientWidth + 1));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await submit.click();
  await dialog.waitFor({ state: "hidden" });
  assert.deepEqual(sent[1], { project: id, mode: "hosts", hosts: ["docs.python.org", "fr.wikipedia.org"] });
  assert.match(await btn.innerText(), /2 /);
  await btn.click();
  assert.equal(await input.inputValue(), "docs.python.org\nfr.wikipedia.org");
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  await page.waitForFunction(() => document.activeElement.matches(".sp-web-link"));
  await btn.click();
  await dialog.locator('[value="off"]').check();
  await submit.click();
  await dialog.waitFor({ state: "hidden" });
  assert.deepEqual(sent[2], { project: id, mode: "off", hosts: [] });
  assert.match(await btn.innerText(), /Désactivé|Off/);
  await btn.click();
  await page.evaluate(async () => {
    const { state } = await import("/static/core.js");
    state.conv = { id: "c2", turns: [], repo: { id: "cp_" + "b".repeat(32), name: "Second", branch: "main" } };
    document.dispatchEvent(new CustomEvent("bird:turn"));
  });
  await dialog.waitFor({ state: "hidden" });
  await btn.waitFor({ state: "hidden" });
  await page.locator('[data-block="environment"]').getByText("Second").waitFor();
  assert.equal(sent.length, 3);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", width, lang, theme);
}

(async () => {
  const executablePath = process.env.BROWSER_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  const browser = await chromium.launch({ executablePath });
  try {
    await scenario(browser, 1440, 900, "fr", "light");
    await scenario(browser, 768, 900, "en", "light");
    await scenario(browser, 360, 720, "fr", "dark");
    await scenario(browser, 360, 720, "fr", "dark", "cap");
    await scenario(browser, 360, 720, "en", "light", "fleet");
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exitCode = 1; });
