// Bird Browser: a guarded Chromium that reads one web page per request for Bird's read_page (docs/BROWSER.md).
//
//   GET  /healthz                                   -> {ok, version, browser, concurrency, busy}
//   POST /v1/read   Authorization: Bearer <token>   {url, screenshot?: bool, lang?: "fr" | "en"}
//        -> {ok: true, url, final_url, status, title, lang, text, html, links, date, redirects, consent,
//            screenshot?: data URL (JPEG, for the model), thumb?: data URL (small JPEG, for the person),
//            blocked: {code: n}, requests, bytes, duration_ms}
//        -> {ok: false, error: code, message}   (HTTP 4xx/5xx; never the page's content)
//
// What protects (docs/BROWSER.md « Modèle de sécurité »): the token (only its SHA-256 is kept in memory, never in
// Chromium's environment); every connection of the page through the guard proxy of netguard.cjs (public addresses
// only, ports 80/443, the checked address is the one connected to); JavaScript on but no cookie, storage, cache,
// service worker, permission or download kept: one fresh browser context per request, closed after; no file:, data:
// or other scheme navigated; at most MAX_REDIRECTS redirects and MAX_NAVIGATIONS page changes; a wall-clock budget,
// a byte budget and a request budget per page; CONCURRENCY pages at a time, the next one answered « busy ».
"use strict";
const crypto = require("crypto");
const http = require("http");
const { checkUrl, resolvePublic, startProxy, Refused } = require("./netguard.cjs");
const { readPage, refuseConsent } = require("./extract.cjs");

const VERSION = 1;
const env = (k, d) => (process.env[k] === undefined || process.env[k] === "" ? d : process.env[k]);
const num = (k, d) => {
  const n = Number(env(k, d));
  return Number.isFinite(n) && n > 0 ? n : d;
};
const PORT = num("PORT", 8080);
const CONCURRENCY = num("BROWSER_CONCURRENCY", 2);
const BUDGET_MS = num("BROWSER_TIMEOUT_S", 25) * 1000;
const MAX_BYTES = num("BROWSER_MAX_MB", 25) * 1_000_000;
const MAX_REQUESTS = num("BROWSER_MAX_REQUESTS", 400);
const MAX_REDIRECTS = 5;
const MAX_NAVIGATIONS = 8;
const MAX_BODY = 8192; // bytes of a request to this service
const SHOT_BYTES = 220_000; // the model's screenshot, decoded
const THUMB_BYTES = 45_000; // the person's thumbnail, decoded
const VIEW = { width: 1280, height: 800 };
const UA = env(
  "BROWSER_USER_AGENT",
  "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
);
const UPSTREAM = env("BROWSER_UPSTREAM_PROXY", ""); // development only: an egress proxy that resolves names itself
const EXECUTABLE = env("BROWSER_CHROMIUM", "/usr/bin/chromium");

// the token: its digest only (BROWSER_TOKEN_SHA256, or the SHA-256 of BROWSER_TOKEN), and both variables taken out of
// the environment before Chromium starts (its environment is also given explicitly below)
const DIGEST = (() => {
  const given = String(env("BROWSER_TOKEN_SHA256", "")).trim().toLowerCase();
  const plain = String(env("BROWSER_TOKEN", ""));
  delete process.env.BROWSER_TOKEN;
  delete process.env.BROWSER_TOKEN_SHA256;
  if (/^[0-9a-f]{64}$/.test(given)) return Buffer.from(given, "hex");
  if (plain.length >= 24) return crypto.createHash("sha256").update(plain).digest();
  return null;
})();

function authorized(req) {
  const m = String(req.headers.authorization || "").match(/^Bearer (\S{24,512})$/);
  if (!m || !DIGEST) return false;
  return crypto.timingSafeEqual(crypto.createHash("sha256").update(m[1]).digest(), DIGEST);
}

// ---------------------------------------------------------------- Chromium

