// Local demo server only. Model status and all chat turns are synthetic.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const path = require("node:path");
const base = process.env.BIRD_URL || "http://127.0.0.1:9471/";
const ok = [{ type: "answer", content: "RESULT", stop_reason: "answer", sources: [] }, { type: "done" }];

async function setup(browser, lang, status, first = false, dual = false) {
  const phone = lang === "fr";
  const page = await browser.newPage({
    reducedMotion: first ? "reduce" : "no-preference",
    viewport: first ? { width: 320, height: 568 } : phone ? { width: 360, height: 740 } : { width: 1280, height: 800 },
    isMobile: phone, hasTouch: phone, colorScheme: phone ? "dark" : "light",
  });
  page.setDefaultTimeout(7500);
  const ctx = { page, posts: [], errors: [], status, probes: 0, films: 0 };
  page.on("request", r => { if (r.url().endsWith(".mp4")) ctx.films++; });
  page.on("pageerror", e => ctx.errors.push(e.message));
  await page.addInitScript(prefs => localStorage.setItem("bird.prefs", JSON.stringify(prefs)), { lang, welcomed: !first });
  await page.route("**/api/health*", async route => {
    ctx.probes++;
    const r = await route.fetch();
    const h = await r.json();
    const hold = ctx.hold;
    if (hold) await hold;
    const ready = ctx.status === "ready";
    await route.fulfill({ response: r, json: {
      ...h, modes: { demo: true, server: true }, default_mode: "server", images_modes: { server: true },
      model_label: "Bird 35B Fast", model_state: ctx.status, model_choice: dual, models_off: ctx.status === "off",
      models_paused: ctx.status === "down" && !ctx.unplanned,
      models: [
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
  await page.waitForFunction(() => document.getElementById("btn-model").classList.contains("is-pending") === false);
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
  await dialog.locator(".bp-write").tap();
  await dialog.locator("#bp-msg").fill("Je voudrais découvrir Bird");
  await dialog.locator("#bp-email").fill("test@example.org");
  await dialog.locator(".bp-opt-in").waitFor();
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight));
  if (process.env.SHOTS) await page.screenshot({path: path.join(process.env.SHOTS, "form-320.png")});
  await dialog.locator(".bp-close").tap();
  await page.fill("#composer-input", "Brouillon");
  await page.locator("#model-status button:not([data-check-model])").first().click();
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
  const contact = dialog.getByRole("button", { name: lang === "fr" ? "Nous contacter" : "Contact us", exact: true });
  const academy = dialog.getByRole("link", { name: lang === "fr" ? "Visiter l’Académie" : "Visit the Academy" });
  const msg = dialog.locator("#bp-msg");
  const text = lang === "fr" ? "Pouvez-vous me rappeler ?\nMerci." : "I would like a demo.\nThanks.";
  const email = dialog.locator("#bp-email");
  const optIn = dialog.locator("input[name=newsletter]");
  const submit = dialog.locator("button[type=submit]");
  const play = dialog.locator(".bp-play");
  const requests = [];
  await page.route("**/api/contact", async route => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1) return route.fulfill({ status: 429, json: { detail: { code: "rate_limited" } } });
    if (requests.length === 2) return route.abort("internetdisconnected");
    return route.fulfill({ json: { ok: true } });
  });
  await dialog.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await play.locator("img").evaluate(img => img.decode());
  assert.equal(c.films, 0, "do not preload the video");
  assert.match(await title.innerText(), /préserver l’environnement|protect the environment/);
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
  const pathToAcademy = lang === "fr" ? "/academie" : "/en/academy";
  assert.equal(await academy.getAttribute("href"), pathToAcademy);
  const [academyTab] = await Promise.all([page.waitForEvent("popup"), academy.click()]);
  await academyTab.waitForLoadState("domcontentloaded");
  assert.equal(new URL(academyTab.url()).pathname, pathToAcademy);
  assert.equal(await academyTab.locator("html").getAttribute("lang"), lang);
  await academyTab.close();
  await page.bringToFront();
  assert.equal(c.films, 0);
  const openForm = async () => {
    if (lang === "fr") await contact.tap();
    else await contact.press("Enter");
    await msg.waitFor();
    assert.equal(await page.locator("dialog:modal").count(), 1);
    assert.equal(await dialog.getAttribute("aria-labelledby"), "bp-contact");
    assert.equal(await page.evaluate(() => document.activeElement.id), lang === "fr" ? "bp-contact" : "bp-msg");
    assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth), true);
    assert.ok(await msg.evaluate(el => el.labels.length > 0));
    assert.ok(await email.evaluate(el => el.labels.length > 0));
  };
  await openForm();
  await shot("form");
  assert.equal(await optIn.isChecked(), false);
  await msg.fill("Hello");
  await submit.click();
  assert.equal(await msg.getAttribute("aria-invalid"), "true");
  assert.equal(await page.evaluate(() => document.activeElement.id), "bp-msg");
  await msg.fill(text);
  assert.equal(await optIn.isVisible(), false);
  assert.equal(await optIn.isChecked(), false);
  await submit.click();
  assert.equal(await email.getAttribute("aria-invalid"), "true");
  assert.equal(requests.length, 0);
  await email.fill("a");
  await optIn.waitFor();
  await optIn.check();
  await email.fill("");
  await optIn.waitFor({state:"hidden"});
  assert.equal(await optIn.isChecked(), false);
  await email.fill("first@example.org");
  await optIn.check();
  await email.fill("test@example.org");
  await optIn.waitFor();
  assert.equal(await optIn.isChecked(), false, "consent does not follow a changed address");
  if (lang === "fr") await dialog.locator(".bp-opt-in").tap();
  await dialog.evaluate(el => Promise.all(el.getAnimations({subtree:true}).map(a => a.finished.catch(() => {}))));
  await shot("consent");
  await dialog.locator(".bp-back").click();
  assert.equal(await dialog.getAttribute("aria-labelledby"), "bp-title");
  assert.equal(await contact.evaluate(el => el === document.activeElement), true);
  assert.equal(requests.length, 0);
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
  await openForm();
  assert.equal(await msg.inputValue(), text);
  assert.equal(await email.inputValue(), "test@example.org");
  assert.equal(await optIn.isChecked(), lang === "fr");
  await submit.evaluate(b => { b.click(); b.click(); });
  await page.waitForSelector("#bp-error:not(:empty)");
  assert.match(await dialog.locator("#bp-error").innerText(), /minute/);
  assert.equal(await email.inputValue(), "test@example.org");
  assert.equal(requests.length, 1);
  await email.press("Enter");
  await dialog.locator("#bp-error").filter({ hasText: lang === "fr" ? /connexion/ : /connection/ }).waitFor();
  assert.equal(requests.length, 2);
  assert.equal(await email.inputValue(), "test@example.org");
  assert.equal(await optIn.isChecked(), lang === "fr");
  assert.ok(await email.isEditable() && await msg.isEditable() && await optIn.isEnabled() && await submit.isEnabled());
  assert.equal(await msg.inputValue(), text);
  await shot("offline");
  await submit.click();
  await dialog.locator(".bp-sent").waitFor();
  assert.equal(requests.length, 3);
  for (const body of requests)
    assert.deepEqual(body, { email: "test@example.org", message: text, lang, newsletter: lang === "fr" });
  assert.equal(await msg.count(), 0);
  await shot("sent");
  await dialog.locator(".bp-form .btn-outline").click();
  await openForm();
  assert.equal(await msg.inputValue(), "");
  assert.equal(await email.inputValue(), "");
  assert.equal(await optIn.isChecked(), false);
  await page.keyboard.press("Escape");
  c.status = "ready";
  await page.locator("#model-status [data-check-model]").click();
  await page.locator("#model-status").waitFor({ state: "hidden" });
  await page.fill("#composer-input", "Message à envoyer");
  assert.equal(c.posts.length, 0);
  c.error = "endpoint_down";
  c.unplanned = true;
  await page.click("#btn-send");
  await dialog.waitFor();
  assert.match(await title.innerText(), /momentanément indisponible|temporarily unavailable/);
  await openForm();
  assert.equal(await msg.inputValue(), "");
  assert.equal(await email.inputValue(), "");
  assert.equal(await optIn.isChecked(), false);
  await page.keyboard.press("Escape");
  assert.equal(c.posts.length, 1, "no automatic retries");
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log(lang, status, "contact, film, manual recovery and a new confirmed outage OK");
}

