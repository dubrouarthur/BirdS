// UI/UX batch B (docs/UX.md « Lot B : accueil, zone de saisie, navigation, réglages »): the centred welcome and its
// one row of chips, the profile row and its menu, the conversation row's anchored menu (a sheet on a phone), settings
// in sections (a rail on a desk, a list then a sub-page on a phone, #reglages-… on an open page), Ctrl/⌘+K and
// Ctrl/⌘+Shift+O, the search's empty line. At 360 and 1280 px, light and dark, FR and EN, on the demo server.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9731 &
//   BIRD_URL=http://127.0.0.1:9731/ SHOTS=/tmp/shots node tests/e2e/uiux_batch_b.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9731/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}

async function open(browser, { phone, scheme, lang }) {
  const ctx = await browser.newContext({
    viewport: phone ? { width: 360, height: 740 } : { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    isMobile: !!phone,
    hasTouch: !!phone,
    colorScheme: scheme,
    locale: lang === "fr" ? "fr-FR" : "en-US",
  });
  const p = await ctx.newPage();
  p.errors = [];
  p.external = [];
  p.on("pageerror", (e) => p.errors.push(String(e)));
  p.on("request", (r) => {
    if (!r.url().startsWith(URL) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) p.external.push(r.url());
  });
  await p.addInitScript((l) => {
    try {
      if (!sessionStorage.getItem("e2e")) localStorage.setItem("bird.prefs", JSON.stringify({ lang: l }));
      sessionStorage.setItem("e2e", "1");
    } catch {
      /* a sandboxed frame has no storage */
    }
  }, lang);
  await p.goto(URL);
  await p.locator("#welcome-start").click({ timeout: 3000 }).catch(() => {});
  await p.waitForFunction(() => !document.querySelector("#welcome")?.open);
  return p;
}

async function send(p, text) {
  await p.fill("#composer-input", text);
  await p.keyboard.press("Control+Enter");
  await p.waitForFunction(
    () => document.querySelector(".turn-bird") && !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 60000 },
  );
}

