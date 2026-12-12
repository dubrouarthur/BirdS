// .venv/bin/python tests/fixtures/academy_program_server.py --port 19590
// BIRD_URL=http://127.0.0.1:19590 node tests/e2e/academy_program.spec.js
// Actual Bird enrolment, quizzes and QR-signed award. Fake identities and a fictitious company, loopback only.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:19590").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");
const out = process.env.SHOTS;
const adminPath = origin + "/api/admin/academy/programs";
const ids = ["usage", "decouvrir"];
const title = "Les bons réflexes de l’équipe";
const partner = "Les Éditions Azur · exemple fictif";
const banks = ids.flatMap(id => require("../../birds/web/academy_bank/" + id + ".json").questions);

async function shot(page, filename) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), filename);
  if (!out) return;
  await page.evaluate(() => Promise.all([...document.querySelectorAll(".ac-company img, .ac-award img, .ac-enrol img")]
    .map(img => { img.loading = "eager"; return img.decode(); })));
  await page.screenshot({ path: path.join(out, filename + ".png"), fullPage: filename.endsWith("-award") });
}

async function setup(browser) {
  const page = await browser.newPage();
  const post = async (url, data) => {
    const r = await page.request.post(url, { data, headers: { "X-Bird-Admin": "1", Origin: origin } });
    assert.equal(r.status(), 200, `admin operation on ${url}`);
    return r.json();
  };
  await post(origin + "/api/admin/session", { code: "e2e-owner-console-code" });
  const logo = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 192;
    const g = canvas.getContext("2d");
    g.fillStyle = "#163b6c";
    g.beginPath(); g.arc(96, 96, 92, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#ffe09b";
    g.beginPath(); g.arc(96, 73, 28, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#8bdecc";
    g.fill(new Path2D("M29 90 L89 111 L89 149 L29 128 Z M103 111 L163 90 L163 128 L103 149 Z"));
    return canvas.toDataURL();
  });
  const { code, program } = await post(adminPath, { title, partner, courses: ids, logo });
  return { code, program, action: action => post(adminPath + "/" + program.id + "/" + action, {}) };
}

async function login(page, email, sso) {
  if (sso) {
    const link = page.locator(".ac-sso").first();
    // Read the outgoing redirect; the provider itself is never contacted.
    await link.evaluate(el => el.addEventListener("click", e => e.preventDefault()));
    await link.click();
    const res = await page.request.get(origin + await link.getAttribute("href"), { maxRedirects: 0 });
    const target = new URL(res.headers().location);
    assert.equal(target.origin, "https://fake-project.supabase.co");
    const back = target.searchParams.get("redirect_to");
    assert.equal(new URL(back).origin, origin);
    const consent = await page.request.post(origin + "/__test/consent", {
      data: { email, challenge: target.searchParams.get("code_challenge"), provider: target.searchParams.get("provider") },
    });
    const { code } = await consent.json();
    await page.goto(back + "&code=" + encodeURIComponent(code));
  } else {
    await page.locator("#ac-login-field").fill(email);
    await page.locator(".ac-account-dialog .ac-form button").first().click();
    await page.locator('[autocomplete="one-time-code"]').fill("123456");
    await page.locator(".ac-account-dialog .ac-form button").first().click();
  }
}

async function answer(page, lang) {
  await page.locator(".ac-remote button").first().click();
  for (let i = 0; i < 10; i++) {
    const text = await page.locator(".ac-remote .ac-q-text").innerText();
    const q = banks.find(x => x.q[lang] === text);
    assert(q, "question in the test bank");
    await page.getByRole("radio", { name: q.choices[q.answer][lang], exact: true }).check();
    await page.locator(".ac-quiz-nav button").last().click();
  }
  await page.locator(".ac-score.is-pass").waitFor();
}

