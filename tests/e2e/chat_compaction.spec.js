// Exercise the real chat UI with a controlled stream. No model or account needed.
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.equal(root.hostname, "127.0.0.1");

function intercept(lang) {
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const original = window.fetch.bind(window);
  const enc = new TextEncoder();
  window.fetch = async (input, init) => {
    if (new URL(input, location.href).pathname !== "/api/chat") return original(input, init);
    return new Response(new ReadableStream({
      start(controller) {
        window.emit = event => {
          controller.enqueue(enc.encode("data: " + JSON.stringify(event) + "\n\n"));
          if (event.type === "done") controller.close();
        };
      },
    }), { headers: { "Content-Type": "text/event-stream" } });
  };
}

async function exercise(browser, lang) {
  const mobile = lang === "fr", errors = [];
  const page = await browser.newPage({
    locale: lang, viewport: { width: mobile ? 360 : 1280, height: 800 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "dark" : "light",
  });
  page.setDefaultTimeout(10000);
  page.on("pageerror", err => errors.push(err.message));
  await page.addInitScript(intercept, lang);
  await page.route("**/*", route => new URL(route.request().url()).origin === root.origin ? route.continue() : route.abort());
  await page.goto(root.href, { waitUntil: "networkidle" });
  await page.fill("#composer-input", mobile ? "Continue le rapport" : "Continue the report");
  await page.press("#composer-input", "Control+Enter");
  await page.waitForFunction(() => !!window.emit);
  const turn = page.locator("#conversation .turn-bird").last();
  const label = mobile ? "Compactage de la session en cours…" : "Compacting the session…";
  const active = turn.locator(".act-now").filter({ hasText: label });
  const send = (...events) => page.evaluate(batch => batch.forEach(window.emit), events);
  const shot = async name => {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (process.env.SHOTS) await page.screenshot({
      animations: "disabled", path: path.join(process.env.SHOTS, lang + "-" + name + ".png"),
    });
  };

  await send({ type: "usage", history: { budget: 1000, history_tokens_est: 950 } });
  await turn.locator(".act-now").waitFor();
  assert.equal(await active.count(), 0, "a full window is not a compaction");
  const start = { type: "status", state: "compacting", message: "PRIVATE_SENTINEL" };
  await send(start, start);
  await active.waitFor();
  await page.locator("#live").filter({ hasText: label }).waitFor({ state: "attached" });
  assert.equal(await active.count(), 1);
  assert.equal(await turn.locator(".act-peek:visible").count(), 0);
  assert(!(await page.locator("body").textContent()).includes("PRIVATE_SENTINEL"));
  await shot("compacting");
  await send({ type: "status", state: "compacted" });
  await active.waitFor({ state: "detached" });
  await turn.locator(".act-now").waitFor();

  // Even a final response with no matching end event must clear the in-progress label.
  await send(start);
  await active.waitFor();
  await send(
    { type: "answer", content: mobile ? "Rapport prêt" : "Report ready" },
    { type: "usage", history: { dropped_turns: 2, summary: "facts", facts: 1 } },
    { type: "final" }, { type: "done" },
  );
  await turn.locator(".cn-badge").waitFor();
  assert.equal(await active.count(), 0);
  assert(!((await turn.innerText()).includes(label)));
  assert.deepEqual(errors, []);
  await shot("done");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await exercise(browser, "fr");
    await exercise(browser, "en");
    console.log("chat compaction: ok");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
