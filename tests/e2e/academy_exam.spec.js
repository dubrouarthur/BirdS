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
      locale: lang, colorScheme: lang === "fr" ? "light" : "dark",
      viewport: { width: lang === "fr" ? 360 : 1280, height: 800 },
    });
    const errors = [];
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
      await loc(".ac-remote button").first().click();
      for (let i = 0; i < n; i++) {
        const text = await loc(".ac-remote .ac-q-text").innerText();
        const q = banks.find(x => x.q[lang] === text);
        assert(q, "question in the test bank");
        const label = q.choices[q.answer][lang];
        await page.getByRole("radio", { name: label, exact: true }).check();
        if (resume && i === 3) {
          await page.reload();
          await loc(".ac-remote .ac-btn-primary").first().click();
          assert.equal(await loc(".ac-remote .ac-q-text").innerText(), text);
          assert(await page.getByRole("radio", { name: label, exact: true }).isChecked());
          await shot("saved-" + n);
        }
        await loc(".ac-quiz-nav button").last().click();
      }
      await loc(".ac-score.is-pass").waitFor();
      assert.equal(await loc(".ac-explain li").count(), n);
      assert.equal(await page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith("bird.academy.attempt:")).length), 0);
    }
    await page.goto(base + cert);
    await loc('.ac-list a[href$="#quiz"]').first().waitFor();
    assert.equal(await loc('.ac-list a[href$="#quiz"]').count(), catalog.courses.filter(c => c.quiz).length);
    for (const c of catalog.courses.filter(c => c.quiz)) {
      await page.goto(base + "/" + c.id + "#quiz");
      await answer(10, c.id === "travail");
    }
    assert(catalog.exam.open, "all courses expected for this check");
    await page.goto(base + exam);
    await loc(".ac-status").waitFor();
    assert.equal(await loc(".ac-status .is-pass").count(), 8);
    await answer(30, true);
    await loc('.ac-remote a[href$="' + cert + '"]').click();
    await loc("#ac-name").fill("42");
    await loc(".ac-form button").click();
    await loc('#ac-name[aria-invalid="true"]').waitFor();
    await loc("#ac-name").fill("Camille Exemple");
    await loc(".ac-form button").click();
    await loc(".ac-cert-name").waitFor();
    assert.equal(await loc(".ac-cert-name").textContent(), "Camille Exemple");
    assert.equal(await loc(".ac-cert-courses li").count(), 8);
    assert.equal(await loc(".ac-cert-qr path").count(), 1);
    await page.reload();
    await loc(".ac-cert-name").waitFor();
    await shot("certificate");
    const downloading = page.waitForEvent("download");
    await loc(".ac-cert-actions button").nth(1).click();
    const download = await downloading;
    assert.equal(await download.failure(), null);
    if (out) {
      await download.saveAs(path.join(out, lang + "-result.png"));
      await page.pdf({ path: path.join(out, lang + "-result.pdf"), format: "A4", preferCSSPageSize: true, printBackground: true });
    }
    assert.deepEqual(errors, []);
    console.log("ok: " + lang + " eight quizzes, reload, exam, certificate, verification and PNG");
  } finally { await b.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