let browserP = null;
function browser() {
  if (!browserP) {
    const { chromium } = require("playwright-core");
    browserP = chromium
      .launch({
        executablePath: EXECUTABLE,
        headless: true,
        chromiumSandbox: env("BROWSER_CHROMIUM_SANDBOX", "0") === "1",
        // a default proxy that answers nothing: a context always sets its own (the page's guard proxy)
        proxy: { server: "http://127.0.0.1:9" },
        env: { PATH: process.env.PATH || "/usr/bin:/bin", HOME: env("BROWSER_HOME", "/tmp"), LANG: "C.UTF-8", TZ: "Europe/Paris" },
        args: [
          "--disable-quic",
          "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
          "--webrtc-ip-handling-policy=disable_non_proxied_udp",
          "--disable-background-networking",
          "--disable-component-update",
          "--disable-domain-reliability",
          "--disable-sync",
          "--no-pings",
          "--dns-prefetch-disable",
          "--disable-features=Translate,MediaRouter,OptimizationHints,InterestFeedContentSuggestions,AutofillServerCommunication",
          "--mute-audio",
        ],
      })
      .catch((e) => {
        browserP = null;
        throw e;
      });
    browserP.then((b) => b.on("disconnected", () => (browserP = null))).catch(() => {});
  }
  return browserP;
}

const ALLOWED_TYPES = new Set(["document", "stylesheet", "image", "script", "font", "xhr", "fetch", "other", "manifest", "texttrack"]);

async function capture(cdp, scale, quality) {
  const r = await cdp.send("Page.captureScreenshot", {
    format: "jpeg",
    quality,
    clip: { x: 0, y: 0, width: VIEW.width, height: VIEW.height, scale },
    captureBeyondViewport: false,
  });
  return r.data; // base64
}

/** A JPEG of at most ``max`` bytes at ``scale``, trying lower qualities; "" when none fits. */
async function shot(cdp, scale, max) {
  for (const q of [60, 45, 30]) {
    const b64 = await capture(cdp, scale, q);
    if (Buffer.byteLength(b64, "base64") <= max) return "data:image/jpeg;base64," + b64;
  }
  return "";
}

/** ``p`` or a « timeout » refusal after ``ms``: a page that blocks its main thread never answers an evaluate. */
function within(p, ms) {
  let t;
  const late = new Promise((_, reject) => {
    t = setTimeout(() => reject(new Refused("timeout", "the page took too long to answer")), Math.max(250, ms));
    t.unref();
  });
  return Promise.race([p, late]).finally(() => clearTimeout(t));
}

/** Closes a context even when its page is frozen; if Chromium itself does not answer, it is relaunched. */
async function dispose(context) {
  try {
    await within(context.close(), 5000);
  } catch {
    const old = browserP;
    browserP = null; // the next read starts a fresh Chromium
    if (old) old.then((b) => within(b.close(), 5000)).catch(() => {});
  }
}

