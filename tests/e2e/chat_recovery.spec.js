// Local demo server only. Model status and all chat turns are synthetic.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const base = process.env.BIRD_URL || "http://127.0.0.1:9471/";
const ok = [{ type: "answer", content: "RESULT", stop_reason: "answer", sources: [] }, { type: "done" }];

async function setup(browser, lang, status, first = false, dual = false, initial = {}) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    reducedMotion: first ? "reduce" : "no-preference",
    viewport: first ? { width: 320, height: 568 } : phone ? { width: 360, height: 740 } : { width: 1280, height: 800 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light",
  });
  page.setDefaultTimeout(7500);
  const ctx = { page, posts: [], errors: [], status, probes: 0, films: 0, ...initial };
  page.on("request", r => { if (r.url().endsWith(".mp4")) ctx.films++; });
  page.on("pageerror", e => ctx.errors.push(e.message));
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)), { lang, welcomed: !first });
  await page.route("**/api/health*", async route => {
    ctx.probes++;
    const r = await route.fetch();
    const h = await r.json();
    const hold = ctx.hold;
    if (hold) await hold;
    if (ctx.failure) return route.fulfill({status:503, json:{model_state:"off", models_off:true, models_paused:true}});
    const ready = ctx.status === "ready";
    await route.fulfill({ response: r, json: {
      ...h, site_url: ctx.noSite ? null : h.site_url, modes: { demo: true, server: true }, default_mode: "server", images_modes: { server: true },
      model_label: "Bird 35B Fast", model_state: ctx.status, model_choice: dual, models_off: ctx.status === "off",
      models_paused: (ctx.status === "off" || ctx.status === "down") && !ctx.unplanned,
      model_selection_pending: !!ctx.pending,
      models: ctx.pending ? [] : [
        { id: "bird-s-4b", label: "Bird S 4B", available: dual, reason: dual ? null : "disabled" },
        { id: "bird-35b-fast", label: "Bird 35B Fast", default: true, available: ready, reason: ready ? null : ctx.status === "off" ? "disabled" : "down" },
      ],
    } });
  });
  await page.route("**/api/chat", route => {
    ctx.posts.push(route.request().postDataJSON());
    if (ctx.sse) return route.fulfill({ contentType: "text/event-stream", body: ctx.sse(ctx.posts.at(-1)) });
    if (ctx.unplanned) ctx.status = "down"; // first failed turn confirms the simulated outage
    if (ctx.error) return route.fulfill({ status: 503, json: { detail: { code: ctx.error } } });
    return route.fulfill({ contentType: "text/event-stream", body: ok.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
  });
  await page.goto(base);
  await page.waitForSelector("#composer-input");
  if (ctx.pending) await page.locator("#model-status [data-check-model]").waitFor();
  else await page.waitForFunction(() => document.getElementById("btn-model").classList.contains("is-pending") === false);
  return ctx;
}

async function firstVisit(browser) {
  const { page, posts, errors } = await setup(browser, "fr", "off", true);
  const dialog = page.locator("dialog.bp-sheet[open]");
  await dialog.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await dialog.locator(".bp-play img").evaluate(img => img.decode());
  assert.equal(await page.locator("dialog:modal").count(), 1);
  assert.equal(await dialog.evaluate(el => el.getAnimations({subtree:true}).length), 0);
  assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth), true);
  assert.equal(await dialog.locator("form").count(), 0);
  assert.equal(await dialog.locator(".bp-actions .btn").evaluateAll(els => els.length === 2 &&
    els.every(el => el.getBoundingClientRect().bottom < innerHeight && el.offsetHeight >= 44)), true);
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "first-320.png")});
  await page.setViewportSize({ width: 568, height: 320 });
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight));
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "landscape.png")});
  await page.setViewportSize({ width: 320, height: 568 });
  await dialog.locator(".bp-close").tap();
  await page.fill("#composer-input", "Brouillon");
  await page.getByRole("button", { name: "À propos et Académie" }).tap();
  await dialog.waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.inputValue("#composer-input"), "Brouillon");
  assert.deepEqual(posts, []);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("320px, first visit, single sheet and reopening OK");
}

