// Local demo, synthetic chat responses. Exercise the actual editor -> composer -> /api/chat boundary.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

async function check(browser, mobile) {
  const lang = mobile ? "fr" : "en", ext = mobile ? ".pptx" : ".docx";
  const page = await browser.newPage({ locale:lang, isMobile:mobile, hasTouch:mobile,
    viewport: mobile ? { width:360, height:740 } : { width:1366, height:860 } });
  page.setDefaultTimeout(7500);
  const sent = [], errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const original = { name:"Notes" + ext, data:"A".repeat(4096) };
  const second = { name:"Notes-v2" + ext, data:"Yg==" };
  const recent = Array.from({ length:10 }, (_, n) => ({ name:"new" + n + ".pdf", data:"cA==" }));
  const answers = [[original], [second, { name:original.name, data:"Yw==" }], recent];
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed:true })), lang);
  await page.route("**/api/chat", route => {
    sent.push(route.request().postDataJSON());
    const answer = { type:"answer", content:"OK", stop_reason:"answer", files:answers.shift() || [] };
    return route.fulfill({ contentType:"text/event-stream",
      body:[answer, { type:"done" }].map(event => "data: " + JSON.stringify(event) + "\n\n").join("") });
  });
  await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9241/");
  await page.waitForSelector("#starters .starter");
  const input = page.locator("#composer-input");
  const send = async n => {
    await input.press("Control+Enter");
    await page.waitForFunction(n => document.querySelectorAll(".turn-bird").length === n &&
      !document.querySelector('.turn-bird[aria-busy="true"]'), n);
  };
  for (const n of [1,2,3]) {
    await input.fill("Notes " + n);
    await send(n);
  }
  await page.locator(".file-card .file-actions button").first().click();
  const editor = page.locator("dialog.dr[open]");
  await editor.locator("textarea").fill("Corrige le titre.");
  await editor.locator(".btn-primary").click();
  const request = await input.inputValue();
  assert.ok(request.includes("Notes-v1" + ext));
  assert.equal(sent.length, 3);
  const limit = async n => page.evaluate(async n => {
    const { state } = await import(new URL("core.js", document.querySelector('script[src$="app.js"]').src));
    state.health.limits.max_binary_chars = n;
  }, n);
  await limit(201000);
  await input.press("Control+Enter");
  await page.locator(".toast-error").filter({ hasText:mobile ? /volumineux/ : /too large/ }).waitFor();
  assert.equal(sent.length, 3, "no silent substitution when the selected file does not fit");
  assert.equal(await input.inputValue(), request);
  await limit(3400000);
  await input.fill(request + "\nMerci.");
  await send(4);
  const payload = sent[3];
  assert.deepEqual(payload.made.slice(0,2), [
    { name:"Notes-v1" + ext, content:original.data, turn:1 },
    { name:second.name, content:second.data, turn:3 },
  ]);
  assert.equal(payload.made.length, 8);
  assert.equal(payload.made.some(f => f.content === "Yw=="), false);
  assert.ok(payload.messages.at(-1).content.includes("Notes-v1" + ext));
  await input.fill("Merci");
  await send(5);
  assert.ok(sent[4].made.every(f => f.name.endsWith(".pdf")), "the target never leaks to the next turn");
  await input.fill(request);
  await input.press("Control+Enter");
  await page.locator(".toast-error").filter({ hasText:mobile ? /Rouvrez/ : /Reopen/ }).waitFor();
  assert.equal(sent.length, 5, "a pasted request cannot select a different namesake");
  assert.deepEqual(errors, []);
  await page.close();
  console.log(lang, ext, "OK");
}

(async () => {
  const browser = await chromium.launch();
  try { for (const mobile of [false, true]) await check(browser, mobile); }
  finally { await browser.close(); }
})();
