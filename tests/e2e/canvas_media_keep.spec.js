// A deck's pictures stay: after another deck is made (both number their pictures w1, w2…), after another
// conversation is opened and this one comes back, and after a reload. The photos are full size (over the old
// 90 000 base64 characters that localStorage could hold): they are kept in IndexedDB (canvas-media.js, keep.js).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9461 &
//   BIRD_URL=http://127.0.0.1:9461/ SHOTS=/tmp/shots node tests/e2e/canvas_media_keep.spec.js [phone|desktop] [light|dark]
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9461/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}
async function idle(page) {
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

/** A photo-sized JPEG (base64), mostly one colour: [r, g, b] is read back from the page to tell the decks apart. */
async function photo(page, rgb) {
  return page.evaluate(([r, g, b]) => {
    const c = document.createElement("canvas");
    c.width = 1280;
    c.height = 720;
    const x = c.getContext("2d");
    x.fillStyle = `rgb(${r},${g},${b})`;
    x.fillRect(0, 0, 1280, 720);
    for (let i = 0; i < 9000; i++) {
      // texture, so the file weighs what a real photo does
      x.fillStyle = `rgba(${(i * 37) % 255},${(i * 91) % 255},${(i * 53) % 255},0.10)`;
      x.fillRect((i * 131) % 1280, (i * 71) % 720, 24, 24);
    }
    return c.toDataURL("image/jpeg", 0.9).split(",")[1];
  }, rgb);
}

/** The dominant colour of the cover picture shown in the canvas. */
const coverColour = (page) =>
  page.evaluate(async () => {
    const img = document.querySelector("#canvas .cv-slide")?.querySelector("img"); // the cover is the first slide
    if (!img) return null;
    await img.decode().catch(() => {});
    const c = document.createElement("canvas");
    c.width = c.height = 8;
    const x = c.getContext("2d");
    x.drawImage(img, 0, 0, 8, 8);
    const d = x.getImageData(0, 0, 8, 8).data;
    let r = 0,
      g = 0,
      b = 0;
    for (let i = 0; i < d.length; i += 4) {
      r += d[i];
      g += d[i + 1];
      b += d[i + 2];
    }
    return r > b && r > g ? "red" : b > r && b > g ? "blue" : "other";
  });

const shownPictures = (page) =>
  page
    .locator("#canvas .cv-slide img")
    .evaluateAll(
      (els) => els.filter((e) => e.naturalWidth > 0 || e.src).length,
    );

async function makeDeck(page, narrow) {
  await page.fill(
    "#composer-input",
    "Fais une présentation : galerie des mises en page",
  );
  await page.keyboard.press("Enter");
  await idle(page);
  if (await page.locator("#canvas").isHidden())
    await page.locator(".cv-card .cv-card-open").last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide", {
    timeout: 20000,
  });
  // attached, not visible: on a phone the status row is hidden, and the cover tools sit behind ⋯
  await page.waitForSelector("#canvas .cv-status:not(.is-writing)", { state: "attached", timeout: 60000 });
  await page.waitForTimeout(300);
  await page.locator('#canvas [data-k="cover-again"]').first().evaluate((el) => el.click());
  await page.waitForFunction(
    () =>
      /Photo test/.test(
        document.querySelector("#canvas .cv-slide")?.textContent || "",
      ),
    null,
    { timeout: 8000 },
  );
  void narrow;
}

async function openDeck(page) {
  if (await page.locator("#canvas").isHidden())
    await page.locator(".cv-card .cv-card-open").last().click();
  await page.waitForSelector("#canvas:not([hidden]) .cv-slide", {
    timeout: 20000,
  });
  // the chat card opens the version its turn made: the cover photo was chosen after, in the latest one
  const latest = page.locator("#canvas button", { hasText: "Revenir à la dernière" });
  if (await latest.count()) await latest.first().click();
  await page
    .waitForFunction(
      () => /Photo test/.test(document.querySelector("#canvas .cv-slide")?.textContent || "") && !!document.querySelector("#canvas .cv-slide img"),
      null,
      { timeout: 8000 },
    )
    .catch(() => {});
}

