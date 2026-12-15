// Real chat, catalogue and brief. No credentials. All account, OAuth, email and agenda replies are fixtures.
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const path = require("node:path");
const { chromium } = require("playwright");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9413");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));
const tz = "Europe/Paris";
const date = new Intl.DateTimeFormat("sv-SE", { timeZone: tz }).format(new Date());
const email = "brief@example.test";
const owner = createHash("sha256").update(email).digest("hex");
const mailTitle = "Prévision 87A · <em>Delta</em>";
const eventTitle = "Atelier 45Z · Paris";
const sender = "Camille Marchand";
const checkPublic = value => {
  for (const word of ["Prévision 87A", "Atelier 45Z", sender, "mail.google.com/mail/", "calendar.google.com/calendar/"])
    assert.ok(!value.includes(word), "personal data in public text, saved state or outbound request: " + word);
};

async function scenario(browser, mobile) {
  const lang = mobile ? "fr" : "en", width = mobile ? 360 : 1280;
  const context = await browser.newContext({ viewport: { width, height: 800 }, locale: lang, timezoneId: tz,
    isMobile: mobile, hasTouch: mobile, colorScheme: mobile ? "dark" : "light", serviceWorkers: "block" });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [], writes = [], prefs = [], requests = [];
  let available = false, chats = 0, outage = false, attempt = 0, statusError = false, calendarOnly = false;
  const health = { accounts: true, model_state: "ready", default_mode: "server", modes: { server: true }, limits: {} };
  const sources = { gmail: { connected: false, enabled: false }, calendar: { connected: true, enabled: true } };
  const card = { type: "brief", v: 1, date, day: "today", tz, at: "08:00",
    place: { name: "Lyon", cc: "FR", via: "words" },
    weather: { ok: true, now: 12, min: 5, max: 13, icon: "cloud", label: mobile ? "Nuageux" : "Cloudy" },
    calendar: { ok: true, workday: true }, news: { ok: true, items: [
      { title: "Lyon · nouvelles lignes", outlet: "Actualités", url: "https://example.test/lyon" }] } };

  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(lang => {
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, welcomed: true, theme: lang === "fr" ? "dark" : "light" }));
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async t => { window.copiedBrief = t; } } });
    Object.defineProperty(navigator, "share", { value: async data => { window.sharedBrief = data.text; } });
  }, lang);
  await context.route("**/*", route => {
    const r = route.request(), url = new URL(r.url()), p = url.pathname;
    const send = json => route.fulfill({ json });
    if (url.origin === "https://accounts.google.com" && p === "/o/oauth2/v2/auth")
      return route.fulfill({ contentType: "text/html", body: "<title>Simulated consent</title>" });
    if (url.origin !== root.origin) { errors.push(url.host); return route.abort(); }
    if (!p.startsWith("/api/")) return route.continue();
    if (r.method() !== "GET") writes.push([p, r.postData()]);
    if (p === "/api/auth/me")
      return send({ enabled: true, account: { email, tier: "premium" }, health });
    if (p === "/api/health") return send(health);
    if (p === "/api/connectors") return send({ storage: "account", connectors: [] });
    if (p === "/api/connectors/catalog") return route.continue();
    if (p.startsWith("/api/personal") && r.headers()["x-bird-personal"] !== owner)
      errors.push("Missing account check: " + p);
    if (p === "/api/personal") return statusError
      ? route.fulfill({ status: 503, json: { detail: { code: "unavailable" } } })
      : send({ available, sources: calendarOnly ? { calendar: sources.calendar } : sources });
    if (p === "/api/personal/authorize") {
      const request = r.postDataJSON();
      if (request.source !== "gmail" || request.lang !== lang) errors.push("Unexpected grant");
      return send({ url: "https://accounts.google.com/o/oauth2/v2/auth?state=fixture", flow: String(++attempt).repeat(32) });
    }
    if (p === "/api/personal/preferences") {
      const { source, enabled } = r.postDataJSON();
      prefs.push([source, enabled]);
      sources[source].enabled = enabled;
      return send({ ok: true });
    }
    if (p === "/api/personal/gmail" && r.method() === "DELETE") {
      sources.gmail = { connected: false, enabled: false };
      return send({ ok: true });
    }
    if (p === "/api/personal/brief") {
      requests.push(Object.fromEntries(url.searchParams));
      const out = {};
      if (sources.gmail.enabled) out.gmail = sources.gmail.expired ? { status: "expired" } : { status: "ok", more: false,
        items: [{ title: mailTitle, sender, at: date + "T06:25:00Z", url: "https://mail.google.com/mail/#inbox/abc123" }] };
      if (sources.calendar.enabled) out.calendar = outage ? { status: "unavailable" } : { status: "ok", more: false, items: [
        { title: eventTitle, all_day: false, start: date + "T10:00:00Z", end: date + "T11:00:00Z",
          url: "https://calendar.google.com/calendar/event?eid=abc123" }] };
      return send({ available, date, tz, sources: out });
    }
    if (p === "/api/chat") {
      const answer = ++chats === 1 ? { content: "", widgets: [card] } : { content: "OK" };
      const frames = [{ type: "answer", stop_reason: "answer", ...answer }, { type: "final" }, { type: "done" }];
      return route.fulfill({ contentType: "text/event-stream", body: frames.map(f => "data: " + JSON.stringify(f) + "\n\n").join("") });
    }
    if (p.startsWith("/api/personal/")) errors.push(p);
    return send({});
  });

  const activate = el => mobile ? el.tap() : el.press("Enter");
  const catalog = page.locator(".cn-catalog[open]"), gmail = catalog.locator('[data-personal="gmail"]');
  const action = id => catalog.locator('[data-act="personal-' + id + '"]');
  const shot = async name => {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    if (await catalog.isVisible()) assert.ok(await catalog.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, lang + "-" + name + ".png"), animations: "disabled" });
  };
  async function openCatalog() {
    if (mobile) await activate(page.locator("#btn-menu"));
    await activate(page.locator("#nav-connectors"));
    await catalog.getByRole("searchbox").waitFor();
  }
  async function closeCatalog() {
    if (mobile) await activate(catalog.locator(".cn-top button").last());
    else await page.keyboard.press("Escape");
    await catalog.waitFor({ state: "hidden" });
  }
  async function consent() {
    const pending = context.waitForEvent("request", r => new URL(r.url()).hostname === "accounts.google.com");
    await activate(action("connect"));
    await pending;
    await action("cancel").waitFor();
  }
  const notify = (number, source = "gmail", status = "connected") =>
    page.evaluate(({ flow, source, status }) => {
      const channel = new BroadcastChannel("bird.personal.oauth");
      channel.postMessage({ type: "bird:personal", source, status, flow });
      channel.close();
    }, { flow: String(number).repeat(32), source, status });
  async function send(text) {
    await page.fill("#composer-input", text);
    await activate(page.locator("#btn-send"));
  }
  async function checkHistory() {
    const history = await page.evaluate(async () => {
      const { state } = await import(new URL("core.js", document.querySelector('script[src*="/app.js"]').src));
      return JSON.stringify([state.conv, localStorage, sessionStorage]);
    });
    checkPublic(history);
    checkPublic(JSON.stringify(writes));
  }
  try {
    await page.goto(root.href, { waitUntil: "domcontentloaded" });
    await page.locator("#nav-account.is-member").waitFor({ state: "attached" });
    // Old saved settings, missing credentials or an error cannot advertise unavailable services.
    for (statusError of [false, true]) {
      await openCatalog();
      assert.ok(await catalog.locator(".cn-tile").count() > 0);
      assert.equal(await catalog.locator('[data-personal], option[value="@brief"]').count(), 0);
      const mine = catalog.locator(".cn-filters button").last();
      assert.match(await mine.innerText(), /\(0\)/);
      if (!statusError) await shot("unavailable");
      for (const q of ["Gmail", "Google Agenda", "Google Calendar"]) {
        await catalog.getByRole("searchbox").fill(q);
        assert.equal(await catalog.locator("[data-personal]").count(), 0);
      }
      await catalog.getByRole("searchbox").fill("");
      await activate(mine);
      assert.equal(await catalog.locator("[data-personal]").count(), 0);
      await closeCatalog();
    }

    statusError = false;
    available = true;
    calendarOnly = true;
    await openCatalog();
    await catalog.getByRole("combobox").selectOption("@brief");
    assert.equal(await gmail.count(), 0);
    assert.equal(await catalog.locator('[data-personal="calendar"]').count(), 1);
    await closeCatalog();
    calendarOnly = false;
    await openCatalog();
    await catalog.getByRole("combobox").selectOption("@brief");
    assert.equal(await catalog.locator("[data-personal]").count(), 2);
    await shot("sources");
    await catalog.getByRole("searchbox").fill("Gmail");
    assert.equal(await catalog.locator("[data-personal]").count(), 1);
    await activate(gmail);
    await consent();
    await activate(action("cancel"));
    assert.equal(await action("toggle").count(), 0);
    await consent();
    await notify(1, "", "denied");
    await notify(2, "", "expired");
    await catalog.locator(".cn-personal-status").filter({ hasText: /expir/i }).waitFor();
    await consent();
    sources.gmail = { connected: true, enabled: true };
    await notify(3);
    const toggled = enabled => catalog.locator('[data-act="personal-toggle"][aria-pressed="' + enabled + '"]');
    await toggled(true).waitFor();
    await shot("connected");
    await activate(toggled(true));
    await activate(toggled(false));
    await toggled(true).waitFor();
    assert.deepEqual(prefs, [["gmail", false], ["gmail", true]]);
    await closeCatalog();
    assert.equal(requests.length, 0, "Opening settings must not access the mailbox");

    await send(mobile ? "Mon brief du matin à Lyon" : "My morning brief in Lyon");
    const brief = page.locator("#conversation:not(.is-busy) .widget-brief");
    await brief.scrollIntoViewIfNeeded();
    const mail = brief.locator('[data-sec="personal-gmail"]');
    const event = brief.locator('[data-sec="personal-calendar"]');
    await mail.getByText(mailTitle).waitFor();
    await event.getByText(eventTitle).waitFor();
    assert.equal(await mail.locator("em").count(), 0, "Treat subject as plain text");
    assert.match(await mail.innerText(), /Camille Marchand/);
    assert.equal(await mail.locator('a[href^="https://mail.google.com/"]').count(), 1);
    assert.equal(await event.locator('a[href^="https://calendar.google.com/"]').count(), 1);
    assert.ok(requests.length && requests.every(q => q.date === date && q.tz === tz));
    await checkHistory();
    await shot("today");
    for (const [act, field] of [["copy", "copiedBrief"], ["share", "sharedBrief"]]) {
      await activate(brief.locator('[data-act="' + act + '"]'));
      const value = await page.evaluate(k => window[k], field);
      assert.match(value, /Lyon/);
      checkPublic(value);
    }
    const refresh = () => page.evaluate(() => {
      const channel = new BroadcastChannel("bird.personal.changes");
      channel.postMessage("refresh");
      channel.close();
    });
    outage = true;
    await refresh();
    const retry = event.locator('[data-act="brief-personal-retry"]');
    await retry.waitFor();
    await mail.getByText(mailTitle).waitFor();
    assert.ok(!(await brief.innerText()).includes("45Z"));
    outage = false;
    await activate(retry);
    await event.getByText(eventTitle).waitFor();
    sources.gmail.expired = true;
    await refresh();
    await mail.locator('[data-act="brief-personal-reconnect"]').waitFor();
    await event.getByText(eventTitle).waitFor();
    assert.ok(!(await brief.innerText()).includes("87A"));
    await shot("partial");
    await activate(mail.locator('[data-act="brief-personal-reconnect"]'));
    await activate(action("disconnect"));
    await activate(action("cancel"));
    assert.equal(sources.gmail.connected, true);
    await activate(action("disconnect"));
    await activate(action("confirm"));
    await action("connect").waitFor();
    assert.equal(sources.gmail.connected, false);
    await closeCatalog();
    await mail.waitFor({ state: "detached" });
    await event.getByText(eventTitle).waitFor();
    await send(mobile ? "Merci" : "Thank you");
    await page.locator("#conversation:not(.is-busy) .turn-bird .md p").filter({ hasText: "OK" }).waitFor();
    assert.equal(chats, 2);
    await checkHistory();
    assert.deepEqual(errors, []);
    console.log("OK", lang, width, "synthetic OAuth cancel and consent, toggles, private brief, copy/share, partial outage and disconnect");
  } finally { await context.close(); }
}

(async () => {
  const browser = await chromium.launch();
  try { for (const mobile of [true, false]) await scenario(browser, mobile); }
  finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
