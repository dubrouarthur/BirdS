// UX lot 3 (docs/UX.md): home controls at 1440 px, jargon in Réglages, requests of a cold and of a repeat visit
// (served from the browser cache are not counted), time to the home's cards on a slow 4G phone (150 ms, 1.6 Mb/s,
// CPU x4). Results: docs/measures/perf-2026-11-29-lot3.json (three runs each).
//   BIRD_RATE_LIMIT=0 .venv/bin/python scripts/serve.py --demo --port 9387 &
//   U=http://127.0.0.1:9387/ [ONLY=home,net,4g] node scripts/perf_measure.js
// Uses the preinstalled Playwright (require('playwright')); never run `playwright install`.
const { chromium } = require("playwright");
const { navTo } = require("../tests/e2e/nav-ui"); // the profile menu's entries (UI/UX batch B)
const URL = process.env.U || "http://127.0.0.1:9387/";
const countVisible = () => {
  const els = [
    ...document.querySelectorAll(
      "a[href],button,input:not([type=hidden]),textarea,select,[role=button],[tabindex]:not([tabindex='-1'])",
    ),
  ];
  return els
    .filter((e) => {
      const r = e.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return false;
      const cs = getComputedStyle(e);
      if (
        cs.visibility === "hidden" ||
        cs.display === "none" ||
        +cs.opacity === 0
      )
        return false;
      if (
        r.bottom < 0 ||
        r.top > innerHeight ||
        r.right < 0 ||
        r.left > innerWidth
      )
        return false;
      const x = Math.min(innerWidth - 1, Math.max(0, r.left + r.width / 2)),
        y = Math.min(innerHeight - 1, Math.max(0, r.top + r.height / 2));
      const top = document.elementFromPoint(x, y);
      if (top && !(e === top || e.contains(top) || top.contains(e)))
        return false;
      return true;
    })
    .map((e) => (e.id || e.className || e.tagName).toString().slice(0, 30));
};
(async () => {
  const b = await chromium.launch();
  const out = {};
  const only = process.env.ONLY || "home,net,4g";
  if (only.includes("home")) {
    const ctx = await b.newContext({
      viewport: { width: 1440, height: 900 },
      deviceScaleFactor: 1,
      locale: "fr-FR",
    });
    const p = await ctx.newPage();
    const errs = [];
    p.on("pageerror", (e) => errs.push(String(e)));
    p.on("console", (m) => {
      if (m.type() === "error") errs.push(m.text());
    });
    await p.goto(URL, { waitUntil: "networkidle" });
    await p.waitForTimeout(900);
    await p.keyboard.press("Escape");
    await p.waitForTimeout(500);
    const list = await p.evaluate(countVisible);
    out.homeInteractive = list.length;
    out.homeList = list.join(" | ");
    await navTo(p, "#nav-settings");
    await p.waitForTimeout(800);
    out.jargon = await p.evaluate(() => {
      const w = document
        .getElementById("view-settings-body")
        .innerText.toLowerCase();
      return [
        "endpoint",
        "vllm",
        "localstorage",
        "inference",
        "mode",
        "token",
        "nvidia",
      ].filter((j) => w.includes(j));
    });
    out.errs = errs;
    await ctx.close();
  }
  if (only.includes("net")) {
    const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } });
    for (const run of ["cold", "warm"]) {
      const p = await ctx.newPage();
      const cdp = await ctx.newCDPSession(p);
      await cdp.send("Network.enable");
      const reqs = [];
      const third = [];
      const origin = new globalThis.URL(URL).origin;
      cdp.on("Network.requestWillBeSent", (e) => {
        const u = e.request.url;
        if (!u.startsWith(origin) && !/^(data|blob):/.test(u)) third.push(u);
      });
      cdp.on("Network.responseReceived", (e) => {
        if (
          !(e.response.fromDiskCache || e.response.fromMemoryCache) &&
          !/^(data|blob):/.test(e.response.url)
        )
          reqs.push(
            e.response.status + " " + e.response.url.replace(origin, ""),
          );
      });
      await p.goto(URL, { waitUntil: "load" });
      const atLoad = reqs.length; // the first screen; what comes later is the idle preload of lazy.js
      await p.waitForTimeout(3000);
      const dcl = await p.evaluate(() =>
        Math.round(
          performance.getEntriesByType("navigation")[0]
            .domContentLoadedEventEnd,
        ),
      );
      out[run] = {
        network: reqs.length,
        firstScreen: atLoad,
        static: reqs.filter((r) => r.includes("/static/")).length,
        dcl,
        third: third.length,
        list: run === "warm" ? reqs : undefined,
      };
      if (process.env.LIST) out[run].list = reqs;
      await p.close();
    }
    await ctx.close();
  }
  if (only.includes("4g")) {
    const ctx = await b.newContext({
      viewport: { width: 360, height: 740 },
      isMobile: true,
    });
    const p = await ctx.newPage();
    const cdp = await ctx.newCDPSession(p);
    await cdp.send("Network.enable");
    await cdp.send("Network.emulateNetworkConditions", {
      offline: false,
      latency: 150,
      downloadThroughput: 1.6e6 / 8,
      uploadThroughput: 750e3 / 8,
    });
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    const t0 = Date.now();
    await p.goto(URL, { waitUntil: "commit", timeout: 120000 });
    await p.waitForFunction(
      () => document.querySelectorAll("#starters li").length > 0,
      null,
      { timeout: 60000, polling: 50 },
    );
    out.slow4gStarters = Date.now() - t0;
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(out, null, 1));
})();
