// Only the local demo with a disposable signing key. Run once in each language on a fresh instance.
// BIRD_SIGNING_SECRET=$(openssl rand -hex 32) .venv/bin/python scripts/serve.py --demo --port 9420
// BIRD_URL=http://127.0.0.1:9420 LANG_TEST=fr node tests/e2e/academy_exam.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const origin = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420").origin;
assert.equal(new URL(origin).hostname, "127.0.0.1");
const lang = process.env.LANG_TEST === "en" ? "en" : "fr";
const base = origin + (lang === "fr" ? "/academie" : "/en/academy");
const exam = lang === "fr" ? "/examen" : "/exam";
const cert = lang === "fr" ? "/certificat" : "/certificate";
const out = process.env.SHOTS;
const catalog = require("../../birds/web/static/academy/catalog.json");
const banks = catalog.courses.filter(c => c.quiz).flatMap(c => require("../../birds/web/academy_bank/" + c.id + ".json").questions);

(async () => {
  const b = await chromium.launch();
  try {
    const page = await b.newPage({
      locale: lang, colorScheme: lang === "fr" ? "light" : "dark", hasTouch: lang === "fr",
      viewport: { width: lang === "fr" ? 360 : 1280, height: 800 },
    });
    const errors = [], claims = [];
    page.on("request", r => {
      const url = new URL(r.url());
      if (url.pathname === "/api/academy/exam") errors.push("unexpected ninth test");
      if (url.pathname === "/api/academy/certificate" && r.method() === "POST") claims.push(r.postDataJSON());
    });
    page.setDefaultTimeout(7500);
    page.on("pageerror", e => errors.push(e.message));
    await page.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const loc = sel => page.locator(sel);
    const shot = async label => {
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), label);
      if (out) {
        fs.mkdirSync(out, { recursive: true });
        await page.screenshot({ path: path.join(out, lang + "-" + label + ".png"), fullPage: true });
      }
    };
    async function answer(n, resume) {
      const sent = [], replies = [];
      if (resume) await page.route(origin + "/api/academy/quiz/travail", async route => {
        if (route.request().method() !== "POST") return route.continue();
        sent.push(route.request().postDataJSON());
        const response = await route.fetch();
        replies.push(await response.json());
        // A real grade has been recorded before the first response is lost.
        if (sent.length === 1) return route.abort("failed");
        if (sent.length === 2) return route.fulfill({ status: 409, json: { detail: { code: "quiz_changed" } } });
        if (sent.length === 3) return route.fulfill({ json: { passed: true } });
        await route.fulfill({ response });
      });
      await loc(".ac-remote button").first().click();
      const skipped = [];
      for (let i = 0; i < n; i++) {
        const text = await loc(".ac-remote .ac-q-text").innerText();
        const q = banks.find(x => x.q[lang] === text);
        assert(q, "question in the test bank");
        const label = q.choices[q.answer][lang];
        if (resume && (i === 0 || i === 4)) skipped.push({ text, label });
        else await page.getByRole("radio", { name: label, exact: true }).check();
        if (resume && i === 3) {
          await page.reload();
          await loc(".ac-remote .ac-btn-primary").first().click();
          assert.equal(await loc(".ac-remote .ac-q-text").innerText(), text);
          assert(await page.getByRole("radio", { name: label, exact: true }).isChecked());
          await shot("saved-" + n);
        }
        await loc(".ac-quiz-nav button").last().click();
      }
      if (resume) {
        // After reaching the last question, go straight to each gap, then submit
        // without walking through the already answered questions a second time.
        for (const [i, gap] of skipped.entries()) {
          assert.equal(await loc(".ac-remote .ac-q-text").innerText(), gap.text);
          const option = page.getByRole("radio", { name: gap.label, exact: true });
          if (lang === "fr") await option.tap();
          else await option.press("Space");
          const action = i ? (lang === "fr" ? "Envoyer mes réponses" : "Send my answers")
            : (lang === "fr" ? "Répondre à la question 5" : "Answer question 5");
          const shortcut = page.getByRole("button", { name: action, exact: true });
          assert.equal(await shortcut.count(), 1, action);
          assert.equal(sent.length, 0, "never submit automatically");
          if (i) {
            await loc(".ac-quiz-nav button").last().click();
            await loc(".ac-quiz-nav button").first().click();
            assert(await option.isChecked(), "review preserves the answer");
          }
          if (out) await loc(".ac-remote").screenshot({ path: path.join(out, lang + "-gap-" + i + ".png") });
          if (lang === "fr") await shortcut.tap();
          else await shortcut.press("Enter");
        }
        const retry = loc(".ac-remote .ac-actions .ac-btn-primary");
        async function checkAlert() {
          const visible = await loc(".ac-remote .ac-guide").evaluate(guide => {
            const header = document.querySelector(".ac-head").getBoundingClientRect();
            const actions = guide.nextElementSibling.getBoundingClientRect();
            return guide.getBoundingClientRect().top >= header.bottom - 1 && actions.bottom <= innerHeight + 1;
          });
          assert(visible, "the sticky header must not cover the feedback or the retry buttons");
        }
        await retry.waitFor();
        assert.equal(replies[0].passed, true);
        assert.equal(await retry.evaluate(el => el === document.activeElement), true);
        await checkAlert();
        assert.match(sent[0].submission_id, /^[a-f0-9]{32}$/);
        if (out) await loc(".ac-remote").screenshot({ path: path.join(out, lang + "-retry.png") });
        if (lang === "fr") await retry.tap();
        else await page.keyboard.press("Enter");
        const changed = loc(".ac-remote .ac-guide").filter({ hasText: lang === "fr" ? "questions ont changé" : "questions have changed" });
        await changed.waitFor();
        await checkAlert();
        assert.equal(await retry.evaluate(el => el === document.activeElement), true);
        if (out) await page.screenshot({ path: path.join(out, lang + "-questions-changed.png") });
        await retry.click();
        await changed.waitFor({ state: "detached" });
        await loc('.ac-remote-body[aria-busy="false"] .ac-btn-primary:enabled').waitFor();
        assert.equal(await loc(".ac-score, .ac-remote .ac-course-cert").count(), 0);
        await checkAlert();
        await page.reload();
        await retry.click();
        await loc(".ac-score").waitFor();
        assert.equal(sent.length, 4);
        assert(sent.every(attempt => JSON.stringify(attempt) === JSON.stringify(sent[0])));
        assert(replies.every(result => result.passed && result.receipt === replies[0].receipt));
      }
      await loc(".ac-score.is-pass").waitFor();
      assert.equal(await loc(".ac-explain li").count(), n);
      assert.equal(await page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith("bird.academy.attempt:")).length), 0);
    }
    await page.goto(base + exam); // old bookmarks go to the list too
    await loc(".ac-diplomas").waitFor();
    assert.equal(await loc(".ac-take-quiz").count(), 8);
    assert.equal(await loc(".ac-final-cert").count(), 0);
    await shot("empty");
    async function issue(number) {
      const field = loc("#ac-name");
      await field.fill("42");
      await loc(".ac-claim .ac-form button").click();
      await loc('#ac-name[aria-invalid="true"]').waitFor();
      await field.fill("Camille Exemple");
      const issued = [];
      if (number === 8) {
        await page.route(origin + "/api/academy/certificate", async route => {
          const response = await route.fetch();
          issued.push(await response.json());
          if (issued.length === 1) return route.abort("failed");
          await route.fulfill({ response });
        });
        // The signature is real. Interrupt once during issuance, and once during verification.
        await page.route(origin + "/api/academy/certificate/*", route => route.abort("failed"), { times: 1 });
      }
      await loc(".ac-claim .ac-form button").click();
      if (number === 8) {
        const retry = loc(".ac-claim .ac-form button:enabled");
        await retry.waitFor();
        assert.equal(await retry.evaluate(el => el === document.activeElement), true);
        assert.equal(await field.inputValue(), "Camille Exemple");
        assert.equal(await loc(".ac-claim .ac-form-msg a").count(), 0);
        if (out) await loc(".ac-claim").screenshot({ path: path.join(out, lang + "-claim-retry.png") });
        await page.keyboard.press("Enter");
        await loc(".ac-banner button").click();
        assert.equal(issued.length, 2);
        assert(issued[0].token && issued[0].token === issued[1].token);
      }
      await loc(".ac-cert-name").waitFor();
      assert.equal(await loc(".ac-cert-name").textContent(), "Camille Exemple");
      assert.equal(await loc(".ac-cert-courses li").count(), number);
      assert.equal(await loc(".ac-cert-qr path").count(), 1);
      assert.equal(await loc(".ac-cert-url a").getAttribute("href"), page.url());
      assert.match(await loc(".ac-cert-url").innerText(), /QR/);
      assert.doesNotMatch(await loc(".ac-cert-url").innerText(), /…|\.\.\./);
      const meta = await loc(".ac-cert-meta").innerText();
      assert(meta.includes(number === 8 ? "80/80" : "10/10"), meta);
      assert(!/exam/i.test(meta));
      const data = claims.at(-1);
      assert.equal(data.receipts.length, number);
      assert(!("exam" in data));
      return page.url();
    }
    async function download(label) {
      const downloading = page.waitForEvent("download");
      await loc(".ac-cert-actions button").nth(1).click();
      const file = await downloading;
      assert.equal(await file.failure(), null);
      const png = fs.readFileSync(await file.path());
      assert.equal(png.readUInt32BE(16), 3508);
      assert.equal(png.readUInt32BE(20), 2480);
      await page.emulateMedia({media: "print"});
      const paper = await page.evaluate(() => {
        const root = getComputedStyle(document.documentElement);
        return [root.colorScheme, root.backgroundColor];
      });
      assert.deepEqual(paper, ["light", "rgb(255, 255, 255)"], "certificate margins must stay white in dark mode");
      const pdf = await page.pdf({ preferCSSPageSize: true, printBackground: true });
      await page.emulateMedia({media: "screen"});
      assert.ok(pdf.toString("latin1").includes("/URI (" + page.url() + ")"), "complete verification link in PDF");
      assert.equal((pdf.toString("latin1").match(/\/Type\s*\/Page\b/g) || []).length, 1);
      if (out) {
        fs.writeFileSync(path.join(out, lang + "-" + label + ".png"), png);
        fs.writeFileSync(path.join(out, lang + "-" + label + ".pdf"), pdf);
      }
    }
    const urls = [];
    for (const c of catalog.courses.filter(c => c.quiz)) {
      await page.goto(base + "/" + c.id + "#quiz");
      await answer(10, c.id === "travail");
      await loc(".ac-remote .ac-course-cert").click();
      urls.push(await issue(1));
      assert.equal(claims.at(-1).course, c.id);
      if (urls.length === 1) {
        await shot("course");
        await download("single");
      }
      await loc(".ac-cert-return a").click();
      await loc(".ac-diplomas").waitFor();
      assert.equal(await loc(".ac-diploma.is-pass").count(), urls.length);
      assert.equal(await loc(".ac-final-cert").count(), urls.length === 8 ? 1 : 0);
      if (urls.length === 2) await shot("partial");
    }
    await page.reload();
    await loc(".ac-final-cert").waitFor();
    assert.deepEqual(await loc(".ac-diploma a.ac-course-cert").evaluateAll(els => els.map(a => a.href)), urls);
    await shot("ready");
    await loc(".ac-final-cert").click();
    const final = await issue(8);
    assert.equal(claims.length, 10);
    assert.equal(new Set(claims.map(c => c.submission_id)).size, 9);
    assert(!("course" in claims.at(-1)));
    await shot("certificate");
    await download("result");
    await page.goto(base + cert);
    await loc("a.ac-final-cert").waitFor();
    assert.equal(await loc("a.ac-final-cert").evaluate(a => a.href), final);
    await loc(".ac-diploma a.ac-course-cert").first().click();
    await loc(".ac-cert-name").waitFor();
    assert.equal(page.url(), urls[0]);
    const publicPage = await b.newPage();
    for (const href of [urls[0], final]) {
      await publicPage.goto(href);
      await publicPage.locator(".ac-banner.is-good").waitFor({ timeout: 5000 });
      assert.equal(await publicPage.locator(".ac-cert-return button").count(), 0);
    }
    await publicPage.close();
    assert.deepEqual(errors, []);
    console.log("ok: " + lang + " eight quizzes, eight individual certificates, one final, public verification, PDF and PNG");
  } finally { await b.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
