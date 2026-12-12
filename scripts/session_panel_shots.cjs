// Session panel: the real page driven in Chromium on scripts/session_panel_rig.py — captures (1440 and 390, light
// and dark, French and English), checks (plain chat, summary, live rail, focus, Escape, no console error,
// no request to another origin) and timings. Usage:
//   node scripts/session_panel_shots.cjs http://127.0.0.1:9741/ seed.json outdir [--plain-only]
const { chromium } = require("playwright");
const fs = require("fs");

const [URL_, SEED, OUT] = process.argv.slice(2);
const seed = JSON.parse(fs.readFileSync(SEED, "utf8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = { checks: [], timings: {}, errors: [] };
const check = (name, ok, detail = "") => { results.checks.push({ name, ok: !!ok, detail: String(detail) }); console.log(ok ? "ok  " : "FAIL", name, detail); };

async function open(browser, { width, height, theme, lang, conv, running = false }) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, colorScheme: theme, isMobile: width < 640, hasTouch: width < 640 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => results.errors.push(`pageerror ${String(e).slice(0, 200)}`));
  page.on("console", (m) => m.type() === "error" && results.errors.push(`console ${m.text().slice(0, 200)}`));
  page.on("request", (r) => { if (!r.url().startsWith(URL_) && !r.url().startsWith("data:") && !r.url().startsWith("blob:")) results.errors.push(`third-party ${r.url().slice(0, 120)}`); });
  // the recorded backend has no model registry: the window the live deployment declares (BIRD_MODEL_35B_FAST_CONTEXT)
  await page.route("**/api/health", async (route) => {
    const r = await route.fetch();
    const body = await r.json();
    body.models = [{ id: "bird-35b-fast", label: "Bird", default: true, available: true, capabilities: { context_tokens: 32768 } }];
    await route.fulfill({ response: r, json: body });
  });
  await page.addInitScript(([c, lang, theme]) => {
    // an init script also runs in the canvas's preview frame, which is sandboxed (no same-origin): reading
    // localStorage there throws « SecurityError » — an error of this script, not of the page (seen on 11/12/2026)
    if (window.top !== window) return;
    localStorage.setItem("bird.prefs", JSON.stringify({ lang, theme, welcomed: true }));
    if (c) {
      localStorage.setItem("bird.convs", JSON.stringify([{ id: c.id, title: c.title, created: c.created, updated: c.updated, n: c.turns.length }]));
      localStorage.setItem(`bird.conv.${c.id}`, JSON.stringify(c));
      localStorage.setItem("bird.last", c.id);
      localStorage.setItem("bird.connectors", JSON.stringify([{ id: "cn1", label: "Notion", url: "https://mcp.notion.com/mcp", auth: "oauth", sealed: "v1.abc" }, { id: "cn2", label: "Context7", url: "https://mcp.context7.com/mcp", auth: "none" }]));
    }
  }, [conv, lang, theme]);
  await page.goto(URL_);
  await page.waitForSelector("#composer-input");
  if (conv) {
    await page.waitForSelector(`[data-conv="${conv.id}"]`, { state: "attached", timeout: 8000 });
    // opened as a person would: the sidebar's row (behind the menu button on a phone)
    if (!(await page.locator(`[data-conv="${conv.id}"] .conv-open`).isVisible())) await page.click("#btn-menu");
    await page.click(`[data-conv="${conv.id}"] .conv-open`);
    await page.waitForSelector(`[data-turn="t1"]`, { timeout: 8000 });
    if (running) {
      // a turn at work: the page's own state, as the stream would leave it (status, a background task running)
      await page.evaluate(async () => {
        const core = performance.getEntriesByType("resource").map((e) => e.name).find((n) => /\/core\.js$/.test(n));
        const { state } = await import(core);
        const t = state.conv.turns.find((x) => x.id === "t1");
        Object.assign(t, { status: "running", workStep: { n: 7, max: 40 } });
        t.steps[4].at = Date.now() - 754000;
        state.busy = true;
        document.dispatchEvent(new CustomEvent("bird:turn", { detail: { turn: t, conv: state.conv } }));
      });
    }
  }
  return { ctx, page };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();

  // ---- a plain chat: no chip, no request to the snapshot route
  {
    const { ctx, page } = await open(browser, { width: 1440, height: 900, theme: "light", lang: "fr", conv: null });
    let asked = 0;
    page.on("request", (r) => r.url().includes("/api/session/state") && asked++);
    await page.waitForFunction(() => !!document.getElementById("btn-session"), null, { timeout: 10000 });
    await sleep(1500);
    check("plain chat: the chip is mounted but hidden", await page.$eval("#btn-session", (el) => el.hidden));
    check("plain chat: the snapshot route is never asked", asked === 0, `asked=${asked}`);
    await page.screenshot({ path: `${OUT}/plain-1440-light.png` });
    await ctx.close();
  }
  if (process.argv.includes("--plain-only")) { await browser.close(); return; }

  for (const lang of ["fr", "en"])
    for (const theme of ["light", "dark"])
      for (const [width, height] of [[1440, 900], [390, 844]]) {
        if (lang === "en" && theme === "dark") continue;
        for (const running of [false, true]) {
          if (running && (lang === "en" || (theme === "dark" && width === 1440))) continue;
          const tag = `${running ? "work" : "done"}-${width}-${theme}-${lang}`;
          const { ctx, page } = await open(browser, { width, height, theme, lang, conv: seed[lang], running });
          await page.waitForSelector("#btn-session:not([hidden])", { timeout: 10000 });
          await sleep(700);
          await page.screenshot({ path: `${OUT}/${tag}-chip.png`, clip: { x: 0, y: 0, width, height: 64 } });
          const t0 = Date.now();
          if (!(await page.$("#session-panel:not([hidden])"))) await page.click("#btn-session");
          await page.waitForSelector("#session-panel:not([hidden]) .sp-block");
          results.timings[tag] = Date.now() - t0;
          await page.waitForSelector('[data-block="environment"]', { timeout: 8000 });
          await sleep(500);
          const mode = await page.$eval("#session-panel", (el) => el.dataset.mode);
          const blocks = await page.$$eval(".sp-block", (els) => els.map((e) => e.dataset.block));
          check(`${tag}: mode`, mode === (width < 640 ? "sheet" : running ? "rail" : "drawer"), mode);
          check(`${tag}: summary before details`, blocks.join() === "outputs,agents,tasks,environment,changes,context,connectors", blocks.join());
          await page.screenshot({ path: `${OUT}/${tag}.png` });
          if (width < 640) {
            check(`${tag}: the sheet is modal`, await page.$eval("#session-panel", (el) => el.getAttribute("aria-modal") === "true" && el.getAttribute("role") === "dialog"));
            const openBlocks = await page.$$eval(".sp-block.is-open", els => els.map(el=>el.dataset.block));
            check(`${tag}: outputs and tasks immediately visible`, openBlocks.join() === "outputs,tasks", openBlocks);
            for (const id of ["context", "outputs", "changes", "tasks"]) {
              await page.click(`[data-key="head-${id}"]`);
              await sleep(200);
              await page.screenshot({ path: `${OUT}/${tag}-${id}.png` });
            }
            // focus stays inside: Tab from the last control comes back to the first
            const inside = await page.evaluate(async () => {
              const p = document.getElementById("session-panel");
              const items = [...p.querySelectorAll("button, a[href]")].filter((x) => x.offsetParent !== null);
              items.at(-1).focus();
              return items.length;
            });
            await page.keyboard.press("Tab");
            check(`${tag}: focus trapped (${inside} controls)`, await page.evaluate(() => document.getElementById("session-panel").contains(document.activeElement)));
            const small = await page.$$eval("#session-panel button, #session-panel a[href]", (els) => els.filter((e) => e.offsetParent !== null).map((e) => [e.dataset.key || e.className, Math.round(e.getBoundingClientRect().height)]).filter(([, hh]) => hh < 44));
            check(`${tag}: targets ≥ 44 px`, small.length === 0, JSON.stringify(small));
            await page.keyboard.press("Escape");
            check(`${tag}: Escape closes`, await page.$eval("#session-panel", (el) => el.hidden));
          } else {
            const w = await page.$eval("#session-panel", (el) => Math.round(el.getBoundingClientRect().width));
            const chatRight = await page.$eval(".main", (el) => Math.round(el.getBoundingClientRect().right));
            if (running) check(`${tag}: the rail shares the width`, w === 320 && chatRight === width - 320, `${w} / ${chatRight}`);
            else check(`${tag}: the popup keeps the chat width`, w === 376 && chatRight === width, `${w} / ${chatRight}`);
            const overflow = await page.$eval("#session-panel .sp-scroll", (el) => el.scrollWidth - el.clientWidth);
            check(`${tag}: nothing overflows sideways`, overflow <= 0, overflow);
            await page.setViewportSize({ width, height: 1500 });
            await sleep(250);
            await page.locator("#session-panel").screenshot({ path: `${OUT}/${tag}-tall.png` });
            await page.setViewportSize({ width, height });
            const names = await page.$$eval("#session-panel button", (els) => els.filter((e) => !(e.getAttribute("aria-label") || e.textContent || "").trim()).length);
            check(`${tag}: every control has a name`, names === 0, names);
            if (running) {
              let stopped = false;
              await page.evaluate(() => document.addEventListener("bird:stop", () => (window.__stopped = true)));
              await page.click('[data-key^="stop-b"]');
              stopped = await page.evaluate(() => !!window.__stopped);
              check(`${tag}: ■ asks the page to stop the work`, stopped);
            }
            // drawer with a narrower window
            await page.setViewportSize({ width: 1024, height: 800 });
            await sleep(300);
            check(`${tag}: a drawer under 1280 px`, (await page.$eval("#session-panel", (el) => el.dataset.mode)) === "drawer");
            if (!running && theme === "light" && lang === "fr") await page.screenshot({ path: `${OUT}/drawer-1024-light-fr.png` });
            await page.keyboard.press("Escape");
            check(`${tag}: Escape closes the drawer`, await page.$eval("#session-panel", (el) => el.hidden));
            check(`${tag}: focus back on the chip`, await page.evaluate(() => document.activeElement?.id === "btn-session"));
          }
          await ctx.close();
        }
      }
  // ---- the canvas open: the panel never covers the preview (production defect of 11/12/2026: a 340 px drawer over
  // a 662 px canvas at 1440 px). It shares the width (rail) or stands over the chat (drawer), and is closed by default.
  for (const theme of ["light", "dark"]) {
    const tag = `canvas-${theme}`;
    const { ctx, page } = await open(browser, { width: 1440, height: 900, theme, lang: "fr", conv: seed.fr, running: true });
    const box = (sel) => page.$eval(sel, (el) => { const r = el.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right) }; });
    await page.waitForSelector("#session-panel:not([hidden])", { timeout: 10000 }); // opened by itself: Bird works on a project
    await page.click('[data-act="cv-open-a1"]');
    await page.waitForSelector("#canvas:not([hidden]) iframe", { timeout: 8000 });
    await sleep(600);
    check(`${tag}: a panel that opened by itself closes when the canvas opens`, await page.$eval("#session-panel", (el) => el.hidden));
    const alone = await box("#canvas");
    await page.screenshot({ path: `${OUT}/${tag}-1440-closed.png` });
    await page.click("#btn-session");
    await page.waitForSelector("#session-panel:not([hidden]) .sp-block");
    await sleep(600);
    let [sp, cv, frame, main] = [await box("#session-panel"), await box("#canvas"), await box("#canvas iframe"), await box(".app > .main")];
    check(`${tag}: 1440 px, three columns side by side`, (await page.$eval("#session-panel", (el) => el.dataset.mode)) === "rail" && main.r <= cv.l && cv.r <= sp.l && sp.r === 1440, JSON.stringify({ main, cv, sp }));
    check(`${tag}: 1440 px, the preview is whole`, frame.l >= cv.l && frame.r <= sp.l && cv.r - cv.l === alone.r - alone.l, JSON.stringify({ frame, before: alone, cv }));
    check(`${tag}: 1440 px, the chat keeps 420 px`, main.r - main.l >= 420, main.r - main.l);
    const bar = await page.$$eval("header.top > *", (els) => Math.max(...els.filter((e) => e.getBoundingClientRect().width).map((e) => Math.round(e.getBoundingClientRect().right))));
    check(`${tag}: 1440 px, the top bar stays inside the chat`, bar <= main.r, `${bar} / ${main.r}`);
    const [send, form] = [await box("#btn-send"), await box("#composer")];
    check(`${tag}: 1440 px, the send button stays inside the composer`, send.r <= form.r, `${send.r} / ${form.r}`);
    await page.screenshot({ path: `${OUT}/${tag}-1440-shared.png` });
    // the sidebar open as well: no room for three columns, the drawer stands over the chat
    await page.click("#btn-menu");
    await sleep(700);
    [sp, cv, frame] = [await box("#session-panel"), await box("#canvas"), await box("#canvas iframe")];
    check(`${tag}: 1440 px with the sidebar, a drawer against the canvas`, (await page.$eval("#session-panel", (el) => el.dataset.mode + (el.hasAttribute("data-cv") ? "+cv" : ""))) === "drawer+cv" && sp.r <= cv.l + 1 && frame.l >= sp.r, JSON.stringify({ sp, cv, frame }));
    if (theme === "light") await page.screenshot({ path: `${OUT}/${tag}-1440-sidebar.png` });
    await page.click("#btn-side-close"); // (a press outside the drawer also closes it: reopened below)
    await sleep(500);
    await page.setViewportSize({ width: 1024, height: 800 });
    await sleep(700);
    if (await page.$eval("#session-panel", (el) => el.hidden)) await page.click("#btn-session");
    await sleep(500);
    [sp, cv, frame] = [await box("#session-panel"), await box("#canvas"), await box("#canvas iframe")];
    check(`${tag}: 1024 px, the drawer stands over the chat, not the preview`, sp.r <= cv.l + 1 && frame.l >= sp.r && sp.l >= 0, JSON.stringify({ sp, cv, frame }));
    check(`${tag}: nothing overflows the window`, (await page.evaluate(() => document.documentElement.scrollWidth)) <= 1024);
    await page.screenshot({ path: `${OUT}/${tag}-1024-drawer.png` });
    await page.keyboard.press("Escape");
    check(`${tag}: Escape closes it, the canvas stays`, (await page.$eval("#session-panel", (el) => el.hidden)) && !(await page.$eval("#canvas", (el) => el.hidden)));
    await page.setViewportSize({ width: 1280, height: 800 });
    await sleep(400);
    await page.click("#btn-session");
    await page.waitForSelector('#session-panel[data-mode="rail"]:not([hidden])');
    for (const size of ["End", "Home"]) {
      await page.locator(".cv-resizer").press(size);
      await sleep(350);
      const fit = await page.evaluate(() => {
        const tabs = document.querySelector(".cv-tabs");
        const { left, right } = tabs.getBoundingClientRect();
        const actions = [...tabs.querySelectorAll(".cv-devices button")];
        return [tabs, document.querySelector(".cv-codebody"), document.querySelector("header.top")].every((el) => el.scrollWidth <= el.clientWidth)
          && actions.length >= 5 && actions.every((el) => {
            const rect = el.getBoundingClientRect();
            return rect.width > 0 && rect.left >= left && rect.right <= right;
          });
      });
      check(`${tag}: 1280 px, ${size} split keeps the preview actions and chat header inside their panels`, fit);
    }
    await ctx.close();
  }
  // a phone: the canvas is the whole screen (its own sheet); its header clears the top edge, its tabs stay inside
  for (const theme of ["light", "dark"]) {
    const tag = `canvas-390-${theme}`;
    const { ctx, page } = await open(browser, { width: 390, height: 844, theme, lang: "fr", conv: seed.fr });
    await page.click('[data-act="cv-open-a1"]');
    await page.waitForSelector("#canvas:not([hidden]) iframe", { timeout: 8000 });
    await sleep(500);
    check(`${tag}: the panel stays closed under the canvas`, await page.$eval("#session-panel", (el) => el.hidden));
    await page.click("#cv-tab-code");
    await sleep(300);
    const kindTop = await page.$eval(".cv-head .cv-kind", (el) => Math.round(el.getBoundingClientRect().top));
    const langRight = await page.$eval(".cv-lang", (el) => Math.round(el.getBoundingClientRect().right));
    const tabsRight = await page.$eval(".cv-tabs", (el) => Math.round(el.getBoundingClientRect().right));
    check(`${tag}: the header clears the top edge`, kindTop >= 10, kindTop);
    check(`${tag}: the language tag stays inside its row`, langRight <= tabsRight, `${langRight} / ${tabsRight}`);
    await page.screenshot({ path: `${OUT}/${tag}-code.png` });
    await ctx.close();
  }
  await browser.close();
  const bad = results.checks.filter((c) => !c.ok);
  results.summary = { checks: results.checks.length, failed: bad.length, errors: results.errors.length };
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
  console.log(JSON.stringify(results.summary), JSON.stringify(results.timings), results.errors.slice(0, 8));
})().catch((e) => { console.error(e); process.exit(1); });