async function read({ url, screenshot }) {
  const started = Date.now();
  const left = () => BUDGET_MS - (Date.now() - started);
  const target = checkUrl(url);
  // the page's own host is resolved and checked here first: a clear « private » answer, before Chromium starts
  try {
    await resolvePublic(target.hostname.replace(/^\[|\]$/g, ""));
  } catch (e) {
    if (!(UPSTREAM && e.code === "dns")) throw e;
  }
  const proxy = await startProxy({ upstream: UPSTREAM || null, maxBytes: MAX_BYTES, maxRequests: MAX_REQUESTS });
  const b = await browser();
  const context = await b.newContext({
    proxy: { server: `http://127.0.0.1:${proxy.port}` },
    userAgent: UA,
    viewport: VIEW,
    deviceScaleFactor: 1,
    locale: "fr-FR",
    timezoneId: "Europe/Paris",
    javaScriptEnabled: true,
    acceptDownloads: false,
    serviceWorkers: "block",
    permissions: [],
    bypassCSP: false,
    ignoreHTTPSErrors: false,
    extraHTTPHeaders: { "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8" },
  });
  // the budget is enforced on the page itself: at its end the context is closed, which ends a frozen page too
  const deadline = setTimeout(() => dispose(context), BUDGET_MS + 1000);
  deadline.unref();
  const blocked = {};
  const note = (code) => (blocked[code] = (blocked[code] || 0) + 1);
  let navigations = 0;
  let status = 0;
  let download = false;
  try {
    // every request the page makes: http(s) only (the proxy then checks address and port); no media, no beacons
    await context.route("**/*", (route) => {
      const req = route.request();
      let ok = /^https?:/i.test(req.url()) && ALLOWED_TYPES.has(req.resourceType());
      if (ok) {
        try {
          checkUrl(req.url());
        } catch (e) {
          ok = false;
          note(e.code || "url");
        }
      } else note(/^https?:/i.test(req.url()) ? "type" : "scheme");
      return ok ? route.continue() : route.abort("blockedbyclient");
    });
    const page = await context.newPage();
    page.on("download", (d) => {
      download = true;
      d.cancel().catch(() => {});
    });
    page.on("dialog", (d) => d.dismiss().catch(() => {}));
    page.on("popup", (p) => p.close().catch(() => {}));
    page.on("framenavigated", (f) => {
      if (f !== page.mainFrame()) return;
      navigations++;
      if (!/^https?:/i.test(f.url()) && f.url() !== "about:blank") note("scheme");
    });
    page.on("response", (r) => {
      if (r.request().isNavigationRequest() && r.frame() === page.mainFrame()) status = r.status();
    });
    let resp;
    try {
      resp = await page.goto(target.href, { waitUntil: "domcontentloaded", timeout: Math.max(3000, left() - 6000) });
    } catch (e) {
      if (download) throw new Refused("download", "the address is a file to download, not a page");
      if (proxy.stats.over) throw new Refused("too_large", "the page is too large");
      const msg = String(e && e.message || "");
      if (/Timeout/i.test(msg)) throw new Refused("timeout", "the page took too long to load");
      if (/ERR_BLOCKED_BY_CLIENT|ERR_TUNNEL_CONNECTION_FAILED|ERR_PROXY/i.test(msg) && Object.keys(proxy.stats.refused).length) {
        throw new Refused(proxy.stats.refused.private ? "private" : "blocked", "the page's address is not allowed");
      }
      throw new Refused("navigation", "the page could not be opened (" + (msg.match(/net::[A-Z_]+/) || ["error"])[0] + ")");
    }
    let redirects = 0;
    for (let r = resp && resp.request().redirectedFrom(); r; r = r.redirectedFrom()) redirects++;
    if (redirects > MAX_REDIRECTS) throw new Refused("redirects", "too many redirects");
    // let the scripts draw the page: the network calms down, or the budget's share runs out
    await page.waitForLoadState("networkidle", { timeout: Math.max(500, Math.min(5000, left() - 5000)) }).catch(() => {});
    let consent = "";
    for (const f of page.frames()) {
      if (consent || left() < 4000) break;
      consent = await within(f.evaluate(refuseConsent), Math.min(2000, left() - 3000)).catch(() => "");
    }
    if (consent) {
      await page.waitForLoadState("networkidle", { timeout: Math.max(500, Math.min(2500, left() - 4000)) }).catch(() => {});
    }
    if (navigations > MAX_NAVIGATIONS) throw new Refused("redirects", "the page keeps changing address");
    const final = page.url();
    try {
      checkUrl(final);
    } catch (e) {
      throw new Refused(e.code || "blocked", "the page went to an address that is not allowed");
    }
    const got = await within(page.evaluate(readPage, { text: 200000, html: 2000000, links: 60 }), Math.max(1500, left()));
    const out = {
      ok: true,
      url: target.href,
      final_url: final,
      status,
      redirects,
      consent: consent ? "refused" : "",
      ...got,
      blocked: { ...blocked, ...proxy.stats.refused },
      requests: proxy.stats.requests,
      bytes: proxy.stats.bytes,
    };
    if (left() > 1500) {
      const cdp = await within(context.newCDPSession(page), 2000);
      out.thumb = await within(shot(cdp, 0.375, THUMB_BYTES), Math.max(500, left())).catch(() => ""); // 480 x 300
      if (screenshot) out.screenshot = await within(shot(cdp, 0.75, SHOT_BYTES), Math.max(500, left())).catch(() => ""); // 960 x 600
    }
    out.duration_ms = Date.now() - started;
    return out;
  } finally {
    clearTimeout(deadline);
    await dispose(context);
    proxy.close();
  }
}

