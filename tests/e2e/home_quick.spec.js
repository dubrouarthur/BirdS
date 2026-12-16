// Lot 1 of the UX audit (28/11/2026): the home screen leads with the code, fits a phone, and the model's pauses,
// rate limits and settings never leave the chat in a dead end. On the demo server (no model); the hosted model's
// state and failures are simulated by routing /api/health and /api/chat.
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9471 &
//   BIRD_URL=http://127.0.0.1:9471/ SHOTS=/tmp/shots node tests/e2e/home_quick.spec.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const { backToChat } = require("./nav-ui"); // the arrow, or the browser's Back on a desk with the sidebar open
const fs = require("fs");
const path = require("path");
const { openReady } = require("./canvas-ui");

const URL = process.env.BIRD_URL || "http://127.0.0.1:9471/";
const SHOTS = process.env.SHOTS || path.join(__dirname, "shots");
fs.mkdirSync(SHOTS, { recursive: true });

function check(cond, what) {
  if (!cond) throw new Error(`FAILED: ${what}`);
  console.log(`  ok  ${what}`);
}
const sse = (events) =>
  events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

async function page(browser, { phone, scheme, lang, hosted }) {
  const ctx = await browser.newContext({
    viewport: phone
      ? { width: 360, height: 740 }
      : { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    isMobile: !!phone,
    hasTouch: !!phone,
    colorScheme: scheme,
  });
  const p = await ctx.newPage();
  p.errors = [];
  p.external = [];
  p.on("pageerror", (e) => p.errors.push(String(e)));
  p.on("request", (r) => {
    if (
      !r.url().startsWith(URL) &&
      !r.url().startsWith("data:") &&
      !r.url().startsWith("blob:")
    )
      p.external.push(r.url());
  });
  if (hosted) {
    p.plan = [];
    p.chats = [];
    p.modelState = hosted;
    await p.route("**/api/health*", async (route) => {
      const r = await route.fetch();
      const j = await r.json();
      j.modes = { demo: true, server: true, user: true };
      j.default_mode = "server";
      j.model_state = p.modelState;
      // Older servers report a status without a catalogue. They cannot confirm an outage.
      j.models = [];
      j.models_off = false;
      await route.fulfill({ response: r, json: j });
    });
    await p.route("**/api/chat", async (route) => {
      const mode = route.request().headers()["x-bird-mode"];
      p.chats.push(mode);
      if (mode === "demo") return route.continue();
      const what = p.plan.shift() || "down";
      if (what === "429")
        return route.fulfill({
          status: 429,
          headers: { "retry-after": "3", "content-type": "text/plain" },
          body: "Too Many Requests",
        });
      if (what === "429c")
        // answers already running from this network (server.py « concurrency_limit », Retry-After 5 there)
        return route.fulfill({
          status: 429,
          headers: { "retry-after": "2" },
          json: { detail: { code: "concurrency_limit", message: "too many answers running at once, wait a moment" } },
        });
      if (what === "422")
        return route.fulfill({
          status: 422,
          json: {
            detail: {
              code: "image_too_small",
              message: "image too small to show",
            },
          },
        });
      if (what === "ok")
        return route.fulfill({
          status: 200,
          headers: { "content-type": "text/event-stream" },
          body: sse([
            {
              type: "answer",
              content: "Bonjour !",
              sources: [],
              stop_reason: "answer",
            },
            { type: "done" },
          ]),
        });
      return route.fulfill({
        status: 200,
        headers: { "content-type": "text/event-stream" },
        body: sse([
          {
            type: "error",
            code: "endpoint_down",
            message: "in error: Hugging Face console",
          },
          { type: "done" },
        ]),
      });
    });
  }
  await p.addInitScript((l) => {
    try {
      if (!sessionStorage.getItem("e2e"))
        localStorage.setItem("bird.prefs", JSON.stringify({ lang: l }));
      sessionStorage.setItem("e2e", "1");
    } catch {
      /* the code preview's sandboxed frame has no storage */
    }
  }, lang);
  await p.goto(URL);
  await p.waitForTimeout(700);
  // the whole style sheets are in (app.js loadAllCss swaps the first-screen sheet): the layout measured is the final one
  await p.waitForFunction(() => !document.querySelector("link[data-all]"), null, { timeout: 15000 }).catch(() => {});
  return p;
}

async function home(browser, opts) {
  const tag = `${opts.phone ? "m360" : "d1280"}-${opts.scheme}-${opts.lang}`;
  console.log(`home ${tag}`);
  const p = await page(browser, opts);
  const fr = opts.lang === "fr";
  // the welcome: its own title (the energy philosophy), real buttons, « Site & mini-app » first
  await p.waitForSelector("#welcome[open] .w-title", { timeout: 8000 });
  await p.locator("#welcome").evaluate((d) => Promise.all(d.getAnimations().map((a) => a.finished.catch(() => null))));
  const w = await p.evaluate(() => {
    const d = document.querySelector("#welcome");
    const r = d.getBoundingClientRect();
    return {
      open: d.open,
      title: d.querySelector(".w-title").textContent,
      caps: d.querySelectorAll(".w-cap, .w-caps").length,
      h: r.height,
      bottom: r.bottom,
      cta: (() => {
        const b = d.querySelector(".btn-cta").getBoundingClientRect();
        return b.top >= 0 && b.bottom <= innerHeight;
      })(),
    };
  });
  // 16/12/2026: the welcome teaches by example (three on a phone, four on a desk: tests/e2e/welcome.spec.js);
  // the former « Commencer par » row of starters stays out (UX audit 03/12/2026)
  check(w.open && w.caps === 0, `${tag}: welcome opens (its examples: welcome.spec.js)`);
  check(w.cta, `${tag}: « Commencer » is on screen without scrolling the welcome`);
  check(
    fr
      ? /Rapprocher les besoins de l’énergie disponible/.test(w.title)
      : /Bringing needs closer to available energy/.test(w.title),
    `${tag}: welcome title on the energy philosophy`,
  );
  if (opts.phone)
    check(
      w.h <= 740 * 0.88 + 1 && Math.abs(w.bottom - 740) < 2,
      `${tag}: welcome is a bottom sheet (${Math.round(w.h)} px)`,
    );
  await p.screenshot({ path: path.join(SHOTS, `home-welcome-${tag}.png`) });
  await p.locator("#welcome-start").click();
  await p.waitForFunction(() => !document.querySelector("#welcome").open);
  check(true, `${tag}: « Commencer » closes the welcome`);
  await p.fill("#composer-input", "");
  // the tiles come in with a short staggered entrance: measure them once it has run (their tops move meanwhile)
  await p.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.target?.closest?.("#starters") && a.effect.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => null)),
    ),
  );
  // the home (UI/UX batch B, 10/12/2026): the title and the message box centred together, one row of 4-5 chips
  // under the box (2x2 on a phone), all of them on screen without scrolling
  const m = await p.evaluate(() => {
    const top = document.querySelector("#composer").getBoundingClientRect().bottom;
    const cards = [
      ...document.querySelectorAll("#starters .starter[data-starter]"),
    ].map((c) => {
      const r = c.getBoundingClientRect();
      return {
        k: c.dataset.starter,
        ok: r.top >= top && r.bottom <= innerHeight && r.height >= 44,
      };
    });
    // every tile of the row, « Plus d'outils » included (desktop), under the message box and on screen
    const tiles = [...document.querySelectorAll("#starters > li")].filter((li) => getComputedStyle(li).display !== "none");
    // a balanced grid: the rows of tiles (by their top), each row's tiles summing to the grid's width; the three
    // large cards (presentation, site, morning brief) share one band on a wide screen
    const grid = document.querySelector("#starters").getBoundingClientRect();
    const rows = new Map();
    for (const li of tiles) {
      const r = li.getBoundingClientRect();
      const k = Math.round(r.top);
      rows.set(k, [...(rows.get(k) || []), r]);
    }
    const ragged = [...rows.values()].filter((rs) => {
      const right = Math.max(...rs.map((r) => r.right));
      const left = Math.min(...rs.map((r) => r.left));
      return Math.abs(left - grid.left) > 1 || Math.abs(right - grid.right) > 1;
    }).length;
    const feat = [...document.querySelectorAll("#starters .starter.is-featured")].map((c) => ({
      k: c.dataset.starter,
      top: Math.round(c.getBoundingClientRect().top),
    }));
    return {
      ragged,
      feat,
      first: cards[0]?.k,
      visible: cards.filter((c) => c.ok).length,
      cards: cards.length,
      tilesHidden: tiles.filter((li) => li.getBoundingClientRect().top < top || li.getBoundingClientRect().bottom > innerHeight).length,
      count: tiles.length,
      promise: document.querySelector(".empty-promise")?.innerText || "",
      gone: !document.querySelector(".fi-eco, .fi-sign, .empty-lead"),
      overflow: document.documentElement.scrollWidth - innerWidth,
    };
  });
  check(
    m.first === "deck",
    `${tag}: « Présentation » is the first starter, « Site & mini-app » beside it`,
  );
  check(
    m.feat.map((f) => f.k).join() === "deck,site,brief" &&
      (opts.phone || new Set(m.feat.map((f) => f.top)).size === 1),
    `${tag}: « Brief du matin » is the third large card (${m.feat.map((f) => f.k).join(", ")})`,
  );
  if (m.ragged) await p.screenshot({ path: path.join(SHOTS, `home-ragged-${tag}.png`) });
  check(m.ragged === 0, `${tag}: a balanced grid, every row full (${m.ragged} ragged)`);
  check(
    m.visible === m.cards && m.tilesHidden === 0,
    `${tag}: ${m.visible}/${m.cards} starters on screen under the message box, ${m.tilesHidden} tile out of place`,
  );
  check(
    m.count >= 4 && m.count <= 5,
    `${tag}: one row of ${m.count} chips (4 on a phone, 5 on a desk)`,
  );
  check(
    fr
      ? /Posez une question ou joignez un fichier/.test(m.promise)
      : /Ask a question or attach a file/.test(m.promise),
    `${tag}: one prompt for a question or file`,
  );
  check(
    m.gone && m.overflow <= 0,
    `${tag}: no extra slogans, no horizontal scroll`,
  );
  await p.screenshot({ path: path.join(SHOTS, `home-empty-${tag}.png`) });
  // « / » lists the whole catalogue and filters as one types; « + Outils » opens it without the keyboard
  await p.fill("#composer-input", "/");
  const all = await p.locator("#slash-list .slash-name").allInnerTexts();
  check(
    // the commands in the interface's language (« /carte », « /meteo » in French; chat audit 4)
    (all.includes("/carte") ? ["/site", "/code", "/doc", "/carte", "/meteo"] : ["/site", "/code", "/doc", "/map", "/weather"]).every((c) =>
      all.includes(c),
    ),
    `${tag}: « / » lists ${all.length} actions`,
  );
  await p.fill("#composer-input", "/co");
  check(
    (await p.locator("#slash-list .slash-name").allInnerTexts()).includes(
      "/code",
    ),
    `${tag}: « /co » keeps /code`,
  );
  await p.keyboard.press("Enter");
  const code = await p.inputValue("#composer-input");
  check(
    fr ? /fonction Python/.test(code) : /Python function/.test(code),
    `${tag}: /code fills its request (« ${code.slice(0, 80)} »)`,
  );
  await p.fill("#composer-input", "");
  // a phone has one « + » (batch B: `[+] [Auto] … [send]`) whose menu holds « Outils et actions rapides »
  if (opts.phone) {
    await p.locator("#btn-photo").click();
    await p.locator("#plus-tools").click();
  } else await p.locator("#btn-tools").click();
  check(
    (await p.locator("#slash-list li").count()) >= 10 &&
      (opts.phone || (await p.getAttribute("#btn-tools", "aria-expanded")) === "true"),
    `${tag}: « + Outils » opens the catalogue`,
  );
  await p.screenshot({ path: path.join(SHOTS, `home-tools-${tag}.png`) });
  await p.keyboard.press("Escape");
  check(await p.locator("#slash-menu").isHidden(), `${tag}: Escape closes it`);
  // the placeholder shows concrete requests on an empty chat
  const ph = await p.getAttribute("#composer-input", "placeholder");
  check(
    !/Écrivez à Bird|Write to Bird/.test(ph),
    `${tag}: placeholder is an example (« ${ph} »)`,
  );
  // the code starter, sent: the code canvas opens (demo)
  await p.locator('#starters [data-starter="site"]').click();
  // Ctrl+Enter sends everywhere; a plain Enter is a new line on a touch screen since 3869db0
  await p.keyboard.press("Control+Enter");
  await p.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]') && document.querySelector(".turn-bird"),
    null,
    { timeout: 60000 },
  );
  // a phone: the sheet never opens by itself over the answer (docs/UX.md, lot 2); its toast opens it, or the card's
  // « Ouvrir » when the card is on screen (no toast then)
  if (opts.phone) await openReady(p);
  await p.waitForSelector("#canvas:not([hidden])", { timeout: 30000 });
  check(true, `${tag}: « Site & mini-app » opens the code canvas`);
  check(p.errors.length === 0, `${tag}: no page error ${p.errors.slice(0, 1)}`);
  check(p.external.length === 0, `${tag}: no third-party request`);
  await p.context().close();
}

