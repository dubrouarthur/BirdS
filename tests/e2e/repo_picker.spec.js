// Local demo, mocked project and GitHub APIs. Optional screenshots via SHOTS.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9624/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
const id = n => "cp_" + String(n).padStart(32, "0");
const repos = [
  { full_name: "camille/vitrine", default_branch: "main", description: "Portail du festival" },
  { full_name: "atelier/calendrier", default_branch: "dev", private: true, description: "API Python" },
  { full_name: "atelier/guide-des-promenades-et-des-villages-de-la-vallee-de-la-loire", default_branch: "main" },
];

async function check(browser, width, lang, session, phase) {
  let linked = false;
  const phone = width <= 640;
  const page = await browser.newPage({ viewport: { width, height: phone ? 720 : 810 },
    isMobile: phone, hasTouch: phone, locale: lang, colorScheme: phone ? "dark" : "light" });
  const errors = [], sent = [], attached = [];
  const slow = phase === "preparing", early = phase === "boot", rollout = phase === "update";
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  const recent = ["Carnet de voyage", "Atelier vélos", "Budget du festival", "Affiche de saison",
    "Site du café", "Un projet avec un nom très long pour tester les limites du menu"]
    .map((name, i) => ({ id: id(i), name, at: 9 - i, branch: i ? "main" : "refonte" }));
  await page.addInitScript(({ lang, recent }) => {
    if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    if (!localStorage.getItem("bird.repos")) localStorage.setItem("bird.repos", JSON.stringify(recent));
    window.environments = 0;
    document.addEventListener("bird:project-environment", () => window.environments++, true);
  }, { lang, recent });
  await page.route("**/*", async r => {
    const req = r.request(), u = new URL(req.url());
    if (u.origin !== url.origin) return r.abort();
    if ((slow && u.pathname.endsWith("/canvas.js")) || (early && u.pathname.endsWith("/turns.js"))) await gate;
    if (u.pathname === "/api/health") {
      const health = await (await r.fetch({ maxRedirects: 0 })).json();
      return r.fulfill({ json: { ...health, session_panel: session } });
    }
    if (u.pathname === "/api/chat") {
      sent.push(req.postDataJSON());
      return r.fulfill({ contentType: "text/event-stream",
        body: 'data: {"type":"answer","content":"OK"}\n\ndata: {"type":"final"}\n\ndata: {"type":"done"}\n\n' });
    }
    if (u.pathname === "/api/session/state") {
      const web = req.postDataJSON().project === id(9) ? { mode: "ask", hosts: [], max_hosts: 8 } : null;
      return r.fulfill({ json: { v: 1, environment: { etag: "e1", name: "Atelier", kind: "dedicated", mode: "online",
        place: "Atelier", state: "ready", network: { level: "none", declared: "none" }, public_web: web } } });
    }
    if (!u.pathname.startsWith("/api/code/")) return r.continue();
    switch (u.pathname.slice(10)) {
      case "github/config": return r.fulfill({ json: { oauth: true, account: linked, signed: true } });
      case "github/repos": {
        assert.equal(req.postDataJSON().sealed, "account");
        return r.fulfill({ json: { login: "camille", repos } });
      }
      case "github/branches": return r.fulfill({ json: { branches: ["dev", "main", "refonte"] } });
      case "github/attach": {
        const { repo, branch } = req.postDataJSON();
        attached.push({ repo, branch });
        return r.fulfill({ headers: rollout ? {"X-Bird-Version": "a1b2c3d4e5f6"} : {},
          json: { project: id(9), branch, source: { kind: "github", full_name: repo } } });
      }
      case "project/new": return r.fulfill({ json: { project: id(8), name: req.postDataJSON().name, branch: "main" } });
      default: return r.fulfill({ json: {} });
    }
  });
  const btn = page.locator("#rp-button"), menu = page.locator("#rp-menu");
  const act = name => menu.locator('[data-act="rp-' + name + '"]');
  const shot = async label => {
    await menu.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished)));
    assert.ok(await menu.evaluate(el => {
      const b = el.getBoundingClientRect();
      return b.left >= 0 && b.top >= 0 && b.bottom <= innerHeight && b.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1;
    }), label + " fits the viewport");
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, width + "-" + lang + "-" + label + ".png") });
  };
  try {
    await page.goto(url.href, { waitUntil: slow || early ? "domcontentloaded" : "networkidle", timeout: 30000 });
    if (slow || early) await page.locator("#btn-model:not(.is-pending)").waitFor({state:"attached"});
    await btn.press("Enter");
    await act("gh-connect").waitFor();
    assert.equal(await act("gh-connect").innerText(), lang === "fr" ? "Connecter GitHub" : "Connect GitHub");
    assert.equal(await menu.locator("[data-repo]").count(), 7);
    assert.equal(await act("environment").count(), 0);
    await shot("menu");
    const rects = await menu.evaluate(el => [...el.querySelectorAll(".rpk-create button")].map(b => {
      const label = b.querySelector("span");
      return [b.offsetTop, b.getBoundingClientRect().bottom <= el.getBoundingClientRect().bottom,
        !label || label.scrollWidth <= label.clientWidth + 1, el.scrollTop];
    }));
    assert.deepEqual(rects, [[rects[0][0], true, true, 0], [rects[0][0], true, true, 0]]);
    await page.keyboard.press("ArrowDown");
    assert.equal(await act("new").evaluate(b => b === document.activeElement), true);
    await page.keyboard.press("Enter");
    await menu.waitFor({ state: "hidden" });
    assert.match(await btn.innerText(), /Nouveau projet 1|New project 1/);
    if (phone) {
      for (const selector of [".md-pill-short", ".rf-pill-name"]) {
        const label = page.locator(".composer-row " + selector).first();
        assert.ok(await label.evaluate(el => el.clientWidth > 1 && el.scrollWidth <= el.clientWidth + 1), selector);
      }
      if (process.env.SHOTS)
        await page.screenshot({ path: path.join(process.env.SHOTS, width + "-" + lang + "-composer.png") });
    }
    await btn.click();
    await menu.locator('[data-repo="' + id(0) + '"]').click();
    await btn.click();
    assert.equal(await menu.locator('[data-repo="' + id(0) + '"]').count(), 1);
    assert.equal(await menu.locator('[aria-checked="true"]').getAttribute("data-repo"), id(0));
    await shot("active");
    // The existing account connector should be found even if it was added in another tab.
    linked = true;
    await page.keyboard.press("Escape");
    await btn.click();
    assert.equal(await menu.locator('input[type="password"]').count(), 0);
    const search = menu.locator('[data-k="rp-search"]');
    await menu.locator("[data-gh]").first().waitFor();
    assert.equal(await menu.locator("[data-gh]").count(), 3);
    assert.ok(await menu.locator(".rp-opt .rp-name").evaluateAll(labels =>
      labels.every(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1)),
      "Distinguish repositories and projects even when only their suffix differs");
    await shot("connected");
    await act("gh-list").click();
    assert.equal(await search.count(), 0);
    await act("gh-list").click();
    await search.fill("python");
    await menu.locator('[data-gh="camille/vitrine"]').waitFor({ state: "hidden" });
    await menu.locator('[data-gh="atelier/calendrier"]').click();
    await page.locator("#rp-branch:enabled").waitFor();
    assert.equal(await page.inputValue("#rp-branch"), "dev");
    await page.selectOption("#rp-branch", "refonte");
    await shot("branch");
    await act("attach").click();
    await menu.waitFor({ state: "hidden" });
    assert.deepEqual(attached, [{ repo: "atelier/calendrier", branch: "refonte" }]);
    assert.match(await btn.getAttribute("aria-label"), /atelier\/calendrier.*refonte/);
    if (rollout) await page.locator("#update-line").waitFor();
    if (early) {
      // Before a turn exists, switching projects cancels the pending send but keeps its draft.
      await page.fill("#composer-input", "Keep my draft");
      await page.tap("#btn-send");
      await btn.tap();
      await menu.locator('[data-repo="' + id(0) + '"]').tap();
      release();
      await page.waitForLoadState("networkidle");
      assert.equal(await page.inputValue("#composer-input"), "Keep my draft");
      assert.equal(sent.length, 0);
      if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "draft-kept.png")});
      await btn.tap();
      await menu.locator('[data-repo="' + id(9) + '"]').tap();
    }
    await page.fill("#composer-input", "Vérifie le calendrier");
    await page.click("#btn-send");
    const change = async repo => {
      await btn.click();
      await act("change").click();
      await menu.locator('[data-repo="' + repo + '"]').click();
      await menu.waitFor({state:"hidden"});
    };
    if (slow) {
      // A turn is already visible. Changing the project now applies to the next message.
      await page.locator("#conversation.is-busy").waitFor();
      await change(id(0));
      assert.equal(sent.length,0);
      release();
    }
    await page.locator("#conversation:not(.is-busy) .turn-bird").waitFor();
    assert.deepEqual(sent.map(r => r.repo), [{ id: id(9) }]);
    if (rollout) assert.equal(await page.evaluate(() => performance.getEntriesByType("navigation")[0].type), "navigate");
    if (slow) {
      const ask = async text => {
        const n = sent.length;
        await page.fill("#composer-input", text);
        await page.press("#composer-input", "Control+Enter");
        await page.locator("#conversation:not(.is-busy) .turn-bird").nth(n).waitFor();
      };
      await ask("Check the travel notes");
      assert.deepEqual(sent[1]?.repo, {id:id(0)});
      await change("");
      await ask("No project");
      assert.equal(sent.length,3);
      assert.ok(!("repo" in sent[2]));
      assert.deepEqual(errors, []);
      console.log("OK", width, lang, "switch during load and explicit removal");
      return;
    }
    await btn.click();
    await act("change").waitFor();
    assert.equal(await menu.locator("[data-gh], [data-repo]").count(), 0);
    await shot("locked");
    if (session === "0") assert.equal(await act("environment").count(), 0);
    else {
      await act("environment").click();
      assert.equal(await menu.isHidden(), true);
      assert.equal(await page.evaluate(() => window.environments), 1);
      const block = page.locator('#session-panel [data-block="environment"]');
      await block.locator('button[data-key="env-web"]').waitFor();
      assert.match(await block.innerText(), /atelier\/calendrier/);
      assert.match(await block.innerText(), /refonte/);
      if (process.env.SHOTS)
        await page.screenshot({ path: path.join(process.env.SHOTS, width + "-" + lang + "-environment.png") });
      await block.locator('button[data-key="env-access"]').click();
      const catalog = page.locator("dialog.cn-browser[open]");
      await catalog.locator("input[type=search]").waitFor();
      await catalog.locator("button.cn-tile").first().waitFor();
      assert.equal(await page.locator("#session-panel").isHidden(), true);
      if (process.env.SHOTS)
        await page.screenshot({ path: path.join(process.env.SHOTS, width + "-" + lang + "-connectors.png") });
    }
    assert.deepEqual(errors, []);
    console.log("OK", width, lang, session);
  } finally { release(); await page.close(); }
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try {
    for (const args of [[1280, "fr", "1", "update"], [360, "fr", "owner"], [320, "fr", "0"], [390, "en", "1", "boot"], [1024, "en", "0", "preparing"]])
      await check(browser, ...args);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