async function popup(browser, lang, status) {
  const c = await setup(browser, lang, status), { page } = c;
  const dialog = page.locator("dialog.bp-sheet[open]");
  const title = dialog.locator("#bp-title");
  const about = dialog.getByRole("link", { name: lang === "fr" ? "À propos" : "About", exact: true });
  const academy = dialog.getByRole("link", { name: lang === "fr" ? "Visiter l’Académie" : "Visit the Academy" });
  const play = dialog.locator(".bp-play");
  const requests = [];
  if (status === "down") {
    await page.locator("#model-status [data-check-model]").waitFor();
    assert.equal(await dialog.count(), 0);
    await page.getByRole("button", {name:/À propos et Académie|About and Academy/}).click();
  }
  await page.context().route("**/api/contact", route => {
    requests.push(route.request().method());
    return route.fulfill({ json: { open: true } });
  });
  await dialog.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await play.locator("img").evaluate(img => img.decode());
  assert.equal(c.films, 0, "do not preload the video");
  assert.match(await title.innerText(), /modèles de Bird sont en pause|models are paused/);
  assert.match(await play.innerText(), /Une journée avec Bird|A day with Bird/);
  assert.match(await play.innerText(), /1:44/);
  assert.equal(await dialog.evaluate(d => d.scrollWidth <= d.clientWidth && d.scrollHeight <= d.clientHeight), true);
  assert.equal(await page.locator("#btn-send").isDisabled(), true);
  const shot = async name => {
    if (process.env.SHOTS) {
      await dialog.evaluate(el => Promise.all(el.getAnimations({subtree:true}).map(a => a.finished.catch(() => {}))));
      await page.screenshot({path: path.join(process.env.SHOTS, name+"-"+lang+".png")});
    }
  };
  await shot("sheet");
  assert.equal(await dialog.locator("form").count(), 0);
  assert.equal(await dialog.locator(".bp-actions a svg[aria-hidden=true]").count(), 2);
  assert.deepEqual(requests, []);
  const pathToAbout = lang === "fr" ? "/a-propos/" : "/a-propos/en/";
  const pathToAcademy = lang === "fr" ? "/academie" : "/en/academy";
  for (const [link, target] of [[about, pathToAbout], [academy, pathToAcademy]]) {
    assert.equal(await link.getAttribute("href"), target);
    assert.equal(await link.getAttribute("target"), "_blank");
    assert.ok(await link.getAttribute("aria-description"));
    const [tab] = await Promise.all([page.waitForEvent("popup"), lang === "fr" ? link.tap() : link.press("Enter")]);
    await tab.waitForLoadState("domcontentloaded");
    assert.equal(tab.url(), new URL(target, base).href);
    assert.equal(await tab.locator("html").getAttribute("lang"), lang);
    assert.ok(await tab.evaluate(() => window.opener === null));
    if (link === about) {
      await tab.locator("#contact [data-message-form]").waitFor();
      assert.ok(await tab.locator('a[href="#contact"]:visible').count());
      assert.deepEqual(requests, ["GET"]);
    }
    await tab.close();
    await page.bringToFront();
    assert.ok(await dialog.isVisible());
  }
  assert.equal(c.films, 0);
  if (lang === "fr") await play.tap();
  else await play.press("Enter");
  await page.waitForFunction(() => document.querySelector(".bp-video")?.currentTime > 0.1);
  const video = await dialog.locator("video").elementHandle();
  assert.equal(await video.evaluate(v => v.controls && v.playsInline && !v.loop &&
    !v.muted && v.videoWidth >= 960 && v.videoWidth * 9 === v.videoHeight * 16 && Math.abs(v.duration - 104) < .1 &&
    Math.abs(v.clientWidth * 9 / 16 - v.clientHeight) <= 1 && (innerWidth < 1000 || v.clientWidth >= 800)), true);
  await shot("player");
  await dialog.locator(".bp-player .btn-outline").click();
  assert.equal(await video.evaluate(v => v.paused && !v.hasAttribute("src")), true);
  assert.equal(await dialog.getAttribute("aria-labelledby"), "bp-title");
  assert.ok(await play.evaluate(el => el === document.activeElement));
  await page.keyboard.press("Escape");
  const check = page.locator("#model-status [data-check-model]");
  await check.focus();
  // Refresh the catalogue with the identical outage. The focused control
  // must survive while the status and the available actions stay the same.
  const probe = page.waitForResponse("**/api/health");
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await (await probe).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.ok(await check.evaluate(el => el === document.activeElement), "background refresh lost Check focus");
  // A scheduled health probe can otherwise remove the button before click.
  // Keep the mock offline until a real click starts or joins a health check.
  let release;
  c.hold = new Promise(resolve => { release = resolve; });
  try {
    await check.click();
    c.status = "ready";
  } finally {
    c.hold = null;
    release();
  }
  await page.locator("#model-status").waitFor({ state: "hidden" });
  await page.fill("#composer-input", "Message à envoyer");
  assert.equal(c.posts.length, 0);
  c.error = "endpoint_down";
  c.unplanned = true;
  c.noSite = true; // Deployments without the public site have the built-in About page.
  await page.click("#btn-send");
  await page.locator("#model-status [data-check-model]").waitFor();
  assert.equal(await dialog.count(), 0, "a provider error is not an administrative shutdown");
  await page.getByRole("button", {name:/À propos et Académie|About and Academy/}).click();
  await dialog.waitFor();
  assert.match(await title.innerText(), /momentanément indisponible|temporarily unavailable/);
  assert.equal(await about.getAttribute("href"), "/#a-propos");
  const [fallback] = await Promise.all([page.waitForEvent("popup"), about.click()]);
  await fallback.locator("#view-about").waitFor();
  await fallback.close();
  await page.bringToFront();
  await page.keyboard.press("Escape");
  assert.equal(c.posts.length, 1, "no automatic retries");
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log(lang, status, "About, Academy, film, manual recovery and a new confirmed outage OK");
}