async function recoveryDuringFilm(browser) {
  const c = await setup(browser, "fr", "down"), { page } = c;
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
  const c = await setup(browser, "fr", "down"), { page } = c;
  const dialog = page.locator("dialog.bp-sheet[open]");
  await dialog.locator(".bp-write").click();
  await dialog.locator("#bp-msg").fill("Je souhaite découvrir Bird.");
  await page.clock.install();
  await page.clock.fastForward(61000);
  c.status = "ready";
  const ready = page.waitForResponse("**/api/health");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await (await ready).finished();
  await page.locator("#model-status").waitFor({ state: "hidden" });
  assert.equal(await dialog.locator("#bp-msg").inputValue(), "Je souhaite découvrir Bird.");
  await dialog.locator(".bp-back").click();
  await dialog.waitFor({ state: "hidden" });
  assert.deepEqual(c.posts, []);
  assert.deepEqual(c.errors, []);
  await page.close();
  console.log("background recovery preserves the contact draft until Back");
}

async function paused(browser, lang) {
  const c = await setup(browser, lang, "down"), { page } = c;
  const sheet = page.locator("dialog.bp-sheet[open]");
  await sheet.waitFor();
  await page.keyboard.press("Escape");
  await sheet.waitFor({ state: "hidden" });
  const check = page.locator("#model-status [data-check-model]");
  await check.waitFor();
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
