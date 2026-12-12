// Free-licence pictures in the chat (backends.free_pictures, docs/CANVAS.md § 12), on the demo server with an
// answer recorded from free_pictures('Mont-Saint-Michel') (tests/fixtures/chat_free_pictures.json: real Openverse
// results, author, licence and source as served):
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9363 &
//   BIRD_URL=http://127.0.0.1:9363/ SHOTS=/tmp/shots [PHOTOS=<dir with p0.jpg, p1.jpg>] node tests/e2e/chat_free_pictures.spec.js
// /api/img is routed to local files (the recorded links are not signed by this server): PHOTOS, else a brand image.
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: the « Images sous licence libre » section and its note, each tile's whole credit visible (author, licence,
// bank: never cut by an ellipsis), the credit in the link's accessible name, a link to the source page; no
// third-party request, no CSP or script error, no horizontal scroll. Screenshots at 360 px and 1280 px, light and
// dark (look at them).
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9363/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const PHOTOS = process.env.PHOTOS || "";
fs.mkdirSync(OUT, { recursive: true });
const FIXTURE = JSON.parse(
  fs.readFileSync(
    path.join(__dirname, "..", "fixtures", "chat_free_pictures.json"),
    "utf8",
  ),
);
const FALLBACK = path.join(
  __dirname,
  "..",
  "..",
  "docs",
  "brand",
  "launch",
  "bird-lancement-post-linkedin-carre-1200x1200.png",
);
const CONFIGS = [
  {
    name: "m360-light",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "light",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "m360-dark",
    viewport: { width: 360, height: 780 },
    deviceScaleFactor: 2,
    colorScheme: "dark",
    isMobile: true,
    hasTouch: true,
  },
  {
    name: "desk-light",
    viewport: { width: 1280, height: 900 },
    colorScheme: "light",
  },
  {
    name: "desk-dark",
    viewport: { width: 1280, height: 900 },
    colorScheme: "dark",
  },
];

