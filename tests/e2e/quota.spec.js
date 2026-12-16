// The daily quota of visitors without an account, end to end (docs/QUOTAS.md), against the real server path:
// tests/fixtures/quota_server.py is the real app with a stable signing key, a scripted model and 0.06 credit a day
// (each scripted turn is measured at 0.01 credit; the line starts under a fifth left), 1 Mode Agent mission.
//   node tests/e2e/quota.spec.js                 (starts and stops the server itself; port 9463, or QUOTA_PORT)
//   SHOTS=/tmp/shots ONLY=desk-light node tests/e2e/quota.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px and 1280 px, light and dark, French and English:
//   - far from the limit: nothing (the usual note under the message box, no card);
//   - close: the discreet line « Encore 16 % de vos crédits du jour. », read out once (aria-live); never a number
//     of messages;
//   - at the limit: the calm card (role=status), when Bird online returns, « Passer sur Bird local · bêta »; a
//     typed message is not sent and stays in the box; no countdown, no automatic resend;
//   - the next day (the server's clock moved): the card leaves, « Vos crédits sont de retour. », the message goes;
//   - a refusal the page did not expect (the last message used elsewhere): the message returns to the box;
//   - cookies blocked: every turn goes, nothing shown (the first stage alone cannot count: accepted, documented);
//   - a turn that fails on the server is refunded; the Mode Agent cap offers « Envoyer en mode simple ».
// No CSP or script error, no third party, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const PY = process.env.PYTHON || path.join(ROOT, ".venv", "bin", "python");
const PORT = Number(process.env.QUOTA_PORT || 9463);
const URL = `http://127.0.0.1:${PORT}/`;
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
const ONLY = process.env.ONLY || "";
fs.mkdirSync(OUT, { recursive: true });

