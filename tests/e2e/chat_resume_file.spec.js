// Local demo, no model. BIRD_URL=http://127.0.0.1:9411/ node tests/e2e/chat_resume_file.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

const base = process.env.BIRD_URL || "http://127.0.0.1:9411/";
const note = "Journal de la visite\n";
const answer = { type: "answer", content: "Visite terminée. Retrouvez le journal en pièce jointe.",
  files: [{ name: "journal.txt", mime: "text/plain", size: Buffer.byteLength(note), data: Buffer.from(note).toString("base64") }] };

function intercept({ lang, scenario }) {
  if (location.protocol === "about:") return;
  localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
  const real = window.fetch.bind(window);
  const enc = new TextEncoder();
  const stream = (init, start) => {
    const body = new ReadableStream({ start(c) {
      window.write = e => c.enqueue(enc.encode(`data: ${JSON.stringify(e)}\n\n`));
      window.cut = () => c.close();
      init.signal.addEventListener("abort", () => { try { c.error(init.signal.reason); } catch {} });
      start();
    }});
    return new Response(body, { headers: { "content-type": "text/event-stream", "x-bird-turn": "ABCDEFGHIJKLMN12345678" } });
  };
  window.fetch = (input, init) => {
    const url = new URL(input, location.href);
    if (!url.pathname.startsWith("/api/chat")) return real(input, init);
    const count = key => localStorage.setItem(key, Number(localStorage.getItem(key)) + 1);
    if (url.pathname === "/api/chat") {
      count("posts");
      return Promise.resolve(stream(init, () => window.write({ type: "delta", content: "Préparation du journal" })));
    }
    if (url.pathname === "/api/chat/cancel") {
      count("cancels");
      return Promise.resolve(new Response("{}"));
    }
    if (url.pathname === "/api/chat/resume") {
      count("gets");
      if (scenario === "gone") return Promise.resolve(new Response("{}", { status: 404 }));
      if (scenario === "empty") return Promise.resolve(stream(init, windowClose));
      return new Promise((resolve, reject) => init.signal.addEventListener("abort", () => reject(init.signal.reason)));
    }
    return real(input, init);
  };
  function windowClose() { window.cut(); }
}

async function test(browser, lang, scenario) {
  const mobile = lang === "fr";
  const context = await browser.newContext({ viewport: mobile ? { width: 360, height: 780 } : { width: 1280, height: 840 },
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "light" : "dark" });
  await context.addInitScript(intercept, { lang, scenario });
  const errors = [];
  async function visit() {
    const p = await context.newPage();
    p.on("pageerror", e => errors.push(e.message));
    p.setDefaultTimeout(9000);
    const health = p.waitForResponse(r => r.url().includes("/api/health"));
    await p.goto(base);
    await health;
    return p;
  }
  let p = await visit();
  await p.fill("#composer-input", "Prépare le rapport de visite.");
  await p.press("#composer-input", "Control+Enter");
  // Wait past the coalesced write at stream start. The actual work comes later.
  await p.waitForFunction(() => {
    const conv = JSON.parse(localStorage.getItem("bird.conv." + localStorage.getItem("bird.current")));
    return conv?.turns.at(-1)?.resume?.n === 1;
  });
  await p.evaluate(answer => {
    window.write({ type: "delta", content: " du mois de mai. ".repeat(120) });
    window.write(answer);
  }, answer);
  const dl = '.file-card[data-file="journal.txt"] .card-dl';
  await p.waitForSelector(dl);
  if (scenario === "empty") {
    await p.evaluate(() => window.cut());
    await p.waitForSelector('[data-act="resume-turn"]', { timeout: 17500 });
    assert.equal(await p.evaluate(() => +localStorage.getItem("gets")), 4);
  } else {
    await p.goto("about:blank");
    await p.close();
    p = await visit();
    await p.waitForFunction(() => localStorage.getItem("gets"));
    if (scenario === "stop") {
      await p.click("#btn-stop");
      await p.waitForFunction(() => +localStorage.getItem("cancels") === 1);
    }
    await p.waitForSelector("#conversation:not(.is-busy) .turn-bird");
    assert.equal(await p.evaluate(() => +localStorage.getItem("gets")), 1);
  }
  const turn = p.locator(".turn-bird").last();
  if (process.env.SHOTS) await p.screenshot({ path: path.join(process.env.SHOTS, `reopen-${lang}-${scenario}.png`) });
  assert.match(await turn.innerText(), /Visite terminée/);
  if (scenario === "gone") {
    assert.match(await turn.innerText(), /Réponse conservée|Answer saved/);
    assert.match(await turn.innerText(), /plus disponible|no longer available/);
    assert.equal(await turn.locator(".notice-details").count(), 0);
  }
  if (scenario === "stop") assert.equal(await turn.locator(".notice-error").count(), 0);
  assert.equal(await p.evaluate(() => +localStorage.getItem("posts")), 1);
  const download = p.waitForEvent("download");
  await p.click(dl);
  assert.equal(await fs.readFile(await (await download).path(), "utf8"), note);
  assert.deepEqual(errors, []);
  console.log(lang, scenario, "message and file intact, one submission");
  await context.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await test(browser, "fr", "gone");
    await test(browser, "en", "stop");
    await test(browser, "fr", "empty");
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
