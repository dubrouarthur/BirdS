// Local demo, scripted chat, intercepted public reads. Never send a project URL to a live endpoint.
// TMPDIR=/dev/shm .venv/bin/python -IB scripts/serve.py --demo --port 9721
// TMPDIR=/dev/shm BROWSER_PATH=/usr/bin/chromium SHOTS=.. node tests/e2e/canvas_public_resources.spec.js
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { openReady } = require("./canvas-ui.js");

const url = new URL(process.env.BIRD_URL || "http://127.0.0.1:9721/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
const data = "https://geo.api.gouv.fr/communes/44109?fields=nom,population";
const photo = "https://upload.wikimedia.org/wikipedia/commons/7/71/ville.webp";
const aid = "ac123456789ab";
const text = `<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font:16px system-ui;margin:0;padding:24px;color:#112f40;background:#f1f8f6}
h1{font:600 1.8rem Georgia;margin:0 0 .4em}img{display:block;width:100%;height:130px;object-fit:cover;border-radius:8px;margin:16px 0}
output{font-weight:600}small{display:block;letter-spacing:.08em;margin-bottom:10px}
</style></head>
<body><small>LOIRE-ATLANTIQUE</small><h1>Escales sur la Loire</h1>
<img id="photo" alt="La Loire" src="${photo}">
<output id="town">…</output>
<script>
const town = document.querySelector("#town");
fetch("${data}").then(r => r.json()).then(row => {
  town.textContent = row.nom + " · " + row.population;
}).catch(() => { town.textContent = "Hors ligne"; });
</script></body></html>`;
const files = [{ name: "index.html", lang: "html", text }];
const doc = { kind: "code", title: "Escales sur la Loire", lang: "fr", v: 1, code: { files, entry: "index.html", lang: "html", text } };
const events = [
  { type: "canvas", aid, kind: "code", open: true, phase: "final", doc },
  { type: "answer", content: "Escales sur la Loire", canvas: { aid, version: 1 } },
  { type: "final" }, { type: "done" },
];

async function preview(page, town, hasImage) {
  // Snapshot refresh replaces the iframe asynchronously, even after the response
  // has arrived. Resolve the matching frame afresh while waiting for the update.
  const selector = "#canvas .cv-frame:not(.cv-loading):only-of-type";
  await page.frameLocator(selector).locator("#town").filter({ hasText: town }).waitFor();
  const iframe = page.locator(selector);
  const frame = await iframe.elementHandle().then(el => el.contentFrame());
  await frame.waitForFunction(() => {
    const photo = document.querySelector("#photo");
    return photo?.complete && photo.naturalWidth && document.querySelector("#town")?.textContent !== "…";
  });
  assert.equal(await frame.locator("#town").textContent(), town);
  const state = await frame.evaluate(() => {
    const img = document.querySelector("#photo");
    return { origin: self.origin, blob: img.src.startsWith("blob:"), width: img.naturalWidth,
      placeholder: img.dataset.birdPh === "1", transient: "__birdPublicData" in self };
  });
  assert.equal(state.origin, "null");
  assert.equal(state.transient, false);
  assert.equal(state.blob, hasImage);
  assert.equal(state.placeholder, !hasImage);
  if (hasImage) assert.equal(state.width, 320);
  return frame;
}

async function run(browser, width, lang, scheme) {
  const phone = width === 360;
  const en = lang === "en";
  const page = await browser.newPage({ viewport: { width, height: 900 }, locale: lang, colorScheme: scheme,
    hasTouch: phone, isMobile: phone });
  page.setDefaultTimeout(10000);
  const calls = [], leaks = [], errors = [];
  let allowed = null;
  let image;
  let population = 320000;
  const shots = process.env.SHOTS;
  const tag = [width, lang, scheme].join("-");
  const snapshot = async name => {
    if (!shots) return;
    fs.mkdirSync(shots, { recursive: true });
    await page.screenshot({ path: path.join(shots, `resources-${tag}-${name}.png`), animations: "disabled" });
  };
  const button = (label, address) => page.getByRole("button", { name: label + " " + address, exact: true });
  const click = async target => phone ? target.tap() : target.press("Enter");
  const load = en ? "Load" : "Charger";
  const refresh = en ? "Refresh" : "Actualiser";
  const remove = en ? "Remove" : "Retirer";
  const header = page.locator("#canvas .cv-resources summary");
  const count = async n => {
    assert.equal(await header.textContent(), (en ? "Public web" : "Web public") + " · " + n + "/2");
    assert.equal(await page.locator("#canvas .cv-resource-row").count(), 2);
    assert.ok(await page.evaluate(() => {
      const row = document.querySelector(".cv-resources");
      return document.documentElement.scrollWidth <= innerWidth + 1 && row.scrollWidth <= row.clientWidth + 1;
    }), "no horizontal overflow");
  };
  const request = async (label, address, status = 200) => {
    const before = calls.length;
    allowed = { url: address, kind: address === photo ? "image" : "json", status };
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url() === new URL("/api/canvas/resource", url).href, { timeout: 5000 }),
      click(button(label, address)),
    ]);
    assert.equal(response.status(), status);
    assert.equal(calls.length, before + 1);
    assert.equal(allowed, null);
  };
  try {
    page.on("pageerror", e => errors.push(e.message));
    await page.route(/^https?:/, async route => {
      const r = route.request();
      const loc = new URL(r.url());
      if (loc.origin !== url.origin) {
        leaks.push("external " + loc.host);
        return route.abort();
      }
      if (loc.pathname === "/api/canvas/resource") {
        const planned = allowed;
        allowed = null;
        const body = r.method() === "POST" ? r.postDataJSON() : null;
        calls.push(body);
        if (!planned || r.frame() !== page.mainFrame() || loc.search ||
            !body || body.url !== planned.url || body.kind !== planned.kind || Object.keys(body).length !== 2) {
          leaks.push("unexpected or untrusted resource request");
          return route.fulfill({ status: 403, json: {} });
        }
        if (planned.wait) await planned.wait;
        const json = body.kind === "json"
          ? { kind: "json", text: JSON.stringify({ nom: "Nantes", population, marker: "</script><b>fixture</b>" }) }
          : { kind: "image", src: image };
        return route.fulfill({ status: planned.status, json: planned.status === 200 ? json : {} });
      }
      if (!r.isNavigationRequest() && r.frame() !== page.mainFrame()) {
        leaks.push("frame " + loc.pathname);
        return route.abort();
      }
      if (loc.pathname === "/api/chat") {
        return route.fulfill({ contentType: "text/event-stream",
          body: events.map(e => "data: " + JSON.stringify(e) + "\n\n").join("") });
      }
      return route.continue();
    });
    await page.addInitScript(lang => {
      if (top === self && location.protocol === "http:") {
        localStorage.setItem("bird.prefs", JSON.stringify({ welcomed: true, lang }));
      }
    }, lang);
    await page.goto(url.href);
    await page.locator("#starters .starter").first().waitFor();
    image = await page.evaluate(() => {
      const c = document.createElement("canvas");
      c.width = 320;
      c.height = 144;
      const ctx = c.getContext("2d");
      for (const [y, color] of [[0, "#ffce92"], [76, "#264b59"], [88, "#367a8d"]]) {
        ctx.fillStyle = color;
        ctx.fillRect(0, y, 320, 144);
      }
      ctx.fillStyle = "#fff4cf";
      ctx.beginPath();
      ctx.arc(215, 54, 18, 0, Math.PI * 2);
      ctx.fill();
      return c.toDataURL("image/webp");
    });
    await page.fill("#composer-input", "Crée un mini-site sur la Loire.");
    await page.keyboard.press("Control+Enter");
    await page.locator('[data-act^="cv-open-"]').last().waitFor({ state: "attached" });
    if (phone) await openReady(page);
    const frame = await preview(page, "Hors ligne", false);
    await click(header);
    await button(load, data).waitFor();
    await count(0);
    await frame.evaluate(address => parent.postMessage({ bird: "resource", url: address }, "*"), data);
    await snapshot("offline");
    assert.deepEqual(calls, [], "opening the panel and preview scripts may not load resources");
    await request(load, data, 429);
    await page.getByText(en ? "Try again later." : "Réessayez un peu plus tard.", { exact: true }).waitFor();
    await count(0);
    await request(load, data);
    await button(refresh, data).waitFor();
    await preview(page, "Nantes · 320000", false);
    await count(1);
    await request(load, photo);
    await button(refresh, photo).waitFor();
    const loaded = await preview(page, "Nantes · 320000", true);
    await count(2);
    await snapshot("loaded");
    const panel = page.locator("#canvas .cv-resources");
    await panel.scrollIntoViewIfNeeded();
    if (phone) {
      assert.ok(await panel.locator("button").evaluateAll(buttons =>
        buttons.every(b => b.getBoundingClientRect().height >= 44)), "mobile hit targets");
      await snapshot("actions");
      assert.ok(await panel.locator(".cv-resource-row").evaluateAll(rows =>
        rows.every(row => {
          const buttons = Array.from(row.querySelectorAll("button"), b => b.getBoundingClientRect());
          return buttons.length === 2 && Math.abs(buttons[0].top - buttons[1].top) < 1;
        })), "keep refresh and remove on the same row on phones");
    }
    const checks = await loaded.evaluate(async address => {
      const denied = async (u, method) => {
        try { await fetch(u, { method }); return false; } catch { return true; }
      };
      return { read: (await (await fetch(new Request(address))).json()).nom,
        post: await denied(address, "POST"), other: await denied(address + "&other", "GET"),
        internal: await denied("/api/canvas/resource", "POST"), markup: !!document.querySelector("b") };
    }, data);
    assert.deepEqual(checks, { read: "Nantes", post: true, other: true, internal: true, markup: false });
    population = 321000;
    await request(refresh, data);
    await preview(page, "Nantes · 321000", true);
    await click(button(remove, data));
    await button(load, data).waitFor();
    await preview(page, "Hors ligne", true);
    await count(1);
    await click(button(remove, photo));
    await button(load, photo).waitFor();
    await preview(page, "Hors ligne", false);
    await count(0);
    assert.equal(calls.length, 4);

    // One saved response and one still in flight. Closing must revoke both.
    await request(load, data);
    await button(refresh, data).waitFor();
    await preview(page, "Nantes · 321000", false);
    await count(1);
    let release;
    const wait = new Promise(resolve => { release = resolve; });
    allowed = { url: photo, kind: "image", status: 200, wait };
    const endpoint = new URL("/api/canvas/resource", url).href;
    try {
      const [pending] = await Promise.all([
        page.waitForRequest(r => r.url() === endpoint),
        click(button(load, photo)),
      ]);
      await Promise.all([
        page.waitForEvent("requestfailed", r => r === pending),
        click(page.locator('#canvas [data-k="close"]')),
      ]);
      await page.locator("#canvas").waitFor({ state: "hidden" });
    } finally {
      release();
    }
    await click(page.locator(".turn-bird").last().locator('[data-act^="cv-open-"]').last());
    await page.locator("#canvas").waitFor();
    await preview(page, "Hors ligne", false);
    await count(0);
    assert.equal(calls.length, 6);
    assert.equal(allowed, null);
    assert.deepEqual(leaks, []);
    assert.deepEqual(errors, []);
    console.log("OK", tag, "6 authorized calls, no frame request, pending read aborted, offline after reopen");
  } catch (error) {
    await snapshot("failure").catch(() => {});
    console.error(tag, { calls, leaks, errors });
    throw error;
  } finally {
    await page.context().close();
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || undefined });
  try {
    await run(browser, 1280, "fr", "light");
    await run(browser, 360, "fr", "light");
    await run(browser, 1280, "en", "dark");
    await run(browser, 360, "en", "dark");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
