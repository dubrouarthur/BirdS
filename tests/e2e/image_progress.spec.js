// Deterministic local stream. Both the upload and the returned JPEG are synthetic.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const base = new URL(process.env.BIRD_URL || "http://127.0.0.1:9411/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));

async function scenario(browser, lang) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    viewport: phone ? { width: 360, height: 780 } : { width: 1280, height: 860 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light",
    reducedMotion: phone ? "no-preference" : "reduce",
  });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(7500);
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true }));
    const normal = window.fetch;
    window.calls = [];
    window.fetch = async (target, options) => {
      if (new URL(target.url || target, location.href).pathname !== "/api/chat") return normal(target, options);
      window.calls.push(JSON.parse(options.body));
      return new Response(new ReadableStream({
        start(control) {
          window.push = data => data ? control.enqueue(new TextEncoder().encode("data: " + JSON.stringify(data) + "\n\n")) : control.close();
          options.signal?.addEventListener("abort", () => control.error(new DOMException("Stopped", "AbortError")));
        },
      }), { headers: { "Content-Type": "text/event-stream" } });
    };
  }, lang);
  await page.route("**/api/health*", async route => {
    const res = await route.fetch();
    const data = await res.json();
    data.tools = [...data.tools, "generate_image"];
    Object.assign(data, { modes: { demo: true, server: true }, default_mode: "server", images_modes: { server: true },
      model_label: "Bird 35B", model_state: "ready", model_choice: false,
      models: [{ id: "bird-35b", label: "Bird 35B", default: true, available: true, caps: { images: "native" } }] });
    await route.fulfill({ response: res, json: data });
  });
  await page.goto(base.href);
  await page.waitForSelector("#composer-input");
  const img = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = c.height = 512;
    const ctx = c.getContext("2d");
    return ["#3b86bc", "#efb243"].map(fill => {
      ctx.fillStyle = fill;
      ctx.fillRect(0, 0, 512, 512);
      return c.toDataURL("image/jpeg").split(",")[1];
    });
  });
  await page.setInputFiles("#file-input", { name: "photo.jpg", mimeType: "image/jpeg", buffer: Buffer.from(img[0], "base64") });
  await page.locator(".att-tray .att-card").first().waitFor();
  const ask = async (s, n) => {
    await page.fill("#composer-input", s);
    await page.click("#btn-send");
    await page.waitForFunction(n => window.calls.length === n, n);
  };
  const emit = data => page.evaluate(e => window.push(e), data);
  const tool = "generate_image";
  const stage = page.locator(".image-progress");
  await ask(phone ? "ameliore le met le dans un avion" : "Improve this photo. Put him in a plane", 1);
  assert.deepEqual(await page.evaluate(() => [window.calls[0].images?.length, window.calls[0].made?.length || 0]), [1, 0]);
  await emit({ type: "step_pending", tool, index: 0, chars: 35 });
  await page.locator('.image-progress[data-phase="preparing"]').waitFor();
  const step = { type: "step", tool, index: 0, arguments: { edit: "change", prompt: "private-prompt" } };
  await emit({ ...step, status: "running" });
  await page.locator('.image-progress[data-phase="editing"]').waitFor();
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".image-progress")).display === "grid");
  await stage.scrollIntoViewIfNeeded();
  assert.equal(await stage.count(), 1);
  assert.doesNotMatch(await stage.innerText(), /private|%/);
  assert.equal(await stage.evaluate(el => el.getAnimations({subtree:true}).length > 0), phone);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "progress-" + lang + ".png")});
  const name = "bird-image-aabbccdd-v1.jpg";
  const w = { type:"image", v:1, state:"ok", id:"aabbccdd", version:1, file:name, title:"Photo", mime:"image/jpeg",
    width:512, height:512, alt:"Photo", prompt:"Picture", source:{}, history:[], left:1, limit:3 };
  await emit({ ...step, status: "done" });
  await emit({ type: "widget", index: 0, widgets:[w] });
  await page.locator('.image-progress[data-phase="receiving"]').waitFor();
  await emit({ type: "answer", content:"Photo", widgets:[w], files:[{ name, mime:"image/jpeg", data:img[1], size: Buffer.from(img[1], "base64").length }], stop_reason:"answer" });
  await emit({ type: "done" });
  await emit(null);
  await page.locator(".image-picture").first().waitFor();
  await stage.waitFor({ state:"detached" });
  await ask(phone ? "Garde le même pilote, au coucher du soleil" : "Keep the same pilot at sunset", 2);
  const sent = await page.evaluate(() => window.calls[1]);
  assert.equal(sent.made?.length, 1);
  assert.ok(sent.made[0].content === img[1], "edit uses the returned picture");
  assert.ok(!sent.images?.length && !sent.attachments?.length);
  await emit({ ...step, status: "running", arguments: {} });
  await page.locator('.image-progress[data-phase="creating"]').waitFor();
  await emit({ ...step, status: "error", summary: "Image unavailable" });
  await stage.waitFor({ state:"detached" });
  await emit({ type: "done" });
  await emit(null);
  assert.deepEqual(errors, []);
  console.log("image progress, reduced motion, reuse, delivery and error OK", lang);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try { for (const lang of ["fr", "en"]) await scenario(browser, lang); }
  finally { await browser.close(); }
})().catch(err => { console.error(err.message.slice(0, 370),err.stack?.slice(-350)); process.exitCode = 1; });
