// Local demo, no external traffic, disposable browser contexts. Sign-in and progress are mocked at Bird's HTTP boundary.
// BIRD_URL=http://127.0.0.1:9420 node tests/e2e/academy_account.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");
const empty = () => ({ v: 1, seen: {}, done: [], receipts: {}, exam: "" });
const user = account => ({ signed_in: true, account, rev: 0, epoch: 0, progress: empty() });
const alice = user("a"), bob = user("b"), errors = [];
const guest = { signed_in: false, enabled: true, providers: ["google", "azure", "not-a-provider"], email_code: true };
const lesson = "/decouvrir/une-idee";
const localKey = "bird.academy.v1";

async function screen(page, label) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), label);
  assert(await page.evaluate(() => document.querySelector(".ac-topbar").offsetHeight <= (innerWidth > 760 ? 78 : 118)), label);
  if (!process.env.SHOTS) return;
  await page.evaluate(() => Promise.all([...document.querySelectorAll(".ac-invite img, dialog img")].map(image => image.decode())));
  fs.mkdirSync(process.env.SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(process.env.SHOTS, label + ".png") });
}

async function device(browser, member, mobile) {
  const page = await browser.newPage({ viewport: { width: mobile ? 360 : 1280, height: 800 }, colorScheme: mobile ? "dark" : "light" });
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  const env = { page, member, down: false, failDelete: false, enabled: true };
  await page.route("**/*", async r => {
    const req = r.request(), url = new URL(req.url());
    if (url.origin !== origin) { errors.push(url.origin); return r.abort(); }
    const ok = (json, status = 200) => r.fulfill({ json, status });
    if (url.pathname === "/api/auth/sso/google") {
      const next = url.searchParams.get("next");
      assert(next.startsWith("/academie") || next.startsWith("/en/academy"));
      env.member = alice;
      return r.fulfill({ status: 302, headers: { location: next + "?signin=ok" } });
    }
    if (url.pathname === "/api/auth/start") return ok({ ok: true });
    if (url.pathname === "/api/auth/verify") {
      if (req.postDataJSON().code !== "123456") return ok({}, 401);
      env.member = bob;
      return ok({ ok: true });
    }
    if (url.pathname === "/api/academy/program") return ok({ account: env.member?.account, program: null });
    if (url.pathname !== "/api/academy/progress") return r.continue();
    if (env.down || (env.failDelete && req.method() === "DELETE")) return ok({}, 503);
    const current = env.member;
    if (req.method() === "GET") return ok(current || { ...guest, enabled: env.enabled });
    if (!current) return ok({}, 401);
    const data = req.postDataJSON();
    if (data.account !== current.account) return ok({}, 403);
    if (data.rev !== current.rev || data.epoch !== current.epoch) return ok(current, 409);
    if (req.method() === "PUT") {
      assert.deepEqual(Object.keys(data.progress).sort(), ["done", "exam", "receipts", "seen", "v"]);
      current.progress = data.progress;
    } else {
      assert.equal(req.method(), "DELETE");
      current.progress = empty();
      current.epoch++;
    }
    current.rev++;
    return ok(current);
  });
  return env;
}