async function run(name, options, scheme) {
  console.log(`${name} ${scheme}`);
  const narrow = name === "phone";
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    deviceScaleFactor: 1,
    locale: "fr-FR",
    colorScheme: scheme,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  await page.goto(URL);
  await page
    .locator("#welcome-start")
    .click({ timeout: 8000 })
    .catch(() => {});
  const photos = {
    red: await photo(page, [200, 40, 40]),
    blue: await photo(page, [40, 60, 210]),
  };
  check(
    photos.red.length > 90000,
    `the test photo is photo-sized (${photos.red.length} base64 characters > 90 000)`,
  );
  let colour = "red";
  await page.route("**/api/canvas/image", async (route) => {
    const body = JSON.parse(route.request().postData() || "{}");
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        media: {
          id: body.mid || "w1",
          kind: "web",
          data: photos[colour],
          fmt: "jpeg",
          w: 1280,
          h: 720,
          alt: "Photo test",
          credit: `Photo test ${colour} — CC BY 4.0 — Wikimedia Commons`,
          licence: "CC BY 4.0",
          source: `https://commons.wikimedia.org/wiki/File:Test_${colour}.jpg`,
        },
      }),
    });
  });
  const tag = `${name}-${scheme}`;
  const closeSheet = async () => {
    if (!(await page.locator("#canvas").isHidden()))
      await page.locator('#canvas [data-k="close"]').first().click();
  };
  // the sidebar may be folded (canvas open, phone): its buttons are pressed where they are
  const newConversation = async () => {
    await closeSheet();
    await page.locator("#btn-new").evaluate((el) => el.click());
  };
  const openConversation = async (i) => {
    await closeSheet();
    await page.locator(".conv-open").nth(i).evaluate((el) => el.click());
    await page.waitForTimeout(300);
  };

  // deck A (red cover), then deck B in another conversation (blue cover): same picture ids, two deliverables
  await makeDeck(page, narrow);
  const total = await shownPictures(page);
  check(total >= 4, `deck A shows ${total} pictures`);
  check(
    (await coverColour(page)) === "red",
    "deck A's cover is its own photo (red)",
  );
  await newConversation();
  colour = "blue";
  await makeDeck(page, narrow);
  check(
    (await coverColour(page)) === "blue",
    "deck B's cover is its own photo (blue)",
  );

  // back on the first conversation: deck A still has its own cover, and every picture
  await closeSheet();
  await page.locator(".conv:not(.is-current) .conv-open").first().evaluate((el) => el.click());
  await page.waitForTimeout(300);
  await openDeck(page);
  check(
    (await coverColour(page)) === "red",
    "back on conversation A: the cover is still deck A's photo",
  );
  check(
    (await shownPictures(page)) === total,
    `back on conversation A: ${total} pictures shown`,
  );

  // a reload: the pictures come back from this browser's storage, with credit, licence and source
  await closeSheet();
  await page.reload({ waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await openConversation(0);
  await page
    .waitForFunction(() => !!document.querySelector(".cv-card .cv-dthumb img"), null, { timeout: 8000 })
    .catch(() => {});
  check(
    (await page.locator(".cv-card .cv-dthumb img").count()) >= 1,
    "after a reload: the chat card shows the cover photo",
  );
  await page.screenshot({ path: path.join(SHOTS, `media-keep-${tag}-chat.png`) });
  await openDeck(page);
  const first = await coverColour(page);
  check(
    first === "red" || first === "blue",
    `after a reload: the deck's own cover photo is back (${first}; full size, from IndexedDB)`,
  );
  check((await shownPictures(page)) === total, `after a reload: ${total} pictures shown`);
  const credit = await page.locator("#canvas .cv-slide").first().textContent();
  check(
    new RegExp(`Photo test ${first} — CC BY 4\\.0 — Wikimedia Commons`).test(credit),
    "after a reload: author, licence and bank are shown",
  );
  await page.screenshot({ path: path.join(SHOTS, `media-keep-${tag}-deck.png`) });
  await closeSheet();
  await page.locator(".conv:not(.is-current) .conv-open").first().evaluate((el) => el.click());
  await page.waitForTimeout(300);
  await openDeck(page);
  const second = await coverColour(page);
  check(
    second === (first === "red" ? "blue" : "red"),
    `after a reload: the other deck has its own cover photo too (${second})`,
  );

  check(
    errors.length === 0,
    `no page error${errors.length ? `: ${errors.join(" | ")}` : ""}`,
  );
  check(
    external.length === 0,
    `no third-party request${external.length ? `: ${external.join(" ")}` : ""}`,
  );
  await browser.close();
}

(async () => {
  const which = process.argv[2] || "desktop";
  const scheme = process.argv[3] || "light";
  const opts =
    which === "phone"
      ? { ...devices["Pixel 5"], viewport: { width: 360, height: 780 } }
      : { viewport: { width: 1280, height: 860 } };
  await run(which, opts, scheme);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
