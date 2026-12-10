// « Conversation longue » in the real page (scripts/compaction_demo.py: scripted model, 700-token history budget):
// two turns leave the meter hidden (under 60 %), the third shows the ring beside the send button (about 75 %); a
// click opens the note above the composer. Light / dark, 360 px and desktop, FR and EN; role="meter" with its value,
// no third-party request, no horizontal scroll, the note inside the screen, Escape closes it, and with AXE given,
// no axe-core violation on the meter and its note (closed and open).
//
//   .venv/bin/python scripts/compaction_demo.py --port 9273 &
//   BIRD_URL=http://127.0.0.1:9273/ SHOTS=docs/screenshots [AXE=/path/to/axe.min.js] node scripts/context_meter_shot.js
//
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const pw = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9273/";
const SHOTS = process.env.SHOTS || path.join(process.cwd(), "context-meter-shots");
const AXE = process.env.AXE ? fs.readFileSync(process.env.AXE, "utf8") : null;
const ASKS = {
  fr: [
    "Bonjour Bird ! On part à Lisbonne avec ma sœur du 14 au 19 mars, budget total de 1 450 euros pour nous deux.",
    "Et pour le logement, plutôt hôtel ou appartement ?",
    "Quel quartier conseilles-tu ?",
  ],
  en: [
    "Hi Bird! We fly to Lisbon on 14 March with my sister, total budget 1,450 euros for two.",
    "Hotel or flat?",
    "Which area do you suggest?",
  ],
};
const failures = [];
const check = (cond, what) => {
  console.log(`  ${cond ? "ok  " : "FAIL"}  ${what}`);
  if (!cond) failures.push(what);
};

async function send(page, text) {
  const n = await page.locator(".turn-bird").count();
  await page.fill("#composer-input", text);
  await page.locator("#btn-send").click();
  await page.waitForFunction((k) => document.querySelectorAll(".turn-bird").length > k, n, { timeout: 30000 });
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
  await page.waitForTimeout(300);
}

async function axe(page, label, tag) {
  if (!AXE) return;
  await page.evaluate(AXE); // through the debugger: the page's own CSP (script-src 'self') stays as it is
  const res = await page.evaluate(async () =>
    (await axe.run(document.querySelector("#cm-slot"), { resultTypes: ["violations"] })).violations.map(
      (v) => `${v.id} (${v.nodes.length}): ${v.nodes[0]?.target}`,
    ),
  );
  check(!res.length, `${tag}: axe ${label}: ${res.length ? res.join(" ; ") : "0 violation"}`);
}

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
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 5000 }).catch(() => {});
  await send(page, ASKS[lang][0]);
  await send(page, ASKS[lang][1]);
  check((await page.locator("#cm-slot [role=meter]").count()) === 0, `${tag}: nothing under 60 %`);
  await send(page, ASKS[lang][2]);
  const meter = page.locator("#cm-slot [role=meter]");
  check((await meter.count()) === 1, `${tag}: the ring beside the send button from 60 %`);
  const now = Number(await meter.getAttribute("aria-valuenow"));
  check(now >= 60 && now <= 100, `${tag}: aria-valuenow ${now}`);
  const valuetext = await meter.getAttribute("aria-valuetext");
  check(/%/.test(valuetext || ""), `${tag}: aria-valuetext « ${valuetext} »`);
  const btn = page.locator("#cm-slot .cm-btn");
  const label = await btn.getAttribute("aria-label");
  const want = lang === "fr" ? /Conversation longue/ : /Long conversation/;
  check(want.test(label || ""), `${tag}: button names it « ${label} »`);
  const rb = await btn.boundingBox();
  check(rb && rb.width >= 32 && rb.height >= 32, `${tag}: target ${rb && Math.round(rb.width)}×${rb && Math.round(rb.height)}`);
  await axe(page, "closed", tag);
  fs.mkdirSync(SHOTS, { recursive: true });
  const closed = path.join(SHOTS, `context-meter-${tag}.png`);
  await page.screenshot({ path: closed, fullPage: false });
  console.log(`  shot ${closed}`);
  await btn.click();
  await page.waitForTimeout(250);
  const pop = page.locator("#cm-pop");
  check((await pop.count()) === 1, `${tag}: the note opens`);
  check((await btn.getAttribute("aria-expanded")) === "true", `${tag}: aria-expanded`);
  const text = await pop.innerText();
  check(/%/.test(text), `${tag}: the note says the share (${text.replace(/\n/g, " | ")})`);
  const box = await pop.boundingBox();
  const vw = page.viewportSize().width;
  check(box && box.x >= 0 && box.x + box.width <= vw + 1 && box.y >= 0, `${tag}: note inside the screen (${box && Math.round(box.x)}..${box && Math.round(box.x + box.width)} of ${vw}, top ${box && Math.round(box.y)})`);
  // seen, not only laid out: the middle of the note is the note itself (a first version was clipped by the dock)
  const seen = await page.evaluate(() => {
    const r = document.getElementById("cm-pop").getBoundingClientRect();
    return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest("#cm-pop");
  });
  check(seen, `${tag}: the note is seen (not clipped nor covered)`);
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(scrollW <= 1, `${tag}: no horizontal scroll (${scrollW})`);
  await axe(page, "open", tag);
  const open = path.join(SHOTS, `context-meter-${tag}-open.png`);
  await page.screenshot({ path: open, fullPage: false });
  console.log(`  shot ${open}`);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(150);
  check((await page.locator("#cm-pop").count()) === 0, `${tag}: Escape closes the note`);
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