async function model(browser, opts) {
  const tag = `${opts.phone ? "m360" : "d1280"}-${opts.scheme}-${opts.lang}`;
  console.log(`model ${tag}`);
  const p = await page(browser, { ...opts, hosted: "down" });
  await p
    .locator("#welcome-start")
    .click({ timeout: 2000 })
    .catch(() => {});
  const fr = opts.lang === "fr";
  // The dot shows a pause. Without a catalogue, the message box remains usable.
  check(!(await p.locator("dialog.bp-sheet[open]").count()), `${tag}: no pause sheet without a catalogue`);
  if (!opts.phone) {
    check(
      await p.locator("#btn-model.is-asleep").count(),
      `${tag}: the pill shows a pause`,
    );
    check(
      (await p.getAttribute("#btn-model", "aria-label")).includes(fr ? "indisponible" : "unavailable"),
      `${tag}: the pill's name says it`,
    );
  } else
    check(
      await p.locator("#btn-menu.is-asleep").count(),
      `${tag}: the dot sits on the menu button`,
    );
  check(
    (opts.phone || (await p.locator("#model-status").isVisible())) &&
      !/démo|demo/i.test(await p.locator("#model-status").innerText()),
    `${tag}: a calm line above the message box, never the demo beside a real model`,
  );
  // production, 29/11: the line ended with the text « false », and on a phone the last row of cards went under it
  const calm = await p.evaluate(() => {
    const line = document.querySelector("#model-status");
    // the chips sit under the message box since batch B: none may overlap the line (or go off screen)
    const l = line.hidden ? null : line.getBoundingClientRect();
    const tiles = [...document.querySelectorAll("#starters > li")].filter((li) => getComputedStyle(li).display !== "none");
    return {
      text: line.textContent,
      under: tiles.filter((li) => {
        const r = li.getBoundingClientRect();
        return r.bottom > innerHeight + 1 || (l && r.top < l.bottom - 1 && r.bottom > l.top + 1);
      }).length,
    };
  });
  check(!/false|undefined/.test(calm.text), `${tag}: the calm line holds only words (« ${calm.text} »)`);
  check(calm.under === 0, `${tag}: ${calm.under} card under the calm line`);
  // production, 29/11 (red-team review of lot 3): on a phone the dot stood alone on a line above its sentence
  const dot = await p.evaluate(() => {
    const line = document.querySelector("#model-status");
    if (line.hidden) return { ok: true };
    const d = line.querySelector(".model-status-dot").getBoundingClientRect();
    const first = line.querySelector("span:not(.model-status-dot)").getClientRects()[0];
    return { ok: d.top >= first.top - 2 && d.bottom <= first.bottom + 2, d: d.top, t: first.top };
  });
  check(dot.ok, `${tag}: the dot sits on the first line of its sentence (${JSON.stringify(dot)})`);
  // a paused model: an honest card, « Me prévenir » and « Réessayer »; never the demo (the owner's rule)
  p.plan = ["down"];
  await p.fill("#composer-input", "Bonjour");
  await p.keyboard.press("Control+Enter");
  await p.waitForSelector(".notice[data-error='endpoint_down']");
  // The composer's unsaved-chat banner can also be present outside the reply.
  const notice = p.locator(".turn-bird .notice").last();
  const card = await notice.innerText();
  check(
    !/quelques minutes|few minutes|Hugging Face/.test(card),
    `${tag}: no delay promised, no infrastructure named`,
  );
  check(
    card.includes(fr ? "Bird est momentanément indisponible" : "Bird is temporarily unavailable") &&
      card.includes(fr ? "Votre message est conservé." : "Your message is saved."),
    `${tag}: the card explains that the service is unavailable and the message is saved`,
  );
  const acts = await notice
    .locator(".notice-actions [data-act]")
    .evaluateAll((b) => b.map((x) => x.dataset.act));
  check(
    !acts.includes("try-demo") &&
      acts[0] === "notify" && // « Me prévenir » leads during a pause
      acts.includes("notify") &&
      acts.includes("retry") &&
      acts.includes("use-local"),
    `${tag}: actions ${acts.join(", ")}`,
  );
  await p.screenshot({ path: path.join(SHOTS, `model-paused-${tag}.png`) });
  await p.locator('[data-act="notify"]').click();
  check(
    /30 s/.test(await notice.innerText()),
    `${tag}: « Me prévenir » says it checks every 30 s`,
  );
  await p.locator('[data-act="stop-wait"]').click();
  // A 429 without a code pauses the retry button. Only an explicit click may resend the message.
  p.plan = ["429", "down"];
  await p.fill("#composer-input", "Encore");
  await p.keyboard.press("Control+Enter");
  await p.waitForSelector(".notice [data-until]");
  const r = await notice.innerText();
  check(
    !/HTTP 429/.test(r.split(fr ? "Détails" : "Technical")[0]) &&
      /demandes|requests/.test(r),
    `${tag}: 429 in words`,
  );
  const n = p.chats.length;
  await p.waitForTimeout(3800);
  check(p.chats.length === n, `${tag}: no automatic resend after the countdown`);
  await Promise.all([p.waitForResponse("**/api/chat"), p.locator('.notice [data-act="retry"]').last().click()]);
  check(p.chats.length === n + 1, `${tag}: retried once on request`);
  await p.waitForFunction(() => !document.querySelector('.turn-bird[aria-busy="true"]'));
  // answers already running from this network: its own words (not « too many requests »), then the same countdown
  p.plan = ["429c", "down"];
  const before = p.chats.length;
  await p.fill("#composer-input", "Encore une fois");
  await p.keyboard.press("Control+Enter");
  await p.waitForFunction(() => /déjà en cours|already running/.test([...document.querySelectorAll(".turn-bird .notice")].pop()?.innerText || ""));
  const rc = await notice.innerText();
  await p.screenshot({ path: path.join(SHOTS, `model-busy-${tag}.png`) });
  // the card's primary button (« Passer sur Bird local ») reads: its words against its own background, WCAG AA
  const ratio = await p.evaluate(() => {
    const b = [...document.querySelectorAll(".notice-error .btn-primary")].pop();
    if (!b) return null;
    const lum = (c) => {
      const [r, g, bl] = c.match(/[\d.]+/g).slice(0, 3).map((v) => {
        const x = Number(v) / 255;
        return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
    };
    const st = getComputedStyle(b);
    const [l1, l2] = [lum(st.color), lum(st.backgroundColor)].sort((x, y) => y - x);
    return (l1 + 0.05) / (l2 + 0.05);
  });
  check(ratio === null || ratio >= 4.5, `${tag}: the error card's primary button is readable (contrast ${ratio?.toFixed(1)})`);
  check(
    !/demandes en peu|requests in a short/.test(rc) && !/HTTP 429/.test(rc.split(fr ? "Détails" : "Technical")[0]) && !!(await p.$(".notice [data-until]")),
    `${tag}: concurrency_limit in its own words, with the countdown`,
  );
  await p.locator(".notice [data-until]").waitFor({ state: "detached", timeout: 5000 });
  check(p.chats.length === before + 1, `${tag}: no automatic loop on a busy network`);
  // a friendly code with the server's English text: the French sentence, the raw text folded away
  p.plan = ["422"];
  await p.fill("#composer-input", "Une image");
  const next = await p.locator(".turn-bird").count();
  await Promise.all([
    p.waitForResponse(r => r.url().endsWith("/api/chat") && r.status() === 422),
    p.keyboard.press("Control+Enter"),
  ]);
  const t422 = await p.locator(".turn-bird").nth(next).locator(".notice-text > p").first().innerText();
  check(
    fr ? /trop petite/.test(t422) : /too small to be read/.test(t422),
    `${tag}: error.image_too_small (« ${t422} »)`,
  );
  if (!opts.phone) {
    // the status dot opens the one model menu (batch B: the composer's, a dialog holding a role=menu list), not
    // the Settings page
    await p.locator("#btn-model").click();
    check(
      (await p.locator("#model-menu:not([hidden]) [role=menu] [role^=menuitem]").count()) >=
        2 && !(await p.locator('#model-menu [data-mode="demo"]').count()),
      `${tag}: model menu, without the demo beside a real model`,
    );
    check(
      await p.locator("#view-settings").isHidden(),
      `${tag}: Settings stay closed`,
    );
    await p.screenshot({ path: path.join(SHOTS, `model-menu-${tag}.png`) });
    await p.keyboard.press("Escape");
    check(
      !(await p.locator("#model-menu:not([hidden])").count()),
      `${tag}: Escape closes the menu`,
    );
  }
  check(p.errors.length === 0, `${tag}: no page error ${p.errors.slice(0, 1)}`);
  await p.context().close();
}

async function lateWelcome(browser) {
  const p = await browser.newPage({ viewport: { width: 360, height: 740 }, hasTouch: true });
  let release;
  const hold = new Promise((resolve) => { release = resolve; });
  await p.route("**/views.js*", async (route) => {
    await hold;
    await route.continue();
  });
  try {
    const loading = p.waitForRequest("**/views.js*");
    await p.goto(URL, { waitUntil: "domcontentloaded" });
    await loading;
    await p.waitForSelector("body.ready");
    await p.evaluate(() => document.getElementById("nav-settings").click());
    release();
    await p.waitForSelector('.set-rail-item[data-set-section="model"]');
    check(!(await p.locator("#welcome").isVisible()), "slow first visit keeps settings in front");
    await p.locator('.set-rail-item[data-set-section="model"]').tap();
    await p.waitForSelector("details.advanced > summary");
  } finally {
    release();
    await p.close();
  }
}

async function settings(browser, opts) {
  const tag = `${opts.phone ? "m360" : "d1280"}-${opts.scheme}-${opts.lang}`;
  console.log(`settings ${tag}`);
  const p = await page(browser, { ...opts, hosted: "ready" });
  await p
    .locator("#welcome-start")
    .click({ timeout: 2000 })
    .catch(() => {});
  await p.evaluate(() => document.querySelector("#nav-settings").click());
  // one's own server is folded under « Avancé » (lot 3, SET-06): closed until asked for
  check(
    !(await p.locator('input[name="mode"][value="user"]').isVisible()),
    `${tag}: « Mon propre serveur » folded under « Avancé »`,
  );
  // settings in sections (batch B): on a phone a list, then the « Modèle » sub-page
  if (opts.phone) await p.locator('.set-rail-item[data-set-section="model"]').click();
  await p.locator("details.advanced > summary").click();
  await p.locator('input[name="mode"][value="user"]').check();
  await p.waitForTimeout(200);
  const prefs = await p.evaluate(() =>
    JSON.parse(localStorage.getItem("bird.prefs") || "{}"),
  );
  check(
    prefs.mode !== "user",
    `${tag}: opening « Mon propre serveur » does not change the mode (${prefs.mode || "default"})`,
  );
  check(
    await p.locator("#endpoint-use").isVisible(),
    `${tag}: « Utiliser ce serveur » is offered`,
  );
  await p.locator("#endpoint-use").click();
  check(
    /valide|valid/.test(await p.locator("#endpoint-result").innerText()),
    `${tag}: no address, the mode is kept`,
  );
  await p.screenshot({ path: path.join(SHOTS, `settings-draft-${tag}.png`) });
  await backToChat(p);
  p.plan = ["ok"];
  await p.fill("#composer-input", "Bonjour");
  await Promise.all([p.waitForResponse("**/api/chat"), p.keyboard.press("Control+Enter")]);
  await p.waitForFunction(
    () => !document.querySelector('.turn-bird[aria-busy="true"]'),
    null,
    { timeout: 30000 },
  );
  check(
    p.chats.at(-1) === "server" &&
      !(await p.locator(".turn-bird .notice").count()),
    `${tag}: the chat still works`,
  );
  check(p.errors.length === 0, `${tag}: no page error ${p.errors.slice(0, 1)}`);
  await p.context().close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    await lateWelcome(browser);
    for (const opts of [
      { phone: true, scheme: "light", lang: "fr" },
      { phone: true, scheme: "dark", lang: "en" },
      { phone: false, scheme: "light", lang: "en" },
      { phone: false, scheme: "dark", lang: "fr" },
    ]) {
      await home(browser, opts);
      await model(browser, opts);
      await settings(browser, opts);
    }
  } finally {
    await browser.close();
  }
  console.log("home_quick: all checks passed");
})().catch((e) => {
  console.error(e.message || e);
  process.exit(1);
});
