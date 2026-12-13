// Walk every published lesson on a disposable demo. The course data is the answer key.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9420");
assert.equal(root.hostname, "127.0.0.1");
const academy = path.join(__dirname, "../../birds/web/static/academy");
const courses = fs.readdirSync(path.join(academy, "courses")).filter(f => f.endsWith(".json"))
  .map(f => JSON.parse(fs.readFileSync(path.join(academy, "courses", f), "utf8")));

async function compareGroups(widget, press, lang, id) {
  const values = widget.locator(".aw-bar-val"), gap = widget.locator(".aw-result strong");
  const baseline = await values.allTextContents();
  if (id === "inclusion") {
    // 4/6 minus 2/6. Do not subtract the rounded percentages.
    assert.match(await gap.innerText(), lang === "en" ? /33\.3 points/ : /33,3 points/);
  }
  for (const group of ["a", "b"]) {
    for (const b of await widget.locator(".aw-person.is-" + group).all()) await press(b);
    assert.equal(await values.first().innerText(), "—");
    assert.equal(await values.last().innerText(), group === "a" ? baseline[1] : "—");
    assert.match(await gap.innerText(), lang === "fr" ? /un dossier par groupe/ : /one record in each group/);
  }
  if (process.env.SHOTS) await widget.locator(".aw-result").screenshot({
    path: path.join(process.env.SHOTS, id + "-" + lang + "-empty.png"),
  });
  // An observed zero rate is different from an empty group.
  await press(widget.locator(".aw-person.is-a:not(.is-hired)").first());
  await press(widget.locator(".aw-person.is-b.is-hired").first());
  assert.deepEqual(await values.allTextContents(), ["0 %", "100 %"]);
  assert.match(await gap.innerText(), /100 points/);
  await press(widget.locator(".aw-actions button").first());
  assert.deepEqual(await values.allTextContents(), ["50 %", "50 %"]);
  assert.match(await gap.innerText(), /\b0 points/);
  await press(widget.locator(".aw-actions button").last());
  assert.deepEqual(await values.allTextContents(), baseline);
}

async function run(browser, lang, width) {
  const mobile = width < 600;
  const page = await browser.newPage({ locale: lang, viewport: { width, height: 800 }, isMobile: mobile, hasTouch: mobile,
    reducedMotion: "reduce", colorScheme: mobile ? "dark" : "light" });
  page.setDefaultTimeout(7500);
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", r => new URL(r.request().url()).origin === root.origin ? r.continue() : r.abort());
  const press = b => mobile ? b.tap() : b.press("Enter");
  const base = root.origin + (lang === "en" ? "/en/academy/" : "/academie/");
  const { columnsFor } = await import("../../birds/web/static/academy/widgets/choice.js");
  let checked = 0;
  try {
    for (const course of courses) {
      for (const lesson of course.lessons) {
        const slug = course.id + "/" + lesson.id;
        const expected = lesson.sections.flatMap(s => s.blocks).filter(b => b.kind === "widget");
        assert.ok(expected.length, slug + " has no activity");
        await page.goto(base + slug + "#ac-activity", { waitUntil: "domcontentloaded" });
        await page.waitForFunction(n => document.querySelectorAll(".ac-widget-body:not(:empty)").length === n, expected.length);
        await page.evaluate(() => document.fonts.ready);
        assert.equal(await page.locator("html").getAttribute("lang"), lang);
        for (const [i, { key, props }] of expected.entries()) {
          const label = lang + " " + slug + " " + key;
          const widget = page.locator(".ac-widget-body").nth(i);
          const controls = widget.locator("button:enabled:visible,input:enabled:visible,select:enabled:visible,textarea:enabled:visible");
          assert.ok(await controls.count(), label + " has no active control");
          const text = await widget.innerText();
          if (props.prompt) assert.ok(text.includes(props.prompt[lang]), label);
          if (key === "bias-sort") await compareGroups(widget, press, lang, lesson.id);
          else if (key === "tokenizer") {
            const input = widget.locator("textarea"), chips = widget.locator(".aw-token"), stats = widget.locator(".aw-result");
            for (const symbol of ["🐦", "👩🏽‍💻", "🇫🇷", "e\u0301"]) {
              await input.fill(symbol);
              assert.deepEqual(await chips.allTextContents(), [symbol], label);
              assert.match(await stats.innerText(), lang === "en" ? /^1 token · 1 character ·/ : /^1 jeton · 1 caractère ·/);
            }
            await input.fill("Cafe\u0301 2026 🐦");
            assert.deepEqual(await chips.allTextContents(), ["Cafe\u0301", "␣202", "6", "␣🐦"]);
            assert.match(await stats.innerText(), lang === "en" ? /^4 tokens · 11 characters/ : /^4 jetons · 11 caractères/);
            if (process.env.SHOTS) await widget.screenshot({path: path.join(process.env.SHOTS, "tokens-" + lang + ".png")});
            await input.fill("");
            assert.equal(await chips.count(), 0);
          } else if (await widget.evaluate(el => el.classList.contains("aw-choice"))) {
            const columns = columnsFor(key, props, lang);
            for (const [j, card] of props.items.entries()) {
              const index = columns.findIndex(c => c.id === card.answer);
              assert.ok(index >= 0, label + " unreachable answer " + card.answer);
              await press(widget.locator(".aw-card").nth(j).locator(".aw-opt").nth(index));
            }
            assert.ok(await widget.locator(".aw-result.is-right").isVisible(), label);
          } else if (props.segments) {
            for (const [j, segment] of props.segments.entries()) {
              if (segment.flag) await press(widget.locator(".aw-seg").nth(j));
            }
            await press(widget.locator(".aw-actions button").first());
            assert.ok(await widget.locator(".aw-result.is-right").isVisible(), label);
          } else if (key === "dilemma") {
            for (const situation of props.cases) {
              assert.equal(await widget.locator(".aw-case").innerText(), situation.text[lang], label);
              for (const n of situation.principles) await press(widget.locator(".aw-opt").nth(n - 1));
              await press(widget.locator(".aw-actions button").first());
              assert.equal(await widget.locator(".aw-actions button").count(), 1, label);
              assert.ok((await widget.locator(".aw-reveal-box").innerText()).includes(situation.reveal[lang]), label);
              await press(widget.locator(".aw-actions button").first());
            }
          }
          assert.ok(await widget.evaluate(el => el.scrollWidth <= el.clientWidth + 1), label);
          assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), label);
          assert.deepEqual(errors, [], label);
          checked++;
        }
      }
      console.log("OK", lang, width, course.id, checked);
    }
  } finally { await page.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try { await Promise.all([run(browser, "fr", 320), run(browser, "en", 1280)]); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
