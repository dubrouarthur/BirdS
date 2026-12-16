// Two tabs of one browser on the same conversation, history kept in this browser (no account sync): the idle tab
// shows what the other one added, and its next message continues that conversation instead of forking it
// (the storage event, app.js otherTabSoon). On the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9213 &
//   BIRD_URL=http://127.0.0.1:9213/ node tests/e2e/chat_two_tabs.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9213/";
const problems = [];

async function say(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.press("#composer-input", "Control+Enter");
  await page.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]') && !document.querySelector("#btn-send")?.hidden, null, { timeout: 90000 });
  await page.waitForTimeout(800);
}
const users = (page) => page.locator(".turn-user").count();

(async () => {
  const browser = await chromium.launch();
  for (const width of [1280, 360]) {
    const name = `w${width}`;
    const ctx = await browser.newContext({ viewport: { width, height: 800 }, locale: "fr-FR" });
    await ctx.addInitScript(() => {
      try {
        if (!localStorage.getItem("bird.prefs")) localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang: "fr" }));
      } catch {}
    });
    const bodies = [];
    const open = async (tag) => {
      const page = await ctx.newPage();
      page.on("pageerror", (e) => problems.push(`${name}/${tag}: pageerror ${e.message}`));
      page.on("request", (r) => {
        if (r.method() === "POST" && /\/api\/chat$/.test(new globalThis.URL(r.url()).pathname)) bodies.push({ tag, body: r.postDataJSON() });
      });
      await page.goto(URL, { waitUntil: "networkidle" });
      await page.waitForFunction(() => document.body.classList.contains("ready"));
      return page;
    };
    const A = await open("A");
    await say(A, "Quelle est la capitale de l'Australie ?");
    const B = await open("B"); // the same browser: the conversation opens there too
    if ((await users(B)) !== 1) problems.push(`${name}: tab B opened with ${await users(B)} question(s), want 1`);
    await A.fill("#composer-input", "un brouillon en cours"); // what is being typed in the idle tab stays
    await say(B, "Et celle de la Nouvelle-Zélande ?");
    await A.bringToFront();
    await A.waitForFunction(() => document.querySelectorAll(".turn-user").length === 2, null, { timeout: 25000 }).catch(() => {});
    if ((await users(A)) !== 2) problems.push(`${name}: the idle tab shows ${await users(A)} question(s) after the other tab's turn, want 2`);
    if ((await A.inputValue("#composer-input")) !== "un brouillon en cours") problems.push(`${name}: the idle tab's draft was lost`);
    await say(A, "Et celle du Canada ?");
    const last = bodies.filter((b) => b.tag === "A").at(-1)?.body;
    const asked = (last?.messages || []).filter((m) => m.role === "user").map((m) => m.content);
    if (asked.length !== 3 || !/Nouvelle-Zélande/.test(asked[1] || ""))
      problems.push(`${name}: tab A's next request carried ${JSON.stringify(asked)} (the other tab's turn is missing)`);
    // a tab that is answering is left alone: nothing is redrawn under a running turn
    await B.bringToFront();
    await B.waitForFunction(() => document.querySelectorAll(".turn-user").length === 3, null, { timeout: 25000 }).catch(() => {});
    if ((await users(B)) !== 3) problems.push(`${name}: tab B shows ${await users(B)} question(s) at the end, want 3`);
    await B.reload({ waitUntil: "networkidle" });
    await B.waitForFunction(() => document.body.classList.contains("ready"));
    await B.waitForTimeout(800);
    if ((await users(B)) !== 3) problems.push(`${name}: after a reload ${await users(B)} question(s) are kept, want 3`);
    if (process.env.SHOTS) await A.screenshot({ path: `${process.env.SHOTS}/two-tabs-${name}.png` });
    console.log(`  ${name}: A=${await users(A)} B=${await users(B)} questions, last request of A: ${asked.length} user messages`);
    await ctx.close();
  }
  await browser.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("chat_two_tabs: all checks passed");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
