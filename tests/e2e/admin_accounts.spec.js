// Real local console and sign-out, synthetic monthly receipts and delayed responses.
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const sleep = require("node:timers/promises").setTimeout;
const root = path.resolve(__dirname, "../..");
const port = process.env.ADMIN_ACCOUNTS_PORT || "19172";
const base = "http://127.0.0.1:" + port;

async function check(browser, lang) {
  const phone = lang === "en";
  const page = await browser.newPage({ viewport:{ width:phone ? 360 : 1280, height:800 },
    isMobile:phone, hasTouch:phone, colorScheme:phone ? "dark" : "light" });
  page.setDefaultTimeout(7500);
  const errors = [], events = [];
  let logouts = 0, release;
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({lang})), lang);
  await page.route("**/*", async r => {
    const url = new URL(r.request().url());
    if (url.origin !== base) return r.abort();
    if (url.pathname === "/api/admin/logout") {
      events.push("logout");
      logouts++;
      if (logouts === 1) return r.fulfill({status:503, json:{detail:{code:"unavailable"}}});
      if (logouts === 2) return r.fulfill({json:{signed_in:true}});
      return r.continue();
    }
    if (url.pathname !== "/api/admin/users") return r.continue();
    const q = url.searchParams.get("q");
    const data = await (await r.fetch()).json();
    for (const row of data.rows) {
      const used = row.email.startsWith("farid") ? 820000 : 110000;
      row.plan_id = row.tier;
      row.credits = {plan_id:row.tier,month:"2026-12",included_micros:1000000,
        amount_micros:used,remaining_micros:1000000-used,incomplete:false};
    }
    if (q === "domi" || q === "camille") {
      await new Promise(resolve => { release = resolve; });
      events.push(q);
    }
    return r.fulfill({json:data});
  });
  const signIn = async () => {
    await page.fill("#admin-code", "e2e-owner-console-code");
    await page.press("#admin-code", "Enter");
    await page.locator("#panel .credit-summary").first().waitFor();
  };
  await page.goto(base+"/admin");
  await signIn();
  const query = page.locator("#q-users");
  const rows = page.locator("#panel tbody tr");
  const delayRead = async q => {
    release = null;
    await query.fill(q);
    for (let i=0;!release && i<100;i++) await sleep(50);
    assert.ok(release, "the previous query reached the server");
  };
  await delayRead("domi");
  await query.fill("farid");
  release();
  await rows.filter({hasText:"farid@example.org"}).locator('progress[value="820000"]').waitFor();
  await rows.nth(1).waitFor({state:"detached"});
  assert.equal(await query.inputValue(), "farid");
  assert.match(await rows.innerText(), /farid@example.org/);
  assert.match(await rows.innerText(), /82\s*%/);

  await delayRead("camille");
  const exit = page.locator("#btn-logout");
  await exit.click();
  await rows.first().waitFor({state:"detached"});
  release();
  const warn = page.locator("#main [role=alert]");
  await warn.waitFor();
  assert.deepEqual(events, ["domi","camille","logout"]);
  assert.equal(await page.locator("#admin-code,#panel").count(), 0);
  assert.match(await warn.innerText(), phone ? /sign.out/i : /déconnexion/i);
  await page.click("#btn-lang");
  await warn.waitFor();
  const rejected = page.waitForResponse(base+"/api/admin/logout");
  await exit.click();
  await rejected;
  await warn.waitFor();
  assert.equal(await page.locator("#admin-code,#panel").count(), 0);
  await exit.click();
  await page.locator("#admin-code").waitFor();
  assert.equal(logouts, 3);
  assert.equal(await page.evaluate(() => fetch("/api/admin/overview").then(r=>r.status)), 401);
  await signIn();
  assert.equal(await query.inputValue(), "");
  assert.equal(await rows.count(), 4);
  assert.deepEqual(errors, []);
  await page.context().close();
  console.log(lang, "account filtering, credits and confirmed sign-out passed");
}

(async () => {
  const server = spawn(process.env.PYTHON || path.join(root,".venv/bin/python"),
    ["tests/fixtures/admin_server.py","--port",port], {cwd:root,stdio:"inherit"});
  let browser;
  try {
    for (let i=0;i<200;i++) {
      if (server.exitCode !== null) throw Error("Local server failed to start");
      if (await fetch(base+"/api/health").then(r=>r.ok).catch(()=>false)) break;
      await sleep(150);
    }
    browser = await chromium.launch({executablePath:process.env.CHROME || undefined});
    for (const lang of ["fr","en"]) await check(browser,lang);
  } finally {
    await browser?.close();
    server.kill();
  }
})().catch(err=>{ console.error(err); process.exitCode = 1; });
