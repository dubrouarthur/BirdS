// The local demo serves a real worksheet. Hold back the analysis to reproduce a slow or stale reply.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(process.env.BIRD_URL || "http://127.0.0.1:9241/", { waitUntil: "networkidle" });
    if (await page.locator("#welcome-start").isVisible()) await page.locator("#welcome-start").click();
    await page.addStyleTag({ url: "/static/workbook.css" });
    await page.evaluate(async () => {
      const { __test: { Viewer } } = await import("/static/workbook.js");
      const content = "Client,Total\n" + Array.from({ length: 160 }, (_, i) => "Client " + i + ",10").join("\n");
      const att = { name: "test.csv", content, encoding: "text" };
      const path = "/api/workbook/open";
      const full = await (await fetch(path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...att, lang: "fr", r0: 1, r1: 160 }),
      })).json();
      if (!full.ok || !full.sheets[0].region) throw Error("Missing worksheet analysis");
      const quick = { ...full, quick: true, audit: null, sheets: [{ ...full.sheets[0], headers: {}, region: null }] };
      const base = window.fetch;
      const frame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      window.exercise = async mode => {
        let finish, signal;
        const calls = [];
        window.fetch = (url, opts) => {
          if (url !== path) return base(url, opts);
          const body = JSON.parse(opts.body);
          calls.push("quick" in body ? body.quick : "full");
          if (body.quick) return Promise.resolve(Response.json(quick));
          signal = opts.signal;
          // Even if cancelled, allow a late response to reach the viewer's own checks.
          return new Promise(resolve => {
            finish = () => resolve(Response.json(mode === "stale" ? { ...full, version: 2 } : full));
          });
        };
        const v = new Viewer({ ...att }, "fr");
        await v.open("full");
        await frame();
        if (v.sheet.region || !v.cell(2, 1)) throw Error("Quick grid missing");
        v.select({ r: 28, c: 1 });
        v.select({ r: 32, c: 2 }, true);
        v.grid.scrollTop = 500;
        const { grid, rows } = v;
        const snapshot = () => JSON.stringify([v.sel, v.cur, v.extra, grid.scrollTop, grid.scrollLeft]);
        const before = snapshot();
        if (mode === "close") v.close();
        if (mode === "rows") v.resetRows();
        if (mode === "preview") v.previewing = { version: 2 };
        if (mode === "rebind") v.att = { ...att };
        if (mode === "edit") v.att.wb = { patches: [{ id: "edit1" }] };
        if (mode === "typing") {
          v.fbar.focus();
          v.fbar.value = "pending input";
        }
        await frame();
        finish();
        await frame();
        if (mode === "typing") {
          if (v.sheet.region || v.fbar.value !== "pending input") throw Error("Draft changed");
          v.grid.focus({ preventScroll: true });
          await frame();
          if (v.fbar.value !== "pending input") throw Error("Draft lost on blur");
        }
        const updated = !!v.sheet.region;
        if (updated && (!v.audit || !Object.keys(v.sheet.headers).length || v.rows !== rows ||
            grid !== v.grid || snapshot() !== before)) throw Error("View replaced or metadata missing");
        if (mode === "close" && !signal.aborted) throw Error("Closed view still loading");
        if (v.root) v.close();
        await frame();
        window.fetch = base;
        return { calls, updated };
      };
    });
    for (const mode of ["success", "typing", "stale", "preview", "rows", "rebind", "edit", "close"]) {
      const result = await page.evaluate(mode => window.exercise(mode), mode);
      assert.deepEqual(result, { calls: [true, "full"], updated: ["success", "typing"].includes(mode) }, mode);
    }
    assert.deepEqual(errors, []);
    console.log("workbook quick: ok");
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exitCode = 1; });