async function learner(browser, lang) {
  const fr = lang === "fr", width = fr ? 1280 : 360;
  const prefix = fr ? "/academie" : "/en/academy", base = origin + prefix;
  const { code, action } = await setup(browser);
  const page = await browser.newPage({ viewport: { width, height: 840 }, colorScheme: fr ? "light" : "dark", locale: lang });
  const errors = [];
  let joins = 0;
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", msg => { if (/Content Security Policy/.test(msg.text())) errors.push(msg.text()); });
  await page.route("**/*", route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== origin || url.href.includes(code)) { errors.push(url.pathname); return route.abort(); }
    if (url.pathname === "/api/academy/program/join") joins++;
    return route.continue();
  });
  const l = selector => page.locator(selector);
  await page.goto(base + "#programme");
  const field = l("#ac-company-code");
  await field.fill("broken");
  await l(".ac-enrol button[type=submit]").click();
  await page.getByText(/16 (?:lettres|letters)/).waitFor();
  await field.fill(code.toLowerCase().replaceAll("-", " "));
  await l(".ac-enrol button[type=submit]").click();
  await login(page, lang + Date.now() + "@example.org", fr);
  await field.waitFor();
  assert.equal(await field.inputValue(), code);
  assert.equal(joins, 0, "joining always requires confirmation after sign-in");
  assert(!page.url().includes(code));
  assert.equal(await page.evaluate(x => JSON.stringify([localStorage, sessionStorage]).includes(x), code), false);
  await shot(page, lang + "-confirm");
  await l(".ac-enrol button[type=submit]").click();
  await l("#ac-company-name").waitFor();
  assert.equal(await l("#ac-company-name").innerText(), title);
  assert.deepEqual(await l(".ac-company-step").evaluateAll(nodes => nodes.map(n => n.getAttribute("href"))), ids.map(id => prefix + "/" + id));
  assert.equal(await l(".ac-company-step.is-next").count(), 1);
  assert.equal(await l(".ac-company-step.is-done").count(), 0);
  await shot(page, lang + "-welcome");
  await page.reload();
  await l(".ac-company-step").first().waitFor();
  for (const [i, id] of ids.entries()) {
    await l(".ac-company-step").nth(i).click();
    await l("#quiz").waitFor();
    assert.equal(page.url(), base + "/" + id);
    await answer(page, lang);
    await l("#quiz .ac-company-entry").click();
    await l(".ac-company-step.is-done").nth(i).waitFor();
    assert.equal(await l(".ac-company .ac-bar").getAttribute("aria-valuenow"), String(i + 1));
  }
  await shot(page, lang + "-complete");
  await l(".ac-company-cover button.ac-btn-primary").click();
  const learner = "Lou Marin";
  await l("#ac-award-name").fill(learner);
  await l(".ac-enrol button[type=submit]").click();
  await l(".ac-award").waitFor();
  const url = page.url();
  assert(url.startsWith(base + "/attestation/"));
  assert.equal(await l(".ac-cert-name").innerText(), learner);
  assert.equal(await l(".ac-award-partner strong").innerText(), partner);
  assert.equal(await l(".ac-cert-courses li").count(), 2);
  assert.equal(await l(".ac-cert-qr").count(), 1);
  assert.equal(await l(".ac-cert-url a").getAttribute("href"), url);
  assert.match(await l(".ac-cert-url").innerText(), /QR/);
  assert.doesNotMatch(await l(".ac-cert-url").innerText(), /…|\.\.\./);
  assert(!/Final exam|Examen final/.test(await l(".ac-award").innerText()));
  assert(await l(".ac-partner-logo").evaluate(img => img.naturalWidth > 0));
  await shot(page, lang + "-award");
  const pdf = await page.pdf({ preferCSSPageSize: true, printBackground: true });
  assert.ok(pdf.toString("latin1").includes("/URI (" + url + ")"), "complete award link in PDF");
  assert.equal((pdf.toString("latin1").match(/\/Type\s*\/Page\b/g) || []).length, 1, "one printable award");
  if (out) fs.writeFileSync(path.join(out, lang + "-print.pdf"), pdf);
  const downloading = page.waitForEvent("download");
  await l(".ac-cert-actions button").nth(1).click();
  const file = await downloading;
  const png = fs.readFileSync(await file.path());
  assert.equal(png.readUInt32BE(16), 3508);
  assert.equal(png.readUInt32BE(20), 2480);
  if (out) fs.writeFileSync(path.join(out, lang + "-export.png"), png);
  const guest = await browser.newPage();
  await guest.goto(url);
  await guest.locator(".ac-banner.is-good").waitFor();
  assert.equal(await guest.locator(".ac-cert-name").innerText(), learner);
  // Model the self-service fields only, using the same real signature and bundled QR.
  await guest.route("**/api/academy/program/verify/**", async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), self_service:true, logo:null } });
  }, { times:1 });
  await guest.setViewportSize({ width, height:840 });
  await guest.reload();
  await guest.locator(".ac-award").waitFor();
  assert.equal(await guest.locator(".ac-partner-logo").count(), 0);
  assert.match(await guest.locator(".ac-award-partner").innerText(), /citée|Named organisation/);
  assert.match(await guest.locator(".ac-cert-verify").innerText(), /tiers|third party/);
  assert.match(await guest.locator(".ac-cert-verify").innerText(), /validation officielle|official endorsement/);
  await shot(guest, lang + "-independent-award");
  const independent = await guest.pdf({ preferCSSPageSize:true, printBackground:true });
  assert.equal((independent.toString("latin1").match(/\/Type\s*\/Page\b/g) || []).length, 1);
  assert.ok(independent.toString("latin1").includes("/URI (" + url + ")"));
  const waiting = guest.waitForEvent("download");
  await guest.locator(".ac-cert-actions button").nth(1).click();
  const image = await waiting;
  assert.equal(await image.failure(), null);
  if (out) {
    fs.writeFileSync(path.join(out, lang + "-independent-print.pdf"), independent);
    await image.saveAs(path.join(out, lang + "-independent-export.png"));
  }
  const token = url.split("/").pop();
  await guest.goto(base + "/attestation/" + (token[0] === "A" ? "B" : "A") + token.slice(1));
  await guest.locator(".ac-banner.is-bad").waitFor();
  await action("pause");
  await page.goto(base);
  await l(".ac-company").waitFor();
  assert.equal(await l(".ac-company-cover button.ac-btn-primary").count(), 0);
  assert.equal(await l('.ac-company-cover a[href*="/attestation/"]').count(), 1);
  await l(".ac-company footer button").click();
  await l(".ac-enrol button.ac-btn-primary").click();
  await l(".ac-hero").waitFor();
  assert.equal(await l(".ac-company").count(), 0);
  await guest.goto(url);
  await guest.locator(".ac-banner.is-good").waitFor();
  assert.deepEqual(errors, []);
  console.log(lang, width, "join, auth, ordered courses, quizzes, award, QR, PNG, tamper, pause, leave OK");
  await guest.close();
  await page.close();
}

(async () => {
  if (out) fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) await learner(browser, lang);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
