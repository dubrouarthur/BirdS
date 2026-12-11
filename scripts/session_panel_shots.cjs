// Session panel: the real page driven in Chromium on scripts/session_panel_rig.py — captures (1440 and 390, light
// and dark, French and English), checks (chip absent in a plain chat, six blocks, focus, Escape, no console error,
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
          await page.waitForFunction(() => /[0-9]/.test(document.querySelector("#btn-session").getAttribute("aria-label") || "") || true);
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
          check(`${tag}: mode`, mode === (width < 640 ? "sheet" : "rail"), mode);
          check(`${tag}: six blocks in order`, blocks.join() === "environment,context,connectors,outputs,changes,tasks", blocks.join());
          await page.screenshot({ path: `${OUT}/${tag}.png` });
          if (width < 640) {
            check(`${tag}: the sheet is modal`, await page.$eval("#session-panel", (el) => el.getAttribute("aria-modal") === "true" && el.getAttribute("role") === "dialog"));
            const openBlocks = await page.$$eval(".sp-block.is-open", (els) => els.length);
            check(`${tag}: one block open at a time`, openBlocks === 1, openBlocks);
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
            check(`${tag}: the rail pushes the chat`, w === 320 && chatRight === width - 320, `${w} / ${chatRight}`);
            const overflow = await page.$eval("#session-panel .sp-scroll", (el) => el.scrollWidth - el.clientWidth);
            check(`${tag}: nothing overflows sideways`, overflow <= 0, overflow);
            await page.setViewportSize({ width, height: 1500 });
            await sleep(250);
            await page.screenshot({ path: `${OUT}/${tag}-tall.png`, clip: { x: width - 400, y: 0, width: 400, height: 1500 } });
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
  await browser.close();
  const bad = results.checks.filter((c) => !c.ok);
  results.summary = { checks: results.checks.length, failed: bad.length, errors: results.errors.length };
  fs.writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1));
  console.log(JSON.stringify(results.summary), JSON.stringify(results.timings), results.errors.slice(0, 8));
})().catch((e) => { console.error(e); process.exit(1); });
