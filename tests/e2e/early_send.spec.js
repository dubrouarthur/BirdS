// A message sent before the chat's script has loaded (a slow connection: Ctrl+Enter in the first second) is not
// dropped: theme.js keeps the intent, app.js sends the message once it is ready. On the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9213 &
//   BIRD_URL=http://127.0.0.1:9213/ node tests/e2e/early_send.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9213/";
const TEXT = "Quelle est la capitale du Portugal ?";

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  for (const [name, width, key] of [["desk", 1280, "Control+Enter"], ["desk-enter", 1280, "Enter"], ["m360", 360, "Control+Enter"]]) {
    const ctx = await browser.newContext({ viewport: { width, height: 780 }, locale: "fr-FR" });
    await ctx.addInitScript(() => {
      try { localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" })); } catch {}
    });
    const page = await ctx.newPage();
    page.on("pageerror", (e) => problems.push(`${name}: pageerror ${e.message}`));
    const posts = [];
    page.on("request", (r) => r.method() === "POST" && /\/api\/chat$/.test(new globalThis.URL(r.url()).pathname) && posts.push(r.postDataJSON()));
    // a slow line: the page is drawn well before its scripts have arrived
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Network.enable");
    await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: 200000, uploadThroughput: -1 });
    await page.goto(URL, { waitUntil: "commit" });
    await page.waitForSelector("#composer-input");
    await page.fill("#composer-input", TEXT);
    const early = await page.evaluate(() => !document.body.classList.contains("ready"));
    if (!early) problems.push(`${name}: the page was ready before the message was typed (nothing tested)`);
    await page.press("#composer-input", key);
    await page.waitForFunction(() => document.body.classList.contains("ready"), null, { timeout: 90000 });
    await page.waitForSelector(".turn-user", { timeout: 30000 }).catch(() => {});
    const said = await page.locator(".turn-user").allInnerTexts();
    if (said.length !== 1 || !said[0].includes(TEXT)) problems.push(`${name}: ${key} before the script loaded sent ${JSON.stringify(said)}`);
    for (let i = 0; i < 100 && !posts.length; i++) await page.waitForTimeout(300);
    await page.waitForTimeout(500);
    if (posts.length !== 1) problems.push(`${name}: ${posts.length} requests to /api/chat (want 1)`);
    else if (posts[0].messages.at(-1).content !== TEXT) problems.push(`${name}: sent ${JSON.stringify(posts[0].messages.at(-1).content)}`);
    const left = await page.inputValue("#composer-input");
    if (left) problems.push(`${name}: the box still holds ${JSON.stringify(left)}`);
    console.log(`  ${name}: ${key} → ${said.length} message, ${posts.length} request`);
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("early_send: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