const CONFIGS = [
  { name: "m360-light", lang: "fr", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "light", isMobile: true, hasTouch: true },
  { name: "m360-dark", lang: "en", viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true },
  { name: "desk-light", lang: "en", viewport: { width: 1280, height: 900 }, colorScheme: "light" },
  { name: "desk-dark", lang: "fr", viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
].filter((c) => !ONLY || c.name === ONLY);

const TEXT = {
  fr: {
    caution: /Bird (montre|cite) ses sources/, // the phone shows the short line (composer.caution.short)
    dock: /^Bird en ligne revient (à minuit|à \d{1,2}\sh(\s\d\d)?)\.$/,
    near: "Encore 16 % de vos crédits du jour.",
    title: "C'est tout pour aujourd'hui en ligne",
    body: /Vous avez utilisé vos crédits du jour sans compte\. Ils reviennent à (minuit|\d{1,2}\sh(\s\d\d)?)\./,
    kept: "Votre message reste dans la zone de saisie.",
    local: "Passer sur Bird local · bêta",
    back: "Vos crédits sont de retour.",
    agent: "Le Mode Agent a rempli ses missions du jour",
    simple: "Envoyer en mode simple",
  },
  en: {
    caution: /Bird (shows|cites) its sources/,
    dock: /^Bird online comes back (at midnight|at \d\d:\d\d)\.$/,
    near: "16% of today's credits left.",
    title: "That's all for today online",
    body: /You have used today's credits without an account\. They come back at (midnight|\d\d:\d\d)\./,
    kept: "Your message stays in the box.",
    local: "Switch to Bird local · beta",
    back: "Your credits are back.",
    agent: "Agent Mode has done its missions for today",
    simple: "Send in simple mode",
  },
};

let failures = 0;
const check = (cond, what) => {
  if (!cond) {
    failures += 1;
    console.error(`  FAILED  ${what}`);
  } else console.log(`  ok  ${what}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const post = (p, body) =>
  new Promise((resolve, reject) => {
    const data = JSON.stringify(body);
    const req = http.request(URL + p, { method: "POST", headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) } }, (res) => {
      res.resume();
      res.on("end", resolve);
    });
    req.on("error", reject);
    req.end(data);
  });
const up = () =>
  new Promise((resolve) => {
    http.get(URL + "api/health", (res) => (res.resume(), resolve(res.statusCode === 200))).on("error", () => resolve(false));
  });

async function open(browser, cfg, { agent = "auto" } = {}) {
  const { name, lang, ...options } = cfg;
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const seen = { chats: 0, errors: [], third: [] };
  page.on("console", (m) => m.type() === "error" && !/status of (429|4\d\d)/.test(m.text()) && seen.errors.push(m.text()));
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => {
    if (r.url().includes("/api/chat")) seen.chats += 1;
    if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url()) && !r.url().startsWith("http://127.0.0.1:8765")) seen.third.push(r.url());
  });
  await page.addInitScript(
    ([l, a]) => {
      localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true }));
      localStorage.setItem("bird.agent.v", "2");
      localStorage.setItem("bird.agent", a);
    },
    [lang, agent],
  );
  await page.goto(URL);
  await page.waitForSelector("#composer-input");
  await page.waitForFunction(() => !!document.querySelector(".dock-note")?.textContent.trim());
  return { context, page, seen, T: TEXT[lang], name };
}

/** Type and send; resolves once the turn is over (the send button is back). */
async function say(page, text) {
  const before = await page.locator(".turn-user").count();
  await page.fill("#composer-input", text);
  await page.click("#btn-send");
  // the message became a turn, or was refused (the limit card, the message back in the box): never two in flight
  await page.waitForFunction(
    (n) => document.querySelectorAll(".turn-user").length > n || document.getElementById("quota-card")?.hidden === false,
    before,
    { timeout: 15000 },
  );
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden, null, { timeout: 15000 });
  await sleep(150);
}
const note = (page) => page.locator(".dock-note").innerText();
const cardShown = (page) => page.evaluate(() => !!document.getElementById("quota-card") && !document.getElementById("quota-card").hidden);
const left = (page) => page.evaluate(() => fetch("/api/health", { cache: "no-store" }).then((r) => r.json()).then((h) => h.quota));
const noScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
const live = (page) => page.evaluate(() => document.getElementById("live").textContent);
const shot = (page, file) => page.screenshot({ path: path.join(OUT, file) });

async function journey(browser, cfg) {
  const { context, page, seen, T, name } = await open(browser, cfg);
  console.log(`\n[${name}] approach, limit, next day`);
  // --- far from the limit: nothing
  check(T.caution.test(await note(page)) && !(await cardShown(page)), "before any message: the usual note, no card");
  for (const i of [1, 2, 3]) await say(page, `Message ${i}`);
  check(T.caution.test(await note(page)) && !(await cardShown(page)), "half of the day's credits left: still nothing (far from the limit)");
  await shot(page, `quota-far-${name}.png`);
  await say(page, "Message 4");
  check(T.caution.test(await note(page)), "a third left: still nothing");
  // --- close to the limit: the discreet line, in credits
  await say(page, "Message 5");
  check((await note(page)) === T.near, `a sixth left: « ${T.near} »`);
  check(!/messages?\b/i.test(await note(page)), "never a number of messages");
  await sleep(400);
  check((await live(page)).includes(T.near), "the line is read out (aria-live)");
  check(await page.evaluate(() => getComputedStyle(document.querySelector(".dock-note")).display !== "none"), "the line is visible");
  await shot(page, `quota-approach-${name}.png`);
  await page.fill("#composer-input", "en train d'écrire");
  await sleep(300);
  check((await note(page)) === T.near, "typing does not change the line");
  await page.fill("#composer-input", "");
  // --- the limit: the calm card
  await say(page, "Message 6");
  check(await cardShown(page), "the day's credits are used up: the card is shown");
  const card = page.locator("#quota-card");
  check((await card.getAttribute("role")) === "status" && (await card.getAttribute("data-error")) === "quota_reached", "the card is a status region, code quota_reached");
  const words = await card.innerText();
  check(words.includes(T.title) && T.body.test(words), "what happens and when Bird online returns");
  check(/crédits|credits/.test(words) && !/\d+ messages?\b/i.test(words), "the limit is said in credits, never as a number of messages");
  check(!/\d+ s\b|Réessayer|Retry/.test(words), "no countdown, no retry button");
  check((await card.locator('[data-act="use-local"]').innerText()).trim() === T.local, `« ${T.local} » is offered`);
  check(!/comptes arrivent|accounts arrive|prévenir|notify/i.test(words), "no « Me prévenir » while nothing real stands behind it");
  // the card says when Bird online returns: the line under the box never says it twice (audit 03/12/2026)
  check(T.caution.test(await note(page)) && !/revient|comes back/.test(await note(page)), `the dock keeps its usual note, the time said once: « ${await note(page)} »`);
  check(await card.evaluate((el) => el.previousElementSibling?.id === "conversation" && !document.getElementById("dock").contains(el)), "the card sits in the conversation, after the last answer, never in the dock");
  check(T.dock.test(await page.getAttribute("#btn-send", "title")), "Send says when Bird online returns (its tooltip)");
  await page.fill("#composer-input", "x");
  check((await page.getAttribute("#btn-send", "aria-disabled")) === "true" && /revient|comes back/.test(await page.getAttribute("#btn-send", "aria-label")), "with a message typed, Send is held (aria-disabled), its label says when");
  await page.fill("#composer-input", "");
  // the last answer stays readable above the dock: its bottom is not covered by the dock (360 px: it was, by ~30 %)
  await page.evaluate(() => document.getElementById("scroll").scrollTo(0, 1e9));
  await sleep(300);
  const covered = await page.evaluate(() => {
    const turns = [...document.querySelectorAll("#conversation > *")];
    const last = turns[turns.length - 1].getBoundingClientRect();
    return last.bottom - document.getElementById("dock").getBoundingClientRect().top;
  });
  check(covered <= 0, `the last answer is clear of the dock (${Math.round(covered)} px)`);
  const dockH = await page.evaluate(() => document.getElementById("dock").getBoundingClientRect().height);
  check(dockH < 0.3 * cfg.viewport.height, `the dock stays small at the limit (${Math.round(dockH)} px)`);
  await shot(page, `quota-limit-${name}.png`);
  // a typed message is not sent and stays in the box
  const before = seen.chats;
  await page.fill("#composer-input", "Mon message important");
  await page.click("#btn-send", { force: true }); // aria-disabled: still pressable, it shows the card again
  await sleep(1500);
  check(seen.chats === before, "at the limit, Send makes no request (and nothing is retried on its own)");
  check((await page.inputValue("#composer-input")) === "Mon message important", "the message stays in the box");
  check((await note(page)) === T.kept && !/revient|comes back/.test(await note(page)), `« ${T.kept} » in the dock line, the time said once (in the card)`);
  check((await live(page)).includes(T.title), "pressing Send reads the card out again");
  check(await noScroll(page), "no horizontal scroll");
  await shot(page, `quota-limit-kept-${name}.png`);
  await page.reload();
  await page.waitForFunction(() => !!document.getElementById("quota-card") && !document.getElementById("quota-card").hidden);
  check(true, "after a reload the card is back (the cookie holds the count)");
  await page.fill("#composer-input", "Mon message important");
  // --- the next day
  await post("__test/clock", { add: 86400 });
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.waitForFunction(() => document.getElementById("quota-card").hidden, null, { timeout: 8000 });
  check(true, "the next day: the card leaves when the tab comes back in front");
  await sleep(400);
  check((await live(page)).includes(T.back), `« ${T.back} » is read out`);
  check((await page.inputValue("#composer-input")) === "Mon message important", "the message kept overnight is still there");
  await page.click("#btn-send");
  await page.waitForFunction(() => !document.getElementById("btn-send").hidden);
  check((await left(page)).credits.remaining === 50000 && T.caution.test(await note(page)), "it goes, and the day starts again with its 0.06 credit");
  await shot(page, `quota-next-day-${name}.png`);
  await post("__test/clock", { reset: true });
  check(seen.errors.length === 0, `no script or CSP error ${seen.errors.join(" | ")}`);
  check(seen.third.length === 0, `no third party ${seen.third.join(" ")}`);
  await context.close();
}

async function surprises(browser, cfg) {
  console.log(`\n[${cfg.name}] refusal by surprise, cookies blocked, refund, Mode Agent`);
  // --- the last message was used elsewhere (another tab): the 429 puts the message back in the box
  let s = await open(browser, cfg);
  for (const i of [1, 2, 3, 4, 5]) await say(s.page, `Message ${i}`);
  await s.context.request.post(URL + "api/chat", { data: { messages: [{ role: "user", content: "ailleurs" }] } });
  const turns = await s.page.locator("[data-turn]").count();
  const chats = s.seen.chats;
  await say(s.page, "Le message de trop");
  check(await cardShown(s.page), "a refusal the page did not expect: the card");
  check((await s.page.inputValue("#composer-input")) === "Le message de trop", "the refused message returns to the box");
  check((await s.page.locator("[data-turn]").count()) === turns, "no failed turn is left in the conversation");
  await sleep(1500);
  check(s.seen.chats === chats + 1, "one request, no automatic resend");
  check(!(await s.page.locator("[data-until]").count()), "no countdown");
  await shot(s.page, `quota-refused-${cfg.name}.png`);
  // --- the page believes the limit is reached, the server does not (a state of another day, a wrong clock):
  // pressing Send asks the server again, the card leaves and the message, still in the box, can go
  await s.context.clearCookies();
  await s.page.click("#btn-send", { force: true }); // held (aria-disabled) but pressable: it asks the server again
  await s.page.waitForFunction(() => document.getElementById("quota-card")?.hidden !== false, null, { timeout: 5000 }).catch(() => {});
  check(!(await cardShown(s.page)), "Send at a limit the server no longer sees: the card leaves");
  check((await s.page.inputValue("#composer-input")) === "Le message de trop", "and the message is still in the box");
  await say(s.page, "Le message de trop");
  check((await s.page.locator("[data-turn]").count()) > turns, "which then goes");
  await s.context.close();

  // --- cookies blocked: every turn starts from a new counter
  s = await open(browser, cfg);
  s.page.on("response", () => s.context.clearCookies().catch(() => {}));
  for (let i = 1; i <= 8; i += 1) {
    await s.context.clearCookies();
    await say(s.page, `Sans cookie ${i}`);
  }
  check((await s.page.locator(".answer, [data-turn] .md").count()) >= 1, "cookies blocked: answers arrive");
  check(!(await cardShown(s.page)) && s.T.caution.test(await note(s.page)), "cookies blocked: 8 messages go, nothing is shown, nobody is refused");
  await s.context.close();

  // --- a turn that fails on the server costs nothing
  s = await open(browser, cfg);
  await say(s.page, "Message 1");
  await say(s.page, "panne");
  await sleep(600);
  check((await left(s.page)).credits.remaining === 50000, "a turn that failed on the server is refunded (0.05 credit left after 1 answer and 1 failure)");
  await s.context.close();

  // --- the Mode Agent cap: « Envoyer en mode simple »
  s = await open(browser, cfg, { agent: "on" });
  await say(s.page, "Mission 1");
  await say(s.page, "Mission 2");
  const card = s.page.locator("#quota-card");
  check((await cardShown(s.page)) && (await card.getAttribute("data-scope")) === "agent", "Mode Agent cap: its own card");
  check((await card.innerText()).includes(s.T.agent), `« ${s.T.agent} »`);
  check(/1 mission (par jour|a day)/.test(await card.innerText()), "one mission: the singular");
  check((await s.page.inputValue("#composer-input")) === "Mission 2", "the message is back in the box");
  await shot(s.page, `quota-agent-${cfg.name}.png`);
  await card.locator('[data-act="quota-simple"]').click();
  await s.page.waitForFunction(() => !document.getElementById("btn-send").hidden && !document.getElementById("composer-input").value);
  await sleep(300);
  check(!(await cardShown(s.page)), `« ${s.T.simple} »: the message goes in simple mode, the card leaves`);
  check((await left(s.page)).credits.remaining === 40000, "two turns counted, the refused one not");
  check(s.seen.errors.length === 0, `no script or CSP error ${s.seen.errors.join(" | ")}`);
  await s.context.close();
}

(async () => {
  let server = null;
  if (!(await up())) {
    server = spawn(PY, [path.join(ROOT, "tests", "fixtures", "quota_server.py"), "--port", String(PORT)], { cwd: ROOT, stdio: ["ignore", "ignore", "inherit"] });
    for (let i = 0; i < 60 && !(await up()); i += 1) await sleep(250);
  }
  const browser = await chromium.launch();
  try {
    await post("__test/clock", { reset: true });
    for (const cfg of CONFIGS) await journey(browser, cfg);
    for (const cfg of CONFIGS.filter((c) => /m360-light|desk-dark|desk-light/.test(c.name)).slice(0, 2)) await surprises(browser, cfg);
  } finally {
    await browser.close();
    if (server) server.kill();
  }
  console.log(failures ? `\n${failures} check(s) FAILED` : "\nall quota checks passed");
  process.exit(failures ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