async function run(browser, opts) {
  const tag = `${opts.phone ? "m360" : "d1280"}-${opts.scheme}-${opts.lang}`;
  const fr = opts.lang === "fr";
  console.log(tag);
  const p = await open(browser, opts);

  // the welcome: the title and the box centred together, one row of chips under the box, all on screen
  const w = await p.evaluate(() => {
    const box = document.querySelector("#composer").getBoundingClientRect();
    const title = document.querySelector("#empty-title").getBoundingClientRect();
    const chips = [...document.querySelectorAll("#starters > li")]
      .filter((li) => getComputedStyle(li).display !== "none")
      .map((li) => li.getBoundingClientRect());
    return {
      dx: Math.abs((box.left + box.right) / 2 - (title.left + title.right) / 2),
      above: title.bottom <= box.top,
      chips: chips.length,
      under: chips.every((r) => r.top >= box.bottom && r.bottom <= innerHeight),
      rows: new Set(chips.map((r) => Math.round(r.top))).size,
      overflow: document.documentElement.scrollWidth - innerWidth,
    };
  });
  check(w.dx < 2 && w.above, `${tag}: title and message box centred together (${Math.round(w.dx)} px)`);
  check(
    w.under && w.chips >= 4 && w.chips <= 5 && w.rows === (opts.phone ? 2 : 1),
    `${tag}: ${w.chips} chips under the box, ${w.rows} row(s), on screen`,
  );
  check(w.overflow <= 0, `${tag}: no horizontal scroll`);
  // the composer keeps one layout, empty or focused: [+] … [send] on a phone
  const layout = async () =>
    p.evaluate(() =>
      [...document.querySelectorAll(".composer-row > *")]
        .filter((e) => e.offsetParent && e.getBoundingClientRect().width)
        .map((e) => e.id || e.className)
        .join("|"),
    );
  const before = await layout();
  await p.locator("#composer-input").focus();
  await p.fill("#composer-input", "Bonjour");
  check((await layout()) === before, `${tag}: the composer's row is the same empty or typed`);
  await p.fill("#composer-input", "");
  await p.screenshot({ path: path.join(SHOTS, `b-home-${tag}.png`) });

  // the search box waits for a conversation; one turn makes a row
  await send(p, fr ? "Bonjour Bird" : "Hello Bird");
  // Ctrl/⌘+K opens the search (the drawer on a phone)
  await p.locator("#composer-input").blur();
  await p.keyboard.press("Control+k");
  await p.waitForTimeout(300);
  check(
    await p.evaluate(() => document.activeElement?.id === "conv-search"),
    `${tag}: Ctrl+K puts the focus in the search`,
  );
  await p.keyboard.type("zzqx");
  await p.waitForTimeout(400);
  const none = await p.locator("#conv-list").innerText();
  check(
    (fr ? /Aucun\srésultat\spour\s«\s?zzqx\s?»/ : /No results for “zzqx”/).test(none),
    `${tag}: the empty line names the query (« ${none.trim().slice(0, 60)} »)`,
  );
  check(await p.locator("#conv-search-clear").isVisible(), `${tag}: a quiet clear button`);
  await p.locator("#conv-search-clear").click();
  check((await p.inputValue("#conv-search")) === "", `${tag}: the clear button empties the search`);

  // the row's ⋯: a floating menu (a sheet on a phone), « Supprimer » last, in red; the rows do not move
  const rowTop = async () => p.evaluate(() => document.querySelector("#conv-list [data-conv-more]")?.closest("li")?.getBoundingClientRect().height);
  const h0 = await rowTop();
  await p.locator("#conv-list [data-conv-more]").first().click();
  await p.waitForSelector("#conv-menu");
  const menu = await p.evaluate(() => {
    const items = [...document.querySelectorAll("#conv-menu [role=menuitem]")];
    const last = items.at(-1);
    const pop = document.querySelector("#conv-pop");
    return {
      n: items.length,
      last: last?.dataset.convAct,
      danger: last?.classList.contains("btn-danger"),
      sheet: pop?.classList.contains("conv-sheet"),
      fixed: getComputedStyle(pop).position === "fixed",
    };
  });
  check(menu.n >= 3 && menu.last === "delete" && menu.danger, `${tag}: « ${fr ? "Supprimer" : "Delete"} » last, in red`);
  check(!!menu.sheet === !!opts.phone && menu.fixed, `${tag}: ${opts.phone ? "a sheet" : "an anchored popover"}`);
  check((await rowTop()) === h0, `${tag}: the menu pushes no row down`);
  await p.waitForTimeout(400); // the menu has settled in
  await p.screenshot({ path: path.join(SHOTS, `b-row-menu-${tag}.png`) });
  await p.keyboard.press("Escape");
  await p.waitForFunction(() => !document.querySelector("#conv-menu"));

  // the profile row opens its menu: Réglages, Empreinte, Raccourcis, À propos
  if (opts.phone && !(await p.locator("#side-profile").isVisible())) await p.locator("#btn-menu").click();
  await p.locator("#side-profile").click();
  await p.waitForSelector("#side-menu:not([hidden])");
  for (const id of ["nav-settings", "nav-footprint", "nav-about"])
    check(await p.locator(`#${id}`).isVisible(), `${tag}: the profile menu holds #${id}`);
  // « Raccourcis » only where there is a keyboard to use them
  check(
    (await p.locator("#nav-shortcuts").isVisible()) === !opts.phone,
    `${tag}: « ${fr ? "Raccourcis" : "Shortcuts"} » ${opts.phone ? "left out on touch" : "in the menu"}`,
  );
  await p.waitForTimeout(400); // the menu has settled in
  await p.screenshot({ path: path.join(SHOTS, `b-profile-${tag}.png`) });
  if (!opts.phone) {
    await p.locator("#nav-shortcuts").click();
    const sheet = await p.locator("dialog[open]").last().innerText({ timeout: 5000 });
    check(/\bK\b/.test(sheet) && /\bO\b/.test(sheet), `${tag}: the shortcuts list Ctrl+K and Ctrl+Shift+O`);
    await p.waitForTimeout(400);
    await p.screenshot({ path: path.join(SHOTS, `b-shortcuts-${tag}.png`) });
    await p.keyboard.press("Escape");
  } else await p.keyboard.press("Escape");

  // Ctrl/⌘+Shift+O starts a new conversation
  await p.waitForFunction(() => !document.querySelector("dialog[open]"));
  await p.keyboard.press("Control+Shift+O");
  await p.waitForTimeout(300);
  check(!(await p.locator("#conversation .turn-bird").count()), `${tag}: Ctrl+Shift+O starts a new conversation`);

  // settings in sections; #reglages-donnees on the open page goes to « Données »
  await p.evaluate(() => (location.hash = "#reglages"));
  await p.waitForSelector("#view-settings:not([hidden]) .set-layout");
  const set = await p.evaluate(() => ({
    rail: [...document.querySelectorAll(".set-rail-item")].map((b) => b.dataset.setSection).join(),
    list: document.querySelector(".set-layout").classList.contains("is-list"),
    top: document.querySelector(".top-title")?.textContent || "",
  }));
  check(set.rail === "general,perso,model,data,account", `${tag}: five sections (${set.rail})`);
  check(!!set.list === !!opts.phone, `${tag}: ${opts.phone ? "a list first on a phone" : "a rail on a desk"}`);
  check((fr ? /Réglages/ : /Settings/).test(set.top), `${tag}: the page name in the top bar (« ${set.top} »)`);
  await p.screenshot({ path: path.join(SHOTS, `b-settings-${tag}.png`) });
  await p.evaluate(() => (location.hash = "#reglages-donnees"));
  await p.waitForTimeout(500);
  const data = await p.evaluate(() => {
    const sec = document.querySelector("#set-sec-data");
    const r = sec.getBoundingClientRect();
    return {
      shown: !sec.hidden && r.height > 0,
      top: r.top,
      rail: document.querySelector('.set-rail-item[aria-current="true"]')?.dataset.setSection || "",
    };
  });
  check(data.shown, `${tag}: #reglages-donnees on the open page shows « ${fr ? "Données" : "Data"} »`);
  if (!opts.phone) check(data.rail === "data", `${tag}: the rail marks « ${fr ? "Données" : "Data"} » (${data.rail})`);
  await p.screenshot({ path: path.join(SHOTS, `b-settings-data-${tag}.png`) });

  check(p.errors.length === 0, `${tag}: no page error ${p.errors.slice(0, 1)}`);
  check(p.external.length === 0, `${tag}: no third-party request ${p.external.slice(0, 1)}`);
  await p.context().close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const opts of [
      { phone: true, scheme: "light", lang: "fr" },
      { phone: true, scheme: "dark", lang: "en" },
      { phone: false, scheme: "light", lang: "en" },
      { phone: false, scheme: "dark", lang: "fr" },
    ])
      await run(browser, opts);
    console.log("uiux_batch_b: all checks passed");
  } catch (e) {
    console.error(e.stack || e.message);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
