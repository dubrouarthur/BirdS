// UX lot 3 (docs/UX.md, 28/11/2026) in the browser, on the demo server (scripted answers, no model).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9387 &
//   BIRD_URL=http://127.0.0.1:9387/ SHOTS=/tmp/shots node tests/e2e/lot3.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
// Checks: each demo widget names what was asked (TURN-09), the phone keyboard closes after a send (SYS-05), editing
// in place sets the composer aside and Escape gives it back (TURN-12), the pages have an address (NAV-01), the
// footprint chip says energy or answers, never tokens (HOME-10), the « Équipe d'agents » choice survives a new tab
// (SET-04), Bird local on a phone probes nothing (LOC-01), no third-party request, no page error.
const { chromium, devices } = require("playwright");
const { navTo } = require("./nav-ui"); // the profile menu's entries (UI/UX batch B)
const path = require("path");
const fs = require("fs");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9387/";
const OUT = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(OUT, { recursive: true });
const origin = new globalThis.URL(URL).origin;
const problems = [];
const ok = (cond, what) => {
  console.log(`  ${cond ? "ok " : "FAIL"} ${what}`);
  if (!cond) problems.push(what);
};

// each demo widget: the request, and what the card must name (the card answers what was asked)
const WIDGETS = [
  [
    "company",
    "Donne-moi la fiche de l'entreprise Airbus",
    ".turn-bird",
    "AIRBUS",
  ],
  [
    "places",
    "Trouve des restaurants près de la gare de Lyon",
    ".turn-bird",
    "Gare de Lyon",
  ],
  ["place", "Où se trouve la tour Eiffel ?", ".turn-bird", "Tour Eiffel"],
  ["weather", "météo à Lyon demain", ".turn-bird", "Lyon"],
  ["fx", "Convertis 100 euros en dollars", ".turn-bird", "USD"],
  ["clock", "quelle heure est-il à New York", ".turn-bird", "New York"],
];

async function fresh(browser, opts = {}) {
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 860 },
    locale: "fr-FR",
    ...opts,
  });
  const page = await ctx.newPage();
  const errors = [];
  const third = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on(
    "console",
    (m) =>
      m.type() === "error" &&
      !/ERR_CONNECTION_REFUSED|127\.0\.0\.1:8765/.test(m.text()) &&
      errors.push(m.text()),
  );
  page.on("request", (r) => {
    const u = r.url();
    if (
      !u.startsWith(origin) &&
      !/^(data|blob):/.test(u) &&
      !/^http:\/\/(127\.0\.0\.1|localhost):8765\//.test(u)
    )
      third.push(u);
  });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForTimeout(500);
  await page.keyboard.press("Escape");
  return { ctx, page, errors, third };
}

async function ask(page, text) {
  await page.fill("#composer-input", text);
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(
    () =>
      !document.querySelector(".turn-bird .live") &&
      !document.querySelector("#btn-stop:not([hidden])"),
    null,
    { timeout: 30000 },
  );
  await page.waitForTimeout(400);
}