async function recoveryDuringFilm(browser) {
  const c = await setup(browser, "fr", "off"), { page } = c;
  const dialog = page.locator("dialog.bp-sheet[open]");
  await dialog.waitFor();
  await page.clock.install();
  await dialog.locator(".bp-play").tap();
  await page.waitForFunction(() => document.querySelector(".bp-video")?.currentTime > 0.1);
  const video = await dialog.locator(".bp-video").elementHandle();
  const probes = c.probes;
  await page.clock.fastForward(61000);
  c.status = "ready";
  const ready = page.waitForResponse("**/api/health");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await (await ready).finished();
  await page.locator("#model-status").waitFor({ state: "hidden" });
  assert.equal(c.probes, probes + 1);
  assert.ok(await dialog.isVisible(), "a healthy model must not interrupt the film");
  const time = await video.evaluate(v => v.currentTime);
  await page.waitForFunction(({ v, time }) => v.isConnected && !v.paused && v.currentTime > time, { v: video, time });
  await dialog.locator(".bp-player .btn-outline").tap();
  await dialog.waitFor({ state: "hidden" });
  assert.ok(await video.evaluate(v => v.paused && !v.hasAttribute("src")));
  await page.fill("#composer-input", "Bonjour");
  assert.ok(await page.locator("#btn-send").isEnabled());
  assert.deepEqual(c.posts, []);
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("background recovery keeps the film playing until Back, then closes the sheet");
}