(async () => {
  const browser = await chromium.launch();
  try {
    const first = await device(browser, null, false);
    const p = first.page, fr = origin + "/academie", en = origin + "/en/academy";
    const ready = async (page, url) => { await page.goto(url); await page.waitForSelector(".ac-ready"); };
    await ready(p, fr + "#parcours");
    for (const width of [320, 360, 760, 761, 851, 986, 1280]) {
      await p.setViewportSize({ width, height: 800 });
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `header at ${width}px`);
    }
    await screen(p, "desktop-offer");
    await p.locator(".ac-invite button").click();
    assert.equal(await p.locator(".ac-sso .acct-sso-logo").count(), 2);
    await screen(p, "desktop-account");
    await p.keyboard.press("Escape");
    await p.locator(".ac-account-dialog").waitFor({ state: "hidden" });
    assert(await p.locator(".ac-invite button").evaluate(el => el === document.activeElement));
    await ready(p, fr + lesson + "#ac-ck");
    const checks = await p.locator(".ac-check .ac-q-wrap").count();
    assert(checks > 0);
    for (let i = 0; i < checks; i++) await p.locator(".ac-check .ac-q-wrap").nth(i).getByRole("button").first().click();
    await p.locator("#ac-account").click();
    await p.locator(".ac-sso").first().click();
    await p.locator(".ac-transfer").waitFor();
    assert.equal(p.url(), fr + lesson + "#ac-ck");
    await p.locator(".ac-account-dialog").getByText("Progression synchronisée").waitFor();
    assert.deepEqual(alice.progress.done, [], "no automatic transfer on shared devices");
    await screen(p, "desktop-merge");
    await p.locator(".ac-transfer button").click();
    await p.locator(".ac-account-dialog").waitFor({ state: "hidden" });
    assert.deepEqual(alice.progress.done, ["decouvrir.une-idee"]);
    assert.equal(await p.evaluate(k => localStorage.getItem(k), localKey), null);
    const second = await device(browser, alice, true);
    const m = second.page;
    await ready(m, en);
    assert.equal(await m.locator(".ac-hero .ac-btn-primary").getAttribute("href"), "/en/academy/decouvrir/histoire");
    await screen(m, "mobile-resume");
    await m.locator(".ac-hero .ac-btn-primary").click();
    await m.locator(".ac-trail .is-done").waitFor();
    await m.locator("#ac-account").click();
    await m.getByText("Progress synced").waitFor();
    assert(alice.progress.seen["decouvrir.histoire"]);
    await m.keyboard.press("Escape");
    await ready(p, fr);
    assert.equal(await p.locator(".ac-hero .ac-btn-primary").getAttribute("href"), "/academie/decouvrir/histoire");
    first.member = bob;
    await p.evaluate(() => window.dispatchEvent(new Event("online")));
    await p.getByRole("link", { name: "Commencer", exact: true }).first().waitFor();
    assert.deepEqual(bob.progress, empty());
    first.member = null;
    await ready(p, fr);
    assert.equal(await p.locator(".ac-hero .ac-btn-primary").getAttribute("href"), "/academie" + lesson);
    await ready(m, en);
    second.failDelete = true;
    m.on("dialog", dialog => dialog.accept());
    await m.getByRole("button", { name: "Erase my progress" }).click();
    await m.getByText(/Could not confirm erasure/).waitFor();
    assert.equal(alice.epoch, 0);
    second.failDelete = false;
    await m.getByRole("button", { name: "Erase my progress" }).click();
    await m.getByText("Progress erased.", { exact: true }).waitFor();
    assert.equal(alice.epoch, 1);
    first.member = alice;
    await ready(p, fr);
    assert.equal(await p.locator(".ac-hero .ac-btn-primary").getAttribute("href"), "/academie" + lesson);
    second.member = null;
    await ready(m, en + "/#parcours");
    await screen(m, "mobile-offer");
    await m.locator("#ac-account").click();
    await screen(m, "mobile-account");
    await m.locator("#ac-login-field").fill("academy@example.invalid");
    await m.locator(".ac-account-dialog .ac-form button").first().click();
    await m.getByText(/Six-digit code sent/).waitFor();
    await m.locator("#ac-login-field").fill("222222");
    await m.locator(".ac-account-dialog .ac-form button").first().click();
    await m.getByText(/Incorrect or expired/).waitFor();
    await m.locator("#ac-login-field").fill("123456");
    await m.locator(".ac-account-dialog .ac-form button").first().click();
    await m.locator(".ac-account.is-member").waitFor();
    second.member = null;
    second.down = true;
    await ready(m, en);
    await m.locator("#ac-account").click();
    await m.locator("dialog").getByText(/Account service unavailable/).waitFor();
    second.down = false;
    await m.getByRole("button", { name: "Try again" }).click();
    await m.locator(".ac-sso").first().waitFor();
    await m.keyboard.press("Escape");
    await ready(m, en + "/langage/jetons#ac-activity");
    await m.locator("#ac-account").click();
    await m.locator(".ac-sso").first().click();
    await m.locator(".ac-transfer").waitFor();
    assert.equal(m.url(), en + "/langage/jetons#ac-activity");
    second.member = null;
    await m.setViewportSize({ width: 320, height: 680 });
    await ready(m, fr + "?signin=cancelled");
    await m.getByText(/Connexion annulée/).waitFor();
    await screen(m, "small-cancelled");
    second.enabled = false;
    await ready(m, fr);
    assert.equal(await m.locator("#ac-account, .ac-invite, .ac-account-dialog").count(), 0);
    assert.deepEqual(errors, []);
    console.log("Academy account · FR/EN · private guest, SSO, code, multi-device, isolation, erasure, offline recovery OK");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err, errors); process.exitCode = 1; });
