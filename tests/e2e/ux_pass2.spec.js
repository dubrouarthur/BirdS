// The chat's second UX pass of 07/12/2026 (docs/UX.md « Passe 2 du 07/12 »), on the demo server:
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9377 &
//   BIRD_URL=http://127.0.0.1:9377/ SHOTS=/tmp/shots node tests/e2e/ux_pass2.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks, at 360 px (dark, touch) and 1280 px (light), French and English:
//   - a phone's home screen shows an even number of starters (never one card alone on its line) and none of them
//     under the message box; a message of several lines makes them step aside instead of slicing a card;
//   - « + Outils » on a phone: the home screen steps back behind the menu, and comes back when it closes;
//   - a long file name is cut in its middle once (start … end.ext), its whole text kept;
//   - on a touch screen no row of icons stands under a question until it is tapped (or reached with the keyboard);
//     a mouse still gets them on hover;
//   - Bird local in closed beta: an error card of the hosted model never proposes it to someone who is not invited
//     (/api/health and /api/chat are routed to play the hosted model and the closed beta).
// No script error, no horizontal scroll. Screenshots: look at them.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9377/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const check = (cond, what) => {
  if (!cond && process.env.SOFT === "1") return console.log(`  FAIL ${what}`);
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
};
const PHONE = { viewport: { width: 360, height: 780 }, deviceScaleFactor: 2, colorScheme: "dark", isMobile: true, hasTouch: true };
const DESK = { viewport: { width: 1280, height: 900 }, colorScheme: "light" };
const LONG_NAME = "notes-de-reunion-du-lundi-7-decembre.txt";

async function open(browser, opts, { lang = "fr", beta } = {}) {
  const ctx = await browser.newContext(opts);
  const pg = await ctx.newPage();
  pg.problems = [];
  pg.on("pageerror", (e) => pg.problems.push(String(e)));
  await pg.addInitScript((l) => localStorage.setItem("bird.prefs", JSON.stringify({ lang: l, welcomed: true })), lang);
  if (beta) {
    // the hosted model, and Bird local as the server describes it (« invite »: the closed beta, nothing offered)
    await pg.route("**/api/health*", async (route) => {
      const r = await route.fetch();
      const j = await r.json();
      j.modes = { demo: true, server: true, user: true };
      j.default_mode = "server";
      j.model_state = "ready";
      j.local_bird = beta === "open" ? { offered: true } : { offered: false, beta };
      j.local_bird_port = 8765;
      await route.fulfill({ response: r, json: j });
    });
    await pg.route("**/api/chat", (route) =>
      route.request().headers()["x-bird-mode"] === "demo"
        ? route.continue()
        : route.fulfill({ status: 429, headers: { "retry-after": "30", "content-type": "text/plain" }, body: "Too Many Requests" }),
    );
  }
  await pg.goto(URL, { waitUntil: "networkidle" });
  await pg.waitForSelector("#composer-input");
  await pg.waitForTimeout(500);
  return { ctx, pg };
}
const send = async (pg, text) => {
  const before = await pg.locator(".turn-user").count();
  await pg.fill("#composer-input", text);
  await pg.press("#composer-input", "Control+Enter");
  await pg.waitForFunction((n) => document.querySelectorAll(".turn-user").length > n, before, { timeout: 15000 });
  await pg.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'), null, { timeout: 60000 });
  await pg.waitForTimeout(300);
};
const shot = (pg, name) => pg.screenshot({ path: path.join(OUT, `ux2-${name}.png`) });