// ---------------------------------------------------------------- the service

let busy = 0;
const STATUS = { bad_url: 400, scheme: 400, credentials: 400, port: 400, private: 403, blocked: 403, dns: 422,
  redirects: 422, download: 422, too_large: 422, navigation: 502, timeout: 504 }; // prettier-ignore

function send(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { "Content-Type": "application/json", "Cache-Control": "no-store", "Content-Length": Buffer.byteLength(body) });
  res.end(body);
}

function log(fields) {
  // one line per read: never the URL, its query or the page's text; the site's last two labels only
  process.stdout.write(JSON.stringify({ event: "read", ...fields }) + "\n");
}

const server = http.createServer((req, res) => {
  if (req.method === "GET" && req.url === "/healthz") {
    return send(res, 200, { ok: true, version: VERSION, browser: "chromium", concurrency: CONCURRENCY, busy });
  }
  if (req.method !== "POST" || req.url !== "/v1/read") return send(res, 404, { ok: false, error: "not_found" });
  if (!authorized(req)) return send(res, 401, { ok: false, error: "unauthorized" });
  let size = 0;
  const chunks = [];
  req.on("data", (d) => {
    size += d.length;
    if (size > MAX_BODY) req.destroy();
    else chunks.push(d);
  });
  req.on("end", async () => {
    let body;
    try {
      body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    } catch {
      return send(res, 400, { ok: false, error: "bad_request", message: "JSON body expected" });
    }
    if (!body || typeof body.url !== "string" || body.url.length > 4000) {
      return send(res, 400, { ok: false, error: "bad_request", message: "url expected" });
    }
    if (busy >= CONCURRENCY) return send(res, 429, { ok: false, error: "busy", message: "the browser is busy" });
    busy++;
    const t0 = Date.now();
    let site = "";
    try {
      site = new URL(body.url).hostname.split(".").slice(-2).join(".").slice(0, 80);
    } catch {
      /* refused below */
    }
    const timer = new Promise((_, reject) =>
      setTimeout(() => reject(new Refused("timeout", "the page took too long to load")), BUDGET_MS + 5000).unref(),
    );
    // the slot is given back when the read has really ended (its context closed), even after a late answer
    let held = true;
    const release = () => {
      if (held) (held = false), busy--;
    };
    const job = read({ url: body.url, screenshot: body.screenshot === true });
    job.then(release, release);
    try {
      const out = await Promise.race([job, timer]);
      log({ site, ok: true, status: out.status, ms: Date.now() - t0, chars: out.text.length, requests: out.requests });
      send(res, 200, out);
    } catch (e) {
      const code = e instanceof Refused ? e.code : "error";
      log({ site, ok: false, error: code, ms: Date.now() - t0 });
      send(res, STATUS[code] || 500, { ok: false, error: code, message: e instanceof Refused ? e.message : "browser error" });
    } finally {
      // the read's own deadline has closed its context by now: a frozen page never keeps a slot
      if (Date.now() - t0 >= BUDGET_MS + 5000) release();
    }
  });
});

if (require.main === module) {
  if (!DIGEST) {
    process.stderr.write("BROWSER_TOKEN (24+ characters) or BROWSER_TOKEN_SHA256 is required: refusing to start\n");
    process.exit(2);
  }
  if (UPSTREAM) process.stderr.write("warning: BROWSER_UPSTREAM_PROXY is set (development only, docs/BROWSER.md)\n");
  server.headersTimeout = 10000;
  server.requestTimeout = BUDGET_MS + 15000;
  server.listen(PORT, env("HOST", "0.0.0.0"), () => process.stdout.write(`bird-browser listening on ${PORT}\n`));
  browser().catch((e) => process.stderr.write(`chromium did not start: ${e.message}\n`));
  // stopped by the platform (a redeploy): Chromium closed, then the process ends (never left holding the port)
  for (const sig of ["SIGTERM", "SIGINT"]) {
    process.on(sig, () => {
      server.close();
      const done = () => process.exit(0);
      setTimeout(done, 3000).unref();
      (browserP || Promise.resolve(null)).then((b) => b && b.close()).then(done, done);
    });
  }
}

module.exports = { server, authorized, within, dispose };