async function recoveryDuringContact(browser) {
  const c = await setup(browser, "fr", "off"), { page } = c;
  const dialog = page.locator("dialog.bp-sheet[open]");
  const posts = [];
  await page.context().route("**/api/contact", route => {
    if (route.request().method() === "GET") return route.fulfill({ json: { open: true } });
    posts.push(route.request().postDataJSON());
    return route.fulfill({ status: 429, json: { detail: { code: "rate_limited" } } });
  });
  const [tab] = await Promise.all([page.waitForEvent("popup"), dialog.locator(".bp-about").tap()]);
  const form = tab.locator("#contact [data-message-form]");
  const message = form.locator("textarea");
  const text = "Je souhaite découvrir Bird.";
  await message.fill(text);
  await page.bringToFront();
  await page.clock.install();
  await page.clock.fastForward(61000);
  c.status = "ready";
  const ready = page.waitForResponse("**/api/health");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await (await ready).finished();
  await page.locator("#model-status").waitFor({ state: "hidden" });
  await dialog.waitFor({ state: "hidden" });
  await tab.bringToFront();
  assert.equal(await message.inputValue(), text);
  assert.deepEqual(posts, []);
  await form.locator("button[type=submit]").click();
  await form.locator("[role=status]").filter({ hasText: /minute/ }).waitFor();
  assert.equal(await message.inputValue(), text);
  assert.deepEqual(posts, [{ message: text, email: "", name: "", website: "", lang: "fr" }]);
  await tab.close();
  assert.deepEqual(c.posts, []);
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("background recovery leaves the public site and its contact draft intact");
}

async function paused(browser, lang) {
  const c = await setup(browser, lang, "down"), { page } = c;
  const sheet = page.locator("dialog.bp-sheet[open]");
  const check = page.locator("#model-status [data-check-model]");
  await check.waitFor();
  assert.equal(await sheet.count(), 0);
  assert.ok((await page.locator("#model-status").innerText()).includes(
    lang === "fr" ? "Les modèles de Bird sont en pause" : "Bird’s models are paused"));
  await page.setInputFiles("#file-input", { name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("Budget 125") });
  await page.locator(".att-tray .att-card").first().waitFor();
  await page.fill("#composer-input", "Analyse");
  assert.equal(await page.isDisabled("#btn-send"), true);
  assert.match(await page.locator("#model-name").textContent(), /35B Fast/);
  await page.keyboard.press("Control+Enter");
  await page.locator("#composer-input").blur();
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".att-card")).display === "flex");
  await page.evaluate(() => document.fonts.ready);
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "draft-" + lang + ".png") });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  const n = c.probes;
  await check.evaluate(b => { b.click(); b.click(); });
  await page.waitForSelector("#model-status [data-check-model]:enabled");
  assert.match(await page.locator("#model-status").innerText(), /encore indisponible|still unavailable/i);
  assert.equal(await sheet.count(), 0, "rechecking the same outage must not reopen the sheet");
  assert.equal(c.probes, n + 1);
  assert.equal(await page.inputValue("#composer-input"), "Analyse");
  assert.equal(c.posts.length, 0);
  c.status = "ready";
  await check.click();
  await check.waitFor({ state: "hidden" });
  assert.equal(c.posts.length, 0, "checking never submits the draft");
  await page.click("#btn-send");
  await page.locator(".turn-bird").filter({ hasText: "RESULT" }).waitFor();
  assert.equal(c.posts.length, 1);
  assert.equal(c.posts[0].messages.at(-1).content, "Analyse");
  assert.equal(c.posts[0].attachments[0].content, "Budget 125");
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log(lang, "paused Fast, original draft and file, manual recovery OK");
}

async function coldOutage(browser, lang) {
  const c = await setup(browser, lang, "down"), {page} = c;
  const line = page.locator("#model-status [data-check-model]");
  await line.waitFor();
  const draft = "Planifier le trimestre";
  await page.fill("#composer-input", draft);
  assert.ok(await page.isDisabled("#btn-send"));
  const probes = c.probes;
  c.status = "ready";
  await line.waitFor({state:"hidden"});
  assert.equal(c.probes, probes + 1);
  assert.equal(await page.inputValue("#composer-input"), draft);
  assert.ok(await page.isEnabled("#btn-send"));
  assert.deepEqual(c.posts, []);
  assert.deepEqual(c.errors, []);
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"cold-"+lang+".png")});
  await page.close();
}

