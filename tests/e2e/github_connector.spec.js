// Real chat, catalogue, storage and OAuth landing script. All GitHub requests stay in the local demo.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL);
assert.equal(base.hostname, "127.0.0.1");
const start = "/api/code/github/oauth/start";
const id = "c-ca602dd499edea08";
const tile = ".cn-tile[data-host='api.githubcopilot.com']";
const sealed = "b".repeat(80);

async function check(browser, scenario) {
  const project = scenario !== "catalog";
  const page = await browser.newPage({ viewport: {width: project ? 360 : 1160, height: 800},
    hasTouch: project, colorScheme: project ? "dark" : "light", locale: "fr-FR" });
  page.setDefaultTimeout(10000);
  const errors = [], sent = [];
  let redirects = 0, authorized = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({lang:"fr",welcomed:true})));
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== base.origin) { errors.push(url.hostname); return route.abort(); }
    const json = body => route.fulfill({ json:body });
    if (url.pathname === "/api/connectors/connect") {
      const body = req.postDataJSON();
      assert.ok(body.token && !body.secret, "signed catalogue card only");
      return json({ needs:"github", start });
    }
    if (url.pathname === "/api/code/github/config")
      return json({ oauth:scenario !== "off", signed:scenario === "off" });
    if (url.pathname === start) {
      redirects++;
      authorized = scenario !== "refused";
      const content = authorized ? sealed : "";
      return route.fulfill({ contentType:"text/html", body:'<meta name="bird-github" content="' + content +
        '" data-connector="' + id + '" data-error="' + (authorized ? "" : "state") +
        '"><script type="module" src="/static/github-done.js"></script><p></p>' });
    }
    if (url.pathname === "/api/code/github/repos") {
      sent.push(req.postDataJSON().sealed);
      return json({ login:"camille", repos:[{full_name:"camille/test",default_branch:"main"}] });
    }
    if (url.pathname.startsWith("/api/code/github/")) { errors.push(url.pathname); return route.abort(); }
    return route.continue();
  });
  try {
    await page.goto(new URL(project ? "/" : "/?connecteurs=1", base).href);
    if (project) {
      await page.click("#rp-button");
      await page.click('[data-act="rp-gh-connect"]');
    } else {
      await page.locator(tile).click();
      const detail = page.locator(".cn-detail");
      assert.doesNotMatch(await detail.innerText(), /jeton/i);
      if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS, "github.png")});
      await page.locator('.cn-browser [data-act="cn-connect"]').click();
    }
    if (scenario === "refused" || scenario === "off") {
      const alert = page.locator(scenario === "off" ? "#rp-menu [role=alert]" : "p[role=alert]");
      await alert.waitFor();
      assert.doesNotMatch(await alert.innerText(), /jeton|token/i);
      assert.equal(redirects, scenario === "off" ? 0 : 1);
      assert.equal(await page.evaluate(() => localStorage.getItem("bird.connectors")), null);
    } else {
      if (!project) {
        await page.locator(tile + '[data-access="saved"]').waitFor();
        await page.keyboard.press("Escape");
        await page.click("#rp-button");
      }
      await page.locator('[data-gh="camille/test"]').waitFor();
      assert.deepEqual(sent, [sealed]);
      assert.equal(redirects, 1);
      assert.deepEqual(await page.evaluate(() => [localStorage.getItem("bird.github"),
        JSON.parse(localStorage.getItem("bird.connectors")).map(r => r.id)]), [null, [id]]);
    }
    assert.equal(await page.locator('#rp-menu input[type="password"]').count(), 0);
    assert.deepEqual(errors, []);
    console.log("GitHub", scenario, "OK");
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const scenario of ["catalog", "project", "off", "refused"]) await check(browser, scenario);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
