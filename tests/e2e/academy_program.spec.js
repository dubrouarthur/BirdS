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

async function sharedProgramme(browser, lang) {
  const fr = lang === "fr", width = fr ? 360 : 1280;
  const base = origin + (fr ? "/academie" : "/en/academy");
  const page = await browser.newPage({ viewport: { width, height: 840 }, colorScheme: fr ? "dark" : "light", locale: lang });
  const contact = lang + Date.now() + "@example.org";
  const published = await page.request.post(origin + "/api/academy/program/create", {
    headers: { Origin: origin },
    data: { lang, title: "Capsule", partner, courses: ids, contact_first: "Camille", contact_last: "Serra", contact_email: contact },
  });
  assert.equal(published.status(), 200);
  const { url, program } = await published.json(), code = url.split("#programme=")[1];
  assert(code && program.self_service && origin + url === base + "#programme=" + code);
  const errors = [], sent = [];
  page.setDefaultTimeout(7500);
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const r = route.request(), req = new URL(r.url()), post = r.postData() || "";
    if (req.origin !== origin || r.url().includes(code) || JSON.stringify(r.headers()).includes(code) ||
        post.includes(contact) || (post.includes(code) && !["/api/academy/program/preview", "/api/academy/program/certificate"].includes(req.pathname)))
      errors.push("invitation exposed");
    if (req.origin !== origin) return route.abort();
    if (req.pathname.startsWith("/api/auth/") || req.pathname.endsWith("/join") || r.method() === "DELETE")
      errors.push("unexpected account operation");
    if (req.pathname.endsWith("/program/certificate")) sent.push(r.postDataJSON());
    return route.continue();
  });
  const l = selector => page.locator(selector);
  const secretKept = async () => {
    assert(!page.url().includes(code));
    assert(await page.evaluate(secret => !JSON.stringify(localStorage).includes(secret) &&
      !document.body.innerHTML.includes(secret) && !document.title.includes(secret), code));
  };
  await page.goto(base + "#programme=broken");
  await l(".ac-banner[role=alert]").waitFor();
  assert.equal(await l("dialog[open]").count(), 0);
  if (fr) {
    // A redirect must never forward the POST body, even to another local page.
    await page.route("**/api/academy/program/preview", route => route.fulfill({
      status: 307, headers: { Location: origin + "/unexpected" },
    }), { times: 1 });
    await page.goto(origin + url);
    await l(".ac-banner[role=alert] button").first().click();
  } else {
    await page.goto(origin + url); // replacing a fragment can happen without reloading the document
  }
  await l("#ac-company-name").waitFor();
  assert.equal(await l("#ac-company-name").innerText(), "Capsule");
  assert.equal(await l(".ac-invite, dialog[open]").count(), 0);
  await secretKept();
  await shot(page, lang + "-guest");
  for (const [i, id] of ids.entries()) {
    await l(".ac-company-step").nth(i).click();
    await l("#quiz").waitFor();
    assert.equal(page.url(), base + "/" + id);
    if (!i) await page.reload();
    await answer(page, lang);
    await l("#quiz .ac-company-entry").click();
    await l(".ac-company-step.is-done").nth(i).waitFor();
    assert.equal(await l(".ac-company-cover button.ac-btn-primary").count(), i + 1 === ids.length ? 1 : 0);
    await secretKept();
  }
  await l(".ac-company-cover button.ac-btn-primary").click();
  await l("#ac-award-name").fill("Lou Marin");
  await l(".ac-enrol button[type=submit]").click();
  await l(".ac-award").waitFor();
  assert.equal(sent.length, 1);
  assert(sent[0].code === code && sent[0].program_id === program.id && !("account" in sent[0]));
  assert.deepEqual(sent[0].receipts.map(receipt => {
    const proof = JSON.parse(Buffer.from(receipt.split(".")[0], "base64url").toString());
    assert(!("u" in proof) && proof.k === "course");
    return proof.c;
  }), ids);
  await secretKept();
  assert.equal(await l(".ac-cert-name").innerText(), "Lou Marin");
  assert.equal(await l(".ac-cert-courses li").count(), ids.length);
  await shot(page, lang + "-guest-award");
  const verify = page.url();
  await page.goto(base);
  await l(".ac-company-cover a[href*='/attestation/']").waitFor();
  await l(".ac-company footer button").click();
  await l(".ac-hero").waitFor();
  assert(!await page.evaluate(secret => JSON.stringify(sessionStorage).includes(secret), code));
  await page.reload();
  await l(".ac-hero button.ac-company-entry").click();
  await l("#ac-company-code").fill(code);
  await l(".ac-enrol button[type=submit]").click();
  await l("#ac-company-name").waitFor();
  assert.equal(await l(".ac-company-step.is-done").count(), ids.length);
  const verifier = await browser.newPage();
  await verifier.goto(verify);
  await verifier.locator(".ac-banner.is-good").waitFor();
  await verifier.close();
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, width, "link, guest quizzes, reload, award, privacy, close, manual code OK");
  return origin + url;
}

async function learner(browser, lang, shared) {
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
  await page.goto(shared);
  await l(".ac-company-step.is-done").nth(1).waitFor();
  assert.equal(await l("#ac-company-name").innerText(), "Capsule");
  await l(".ac-company footer button").click();
  await l(".ac-company-cover a[href*='/attestation/']").waitFor();
  assert.equal(await l("#ac-company-name").innerText(), title);
  assert.equal(joins, 1, "the link must not enrol or replace the existing programme");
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
    for (const lang of ["fr", "en"]) await learner(browser, lang, await sharedProgramme(browser, lang));
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