async function transientCatalogue(browser, lang) {
  const c = await setup(browser, lang, "probing", false, false, {pending:true}), {page} = c;
  const status = page.locator("#model-status"), sheet = page.locator("dialog.bp-sheet[open]");
  const draft = "Rédige le budget de mars";
  await page.fill("#composer-input", draft);
  await page.setInputFiles("#file-input", {name:"mars.txt",mimeType:"text/plain",buffer:Buffer.from("125")});
  await page.locator(".att-tray .att-card").first().waitFor();
  assert.ok(await page.isDisabled("#btn-send"));
  assert.doesNotMatch(await status.innerText(), /pause|éteints|environment/i);
  assert.equal(await status.locator("button").count(), 1, "only show the retry action while connecting");
  assert.equal(await page.locator("#md-button .md-pill-name").innerText(), "Bird");
  assert.equal(await sheet.count(),0);
  if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"selection-"+lang+".png")});
  c.failure = true;
  await page.waitForResponse(r => r.url().endsWith("/api/health") && r.status() === 503);
  c.failure = false;
  c.status = "down";
  await page.waitForResponse("**/api/health");
  assert.equal(await sheet.count(),0);
  c.status = "ready";
  c.pending = false;
  await status.waitFor({state:"hidden"});
  const refresh = async (event) => {
    const read = page.waitForResponse("**/api/health");
    await page.evaluate(name => (name === "online" ? window : document).dispatchEvent(new Event(name)), event);
    await (await read).finished();
  };
  c.status = "off";
  await refresh("visibilitychange");
  await status.waitFor();
  assert.equal(await sheet.count(),0,"even a real pause must not cover an existing draft");
  c.status = "ready";
  await refresh("online");
  await status.waitFor({state:"hidden"});
  assert.equal(await page.inputValue("#composer-input"),draft);
  assert.ok(await page.isEnabled("#btn-send"));
  assert.equal(c.posts.length,0);
  c.error="models_disabled";
  const check = page.waitForResponse("**/api/health");
  await page.click("#btn-send");
  await (await check).finished();
  assert.equal(c.posts.length,1);
  assert.equal(c.posts[0].attachments[0].content,"125");
  assert.equal(await sheet.count(),0,"a single 503 must not overwrite a ready catalogue");
  assert.ok(await status.isHidden());
  assert.deepEqual(c.errors,[]);
  await page.close();
  console.log("OK",lang,"cold catalogue, failed probe, recovery, draft, online and isolated 503");
}

async function pending(browser, cancel) {
  const c = await setup(browser, "fr", "ready"), { page } = c;
  await page.clock.install();
  c.error = "endpoint_down";
  await page.fill("#composer-input", "En attente");
  await page.click("#btn-send");
  await page.locator("[data-act=notify]").click();
  assert.equal(await page.locator("dialog.bp-sheet[open]").count(), 0, "a failed turn alone is inconclusive");
  const stop = page.locator("[data-act=stop-wait]");
  await stop.waitFor();
  let release;
  c.hold = new Promise(resolve => { release = resolve; });
  c.error = null;
  const poll = page.waitForRequest("**/api/health");
  await page.clock.fastForward(31000);
  await poll;
  if (cancel) await stop.click();
  const ready = page.waitForResponse("**/api/health");
  release();
  await (await ready).finished();
  if (cancel) {
    await page.locator("[data-act=notify]").waitFor();
    await page.clock.fastForward(31000);
    assert.equal(c.posts.length, 1, "late health after cancel must not submit or rearm");
  } else {
    await page.locator(".turn-bird").filter({ hasText: "RESULT" }).waitFor();
    assert.equal(c.posts.length, 2);
    assert.deepEqual(c.posts[0].messages, c.posts[1].messages);
  }
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("in-flight status check", cancel ? "cancelled safely" : "sent once");
}

