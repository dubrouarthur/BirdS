// node tests/e2e/canvas_git_target.spec.js. Real publish dialog and styles, fake HTTP only.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "../../birds/web/static");
const origin = "https://bird.test";
const repo = (full_name, default_branch) => ({ full_name, default_branch, private: true });
const first = repo("ada/front", "trunk"), second = repo("ada/lib", "develop");
const distant = repo("team/" + "x".repeat(75), "release/v7");
const initial = [first, second, ...Array.from({ length: 28 }, (_, i) => repo("ada/test" + i, "main"))];

async function run(browser, lang, width) {
  const en = lang === "en", phone = width < 500;
  const page = await browser.newPage({ viewport: { width, height: phone ? 650 : 820 }, hasTouch: phone,
    isMobile: phone, colorScheme: en ? "dark" : "light" });
  page.setDefaultTimeout(5000);
  const errors = [], queries = [], reviews = [];
  let retry = false, release, wait;
  function delay() {
    wait = new Promise(resolve => { release = resolve; });
  }
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", async r => {
    const url = new URL(r.request().url()), p = url.pathname;
    const json = (body, status = 200) => r.fulfill({ json: body, status });
    if (url.origin !== origin) { errors.push(url.origin); return r.abort(); }
    if (p === "/") return r.fulfill({ contentType: "text/html", body:
      '<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/app.css"><link rel="stylesheet" href="/conversation.css"><button>Open</button>' });
    if (/^\/([\w.-]+\/)*[\w.-]+\.(css|js|woff2)$/.test(p)) return r.fulfill({ path: path.join(root, p) });
    if (p === "/api/code/project/state") return json({ project: "project", head: "v1", name: "Bird", log: [] });
    if (p.endsWith("/config")) return json({ signed: true, account: true, oauth: true });
    if (p.endsWith("/connect")) return json({ login: "ada" });
    if (p.endsWith("/repos")) {
      const { query } = r.request().postDataJSON();
      queries.push(query);
      if (query === "late") { await wait; return json({}, 401); }
      if (query === "retry" && !retry) { retry = true; return json({}, 503); }
      if (query === "empty") return json({ repos: [] });
      if (query === "other") return json({ login: "different", repos: initial });
      return json({ repos: query ? [distant] : initial });
    }
    if (p.endsWith("/prepare")) {
      const body = r.request().postDataJSON();
      reviews.push(body);
      if (body.branch === "old") { await wait; return json({}, 401); }
      return json({ full_name: body.repo, target: body, message: "Review", count: 1, bytes: 42, files: ["index.html"],
        report: { secrets: [], executables: [], binary: [] }, ack: [], last_changes: [], confirm: "fixture" });
    }
    if (p.startsWith("/api/")) errors.push(p);
    return r.abort();
  });
  await page.goto(origin);
  await page.evaluate(async lang => {
    const git = await import("/canvas-git.js"), { state } = await import("/core.js");
    state.prefs.lang = lang;
    document.documentElement.lang = lang;
    document.documentElement.dataset.theme = lang === "en" ? "dark" : "light";
    const ctx = { a: { aid: "a1", project: { id: "project", head: "v1" }, versions: [] },
      inProject: () => true, headers: () => ({}), doc: () => null };
    await new Promise(resolve => { ctx.render = resolve; git.pane(ctx); });
    document.querySelector("button").onclick = () => git.openPublish(ctx);
  }, lang);
  const gh = k => page.locator('[data-k="gh-' + k + '"]');
  const activate = async el => phone ? el.tap() : el.press("Enter");
  const check = () => activate(gh("check"));
  const value = (k, v) => page.waitForFunction(([k,v]) => document.querySelector('[data-k="gh-'+k+'"]')?.value === v, [k,v]);
  const focused = async k => assert.ok(await gh(k).evaluate(n => n === document.activeElement), "focus " + k);
  await activate(page.getByText("Open"));
  await gh("name").fill("my-draft");
  if (phone) await gh("mode-existing").tap();
  else {
    await gh("mode-new").press("ArrowRight");
    await focused("mode-existing");
    await page.keyboard.press("Tab");
    await focused("search");
  }
  await value("base", "trunk");
  await gh("repo").press("ArrowDown");
  await value("base", "develop");
  await gh("base").fill("custom");
  await gh("repo").selectOption(first.full_name);
  await value("base", "trunk");
  assert.equal(await page.getByRole("searchbox", { name: /Search|Rechercher/ }).count(), 1);
  assert.equal(await page.getByRole("textbox", { name: en ? "Base branch" : "Branche cible" }).count(), 1);

  delay();
  await gh("search").fill("late");
  assert.ok(await gh("check").isDisabled());
  await Promise.all([page.waitForRequest(r => r.url().endsWith("/repos")), gh("search").press("Enter")]);
  await gh("search").fill(distant.full_name);
  await value("base", distant.default_branch);
  const response = page.waitForResponse(r => r.status() === 401);
  release();
  await response;
  await gh("search").press("Enter");
  await focused("repo");
  assert.equal(reviews.length, 0);
  assert.equal(await gh("repo").inputValue(), distant.full_name);
  assert.ok(await page.locator("dialog").evaluate(n => n.scrollWidth <= n.clientWidth), "dialog fits");
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, lang+"-"+width+".png")});

  await gh("branch").fill("feature");
  await gh("base").fill("release/manual");
  await gh("mode-new").check();
  await value("name", "my-draft");
  await gh("mode-existing").check();
  await value("base", "release/manual");
  await check();
  await gh("back").waitFor();
  assert.equal(reviews[0].repo, distant.full_name);
  assert.equal(reviews[0].base, "release/manual");
  assert.equal(reviews[0].branch, "feature");
  assert.ok(reviews[0].pr);
  await activate(gh("back"));
  await value("base", "release/manual");
  assert.deepEqual(queries, ["", "late", distant.full_name]);
  assert.equal(await gh("search").inputValue(), distant.full_name);

  await gh("base").fill("feature");
  await check();
  await page.getByRole("alert").waitFor();
  assert.equal(reviews.length, 1);
  await gh("pr").uncheck();
  await check();
  await gh("back").waitFor();
  assert.ok(!reviews[1].pr);
  await activate(gh("back"));

  delay();
  await gh("branch").fill("old");
  await Promise.all([page.waitForRequest(r => r.url().endsWith("/prepare")), check()]);
  await gh("search").fill("empty");
  await page.getByText(en ? "No repositories found." : "Aucun dépôt trouvé.").waitFor();
  release();
  assert.ok(await gh("check").isDisabled());
  await gh("search").fill("retry");
  await activate(page.getByRole("button", { name: en ? "Try again" : "Réessayer" }));
  await value("base", "feature");
  await gh("repo").locator('option[value="' + distant.full_name + '"]').waitFor({ state:"attached" });
  assert.ok(await gh("check").isEnabled());
  assert.equal(queries.at(-1), "retry");
  await gh("search").fill("team/missing");
  await gh("search").press("Enter");
  await gh("repo").locator('option[value=""]').waitFor({ state: "attached" });
  await focused("repo");
  assert.ok(await gh("check").isDisabled(), "never substitute a different owner silently");
  await gh("repo").selectOption(distant.full_name);
  await value("base", "feature");
  await gh("search").fill("other");
  await gh("oauth").waitFor();
  await gh("oauth").press("Escape");
  await page.locator("dialog").waitFor({state:"detached"});
  assert.deepEqual(errors, []);
  console.log("OK", lang, width, queries.length, "lookups", reviews.length, "reviews, no publish");
  await page.close();
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    for (const [lang, width] of [["fr", 1200], ["en", 360], ["fr", 320], ["en", 1200]]) await run(browser, lang, width);
  } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode = 1;});
