// Local and self-contained. No real admin session, external mail or database.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const web = path.resolve(__dirname, "../../birds/web");
const time = "2026-12-10T09:00:00Z";
const archive = "<strong>Un ancien message</strong>\nLigne 2";

async function check(browser, lang, width) {
  const mobile = width < 720, fr = lang === "fr";
  const page = await browser.newPage({
    viewport: { width, height: 860 }, hasTouch: mobile, isMobile: mobile, colorScheme: fr ? "light" : "dark",
  });
  page.setDefaultTimeout(5800);
  await page.addInitScript(lang => localStorage.setItem("bird.prefs", JSON.stringify({ lang })), lang);
  const rows = [
    { id: "ada", kind: "reminder", email: "ada@example.org", newsletter_at: time, contacted_at: null },
    { id: "zoe", kind: "reminder", email: "zoe@example.org", newsletter_at: null, contacted_at: time, read_at: time },
    { id: "old", name: "Marc", email: "marc@example.org", message: archive },
    { id: "new", kind: "message", message: "newsletter", email: null },
    { id: "long", kind: "reminder", email: "a".repeat(62) + "@example.org", newsletter_at: null },
    { id: "mia", kind: "message", email: "mia@example.org", newsletter_at: time, message: "Question pour Bird." },
  ].map(row => ({ lang, created_at: "2026-12-09", message: "Je souhaite être recontacté par e-mail au retour de Bird.", ...row }));
  const requests = [], writes = [], errors = [];
  let refuseWrite = false;
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    const unread = rows.filter(r => !r.read_at).length;
    if (file === "/admin") return route.fulfill({ path: path.join(web, "admin/index.html") });
    if (file.startsWith("/admin/assets/"))
      return route.fulfill({ path: path.join(web, "admin", path.basename(file)) });
    if (file === "/static/theme.js" || file.startsWith("/static/type/"))
      return route.fulfill({ path: path.join(web, file) });
    if (file === "/api/admin/session") return route.fulfill({ json: { signed_in: true } });
    if (file === "/api/admin/overview") return route.fulfill({ json: { counts: { messages_unread: unread } } });
    if (file === "/api/admin/users") return route.fulfill({ json: { rows: [], total: 0, page: 1 } });
    if (file === "/api/admin/messages") {
      requests.push(url.search);
      const kind = url.searchParams.get("kind"), n = Number(url.searchParams.get("page")), size = 3;
      const subset = rows.filter(r => kind === "all" || (kind === "newsletter" ? !!r.newsletter_at : (r.kind || "message") === kind));
      return route.fulfill({ json: {
        available: true, rows: subset.slice((n - 1) * size, n * size), total: subset.length, page: n, size, unread,
      } });
    }
    const match = file.match(/^\/api\/admin\/messages\/(\w+)\/(contacted|read|unsubscribe)$/);
    if (match && req.method() === "POST") {
      const [, id, action] = match, body = req.postDataJSON();
      writes.push([id, action, body, req.headers()["x-bird-admin"]]);
      if (refuseWrite) return route.fulfill({ status: 404, json: { detail: { code: "not_found" } } });
      const row = rows.find(r => r.id === id);
      if (action === "contacted") {
        row.contacted_at = body.contacted ? time : null;
        if (body.contacted) row.read_at = time;
      }
      if (action === "read") row.read_at = body.read ? time : null;
      if (action === "unsubscribe") row.newsletter_at = null;
      return route.fulfill({ json: { ok: true } });
    }
    if (req.method() !== "GET") errors.push(file);
    return route.abort();
  });
  const locate = selector => page.locator(selector);
  const press = async selector => mobile ? locate(selector).tap() : locate(selector).press("Enter");
  const ready = async selector => locate("#panel:not([aria-busy]) " + selector).waitFor();
  const shot = async name => {
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, name + "-" + lang + "-" + width + ".png") });
  };
  const filter = async kind => {
    await press("#msg-filter-" + kind);
    await ready("#msg-filter-" + kind + '[aria-pressed="true"]');
    assert.equal(requests.at(-1), "?page=1&kind=" + kind);
    assert.ok(await locate("#msg-filter-" + kind).evaluate(el => el === document.activeElement));
  };
  await page.goto("http://127.0.0.1/admin");
  await press("#tab-contact");
  await ready("#msg-follow-ada");
  await page.evaluate(() => document.fonts.ready);
  assert.deepEqual(requests, ["?page=1&kind=all"]);
  assert.equal(await locate("#req-messages").innerText(), fr ? "Contacts et prospects" : "Contacts and leads");
  assert.equal(await locate(".msg-text").textContent(), archive);
  assert.equal(await locate(".msg-text strong").count(), 0);
  assert.equal(await locate(".msg-scope").count(), 2);
  assert.equal(await locate(".msg-remove").count(), 1);
  assert.equal(await locate(".msg-pending").count(), 1);
  assert.match(await locate(".msg-scope").first().innerText(), fr ? /Contact et newsletter\s+Accord du 10 déc/ : /Contact and newsletter\s+Consent given on 10 Dec/);
  assert.equal(await locate(".msg-scope").last().innerText(), fr ? "Rappel uniquement" : "One-time reminder only");
  await shot("contacts");
  assert.deepEqual(writes, []);
  await press(".pager-btns button:last-child");
  await ready("#msg-follow-long");
  assert.equal(requests.at(-1), "?page=2&kind=all");
  assert.ok(await locate("#panel").evaluate(p => [p, ...p.querySelectorAll(".msg, .msg .btn")].every(el =>
    el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth)));
  await filter("message");
  const mia = ".msg:has(#msg-mark-mia)";
  assert.equal(await locate('[id^="msg-follow-"], .msg-pending, .msg-reminder').count(), 0);
  assert.equal(await locate(".msg-remove").count(), 1);
  assert.equal(await locate(".msg-actions a").count(), 2);
  assert.equal(await locate(mia + " .msg-text").textContent(), "Question pour Bird.");
  assert.match(await locate(mia + " .msg-scope").innerText(), fr ? /Accord du 10 déc/ : /Consent given on 10 Dec/);
  await locate(mia).scrollIntoViewIfNeeded();
  await shot("contact-with-newsletter");
  await press(mia + " .msg-remove");
  await locate("dialog[open]").waitFor();
  assert.match(await locate("dialog[open]").innerText(), fr ? /message restera/ : /message will remain/);
  await press("dialog[open] .btn-danger");
  await page.waitForFunction(() => document.activeElement?.id === "msg-mark-mia");
  assert.equal(await locate(mia + " .msg-text").textContent(), "Question pour Bird.");
  assert.equal(await locate(".msg-scope, .msg-remove").count(), 0);
  await press("#msg-mark-old");
  await ready(".msg:not(.is-unread) #msg-mark-old");
  await filter("reminder");
  assert.equal(await locate(".msg").count(), 3);
  const ada = ".msg:has(#msg-follow-ada)";
  refuseWrite = true;
  await press("#msg-follow-ada");
  await locate('#toast[data-kind="error"]').waitFor();
  assert.ok(await locate(ada + " .msg-pending").isVisible());
  refuseWrite = false;
  await press("#msg-follow-ada");
  await ready(ada + " .state-live");
  assert.equal(await locate(ada + " .msg-dot").count(), 0);
  await press("#msg-follow-ada");
  await ready(ada + " .msg-pending");
  await filter("newsletter");
  assert.equal(await locate(".msg").count(), 1);
  await press(".msg-remove");
  await locate("dialog[open]").waitFor();
  await shot("unsubscribe");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement?.classList.contains("msg-remove"));
  assert.equal(writes.length, 5);
  await press(".msg-remove");
  await press("dialog[open] .btn-danger");
  await ready(".empty");
  assert.ok(await locate("#msg-filter-newsletter").evaluate(el => el === document.activeElement));
  await filter("all");
  assert.equal(await locate(".msg-remove").count(), 0);
  assert.ok(await locate(ada + " .msg-pending").isVisible());
  assert.deepEqual(writes, [
    ["mia", "unsubscribe", {}, "1"],
    ["old", "read", { read: true }, "1"],
    ["ada", "contacted", { contacted: true }, "1"],
    ["ada", "contacted", { contacted: true }, "1"],
    ["ada", "contacted", { contacted: false }, "1"],
    ["ada", "unsubscribe", {}, "1"],
  ]);
  assert.deepEqual(errors, []);
  await page.close();
  console.log("OK", lang, width);
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    for (const [lang, width] of [["fr", 360], ["en", 1366], ["en", 320], ["fr", 1280]])
      await check(browser, lang, width);
  } finally { await browser.close(); }
})().catch(err => { console.error(err); process.exitCode = 1; });
