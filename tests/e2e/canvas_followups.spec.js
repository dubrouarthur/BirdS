// Follow-ups on the page open in the canvas (owner's report, 29/11/2026), on the demo server (no model): the page
// is made, then « ajoute une section sur pourquoi des velos cargos a paris » is a NEW VERSION of that page (v2, the
// section in the preview, the change strip, 2-3 next-step chips), never the Mode Agent or a new deliverable.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9261 &
//   BIRD_URL=http://127.0.0.1:9261/ SHOTS=/tmp/shots node tests/e2e/canvas_followups.spec.js [desktop|phone]
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9261/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.argv[2] || "";

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function idle(page) {
  await page.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    {
      timeout: 60000,
    },
  );
  await page.waitForSelector("#btn-send:not([hidden])", { timeout: 60000 });
}

// a phone: the sheet never opens by itself over the answer; its toast opens it
async function reopen(page) {
  if (!(await page.evaluate(() => matchMedia("(max-width: 1000px)").matches)))
    return;
  if (await page.locator("#canvas:not([hidden])").count()) return;
  const act = page.locator("#toasts .toast-action").last();
  if (await act.count()) await act.click();
}

async function say(page, text) {
  if (await page.evaluate(() => !!document.querySelector(".main")?.inert))
    await page.locator('#canvas [data-k="close"]').click();
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForTimeout(150);
  await idle(page);
}

async function shownFrame(page) {
  await page.waitForSelector("#canvas .cv-frame:not(.cv-loading)", {
    timeout: 10000,
  });
  const handles = await page.$$("#canvas .cv-frame:not(.cv-loading)");
  return handles.at(-1).contentFrame();
}

async function run(name, options, scheme) {
  const tag = `${name}-${scheme}`;
  console.log(tag);
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    ...options,
    locale: "fr-FR",
    colorScheme: scheme,
  });
  const page = await ctx.newPage();
  const errors = [];
  const external = [];
  page.on(
    "pageerror",
    (e) =>
      /\b(?:script\.js|index\.html@\d+):\d+/.test(e.stack || "") ||
      errors.push(String(e)),
  );
  page.on("response", (res) => {
    const u = res.request().url();
    if (!u.startsWith(URL) && !/^(blob|data|about):/.test(u)) external.push(u);
  });
  const bodies = [];
  page.on(
    "request",
    (r) =>
      r.url().endsWith("/api/chat") &&
      bodies.push(JSON.parse(r.postData() || "{}")),
  );
  await page.goto(URL);
  await page.locator("#welcome-start").click({ timeout: 8000 }).catch(() => {});
  await page.waitForSelector("#composer-input");

  // 1. the page (the request of turn 1, word for word)
  await say(
    page,
    "code un mini site web sur les velo cargo pour vendre des velo cargo a paris avec des images",
  );
  await reopen(page);
  await page.waitForSelector("#canvas:not([hidden])", { timeout: 15000 });
  await shownFrame(page);
  const title =
    (await page
      .locator("#canvas .cv-title, #canvas [data-k='title']")
      .first()
      .textContent()) || "";
  check(
    !/pour vendre/i.test(title),
    `the title is not the request's echo: « ${title.trim()} »`,
  );

  // 2. the follow-up of turn 5: a new version of THIS page, never the team
  await say(page, "ajoute une section sur pourquoi des velos cargos a paris");
  await reopen(page);
  const sent = bodies.at(-1) || {};
  check(
    sent.canvas?.doc?.kind === "code",
    "the open page travels with the follow-up",
  );
  check(
    (await page
      .locator(".agent-card, .agent-lanes, [data-agent-lane]")
      .count()) === 0,
    "no Mode Agent team",
  );
  const last = (await page.locator(".turn-bird").last().textContent()) || "";
  check(
    /Nouvelle version du code/.test(last),
    `a new version, said plainly: ${last.slice(0, 80)}`,
  );
  check(
    !/recherche approfondie|Ouvrir le rapport/i.test(last),
    "no deep research, no report",
  );
  const frame = await shownFrame(page);
  const h2 = await frame
    .locator("section.why h2")
    .textContent({ timeout: 5000 })
    .catch(() => "");
  check(
    /pourquoi des velos cargos a paris/i.test(h2 || ""),
    `the section is in the preview: ${h2}`,
  );
  const strip =
    (await page
      .locator("#canvas .cv-changes")
      .textContent()
      .catch(() => "")) || "";
  check(
    /v2/.test(strip) && /index\.html/.test(strip),
    `v2 changed index.html: ${strip.trim().slice(0, 60)}`,
  );
  const chips = await page.locator(".chips-row .mchip").allTextContents();
  check(
    chips.length >= 2 && chips.length <= 3,
    `2-3 next-step chips: ${chips.join(" | ")}`,
  );
  await frame.evaluate(() => document.querySelector("section.why")?.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(SHOTS, `followup-v2-${tag}.png`) });

  check(errors.length === 0, `no page error: ${errors.join(" / ")}`);
  check(external.length === 0, `no third-party request: ${external.join(" ")}`);
  await browser.close();
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  for (const scheme of ["light", "dark"]) {
    if (ONLY !== "phone")
      await run(
        "desktop-1440",
        { viewport: { width: 1440, height: 900 } },
        scheme,
      );
    if (ONLY !== "desktop")
      await run(
        "phone-360",
        { ...devices["Pixel 5"], viewport: { width: 360, height: 760 } },
        scheme,
      );
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