(async () => {
  const browser = await chromium.launch();

  console.log("demo widgets name what was asked (TURN-09)");
  for (const [id, text, sel, name] of WIDGETS) {
    const { ctx, page, errors, third } = await fresh(browser);
    await ask(page, text);
    const card = await page.locator(sel).last().innerText();
    ok(
      card.toLowerCase().includes(name.toLowerCase()),
      `${id}: « ${name} » in the card`,
    );
    ok(
      !/\bDÉMO\b/.test(
        await page.locator(".turn-bird .byline").last().innerText(),
      ),
      `${id}: no demo badge on the answer`,
    );
    ok(
      !errors.length && !third.length,
      `${id}: no page error, no third party ${errors.concat(third).join(" ")}`,
    );
    if (id === "weather")
      await page.screenshot({ path: path.join(OUT, "lot3-weather.png") });
    await ctx.close();
  }
  {
    const { ctx, page } = await fresh(browser);
    await ask(page, "Donne-moi la fiche de l'entreprise Doctolib");
    const text = await page.locator(".turn-bird").last().innerText();
    ok(
      !/383\s?474\s?814/.test(text) && /Airbus/i.test(text),
      "unrecorded company: no other company's card, Airbus offered",
    );
    await page
      .waitForSelector(
        ".turn-bird .chip, .turn-bird [data-chip], .chips button",
        { timeout: 8000 },
      )
      .catch(() => {});
    const chip = page.getByRole("button", { name: "Fiche Airbus" });
    ok((await chip.count()) > 0, "« Fiche Airbus » is a clickable next step");
    await ctx.close();
  }

  console.log(
    "phone: the keyboard closes after a send, edit in place, ⋯ sheet (SYS-05, TURN-12, TURN-13)",
  );
  {
    const { ctx, page, errors } = await fresh(browser, {
      ...devices["Pixel 5"],
      viewport: { width: 360, height: 740 },
      deviceScaleFactor: 1,
    });
    await page.tap("#composer-input");
    await page.fill("#composer-input", "Bonjour Bird");
    await page.tap("#btn-send");
    await page.waitForTimeout(300);
    ok(
      await page.evaluate(
        () => document.activeElement?.id !== "composer-input",
      ),
      "after a send, the text box is not focused (keyboard closed)",
    );
    await page.waitForFunction(
      () => !document.querySelector("#btn-stop:not([hidden])"),
      null,
      { timeout: 30000 },
    );
    await page.locator('.turn-user [data-act="edit"]').last().tap();
    await page.waitForTimeout(300);
    const st = await page.evaluate(() => ({
      inert: document.getElementById("composer").inert,
      ph: document.getElementById("composer-input").placeholder,
      focus: document.activeElement?.className,
    }));
    ok(
      st.inert &&
        /Modification en cours/.test(st.ph) &&
        /cx-edit-input/.test(st.focus),
      `editing: composer set aside, focus in the edit (${JSON.stringify(st)})`,
    );
    await page.screenshot({ path: path.join(OUT, "lot3-m360-edit.png") });
    await page.keyboard.press("Escape");
    await page.waitForTimeout(200);
    ok(
      !(await page.evaluate(() => document.getElementById("composer").inert)),
      "Escape: the composer is back",
    );
    await page.locator('.turn-bird [data-act="more"]').last().tap();
    await page.waitForTimeout(250);
    const items = await page.$$eval(".menu:not([hidden]) .menu-item", (els) =>
      els.map((e) => Math.round(e.getBoundingClientRect().height)),
    );
    ok(
      items.length && items.every((hgt) => hgt >= 44),
      `⋯ entries at least 44 px (${items})`,
    );
    const sheet = await page.$eval(".menu:not([hidden])", (m) =>
      Math.round(innerHeight - m.getBoundingClientRect().bottom),
    );
    ok(sheet <= 16, `⋯ is a sheet at the bottom (${sheet} px from the edge)`);
    await page.screenshot({ path: path.join(OUT, "lot3-m360-more.png") });
    ok(!errors.length, `phone: no page error ${errors.join(" ")}`);
    await ctx.close();
  }

  console.log(
    "addresses, footprint chip, agent team, about (NAV-01, HOME-10, SET-04, SET-02)",
  );
  {
    const { ctx, page, errors } = await fresh(browser);
    ok(
      await page.$eval("#btn-footprint", (b) => b.hidden),
      "footprint chip hidden before any answer",
    );
    ok(
      await page.$eval(
        "#btn-new-top",
        (b) => b.disabled || getComputedStyle(b).display === "none",
      ),
      "no « new conversation » to start on an empty chat",
    );
    await ask(page, "Bonjour Bird");
    const chip = await page.$eval("#btn-footprint", (b) => [
      b.hidden,
      b.innerText,
      b.getAttribute("aria-label"),
    ]);
    ok(
      // UI/UX batch B (C13): the word « Empreinte » (and the figure when there is one), the label says what it is
      !chip[0] && !/tokens/.test(chip[1]) && /Empreinte/.test(chip[1]) && /^Empreinte de cette conversation/.test(chip[2]),
      `chip: ${chip.join(" | ")}`,
    );
    await navTo(page, "#nav-settings");
    await page.waitForTimeout(300);
    ok(
      (await page.evaluate(() => location.hash)) === "#reglages",
      "Réglages has #reglages",
    );
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(400);
    ok(
      await page.evaluate(
        () => !document.getElementById("view-settings").hidden,
      ),
      "a reload stays on Réglages",
    );
    await page.goBack();
    await page.waitForTimeout(300);
    ok(
      await page.evaluate(
        () => document.getElementById("view-settings").hidden && !location.hash,
      ),
      "Back: the chat, no address left",
    );
    await navTo(page, "#nav-settings");
    await page.selectOption("#agent-mode", "on");
    await page.waitForTimeout(300);
    ok(
      /Enregistré/.test(
        await page
          .locator(".saved-mark")
          .innerText()
          .catch(() => ""),
      ),
      "« Enregistré » beside the field",
    );
    ok(
      /Chaque demande/.test(await page.locator("#agent-mode-hint").innerText()),
      "the hint follows the choice",
    );
    const tab = await ctx.newPage();
    await tab.goto(`${URL}#reglages`, { waitUntil: "networkidle" });
    await tab.waitForTimeout(400);
    ok(
      (await tab.inputValue("#agent-mode")) === "on",
      "« Activé » kept in a new tab",
    );
    await tab.selectOption("#agent-mode", "auto");
    await tab.close();
    const jargon = await page.evaluate(() => {
      const w = document
        .getElementById("view-settings-body")
        .innerText.toLowerCase();
      return [
        "endpoint",
        "vllm",
        "localstorage",
        "inference",
        "mode agent",
      ].filter((j) => w.includes(j));
    });
    ok(!jargon.length, `no jargon in Réglages (${jargon})`);
    // « À propos » opens Bird's About site (owner's choice, 29/11) when the deployment serves it
    const siteUrl = await page.evaluate(async () => (await (await fetch("/api/health")).json()).site_url);
    await Promise.all([
      siteUrl ? page.waitForURL(/\/a-propos\//) : page.waitForTimeout(300),
      navTo(page, "#nav-about"),
    ]);
    ok(
      siteUrl
        ? (await page.evaluate(() => location.pathname)).startsWith("/a-propos/")
        : await page.evaluate(() => !document.getElementById("view-about").hidden),
      "À propos opens the About site (or the in-app page without one)",
    );
    if (siteUrl) await page.goBack();
    ok(!errors.length, `desktop: no page error ${errors.join(" ")}`);
    await ctx.close();
  }

  console.log("Bird local on a phone probes nothing (LOC-01)");
  {
    const { ctx, page } = await fresh(browser, {
      ...devices["iPhone 13"],
      viewport: { width: 360, height: 740 },
      deviceScaleFactor: 1,
    });
    let probes = 0;
    page.on("request", (r) => /:8765\//.test(r.url()) && probes++);
    await page.goto("about:blank"); // a hash change alone does not open Réglages (the address is read at start)
    await page.goto(`${URL}#reglages-modele`, { waitUntil: "networkidle" });
    await page.waitForTimeout(400);
    const local = page.locator('input[name="mode"][value="local"]');
    if (await local.count()) {
      await local.click({ force: true }); // the radio keeps the mode in use checked until Bird local runs (views.js)
      await page.waitForTimeout(5000);
      const text = await page.locator("#local-panel").innerText();
      ok(
        /s'installe sur un ordinateur/.test(text) && !/curl|irm/.test(text),
        "phone: one line, no command",
      );
      ok(probes === 0, `phone: no probe of the machine (${probes})`);
      // a phone cannot run Bird local: no « pas encore connecté … basculera » promise under the choices
      ok(!(await page.locator(".local-pending").count()), "phone: no « Bird local pas encore connecté » block");
      await page.screenshot({ path: path.join(OUT, "lot3-iphone-local.png") });
    } else console.log("  (Bird local is not offered on this server)");
    await ctx.close();
  }

  // red-team review of lot 3: opening #reglages-modele scrolled the window itself (scrollIntoView): the top bar went
  // off screen above an empty band, and nothing could scroll it back (body overflow: hidden). A phone's tap on the
  // Bird local tile looks at nothing either (it cannot run Bird local).
  console.log("#reglages-modele keeps the top bar on screen; the phone tile probes nothing");
  for (const [tag, opts] of [
    ["desktop", { viewport: { width: 1280, height: 860 } }],
    ["phone", { ...devices["iPhone 13"], viewport: { width: 360, height: 780 }, deviceScaleFactor: 1 }],
  ]) {
    const { ctx, page } = await fresh(browser, opts);
    let probes = 0;
    page.on("request", (r) => /:8765\//.test(r.url()) && probes++);
    const tile = page.locator("#starters .local-tile button");
    if (tag === "phone" && (await tile.isVisible())) {
      // the phone's tile sends this page's link to a computer (share sheet, else copied): never the install flow
      await page.evaluate(() => {
        window.__shared = null;
        navigator.share = async (d) => { window.__shared = d; };
      });
      ok(/lien pour PC/.test(await tile.innerText()), "phone: the tile says « Bird local · lien pour PC »");
      await tile.click();
      await page.waitForTimeout(1500);
      ok(probes === 0, `phone: a tap on the Bird local tile probes nothing (${probes})`);
      const shared = await page.evaluate(() => window.__shared);
      ok(/#reglages-modele$/.test(shared?.url || ""), `phone: the tile shares the page's link (${shared?.url})`);
      ok(await page.evaluate(() => document.getElementById("view-settings").hidden), "phone: the tile stays on the chat");
    }
    await page.goto("about:blank");
    await page.goto(`${URL}#reglages-modele`, { waitUntil: "networkidle" });
    await page.waitForTimeout(600);
    const got = await page.evaluate(() => ({
      root: document.scrollingElement.scrollTop,
      menu: document.querySelector("#btn-menu").getBoundingClientRect().top,
      model: document.querySelector("#settings-model")?.getBoundingClientRect().top ?? -1,
    }));
    ok(got.root === 0 && got.menu >= 0, `${tag}: the window stays put, the top bar on screen (${JSON.stringify(got)})`);
    ok(got.model >= 0 && got.model < 300, `${tag}: the model section opens at the top of the page (${got.model})`);
    await ctx.close();
  }

  await browser.close();
  if (problems.length) {
    console.log(`lot3 e2e: ${problems.length} problem(s)`);
    process.exit(1);
  }
  console.log("lot3 e2e: all good");
})();
