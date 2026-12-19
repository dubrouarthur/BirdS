#!/usr/bin/env node
// Run only inside the isolated Atelier worker. Chromium sees a fresh context and one preview origin.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { randomUUID } = require("node:crypto");

const started = Date.now();
function finish(info) {
  fs.writeSync(1, "BIRD-SHOT " + JSON.stringify({ ...info, ms: Date.now() - started }) + "\n");
  process.exit(info.ok ? 0 : 1);
}
// Bound the entire invocation including stalled page scripts, fonts and browser shutdown.
const watchdog = setTimeout(() => finish({ ok: false, error: "capture timed out" }), 45000);

function options([url, output, ...flags]) {
  if (!/^http:\/\/(127\.0\.0\.1|localhost):\d{2,5}(?:\/[^\s\\]*)?$/.test(url) ||
      !(Number(new URL(url).port) >= 1024)) throw Error("expected a local HTTP preview port");
  if (!output || !output.endsWith(".png")) throw Error("expected a PNG destination");
  const opts = { url: new URL(url), output, width: 1280, height: 800, wait: 0 };
  const bounds = { width: [320, 1920], height: [240, 2400], wait: [0, 10000] };
  while (flags.length) {
    const flag = flags.shift();
    if (flag === "--dark" || flag === "--full") opts[flag.slice(2)] = true;
    else {
      if (!/^--(width|height|wait)$/.test(flag)) throw Error("unknown flag");
      const key = flag.slice(2), [min, max] = bounds[key], value = flags.shift();
      if (!/^\d+$/.test(value) || +value < min || +value > max) throw Error("invalid " + key);
      opts[key] = +value;
    }
  }
  return opts;
}

function publish(dest, png) {
  // The caller clears the old picture. Never follow or overwrite a pre-existing output.
  const temp = path.join(path.dirname(dest), ".bird-shot-" + randomUUID());
  const fd = fs.openSync(temp, "wx", 0o600);
  try {
    try { fs.writeFileSync(fd, png); }
    finally { fs.closeSync(fd); }
    fs.linkSync(temp, dest);
  } finally {
    fs.unlinkSync(temp);
  }
}

async function capture(opts) {
  // The driver, too, must contact the local server directly, ignoring any shell proxy.
  for (const key of Object.keys(process.env)) {
    if (/^(?:http|https|all)_proxy$/i.test(key)) delete process.env[key];
  }
  process.env.NO_PROXY = "*";
  const { chromium } = require(process.env.BIRD_PLAYWRIGHT || "playwright-core");
  const browser = await chromium.launch({
    executablePath: process.env.BIRD_CHROMIUM || "/usr/bin/chromium",
    timeout: 9000, headless: true,
    env: { HOME: os.tmpdir(), TMPDIR: os.tmpdir(), LANG: "C.UTF-8", PATH: "/usr/bin:/bin" },
    // The browser must not make direct connections. The route below fetches allowed requests.
    args: ["--disable-dev-shm-usage", "--disable-background-networking", "--dns-prefetch-disable",
      "--host-resolver-rules=MAP * ~NOTFOUND", "--proxy-server=http://127.0.0.1:0",
      "--proxy-bypass-list=<-loopback>", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
  });
  try {
    const { width, height, url } = opts;
    const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1,
      colorScheme: opts.dark ? "dark" : "light", serviceWorkers: "block", acceptDownloads: false });
    if (context.routeWebSocket) await context.routeWebSocket("**/*", socket => socket.close());
    let blocked = 0;
    const local = u => u.origin === url.origin && !u.username && !u.password;
    await context.route("**/*", async route => {
      try {
        const request = route.request(), target = new URL(request.url());
        if (!local(target) || !["GET", "HEAD"].includes(request.method())) throw Error("not a preview resource");
        // Do not let the driver automatically follow a redirect to a different port or host.
        target.hostname = "127.0.0.1";
        const response = await route.fetch({ url: target.href, maxRedirects: 0, timeout: 8000 });
        const redirect = response.headers().location;
        if (redirect && !local(new URL(redirect, request.url()))) throw Error("off-origin redirect");
        await route.fulfill({ response });
      } catch {
        blocked++;
        await route.abort("blockedbyclient").catch(() => {});
      }
    });
    const page = await context.newPage();
    const console_errors = [], page_errors = [];
    page.on("console", msg => {
      if (msg.type() === "error" && console_errors.length < 8) console_errors.push(msg.text().slice(0, 240));
    });
    page.on("pageerror", err => {
      if (page_errors.length < 8) page_errors.push(String(err.message).slice(0, 240));
    });
    const response = await page.goto(url.href, { waitUntil: "load", timeout: 14000 });
    if (!response || !response.ok()) throw Error("preview returned HTTP " + (response?.status() || 0));
    if (opts.wait) await page.waitForTimeout(opts.wait);
    const doc = await page.evaluate(async () => {
      await Promise.race([document.fonts.ready, new Promise(resolve => setTimeout(resolve, 2000))]);
      const root = document.documentElement;
      return { title: document.title.slice(0, 240), text: (document.body?.innerText || "").slice(0, 400),
        doc_height: root.scrollHeight, overflow_px: Math.max(0, root.scrollWidth - innerWidth) };
    });
    const h = opts.full ? Math.max(height, doc.doc_height) : height;
    if (!Number.isSafeInteger(h) || h > 16000 || h * width > 16000000) throw Error("page too tall to capture");
    const png = await page.screenshot({ type: "png", animations: "disabled", timeout: 7000,
      fullPage: !!opts.full, clip: { x: 0, y: 0, width, height: h } });
    if (!local(new URL(page.url())) || png.length > 6000000 || png.readUInt32BE(16) !== width ||
        png.readUInt32BE(20) !== h) throw Error("unexpected screenshot size or navigation");
    return { png, info: { ...doc, width, height: h, console_errors, page_errors, blocked, status: response.status() } };
  } finally {
    await browser.close();
  }
}

(async () => {
  const opts = options(process.argv.slice(2));
  const { info, png } = await capture(opts);
  clearTimeout(watchdog);
  publish(opts.output, png);
  finish({ ...info, ok: true });
})().catch(err => finish({ ok: false, error: String(err.message).split("\n")[0].slice(0, 160) }));
