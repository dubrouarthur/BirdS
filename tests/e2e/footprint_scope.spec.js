// Empreinte with no conversation open: « Tout l'historique » is shown (never a page of zeros) and « Cette
// conversation » is disabled until a conversation has answers. On the demo server:
//   BIRD_URL=http://127.0.0.1:9471/ node tests/e2e/footprint_scope.spec.js
const { chromium } = require("playwright");
const URL = process.env.BIRD_URL || "http://127.0.0.1:9471/";
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1280, height: 860 } });
  const problems = [];
  await p.goto(URL);
  await p.waitForTimeout(1200);
  const w = p.locator("#welcome-start");
  if ((await w.count()) && (await w.isVisible())) await w.click();
  await p.fill("#composer-input", "Bonjour");
  await p.keyboard.press("Enter");
  await p.waitForTimeout(4000);
  await p.evaluate(() => (document.getElementById("btn-new-top") || document.getElementById("btn-new")).click());
  await p.waitForTimeout(600);
  await p.evaluate(() => document.getElementById("nav-footprint").click());
  await p.waitForTimeout(600);
  const segs = await p.$$eval("#view-footprint-body .seg", (els) =>
    els.map((e) => ({ scope: e.dataset.scope, on: e.classList.contains("is-on"), dis: e.disabled })));
  const conv = segs.find((s) => s.scope === "conv");
  const all = segs.find((s) => s.scope === "all");
  if (!all?.on) problems.push("no conversation: « Tout l'historique » is not the shown scope");
  if (!conv?.dis) problems.push("no conversation: « Cette conversation » is not disabled");
  const answers = await p.$$eval("#view-footprint-body .stat-value", (els) => els.map((e) => e.textContent));
  if (!answers.some((v) => /[1-9]/.test(v))) problems.push(`no conversation: totals are all zero (${answers})`);
  // back in the conversation that has an answer: both scopes are available again
  await p.click("#sidebar >> text=Bonjour").catch(() => {});
  await p.waitForTimeout(500);
  await p.evaluate(() => document.getElementById("nav-footprint").click());
  await p.waitForTimeout(500);
  const dis = await p.$eval('#view-footprint-body .seg[data-scope="conv"]', (e) => e.disabled).catch(() => null);
  if (dis !== false) problems.push(`with a conversation: « Cette conversation » should be enabled (${dis})`);
  await b.close();
  if (problems.length) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log("footprint_scope: ok");
})();
