#!/usr/bin/env node
// bird-shot: a screenshot and the facts of one page, from inside an Atelier machine (docs/ATELIER.md « Boîte à
// outils »). Headless Chromium (the golden image's /usr/bin/chromium) driven by the runner's own playwright-core.
//
//   bird-shot <url> <out.png> [--width 1280] [--height 800] [--full] [--wait 800] [--timeout 15000] [--dark]
//
// Prints ONE line: BIRD-SHOT {"ok", "status", "title", "width", "height", "doc_height", "overflow_px",
// "console_errors": [...], "page_errors": [...], "failed": [...], "text", "shot", "bytes", "ms"}.
// The page is reached on the machine's loopback (a dev server the session started in the background: run this
// command so that it shares that task's machine). The run has no other network: an outside address fails, said
// in "failed". Exit code 0 when the page answered 2xx/3xx and rendered, 1 otherwise, 2 on bad arguments.
"use strict";

const fs = require("fs");
const DRIVER = process.env.BIRD_PLAYWRIGHT || "/opt/bird-runner/node_modules/playwright-core";
const CHROMIUM = process.env.BIRD_CHROMIUM || "/usr/bin/chromium";

function args(argv) {
  const out = { width: 1280, height: 800, full: false, wait: 800, timeout: 15000, dark: false, pos: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--full") out.full = true;
    else if (a === "--dark") out.dark = true;
    else if (["--width", "--height", "--wait", "--timeout"].includes(a)) out[a.slice(2)] = Number(argv[++i]);
    else out.pos.push(a);
  }
  return out;
}

function say(obj, code) {
  process.stdout.write("BIRD-SHOT " + JSON.stringify(obj) + "\n");
  process.exit(code);
}

async function main() {
  const a = args(process.argv.slice(2));
  const [url, out] = a.pos;
  const okNum = (n, lo, hi) => Number.isFinite(n) && n >= lo && n <= hi;
  if (!url || !out || !/^https?:\/\//i.test(url) || !/\.(png|jpe?g)$/i.test(out) ||
      !okNum(a.width, 200, 3840) || !okNum(a.height, 200, 4000) || !okNum(a.wait, 0, 20000) ||
      !okNum(a.timeout, 1000, 60000)) {
    say({ ok: false, error: "usage: bird-shot <http(s) url> <out.png|.jpg> [--width N] [--height N] [--full] [--wait ms] [--timeout ms] [--dark]" }, 2);
  }
  const t0 = Date.now();
  const { chromium } = require(DRIVER);
  const browser = await chromium.launch({
    executablePath: CHROMIUM, headless: true,
    args: ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--no-first-run", "--disable-extensions"],
  });
  const facts = { ok: false, status: null, console_errors: [], page_errors: [], failed: [] };
  try {
    const ctx = await browser.newContext({ viewport: { width: a.width, height: a.height },
      colorScheme: a.dark ? "dark" : "light", deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    page.on("console", (m) => { if (m.type() === "error" && facts.console_errors.length < 8) facts.console_errors.push(m.text().slice(0, 300)); });
    page.on("pageerror", (e) => { if (facts.page_errors.length < 8) facts.page_errors.push(String(e && e.message || e).slice(0, 300)); });
    page.on("requestfailed", (r) => { if (facts.failed.length < 8) facts.failed.push((r.url() + " " + ((r.failure() || {}).errorText || "")).slice(0, 200)); });
    let resp = null;
    try {
      resp = await page.goto(url, { waitUntil: "load", timeout: a.timeout });
    } catch (e) {
      facts.error = String(e && e.message || e).split("\n")[0].slice(0, 300);
    }
    if (a.wait) await page.waitForTimeout(a.wait);
    facts.status = resp ? resp.status() : null;
    facts.title = (await page.title().catch(() => "")).slice(0, 200);
    const m = await page.evaluate(() => {
      const d = document.documentElement, b = document.body;
      const text = (b && b.innerText || "").replace(/\s+/g, " ").trim();
      return { doc_height: Math.max(d.scrollHeight, b ? b.scrollHeight : 0),
               overflow_px: Math.max(0, d.scrollWidth - d.clientWidth), text: text.slice(0, 600),
               elements: document.querySelectorAll("body *").length };
    }).catch(() => ({}));
    Object.assign(facts, m, { width: a.width, height: a.height });
    const type = /\.png$/i.test(out) ? "png" : "jpeg";
    await page.screenshot({ path: out, fullPage: a.full, type, ...(type === "jpeg" ? { quality: 80 } : {}) });
    facts.shot = out;
    facts.bytes = fs.statSync(out).size;
    facts.ok = facts.status !== null && facts.status < 400 && !facts.error;
  } finally {
    await browser.close().catch(() => {});
  }
  facts.ms = Date.now() - t0;
  say(facts, facts.ok ? 0 : 1);
}

main().catch((e) => say({ ok: false, error: String(e && e.message || e).split("\n")[0].slice(0, 300) }, 1));