function seed(fixture) {
  const id = "freepicsconv1";
  const now = Date.now();
  const conv = {
    id,
    title: fixture.title,
    created: now - 60000,
    updated: now,
    turns: fixture.turns,
    attachments: [],
    canvas: { list: {}, active: null },
    lang: "fr",
  };
  localStorage.setItem(`bird.conv.${id}`, JSON.stringify(conv));
  localStorage.setItem(
    "bird.convs",
    JSON.stringify([
      {
        id,
        title: fixture.title,
        created: conv.created,
        updated: now,
        n: fixture.turns.length,
      },
    ]),
  );
  localStorage.setItem("bird.current", id);
  localStorage.setItem(
    "bird.prefs",
    JSON.stringify({
      lang: "fr",
      theme: "system",
      thinking: true,
      thinkingV: 2,
      mode: "",
      endpoint: "",
      token: "",
      model: "",
      access: "",
      welcomed: true,
    }),
  );
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];
  let checks = 0;
  const check = (ok, msg) => {
    checks += 1;
    if (!ok) problems.push(msg);
  };
  for (const cfg of CONFIGS) {
    const { name, ...opts } = cfg;
    const ctx = await browser.newContext({
      ...opts,
      locale: "fr-FR",
      timezoneId: "Europe/Paris",
    });
    const page = await ctx.newPage();
    await page.route("**/api/img?**", (route) => {
      const u =
        new globalThis.URL(route.request().url()).searchParams.get("u") || "";
      const file =
        PHOTOS && /^p\d$/.test(u) ? path.join(PHOTOS, `${u}.jpg`) : FALLBACK;
      route.fulfill({
        status: 200,
        contentType: file.endsWith(".png") ? "image/png" : "image/jpeg",
        body: fs.readFileSync(file),
      });
    });
    page.on("request", (r) => {
      const u = r.url();
      if (
        !u.startsWith("http://127.0.0.1") &&
        !u.startsWith("data:") &&
        !u.startsWith("blob:")
      )
        problems.push(`${name}: third-party request ${u}`);
    });
    page.on("console", (m) => {
      if (
        m.type() === "error" ||
        /Content Security Policy|Refused/.test(m.text())
      )
        problems.push(`${name}: console ${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) =>
      problems.push(`${name}: pageerror ${e.message}`),
    );
    await page.goto(URL, { waitUntil: "networkidle" });
    await page.evaluate(seed, FIXTURE);
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(1200);
    await page.evaluate(() => document.querySelector("dialog[open]")?.close());

    const sec = page.locator("section.web-images");
    check((await sec.count()) === 1, `${name}: no picture section`);
    if (!(await sec.count())) continue;
    check(
      /sous licence libre/i.test(await sec.locator("h3").innerText()),
      `${name}: not titled « Images libres de droits »`,
    );
    check(
      /licence/i.test(await sec.locator(".web-image-note").innerText()),
      `${name}: no free-licence note`,
    );
    const tiles = sec.locator("a.web-image");
    const n = await tiles.count();
    check(
      n === FIXTURE.turns[1].answer.web_images.length,
      `${name}: ${n} tiles`,
    );
    for (let i = 0; i < n; i++) {
      const want = FIXTURE.turns[1].answer.web_images[i];
      const tile = tiles.nth(i);
      // since 4a24b78 the credit sits under the picture's link, not in it (its licence is a link to the terms: no
      // link inside a link), so the tile's name is its title and source; the credit is read beside it
      const cred = tile.locator("xpath=..").locator(".web-image-credit");
      check(
        (await cred.innerText()) === want.credit,
        `${name}: tile ${i} credit « ${await cred.innerText()} »`,
      );
      // whole: its text fits its box (no ellipsis, no clip)
      const cut = await cred.evaluate(
        (el) =>
          el.scrollWidth > el.clientWidth + 1 ||
          el.scrollHeight > el.clientHeight + 1,
      );
      check(!cut, `${name}: tile ${i} credit cut`);
      const label = (await tile.getAttribute("aria-label")) || "";
      check(
        label.includes(want.title || "") && label.length > 0,
        `${name}: tile ${i} aria-label without its title: ${label}`,
      );
      const terms = await cred.locator("a").evaluateAll((as) => as.map((a) => [a.textContent, a.getAttribute("rel")]));
      check(
        terms.length === 0 || (terms[0][0] === want.licence && /license/.test(terms[0][1] || "")),
        `${name}: tile ${i} licence link ${JSON.stringify(terms)}`,
      );
      check(
        (await tile.getAttribute("href")) === want.page,
        `${name}: tile ${i} source link`,
      );
      const loaded = await tile
        .locator("img")
        .evaluate((im) => im.complete && im.naturalWidth > 0);
      check(loaded, `${name}: tile ${i} picture not loaded`);
      check(await tile.locator("img").evaluate((im) => getComputedStyle(im).objectFit === "contain"),
        `${name}: tile ${i} crops the picture`);
    }
    const hscroll = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    );
    check(!hscroll, `${name}: horizontal scroll`);
    await sec.scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    const bird = page.locator(".turn-bird").first();
    const box = await bird.boundingBox();
    const vp = page.viewportSize();
    await page.screenshot({
      path: path.join(OUT, `chat-free-pictures-${name}.png`),
      clip: {
        x: 0,
        y: Math.max(0, box.y - 12),
        width: vp.width,
        height: Math.min(vp.height - Math.max(0, box.y - 12), box.height + 24),
      },
    });
    const first = tiles.first();
    const url = await first.getAttribute("href");
    await first.locator("img").dispatchEvent("error");
    check(await first.locator(".web-image-missing").isVisible() && (await first.getAttribute("href")) === url,
      `${name}: no source after the preview expired`);
    check(await first.locator("xpath=..").locator(".web-image-credit").isVisible(), `${name}: credit lost`);
    await ctx.close();
  }
  await browser.close();
  console.log(`${checks} checks, ${problems.length} problems`);
  for (const p of problems) console.log("  -", p);
  process.exit(problems.length ? 1 : 0);
})();