async function lostPhoto(browser) {
  const c = await setup(browser, "en", "ready"), { page } = c;
  c.error = "endpoint_down";
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 512;
    canvas.getContext("2d").fillRect(5, 5, 160, 280);
    return canvas.toDataURL().split(",")[1];
  });
  await page.setInputFiles("#file-input", { name: "photo.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
  await page.locator(".att-tray .att-card").first().waitFor();
  await page.fill("#composer-input", "Edit this image");
  await page.click("#btn-send");
  const retry = page.locator(".notice [data-act=retry]").last();
  await retry.waitFor();
  await page.reload();
  await retry.click();
  assert.equal(await page.inputValue("#composer-input"), "Edit this image");
  await page.fill("#composer-input", "Another draft");
  await page.locator("[data-act=notify]").click();
  assert.equal(await page.locator("[data-act=stop-wait]").count(), 0);
  assert.equal(await page.inputValue("#composer-input"), "Another draft");
  assert.equal(c.posts.length, 1);
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("HTTP 503 with absent photo never silently turns into a text request");
}

async function streamRecovery(browser) {
  const c = await setup(browser, "en", "ready", false, true), { page } = c;
  const complete = 'data: {"type":"answer","content":"Café 🐦"}\r\n\r\ndata: {"type":"done"}';
  const partial = 'data: {"type":"delta","content":"Début"}\r\n\r\ndata: {"type":"do';
  const send = async (question, body) => {
    c.sse = () => body;
    await page.fill("#composer-input", question);
    await page.click("#btn-send");
  };
  await send("Say hello", complete);
  await page.locator(".turn-bird").filter({ hasText: "Café 🐦" }).waitFor();
  assert.equal(await page.locator(".turn-bird .notice").count(), 0);
  await send("Go on", partial);
  await page.locator(".turn-bird").filter({ hasText: "Début" }).locator("[data-act=continue]").waitFor();
  assert.equal(c.posts.length, 2);
  assert.equal(c.posts[1].messages.some(m => m.role === "assistant" && m.content === "Café 🐦"), true);

  // A server answer can arrive before its final marker. Keep the text but mark that history interrupted.
  await send("Explain", 'data: {"type":"answer","content":"Partie 2"}');
  await page.locator(".turn-bird").filter({ hasText: "Partie 2" }).locator(".notice").waitFor();
  await send("Finish", 'data: {"type":"answer","content":"Fin."}\r\n\r\ndata: {"type":"final"}');
  await page.locator(".turn-bird").filter({ hasText: "Fin." }).waitFor();
  assert.deepEqual(c.posts[3].messages.filter(m => m.interrupted).map(m => m.content), ["Début", "Partie 2"]);

  await page.click("#btn-model");
  await page.click("[data-act=arena]");
  await page.fill("#arena-q", "Compare");
  const arena = page.locator(".arena");
  const go = arena.locator(".arena-go");
  const live = arena.locator(".sr-only[aria-live]");
  c.sse = b => b.model === "bird-s-4b" ? partial : complete;
  await go.click();
  await arena.locator('.arena-col[data-status=done]').filter({ hasText: "Café 🐦" }).waitFor();
  const failed = arena.locator('.arena-col[data-status=error]');
  await failed.filter({ hasText: "Début" }).waitFor();
  assert.match(await failed.locator(".arena-notice").textContent(), /connection dropped/i);
  assert.match(await live.textContent(), /error/i);
  assert.equal(await arena.locator(".arena-badge").count(), 0);

  c.sse = () => complete;
  await go.click();
  await page.waitForFunction(() => document.querySelectorAll(".arena-col[data-status=done]").length === 2);
  assert.match(await live.textContent(), /both answers/i);
  c.sse = () => "";
  await go.click();
  await page.waitForFunction(() => document.querySelectorAll(".arena-col[data-status=error]").length === 2);
  assert.doesNotMatch(await live.textContent(), /both answers/i);
  assert.equal(c.posts.length, 10, "no unrequested retry");
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("chat and Arena distinguish complete trailing frames from interrupted and empty streams");
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const lang of ["fr", "en"]) await coldOutage(browser,lang);
    for (const lang of ["fr", "en"]) await transientCatalogue(browser,lang);
    await streamRecovery(browser);
    await firstVisit(browser);
    await popup(browser, "fr", "down");
    await popup(browser, "en", "off");
    await recoveryDuringFilm(browser);
    await recoveryDuringContact(browser);
    for (const lang of ["fr", "en"]) await paused(browser, lang);
    await pending(browser, true);
    await pending(browser, false);
    await lostPhoto(browser);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
