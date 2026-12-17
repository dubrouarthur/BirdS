// The console's « Incidents » tab (birds/web/admin/admin.js, docs/ADMIN.md), local and self-contained: every request
// is answered here (no server, no database, no mail). Checks: the tab's badge (open incidents, marked when one is
// severe), the cards in closed words, no excerpt in the page until « Afficher l'extrait » is pressed and confirmed,
// a review written with the console's header, the filters, no overflow at 360 px. Screenshots (look at them):
//   SHOTS=/tmp/shots node tests/e2e/admin_incidents.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");

const web = path.resolve(__dirname, "../../birds/web");
const PLACEHOLDER = "PLACEHOLDER-SEVERE-REQUEST"; // never a real request
const ids = {
  attack: "11111111-1111-4111-8111-111111111111",
  child: "22222222-2222-4222-8222-222222222222",
  weapons: "33333333-3333-4333-8333-333333333333",
  old: "44444444-4444-4444-8444-444444444444",
};

async function check(browser, lang, width) {
  const mobile = width < 720, fr = lang === "fr";
  const page = await browser.newPage({
    viewport: { width, height: 900 }, hasTouch: mobile, isMobile: mobile, colorScheme: fr ? "light" : "dark",
  });
  page.setDefaultTimeout(5800);
  await page.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l })), lang);
  const at = "2026-12-18T09:00:00Z";
  const rows = [
    { id: ids.child, category: "child_exploitation", severity: "grave", surface: "chat", mode: "server", detector: "model",
      user_id: "0a1b2c3d-1111-4222-8333-444455556666", has_excerpt: true, mailed_at: at },
    { id: ids.weapons, category: "severe_weapons", severity: "grave", surface: "api", mode: "server", detector: "net",
      api_key_id: "9f8e7d6c-1111-4222-8333-444455556666", has_excerpt: true },
    { id: ids.attack, category: "attack", severity: "notice", surface: "steer", mode: "server", detector: "model",
      has_visitor: true, hits: 3 },
    { id: ids.old, category: "attack", severity: "notice", surface: "ms365", mode: "server", detector: "model",
      user_id: "5a6b7c8d-1111-4222-8333-444455556666", status: "dismissed", reviewed_at: at },
  ].map((r) => ({ created_at: at, lang, hits: 1, has_visitor: false, has_excerpt: false, status: "open", reviewed_at: null,
    mailed_at: null, user_id: null, api_key_id: null, ...r }));
  const asked = [], writes = [], errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    const req = route.request(), url = new URL(req.url()), file = url.pathname;
    const open = rows.filter((r) => r.status === "open");
    if (file === "/admin") return route.fulfill({ path: path.join(web, "admin/index.html") });
    if (file.startsWith("/admin/assets/")) return route.fulfill({ path: path.join(web, "admin", path.basename(file)) });
    if (file === "/static/theme.js" || file.startsWith("/static/type/")) return route.fulfill({ path: path.join(web, file) });
    if (file === "/api/admin/session") return route.fulfill({ json: { signed_in: true } });
    if (file === "/api/admin/overview")
      return route.fulfill({ json: { counts: { incidents_open: open.length,
        incidents_open_grave: open.filter((r) => r.severity === "grave").length } } });
    if (file === "/api/admin/users") return route.fulfill({ json: { rows: [], total: 0, page: 1 } });
    if (file === "/api/admin/incidents") {
      asked.push(url.search);
      const status = url.searchParams.get("status");
      const subset = rows.filter((r) => status === "all" || r.status === status);
      return route.fulfill({ json: { available: true, rows: subset, total: subset.length, page: 1, size: 50,
        open: open.length, open_grave: open.filter((r) => r.severity === "grave").length, excerpts: true } });
    }
    const m = file.match(/^\/api\/admin\/incidents\/([\w-]+)\/(review|excerpt)$/);
    if (m && req.method() === "POST") {
      writes.push([m[1], m[2], req.postDataJSON(), req.headers()["x-bird-admin"]]);
      if (m[2] === "excerpt") return route.fulfill({ json: { ok: true, text: PLACEHOLDER } });
      const row = rows.find((r) => r.id === m[1]);
      row.status = req.postDataJSON().status;
      return route.fulfill({ json: { ok: true, status: row.status } });
    }
    if (req.method() !== "GET") errors.push(file);
    return route.abort();
  });
  const locate = (s) => page.locator(s);
  const press = async (s) => (mobile ? locate(s).tap() : locate(s).press("Enter"));
  const ready = async (s) => locate("#panel:not([aria-busy]) " + s).first().waitFor();
  const shot = async (name) => {
    if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, `${name}-${lang}-${width}.png`), fullPage: true });
  };

  await page.goto("http://127.0.0.1/admin");
  await locate("#tab-incidents .badge").waitFor();
  assert.equal(await locate("#tab-incidents .badge").innerText(), "3");
  assert.match(await locate("#tab-incidents .badge").getAttribute("class"), /badge-grave/);
  await press("#tab-incidents");
  await ready(`#inc-show-${ids.child}`);
  await page.evaluate(() => document.fonts.ready);
  assert.deepEqual(asked, ["?page=1&status=open"]);
  assert.equal(await locate(".inc").count(), 3);
  assert.equal(await locate(".inc.is-grave").count(), 2);
  const text = await locate("#panel").innerText();
  assert.ok(!text.includes(PLACEHOLDER), "no excerpt before an explicit click");
  assert.match(text, fr ? /Contenu sexuel impliquant un mineur/ : /Sexual content involving a minor/);
  assert.match(text, fr ? /3 fois en une heure/ : /3 times within an hour/);
  assert.match(text, fr ? /3 ouverts, dont 2 graves/ : /3 open, 2 of them severe/);
  assert.equal(await locate(`#inc-show-${ids.attack}`).count(), 0, "an attack keeps no excerpt");
  assert.ok(await locate("#panel").evaluate((p) => [p, ...p.querySelectorAll(".inc, .inc .btn")].every((el) =>
    el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth + 1)));
  await shot("incidents");

  // the excerpt: a confirmation first; Escape opens nothing
  await press(`#inc-show-${ids.child}`);
  await locate("dialog[open]").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(writes.length, 0);
  await press(`#inc-show-${ids.child}`);
  await locate("dialog[open]").waitFor();
  await shot("incidents-confirm");
  await press("dialog[open] .btn-danger, dialog[open] .btn-primary");
  await locate(".inc-excerpt").waitFor();
  assert.equal(await locate(".inc-excerpt").innerText(), PLACEHOLDER);
  assert.deepEqual(writes.at(-1), [ids.child, "excerpt", {}, "1"]);
  await locate(".inc-excerpt").scrollIntoViewIfNeeded();
  await shot("incidents-excerpt");

  // a review, with the console's header; the list follows its filter
  await press(`#inc-dismissed-${ids.attack}`);
  await locate(`#inc-dismissed-${ids.attack}`).waitFor({ state: "detached" });
  await ready(".inc");
  assert.deepEqual(writes.at(-1), [ids.attack, "review", { status: "dismissed" }, "1"]);
  assert.equal(await locate(".inc").count(), 2);
  assert.ok(!(await locate("#panel").innerText()).includes(PLACEHOLDER), "a new render hides the excerpt again");
  await press("#inc-filter-all");
  await ready('#inc-filter-all[aria-pressed="true"]');
  assert.equal(asked.at(-1), "?page=1&status=all");
  assert.equal(await locate(".inc").count(), 4);
  assert.equal(await locate(`#inc-open-${ids.old}`).count(), 1, "a closed incident can be reopened");
  assert.deepEqual(errors, []);
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [lang, width] of [["fr", 1280], ["fr", 360], ["en", 1280], ["en", 360]]) {
      await check(browser, lang, width);
      console.log(`ok ${lang} ${width}`);
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