(async () => {
  const browser = await chromium.launch();

  for (const lang of ["fr", "en"]) {
    console.log(`phone, ${lang}`);
    const { ctx, pg } = await open(browser, PHONE, { lang });
    // ---- the home screen
    const tiles = await pg.evaluate(() => {
      const top = document.querySelector("#composer").getBoundingClientRect().top;
      const shown = [...document.querySelectorAll("#starters > li")].filter((li) => getComputedStyle(li).display !== "none");
      const rows = new Map();
      for (const li of shown) rows.set(Math.round(li.getBoundingClientRect().top), (rows.get(Math.round(li.getBoundingClientRect().top)) || 0) + 1);
      return { n: shown.length, alone: [...rows.values()].filter((v) => v === 1).length, under: shown.filter((li) => li.getBoundingClientRect().bottom > top).length };
    });
    check(tiles.n >= 4 && tiles.n % 2 === 0 && tiles.alone === 0, `an even number of starters, none alone on its line (${JSON.stringify(tiles)})`);
    check(tiles.under === 0, "no starter under the message box");
    await shot(pg, `home-${lang}-m360`);
    // ---- « + Outils »: the home screen steps back
    await pg.locator("#btn-tools").click();
    await pg.waitForTimeout(350);
    const dim = Number(await pg.locator("#empty").evaluate((el) => getComputedStyle(el).opacity));
    check(dim < 0.5, `« + Outils » open: the home screen steps back behind the menu (opacity ${dim})`);
    const menu = await pg.locator("#slash-menu").evaluate((el) => ({ rows: el.querySelectorAll("li[role=option]").length, small: [...el.querySelectorAll("li[role=option]")].filter((li) => li.getBoundingClientRect().height < 44).length }));
    check(menu.rows >= 6 && menu.small === 0, `every tool is a 44 px row (${JSON.stringify(menu)})`);
    await shot(pg, `tools-${lang}-m360`);
    await pg.keyboard.press("Escape");
    await pg.waitForTimeout(350);
    check(Number(await pg.locator("#empty").evaluate((el) => getComputedStyle(el).opacity)) === 1, "…and comes back when the menu closes");
    // ---- a message of several lines: the starters step aside, no card is sliced by the message box
    await pg.fill("#composer-input", "Bonjour Bird,\npeux-tu m'aider ?\nVoici les points :\n- budget\n- planning\n- recrutement\n- locaux");
    await pg.waitForTimeout(300);
    const sliced = await pg.evaluate(() => {
      const top = document.querySelector("#composer").getBoundingClientRect().top;
      return [...document.querySelectorAll("#starters > li")].filter((li) => {
        const r = li.getBoundingClientRect();
        return getComputedStyle(li).visibility !== "hidden" && r.height > 0 && r.bottom > top + 1;
      }).length;
    });
    check(sliced === 0, `a long message: no starter half hidden behind the message box (${sliced})`);
    await shot(pg, `typing-${lang}-m360`);
    await pg.fill("#composer-input", "");
    await pg.waitForTimeout(200);
    check((await pg.locator("#starters > li").first().evaluate((li) => getComputedStyle(li).visibility)) === "visible", "…and they are back once the box is empty");
    // ---- a long file name: cut once, in its middle
    await pg.setInputFiles("#file-input", { name: LONG_NAME, mimeType: "text/plain", buffer: Buffer.from("Ordre du jour\n- budget\n".repeat(20)) });
    await pg.waitForSelector(".att-tray .att-doc");
    const name = await pg.locator(".att-tray .att-doc .att-name").evaluate((el) => {
      const head = el.querySelector(".att-name-head");
      const tail = el.querySelector(".att-name-tail");
      const box = el.closest(".att-card").getBoundingClientRect();
      return { text: el.textContent, tail: tail?.textContent || "", cut: head.scrollWidth > head.clientWidth, inside: tail ? tail.getBoundingClientRect().right <= box.right : false };
    });
    check(name.text === LONG_NAME && !name.text.includes("…"), `the name's text is whole (${name.text})`);
    check(name.cut && /\.txt$/.test(name.tail) && name.inside, `…cut once, in its middle: its end and its extension stay in the card (${JSON.stringify(name)})`);
    await shot(pg, `attach-${lang}-m360`);
    // ---- the question's own actions: no row of icons until it is tapped
    await send(pg, lang === "fr" ? "Résume ce document." : "Summarise this document.");
    const you = pg.locator(".turn-user").last();
    const row = () => you.locator(".cx-user-acts").evaluate((el) => Math.round(el.getBoundingClientRect().height));
    check((await row()) <= 1, `touch: no row of icons under the question (${await row()} px)`);
    check((await you.locator(".cx-user-acts button").count()) >= 2, "…its actions stay in the page for a screen reader and the keyboard");
    await shot(pg, `question-${lang}-m360`);
    await you.locator(".bubble-text").click();
    await pg.waitForTimeout(200);
    const taps = await you.locator(".cx-user-acts button").evaluateAll((bs) => bs.filter((b) => b.getBoundingClientRect().width > 0).map((b) => Math.round(Math.min(b.getBoundingClientRect().width, b.getBoundingClientRect().height))));
    check(taps.length >= 2 && taps.every((v) => v >= 44), `tapped, the question shows its actions, 44 px each (${taps})`);
    await shot(pg, `question-tapped-${lang}-m360`);
    await you.locator(".bubble-text").click();
    await pg.waitForTimeout(200);
    check((await row()) <= 1, "…and a second tap folds them again");
    check(!(await pg.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), "no horizontal scroll");
    check(!pg.problems.length, `no script error ${pg.problems.join(" | ")}`);
    await ctx.close();
  }

  console.log("desk");
  {
    const { ctx, pg } = await open(browser, DESK);
    const n = await pg.locator("#starters > li").evaluateAll((lis) => lis.filter((li) => getComputedStyle(li).display !== "none").length);
    check(n === 7, `a desk keeps its seven starters (${n})`);
    await pg.locator("#btn-tools").click();
    await pg.waitForTimeout(300);
    check(Number(await pg.locator("#empty").evaluate((el) => getComputedStyle(el).opacity)) === 1, "a desk's home screen is not dimmed by « + Outils » (the menu covers nothing there)");
    await pg.keyboard.press("Escape");
    await send(pg, "Bonjour");
    const you = pg.locator(".turn-user").last();
    await pg.mouse.move(5, 5);
    await pg.waitForTimeout(250);
    const off = Number(await you.locator(".cx-user-acts").evaluate((el) => getComputedStyle(el).opacity));
    await you.locator(".bubble").hover();
    await pg.waitForTimeout(250);
    const on = Number(await you.locator(".cx-user-acts").evaluate((el) => getComputedStyle(el).opacity));
    check(off === 0 && on === 1, `a mouse gets the question's actions on hover (${off} → ${on})`);
    check(!pg.problems.length, `no script error ${pg.problems.join(" | ")}`);
    await ctx.close();
  }

  // ---- Bird local in closed beta: nothing proposes it to someone who is not invited, an error card included
  for (const [beta, offered] of [["invite", false], ["closed", false], ["open", true]]) {
    console.log(`hosted model at its limit, Bird local « ${beta} »`);
    const { ctx, pg } = await open(browser, PHONE, { beta });
    const before = await pg.locator(".turn-user").count();
    await pg.fill("#composer-input", "Bonjour");
    await pg.press("#composer-input", "Control+Enter");
    await pg.waitForFunction((k) => document.querySelectorAll(".turn-user").length > k, before);
    await pg.waitForSelector(".notice [data-until]", { timeout: 15000 });
    const acts = await pg.locator(".turn-bird").last().locator(".notice-actions [data-act]").evaluateAll((b) => b.map((x) => x.dataset.act));
    const words = (await pg.locator("main").innerText()).replace(/\s+/g, " ");
    await shot(pg, `limit-beta-${beta}-m360`);
    if (offered) check(acts.includes("use-local"), `open: the card offers Bird local (${acts})`);
    else {
      check(!acts.includes("use-local"), `not invited: the error card does not propose Bird local (${acts})`);
      check(!/Passer sur Bird local|Utiliser Bird local|Switch to Bird local/.test(words), "…nor any other line of the screen");
      check((await pg.locator("[data-act='ls-use'], [data-act='ls-send']").count()) === 0, "…and the home line has no install button");
    }
    check(!pg.problems.length, `no script error ${pg.problems.join(" | ")}`);
    await ctx.close();
  }
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
