// Bird 35B's own energy figures in the real page (scripts/energy_35b_demo.py: two scripted models, each priced with
// its figures): one turn answered by Bird 35B, then its receipt (energy, graphics card time = its share, not the
// stream's) and the Consommation panel (« Par modèle »: Bird S 4B and Bird 35B, each with its figures, range, the
// 35B's measurement line and sources). Light / dark, 360 px and desktop, FR and EN; no third-party request, no
// horizontal scroll, no page error.
//
//   .venv/bin/python scripts/energy_35b_demo.py --port 9274 &
//   BIRD_URL=http://127.0.0.1:9274/ SHOTS=docs/screenshots node scripts/energy_35b_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9274/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "energy-shots");
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function run(browser, size, theme, lang) {
  const tag = `${lang}-${size[0]}-${theme}`;
  console.log(`# ${tag}`);
  const ctx = await browser.newContext({ locale: lang === "en" ? "en-GB" : "fr-FR", colorScheme: theme, ...size[1] });
  await ctx.addInitScript((l) => {
    try {
      const p = JSON.parse(localStorage.getItem("bird.prefs") || "{}");
      localStorage.setItem("bird.prefs", JSON.stringify({ ...p, lang: l }));
    } catch {}
  }, lang);
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    const u = new globalThis.URL(r.url());
    if (!["127.0.0.1", "localhost"].includes(u.hostname) && !u.protocol.startsWith("data")) outside.push(r.url());
  });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  await page.keyboard.press("Escape").catch(() => {});
  await page.fill("#composer-input", lang === "en" ? "Hello Bird" : "Bonjour Bird");
  await page.locator("#btn-send").click();
  await page.waitForFunction(() => document.querySelectorAll(".turn-bird").length > 0, null, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await page.waitForTimeout(500);
  const used = await page.evaluate(() => {
    const k = Object.keys(localStorage).find((x) => /ledger|usage|footprint/i.test(x)) || "";
    return k;
  });
  console.log(`  ledger key: ${used || "-"}`);
  // the receipt of the answer: Bird 35B's figures
  const last = page.locator(".turn-bird").last();
  const chip = last.locator(".receipt-chip");
  if (await chip.count()) {
    await chip.click();
    await page.waitForTimeout(300);
    const fp = last.locator(".fp-answer");
    const t = (await fp.count()) ? await fp.innerText() : "";
    check(/Wh/.test(t), `${tag}: the receipt shows an energy`);
    // the card's time: this answer's share (2 000 uncached read x 0.024 + 400 written x 2.8 s per 1 000 = 1.2 s),
    // never the 2.0 s of the HTTP stream
    check(/\b1[,.]2\s*s\b/.test(t) && !/\b2[,.]0\s*s\b/.test(t), `${tag}: graphics card time is the share`);
    fs.mkdirSync(SHOTS, { recursive: true });
    await fp.locator(".fp-gpu").scrollIntoViewIfNeeded().catch(() => {});
    await page.screenshot({ path: path.join(SHOTS, `energy-35b-receipt-${tag}.png`) });
  } else check(false, `${tag}: a receipt chip under the answer`);
  // the Consommation panel
  await page.click("#btn-footprint");
  await page.waitForSelector("#view-footprint-body", { timeout: 10000 });
  await page.waitForTimeout(400);
  const models = page.locator('#view-footprint-body [data-fp="models"]');
  check((await models.count()) === 1, `${tag}: « Par modèle » section`);
  const big = models.locator('[data-model="bird-35b"]');
  const four = models.locator('[data-model="bird-s-4b"]');
  const bt = await big.innerText();
  const ft = await four.innerText();
  const n = (x) => (lang === "fr" ? x.replace(".", ",") : x);
  check(bt.includes(n("0.28")) && bt.includes(n("0.0058")), `${tag}: Bird 35B's own figures (${bt.split("\n")[1]})`);
  check(!bt.includes(n("0.091")), `${tag}: never the 4B's figure in the 35B's row`);
  check(ft.includes(n("0.091")) && ft.includes(n("0.0055")), `${tag}: Bird S 4B keeps its own`);
  check(/H200/.test(bt) && (lang === "fr" ? /sans la latence réseau/ : /network latency/).test(bt), `${tag}: measurement line`);
  check((await big.locator("a[href^='https://']").count()) >= 4, `${tag}: the 35B's sources are links`);
  check(lang === "fr" ? /Fourchette/.test(bt) : /Range/.test(bt), `${tag}: range shown`);
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(scrollW <= 1, `${tag}: no horizontal scroll (${scrollW})`);
  await models.scrollIntoViewIfNeeded();
  fs.mkdirSync(SHOTS, { recursive: true });
  await models.screenshot({ path: path.join(SHOTS, `energy-35b-panel-${tag}.png`) });
  // the method table: one pair of rows per model
  const method = page.locator('#view-footprint-body [data-fp="method"]');
  if (await method.count()) {
    await method.locator("summary").first().click().catch(() => {});
    await page.waitForTimeout(200);
    const mt = await method.innerText();
    check(mt.includes("Bird 35B") && mt.includes(n("0.28")), `${tag}: method table names Bird 35B's figures`);
  }
  check(!errors.length, `${tag}: no page error ${errors.join(" ")}`);
  check(!outside.length, `${tag}: no third-party request ${outside.join(" ")}`);
  await ctx.close();
}

(async () => {
  const browser = await pw.chromium.launch();
  const sizes = [
    ["1440", { viewport: { width: 1440, height: 900 } }],
    ["360", { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }],
  ];
  for (const lang of ["fr", "en"])
    for (const size of sizes) for (const theme of ["light", "dark"]) await run(browser, size, theme, lang);
  await browser.close();
  console.log(failures.length ? `FAILED ${failures.length}` : "all ok");
  process.exit(failures.length ? 1 : 0);
})();
