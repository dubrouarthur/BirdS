// Real chat UI with scripted SSE. A pending Atelier result is checked only on a click.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const width of [1280, 360]) {
      const mobile = width === 360;
      const page = await browser.newPage({ viewport: { width, height: 800 }, isMobile: mobile, hasTouch: mobile });
      page.setDefaultTimeout(10000);
      const errors = [], reads = [], posts = [];
      page.on("pageerror", e => errors.push(e.message));
      const id = "u".repeat(22);
      const reply = (route, pending) => route.fulfill({
        status: 200, headers: { "Content-Type": "text/event-stream", "X-Bird-Turn": id },
        body: [
          { type: "answer", content: pending ? "Sauvegarde à confirmer." : "Version récupérée.", stop_reason: "answer" },
          { type: "final", ...(pending ? { atelier_pending: true } : {}) },
          { type: "done" },
        ].map(e => "data: " + JSON.stringify(e) + "\n\n").join(""),
      });
      await page.route("**/api/chat", route => {
        posts.push(route.request().method());
        return reply(route, true);
      });
      await page.route("**/api/chat/resume?*", route => {
        const q = new URL(route.request().url()).searchParams;
        reads.push([route.request().method(), q.get("turn"), q.get("after"), q.get("project"), q.get("wait")]);
        return reply(route, reads.length === 1);
      });
      await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9241/", { waitUntil: "networkidle" });
      if (await page.locator("#welcome-start").isVisible()) await page.click("#welcome-start");
      await page.fill("#composer-input", "Corrige mon script et lance son test");
      await page.press("#composer-input", "Control+Enter");
      const resume = page.locator('#conversation [data-act="resume-turn"]');
      await resume.waitFor();
      const nextRead = () => page.waitForResponse(r => r.url().includes("/api/chat/resume?"));
      const firstRead = nextRead();
      if (mobile) await page.reload({ waitUntil: "networkidle" });
      await firstRead;
      await resume.waitFor();
      assert.deepEqual(reads, [["GET", id, "0", "1", "1"]]);
      const secondRead = nextRead();
      if (mobile) await resume.tap();
      else await page.reload({ waitUntil: "networkidle" });
      await secondRead;
      await page.locator("#conversation .turn-bird", { hasText: "Version récupérée" }).waitFor();
      assert.deepEqual(reads, Array(2).fill(["GET", id, "0", "1", "1"]));
      assert.equal(await resume.count(), 0);
      assert.equal(await page.locator("#conversation .turn-bird").count(), 1);
      assert.deepEqual(posts, ["POST"]);
      assert.deepEqual(errors, []);
      await page.close();
    }
    console.log("atelier resume: ok");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
