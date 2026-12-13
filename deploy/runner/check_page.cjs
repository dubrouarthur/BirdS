// Bird Runner's page check (POST /v1/check-page, runner.py): a page of the code canvas run in a real headless
// Chromium, the way the preview runs it, and what the browser itself reports. Runs inside the session's sandbox
// (same user, namespaces, limits and absence of network as /v1/exec), started by the service:
//   node check_page.cjs <input.json>        -> one JSON object on stdout
// input: {doc: {kind: "code", code: {files: [...]}}, bundler: {"canvas-code.js", "canvas-vendor.js", "manifest.js"},
//         frame: {html, csp}, widths: [360, 1280], shot: 0 | 360 | 1280, budget_s,
//         shots: [360, 1280] (optional), dark: true (optional)}
// The page is built by the SAME bundler as the preview (canvas-code.js, sent by Bird with each check), put in the
// preview frame's own document (canvas_web.FRAME_HTML) under the preview frame's own CSP (FRAME_CSP, as a response
// header), and three.js comes from Bird's copies baked read-only into the image (vendor/three/). Nothing reaches a
// network: every request the page makes is refused here (the CSP refuses first; the session has no interface).
// Reported (counted by the browser, never judged by eye): renders (pixels off the page's main colour, or text),
// errors with file:line (5 kept), requests the CSP refused, horizontal overflow per width, one click on each
// button and element that listens to the pointer (8 at most), and an optional small screenshot (PNG).
// ``shots`` (runner v7): screenshots for the model to look at, one per width asked (the page from its top, at most
// SHOT_MAX_H px tall, shrunk to SHOT_W px wide at most, JPEG), and with ``dark`` one more at the narrowest width with
// the system in dark mode (kept only when it differs from the light one). A client that does not ask gets none.
// ``accept`` (runner v10): acceptance checks stated by the model that wrote the page (birds/canvas/acceptance.py), each
// a few steps a person would do (press a key, click, type) and the visible change expected. Each one runs on a fresh
// load of the page at 1280 px; what comes back is what the browser observed (the step that found no element, the
// handlers that ran, whether the text or the pixels changed, the text looked for), never a judgement. The steps are
// data, checked by the service (runner.py ``accept_request``): fixed verbs, key names, short strings.
// Shares its probe and console watch with the evaluation checkers (page_probe.cjs, scripts/*_check.cjs).
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const { performance } = require("perf_hooks");
const { PROBE, watch, withProbe, wrapProps, CSP_LINE, CHROMIUM_ARGS } = require("./page_probe.cjs");

const FRAME_URL = "https://preview.bird.invalid/canvas/frame"; // never resolved: answered from memory (route)
const HEIGHT = { 360: 740, 768: 900, 1280: 800 };
const MAX_ERRORS = 5;
const MAX_CLICKS = 8;
const SHOT_BYTES = 200_000; // the screenshot's PNG, base64 excluded
const SHOT_W = 640; // a screenshot for the model: this wide at most (a 1280 px page is shrunk by half)
const SHOT_MAX_H = { 360: 1400, 768: 1400, 1280: 1600 }; // and this tall at most, from the top of the page
const SHOTS_BYTES = 160_000; // one JPEG for the model, base64 excluded (a larger one is left out)
const started = Date.now();
const out = { ok: true, widths: {}, errors: [], errors_total: 0, csp_blocked: [], csp_total: 0, network_blocked: [],
  clicks: { tried: 0, clicked: 0, errors: 0 }, external: [], vendor_missing: [], shot: null, shots: [], timed_out: false,
  accept: [], timing_ms: { launch: 0, capture: 0 } };

// Keep stage timings on the driver side. The page can neither supply labels nor access the measurements.
async function timed(stage, work) {
  const start = performance.now();
  try { return await work(); }
  finally { out.timing_ms[stage] += Math.round(performance.now() - start); }
}

// the pictures (« shot », « shots ») go to a file of their own beside the input when the service names one
// (``images_to``): its stdout keeps the last 64 000 characters only, which a screenshot alone can pass
function emit(extra = {}) {
  out.duration_ms = Date.now() - started;
  const all = { ...out, ...extra };
  if (imagesTo && (all.shot || all.shots.length)) {
    try {
      fs.writeFileSync(imagesTo, JSON.stringify({ shot: all.shot, shots: all.shots }), { flag: "wx", mode: 0o600 });
      all.images_file = true;
    } catch {
      /* written by an earlier emit, or not writable: the line below carries no picture then */
    }
    all.shot = null;
    all.shots = [];
  }
  process.stdout.write(JSON.stringify(all) + "\n");
}
let imagesTo = null;

function fail(code, message) {
  process.stdout.write(JSON.stringify({ ok: false, error: code, message: String(message).slice(0, 300) }) + "\n");
  process.exit(0);
}

// what each check adds to the page, before the page's own scripts: the console bridge of the preview frame sends
// its messages to « parent » (here the page itself, a top-level document): they are kept, with the CSP's refusals
const COLLECT = `<script>(function(){var B=window.__bird={msgs:[],csp:[]};addEventListener("message",function(e){
var d=e.data;if(d&&d.bird==="console"&&B.msgs.length<200)B.msgs.push({level:String(d.level),text:String(d.text).slice(0,600)})});
document.addEventListener("securitypolicyviolation",function(e){if(B.csp.length<50)B.csp.push({directive:String(e.effectiveDirective||e.violatedDirective),
uri:String(e.blockedURI||"").slice(0,160)})});})();</scr` + `ipt>`;

async function loadBundler(given) {
  // the bundler Bird sent (its own canvas-code.js: byte-identical to the preview's), else the copy beside the vendor
  // tree (local use); written as ES modules in this run's own /tmp
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "bird-web-"));
  fs.mkdirSync(path.join(dir, "vendor", "three"), { recursive: true });
  fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
  const web = process.env.BIRD_WEB || path.join(__dirname, "web");
  const src = (name, rel) =>
    typeof given?.[name] === "string" ? given[name] : fs.readFileSync(path.join(web, rel), "utf8");
  fs.writeFileSync(path.join(dir, "canvas-code.js"), src("canvas-code.js", "canvas-code.js"));
  fs.writeFileSync(path.join(dir, "canvas-vendor.js"), src("canvas-vendor.js", "canvas-vendor.js"));
  fs.writeFileSync(path.join(dir, "vendor", "three", "manifest.js"), src("manifest.js", "vendor/three/manifest.js"));
  const cc = await import(path.join(dir, "canvas-code.js"));
  const mf = await import(path.join(dir, "vendor", "three", "manifest.js"));
  return { cc, files: mf.THREE_FILES || {}, web };
}

/** The three.js files the page imports, from Bird's copies baked in the image (read-only): {spec: text}. */
function libsFor(b, files, web) {
  const libs = {};
  const want = [...(b.vendor || []), ...(b.vendorGlobal ? ["three:global"] : [])];
  for (const spec of want) {
    const rel = files[spec]?.[0];
    const file = rel && path.join(web, "vendor", "three", rel);
    if (!file || !path.resolve(file).startsWith(path.resolve(web, "vendor", "three") + path.sep)) {
      out.vendor_missing.push(String(spec).slice(0, 80));
      continue;
    }
    try {
      libs[spec] = fs.readFileSync(file, "utf8");
    } catch {
      out.vendor_missing.push(String(spec).slice(0, 80)); // a version of three.js this image does not carry
    }
  }
  return libs;
}

// the browser's own lines about a request it refused (the check's network rules, a local file): not an error of the
// page's JavaScript; the request is counted with the others the check refused
const NET_LINE = /net::ERR_BLOCKED_BY_CLIENT|Failed to load resource|Not allowed to load local resource/;

function addError(text, where, width, phase) {
  const s = String(where.text || text || "").replace(/\s+/g, " ").trim().slice(0, 300);
  if (NET_LINE.test(s)) {
    const u = (s.match(/(?:https?|wss?|file|data|blob):\S+/) || [s])[0].slice(0, 160);
    if (out.network_blocked.length < MAX_ERRORS && !out.network_blocked.includes(u)) out.network_blocked.push(u);
    return;
  }
  if (!s || out.errors.some((e) => e.text === s)) return; // the same error at two widths: once
  out.errors_total++;
  if (out.errors.length < MAX_ERRORS) out.errors.push({ text: s, file: where.file, line: where.line, width, phase });
}

// pixels away from the page's main colour, read from a screenshot in a blank page of its own (never the checked
// page: what the page draws cannot change this count), and the screenshot made small for the card
async function measure(analysis, png, shrinkTo) {
  return analysis.evaluate(
    async ([b64, w]) => {
      const img = new Image();
      img.src = "data:image/png;base64," + b64;
      await img.decode();
      const k = document.createElement("canvas");
      k.width = 128;
      k.height = 80;
      const c = k.getContext("2d", { willReadFrequently: true });
      c.drawImage(img, 0, 0, 128, 80);
      const px = c.getImageData(0, 0, 128, 80).data;
      const n = {};
      for (let i = 0; i < px.length; i += 4) {
        const key = (px[i] >> 4) * 256 + (px[i + 1] >> 4) * 16 + (px[i + 2] >> 4);
        n[key] = (n[key] || 0) + 1;
      }
      const painted = 1 - Math.max(...Object.values(n)) / (128 * 80);
      let small = null;
      if (w) {
        const s = document.createElement("canvas");
        s.width = Math.min(w, img.naturalWidth);
        s.height = Math.round((img.naturalHeight * s.width) / img.naturalWidth);
        s.getContext("2d").drawImage(img, 0, 0, s.width, s.height);
        small = s.toDataURL("image/png").split(",")[1];
      }
      return { painted: Math.round(painted * 1000) / 1000, small };
    },
    [png.toString("base64"), shrinkTo || 0],
  );
}

// a screenshot for the model: the page from its top (beyond the screen when it is longer), shrunk and as JPEG, read
// in the blank analysis page (the checked page never sees it); null when it would be too large or time is short
async function snap(page, analysis, width, deadline, measured) {
  const { tall, atTop } = await page.evaluate(() => ({
    tall: Math.max(document.documentElement.scrollHeight, document.body?.scrollHeight || 0),
    atTop: !window.scrollX && !window.scrollY,
  })).catch(() => ({ tall: 0, atTop: false }));
  const height = Math.max(HEIGHT[width] || 800, Math.min(tall || 0, SHOT_MAX_H[width] || 1400));
  // Use the exact frame we measured when the entire light page fits in the viewport.
  // Longer, scrolled and dark-mode pages must be captured separately.
  const png = measured && atTop && height === HEIGHT[width] ? measured :
    await page.screenshot({ type: "png", fullPage: true, clip: { x: 0, y: 0, width, height },
    timeout: Math.max(800, deadline - Date.now() - 800) });
  const jpeg = await analysis.evaluate(
    async ([b64, w]) => {
      const img = new Image();
      img.src = "data:image/png;base64," + b64;
      await img.decode();
      const s = document.createElement("canvas");
      s.width = Math.min(w, img.naturalWidth);
      s.height = Math.round((img.naturalHeight * s.width) / img.naturalWidth);
      const c = s.getContext("2d");
      c.fillStyle = "#fff";
      c.fillRect(0, 0, s.width, s.height);
      c.drawImage(img, 0, 0, s.width, s.height);
      return s.toDataURL("image/jpeg", 0.72).split(",")[1];
    },
    [png.toString("base64"), SHOT_W],
  );
  return jpeg && Buffer.byteLength(jpeg, "base64") <= SHOTS_BYTES ? jpeg : null;
}

async function checkWidth(browser, analysis, input, html, libs, width, cc, deadline) {
  const ctx = await browser.newContext({ viewport: { width, height: HEIGHT[width] || 800 }, javaScriptEnabled: true,
    acceptDownloads: false });
  const page = await ctx.newPage();
  // nothing leaves: the frame's own document is answered from memory with the preview's CSP; every other request
  // (an image, a font, a fetch the CSP let through, a navigation) is refused and counted
  await page.route("**/*", (route) => {
    const u = route.request().url();
    if (u === FRAME_URL)
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: input.frame.html,
        headers: { "Content-Security-Policy": input.frame.csp, "Cache-Control": "no-store",
          "Permissions-Policy": "camera=(), microphone=(), geolocation=(), display-capture=(), usb=(), serial=(), hid=(), bluetooth=(), payment=(), clipboard-read=()" } });
    if (out.network_blocked.length < MAX_ERRORS && !out.network_blocked.includes(u.slice(0, 160)))
      out.network_blocked.push(u.slice(0, 160));
    return route.abort("blockedbyclient");
  });
  const seen = watch(page);
  await page.goto(FRAME_URL, { timeout: Math.max(1000, deadline - Date.now()) });
  await page.evaluate(([h, l]) => window.postMessage({ bird: "render", html: h, libs: l }, "*"), [html, libs]);
  // the frame says « ready » on load; then a moment for the first frames, timers and module scripts
  const ready = Date.now();
  while (Date.now() - ready < 2500 && Date.now() < deadline - 1500) {
    const done = await page.evaluate(() => (window.__bird?.msgs || []).some((m) => m.level === "ready")).catch(() => false);
    if (done) break;
    await page.waitForTimeout(100);
  }
  await page.waitForTimeout(Math.min(600, Math.max(0, deadline - Date.now() - 1200)));
  const state = await page.evaluate(() => {
    const se = document.scrollingElement || document.documentElement;
    const vis = [...(document.body?.querySelectorAll("*") || [])].filter((e) => {
      const r = e.getBoundingClientRect();
      return r.width > 2 && r.height > 2;
    }).length;
    return { overflow: Math.max(0, Math.round(se.scrollWidth - window.innerWidth)), visible: vis,
      text: (document.body?.innerText || "").trim().length, ctx: (window.__probe?.ctx || []).slice() };
  });
  const png = await timed("capture", () => page.screenshot({ type: "png", timeout: Math.max(1000, deadline - Date.now()) }));
  const m = await timed("capture", () => measure(analysis, png, input.shot === width ? Math.min(width, 640) : 0));
  const row = { painted: m.painted, overflow_px: state.overflow, visible: state.visible, text: state.text,
    context: state.ctx.includes("webgl2") ? "webgl2" : state.ctx.find((c) => /webgl/.test(c)) || state.ctx[0] || null };
  row.rendered = m.painted >= 0.003 || (state.visible > 0 && state.text > 0);
  out.widths[width] = row;
  if (m.small && Buffer.byteLength(m.small, "base64") <= SHOT_BYTES) out.shot = { width, png: m.small };
  // the screenshots for the model (asked by ``shots``), before the clicks change the page
  const asked = Array.isArray(input.shots) ? input.shots : [];
  if (asked.includes(width) && Date.now() < deadline - 2500) {
    try {
      const light = await timed("capture", () => snap(page, analysis, width, deadline, png));
      if (light) out.shots.push({ width, scheme: "light", jpeg: light });
      if (input.dark === true && width === Math.min(...asked) && Date.now() < deadline - 2200) {
        await page.emulateMedia({ colorScheme: "dark" });
        await page.waitForTimeout(250);
        const dark = await timed("capture", () => snap(page, analysis, width, deadline));
        await page.emulateMedia({ colorScheme: "light" });
        if (dark && dark !== light) out.shots.push({ width, scheme: "dark", jpeg: dark });
      }
    } catch {
      /* no screenshot this time (time ran short): the measurements above stand */
    }
  }
  // one click on each button and element that listens to the pointer, at the widest size: the errors it throws
  if (input.clicks !== false && width === Math.max(...input.widths) && Date.now() < deadline - 1500) {
    const before = { msgs: (await collected(page)).errors.length, page: seen.errors.length };
    const n = await page.evaluate((max) => {
      const vis = (e) => {
        const r = e.getBoundingClientRect();
        const cs = getComputedStyle(e);
        return r.width > 2 && r.height > 2 && cs.visibility !== "hidden" && cs.display !== "none";
      };
      const els = [...document.querySelectorAll('button, input[type="button"], input[type="submit"], [role="button"], [onclick]')]
        .concat(window.__probe?.els || []);
      const keep = [];
      for (const e of els) if (e.isConnected && vis(e) && !keep.includes(e) && keep.length < max) keep.push(e);
      keep.forEach((e, i) => e.setAttribute("data-bird-click", String(i)));
      return keep.length;
    }, MAX_CLICKS).catch(() => 0);
    out.clicks.tried = n;
    for (let i = 0; i < n && Date.now() < deadline - 1200; i++) {
      try {
        await page.click(`[data-bird-click="${i}"]`, { timeout: 400, noWaitAfter: true });
        out.clicks.clicked++;
      } catch {
        /* covered, moved or removed by an earlier click: not an error of the page */
      }
    }
    if (n || input.scripted) await page.waitForTimeout(Math.min(300, Math.max(0, deadline - Date.now() - 1000)));
    const after = await collected(page);
    const js = (list) => list.filter((e) => !NET_LINE.test(typeof e === "string" ? e : e.text)).length;
    out.clicks.errors = Math.max(js(after.errors.slice(before.msgs)), js(seen.errors.slice(before.page)), 0);
    for (const e of after.errors.slice(before.msgs)) addError(e.text, cc.whereIs(e.text), width, "click");
  }
  const got = await collected(page);
  for (const e of got.errors) addError(e.text, cc.whereIs(e.text), width, "load");
  // an error the frame's console bridge did not carry (the page broke before it ran)
  for (const e of seen.errors)
    if (!got.errors.some((x) => x.text.includes(e.slice(0, 60)))) addError(e, { text: e, file: null, line: null }, width, "load");
  // the page's own record of what its CSP refused; the browser's console lines when the page could not keep one
  const csp = got.csp.length ? got.csp.map((c) => `${c.directive} ${c.uri}`.trim()) : seen.blocked;
  out.csp_total = Math.max(out.csp_total, csp.length);
  for (const c of csp) if (out.csp_blocked.length < MAX_ERRORS && !out.csp_blocked.includes(c.slice(0, 200))) out.csp_blocked.push(c.slice(0, 200));
  await ctx.close().catch(() => {});
}

// ---------------------------------------------------------------- acceptance checks (v10)
const ACCEPT_W = 1280;
const norm = (s) => String(s || "").toLowerCase().replace(/\s+/g, " ").trim();

// in the page: the element a step names. A CSS selector when it is one and matches something visible; else the
// control whose text, value, label, placeholder, title or id says it (exact first, then contains).
function locate([target, kind]) {
  const fold = (s) => String(s || "").toLowerCase().replace(/\s+/g, " ").trim();
  const vis = (e) => {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && cs.visibility !== "hidden" && cs.display !== "none";
  };
  const mark = (e) => {
    document.querySelectorAll("[data-bird-step]").forEach((x) => x.removeAttribute("data-bird-step"));
    e.setAttribute("data-bird-step", "1");
    return { found: true, tag: e.tagName.toLowerCase() };
  };
  const want = fold(target);
  const fields = [...document.querySelectorAll("input:not([type=hidden]):not([type=button]):not([type=submit]):not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable=''], [contenteditable=true]")].filter(vis);
  if (kind === "type" && !want) return fields[0] ? mark(fields[0]) : { found: false, seen: [] };
  if (want) {
    try {
      const hit = [...document.querySelectorAll(target)].find(vis);
      if (hit) return mark(hit);
    } catch { /* not a selector: a name then */ }
  }
  const label = (e) => {
    const out = [e.getAttribute("aria-label"), e.getAttribute("placeholder"), e.getAttribute("title"), e.getAttribute("name"), e.id, e.value && e.tagName !== "TEXTAREA" && e.type !== "text" ? e.value : ""];
    if (e.labels) for (const l of e.labels) out.push(l.innerText);
    if (kind !== "type") out.push(e.innerText);
    return out.map(fold).filter(Boolean);
  };
  const pool = kind === "type" ? fields
    : [...document.querySelectorAll('button, a[href], [role="button"], [role="tab"], [role="checkbox"], [role="switch"], input, select, summary, label, [onclick], [tabindex]')]
        .concat(window.__probe?.els || []).filter((e) => e instanceof Element && e.isConnected && vis(e));
  const exact = pool.find((e) => label(e).includes(want));
  if (exact) return mark(exact);
  const part = pool.find((e) => label(e).some((x) => x.includes(want) || (x.length > 2 && want.includes(x))));
  if (part) return mark(part);
  if (kind !== "type") {
    // any visible element whose own text is the target (a list item, a card, a cell): the smallest one
    const any = [...document.body.querySelectorAll("*")].filter((e) => vis(e) && fold(e.innerText) === want)
      .sort((a, b) => a.querySelectorAll("*").length - b.querySelectorAll("*").length)[0];
    if (any) return mark(any);
  }
  // what the page offers, named as a person reads it (the visible text first: « ajouter », not the id « add »)
  const shown = (e) => fold(kind !== "type" ? e.innerText : "") || label(e)[0] || "";
  return { found: false, seen: [...new Set(pool.map(shown).filter(Boolean))].slice(0, 10).map((x) => x.slice(0, 40)) };
}

// in the page: what a person could read (text, and what the fields hold), and how often input handlers ran
function readState() {
  // a field the check itself typed into says nothing of what the page did with the text: left out
  const vals = [...document.querySelectorAll("input:not([type=hidden]):not([type=password]), textarea, select")]
    .filter((e) => !e.hasAttribute("data-bird-typed"))
    .map((e) => (e.type === "checkbox" || e.type === "radio" ? (e.checked ? "[x]" : "[ ]") : String(e.value || ""))).join(" | ");
  const calls = Object.assign({}, window.__probe?.calls || {});
  return { text: (document.body?.innerText || "").slice(0, 6000), values: vals.slice(0, 2000), calls,
    title: document.title.slice(0, 120), raf: window.__probe?.raf || 0 };
}

const INPUT_EVENTS = ["keydown", "keyup", "keypress", "click", "pointerdown", "pointerup", "mousedown", "mouseup", "touchstart",
  "input", "change", "submit"];
// The page's visible state, element by element: its text lines and a digest of each canvas it can read.
function signature() {
  const lines = String(document.body ? document.body.innerText : "").split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 400);
  const canv = [...document.querySelectorAll("canvas")].slice(0, 6).map((c) => {
    try { const d = c.toDataURL(); let h = 0; for (let i = 0; i < d.length; i += 5) h = (h * 31 + d.charCodeAt(i)) | 0; return d.length + ":" + h; }
    catch { return "x"; }
  });
  return { lines, canv };
}
function sigDiff(a, b) {
  const out = new Set();
  if (a.lines.length !== b.lines.length) out.add("#lines");
  for (let i = 0; i < Math.min(a.lines.length, b.lines.length); i++) if (a.lines[i] !== b.lines[i]) out.add("l" + i);
  for (let i = 0; i < Math.max(a.canv.length, b.canv.length); i++) if (a.canv[i] !== b.canv[i]) out.add("c" + i);
  return out;
}
const handled = (a, b) => INPUT_EVENTS.reduce((n, k) => n + Math.max(0, (b.calls[k] || 0) - (a.calls[k] || 0)), 0);

async function acceptOne(browser, input, html, libs, cc, check, deadline) {
  const row = { name: String(check.name || "").slice(0, 80), pass: false, ran: false, why: "", facts: {} };
  const ctx = await browser.newContext({ viewport: { width: ACCEPT_W, height: HEIGHT[ACCEPT_W] }, javaScriptEnabled: true,
    acceptDownloads: false });
  try {
    const page = await ctx.newPage();
    await page.route("**/*", (route) => {
      if (route.request().url() === FRAME_URL)
        return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: input.frame.html,
          headers: { "Content-Security-Policy": input.frame.csp, "Cache-Control": "no-store" } });
      return route.abort("blockedbyclient");
    });
    page.on("dialog", (d) => d.dismiss().catch(() => {})); // an alert never holds the check
    const seen = watch(page);
    await page.goto(FRAME_URL, { timeout: Math.max(1000, deadline - Date.now()) });
    await page.evaluate(([h, l]) => window.postMessage({ bird: "render", html: h, libs: l }, "*"), [html, libs]);
    const ready = Date.now();
    while (Date.now() - ready < 2000 && Date.now() < deadline - 800) {
      const done = await page.evaluate(() => (window.__bird?.msgs || []).some((m) => m.level === "ready")).catch(() => false);
      if (done) break;
      await page.waitForTimeout(80);
    }
    await page.waitForTimeout(250);
    await page.evaluate(wrapProps).catch(() => {});
    const errs0 = { msgs: (await collected(page)).errors.length, page: seen.errors.length };
    // does the page move by itself (a game loop, an animation)? then moving pixels prove nothing about the steps
    await page.mouse.move(1, 1).catch(() => {});
    const p0 = await page.screenshot({ type: "png", timeout: 3000 });
    await page.waitForTimeout(220);
    const p1 = await page.screenshot({ type: "png", timeout: 3000 });
    const animated = !p0.equals(p1);
    // what the page changes BY ITSELF (a clock, a falling piece), element by element, over a second: a change
    // the steps are credited with must be one the page does not make alone. Live 11/12/2026: a Tetris whose board
    // stayed empty passed « play with the keyboard: changed » four times, its timer being the only thing that moved.
    let idle = null, sig1 = null;
    if (check.expect && check.expect.changed === true && Date.now() < deadline - 2400) {
      const sig0 = await page.evaluate(signature).catch(() => null);
      await page.waitForTimeout(1150);
      sig1 = await page.evaluate(signature).catch(() => null);
      idle = sig0 && sig1 ? sigDiff(sig0, sig1) : null;
    }
    const before = await page.evaluate(readState);
    row.ran = true;
    for (const st of check.steps || []) {
      if (Date.now() > deadline - 600) { row.why = "the check ran out of time before its last steps"; row.timeout = true; break; }
      if (st.do === "wait") { await page.waitForTimeout(Math.min(1500, Math.max(0, Number(st.ms) || 300))); continue; }
      if (st.do === "press") {
        const times = Math.min(20, Math.max(1, Number(st.times) || 1));
        try {
          for (let i = 0; i < times; i++) { await page.keyboard.press(String(st.key), { delay: 20 }); await page.waitForTimeout(40); }
        } catch (e) { row.why = `the key « ${String(st.key).slice(0, 20)} » is not a key name the browser knows`; break; }
        await page.waitForTimeout(120);
        continue;
      }
      const got = await page.evaluate(locate, [String(st.target || ""), st.do]).catch(() => ({ found: false, seen: [] }));
      if (!got.found) {
        row.why = `step ${st.do}: no visible element matches « ${String(st.target || "").slice(0, 60)} »`;
        row.facts.controls = got.seen || [];
        break;
      }
      try {
        if (st.do === "click") await page.click("[data-bird-step]", { timeout: 800, noWaitAfter: true });
        else if (got.tag === "select") await page.selectOption("[data-bird-step]", { label: String(st.text || "") }, { timeout: 800 })
          .catch(() => page.selectOption("[data-bird-step]", String(st.text || ""), { timeout: 800 }));
        else {
          await page.fill("[data-bird-step]", String(st.text || ""), { timeout: 800 });
          await page.evaluate(() => document.querySelector("[data-bird-step]")?.setAttribute("data-bird-typed", "1")).catch(() => {});
          if (st.enter === true) await page.press("[data-bird-step]", "Enter", { timeout: 800 });
        }
      } catch (e) {
        row.why = `step ${st.do} on « ${String(st.target || "").slice(0, 60)} » could not be done (covered, disabled or not a field)`;
        break;
      }
      await page.waitForTimeout(150);
    }
    // the pointer left where it clicked and the focus ring of a button are not a change of the page: set aside
    await page.mouse.move(1, 1).catch(() => {});
    await page.evaluate(() => {
      const a = document.activeElement;
      if (a && /^(BUTTON|A|SUMMARY)$/.test(a.tagName)) a.blur();
    }).catch(() => {});
    await page.waitForTimeout(Math.min(450, Math.max(0, deadline - Date.now() - 500)));
    const after = await page.evaluate(readState).catch(() => before);
    const p2 = await page.screenshot({ type: "png", timeout: 3000 }).catch(() => p1);
    const errors = (await collected(page)).errors.slice(errs0.msgs).map((e) => e.text)
      .concat(seen.errors.slice(errs0.page)).filter((e) => !NET_LINE.test(e));
    const jsErr = errors[0] || "";
    const all = norm(after.text + " " + after.values + " " + after.title);
    const f = row.facts;
    f.text_changed = norm(before.text + before.values) !== norm(after.text + after.values);
    f.pixels_changed = !p1.equals(p2);
    f.animated = animated;
    const ex0 = check.expect || {};
    if (typeof ex0.moving === "boolean") {
      // is the page moving by itself once the steps are done (a game running, a timer counting) or at rest (a
      // pause, a game over)? Captures a moment apart: what a person would see, whatever draws it. Up to three,
      // over about a second: a game that steps three times a second (live 11/12/2026, a snake at 3 cells/s) was
      // read « not moving » between two captures 320 ms apart, and the model redrew its grid to pass
      f.moving_after = false;
      for (let i = 0; i < 3 && !f.moving_after; i++) {
        if (i && Date.now() > deadline - 900) break;
        await page.waitForTimeout(Math.min(320, Math.max(0, deadline - Date.now() - 300)));
        const p3 = await page.screenshot({ type: "png", timeout: 3000 }).catch(() => p2);
        f.moving_after = !p2.equals(p3);
      }
    }
    f.handlers = handled(before, after);
    f.text_after = after.text.replace(/\s+/g, " ").trim().slice(0, 240);
    const ex = check.expect || {};
    if (!row.why) {
      const fails = [];
      if (jsErr) fails.push(`JavaScript error during the steps: « ${String(jsErr).replace(/\s+/g, " ").slice(0, 200)} »`);
      if (typeof ex.text === "string" && ex.text && !all.includes(norm(ex.text)))
        fails.push(`the text « ${ex.text.slice(0, 80)} » is not on the page after the steps`);
      if (typeof ex.gone === "string" && ex.gone && all.includes(norm(ex.gone)))
        fails.push(`the text « ${ex.gone.slice(0, 80)} » is still on the page after the steps`);
      if (ex.moving === true && f.moving_after === false)
        fails.push("the page is not moving after the steps (captures taken over a second are identical)");
      if (ex.moving === false && f.moving_after === true)
        fails.push("the page is still moving after the steps (captures taken a moment apart differ)");
      if (ex.changed === true) {
        let moved = f.text_changed || (f.pixels_changed && !animated) || (animated && f.handlers > 0);
        let alone = false;
        if (idle && idle.size && (check.steps || []).some((st) => st.do !== "wait")) {
          const sig2 = await page.evaluate(signature).catch(() => null);
          const step = sig2 ? sigDiff(sig1, sig2) : new Set();
          const more = [...step].some((k) => !idle.has(k));
          const live = [...step].some((k) => k[0] === "c" && idle.has(k)); // a canvas that animates: the handlers say
          f.self_changing = true;
          alone = !(more || (live && f.handlers > 0));
          moved = !alone;
        }
        if (alone)
          fails.push("only what the page changes by itself changed (a clock, a counter): the steps had no visible effect");
        else if (!moved)
          fails.push(f.handlers === 0 && (check.steps || []).some((s) => s.do !== "wait")
            ? "nothing changed on the page and no input handler of the page ran for these steps"
            : "nothing visible changed on the page after the steps");
      }
      row.why = fails.join("; ");
      row.pass = !fails.length;
    }
  } catch (e) {
    row.why = row.why || `the check could not run: ${String(e.message || e).split("\n")[0].slice(0, 160)}`;
  } finally {
    await ctx.close().catch(() => {});
  }
  return row;
}

async function collected(page) {
  const got = await page.evaluate(() => ({ msgs: (window.__bird?.msgs || []).slice(), csp: (window.__bird?.csp || []).slice() }))
    .catch(() => ({ msgs: [], csp: [] }));
  return { errors: got.msgs.filter((m) => m.level === "error"), csp: got.csp };
}

(async () => {
  const file = process.argv[2];
  let input;
  try {
    input = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (e) {
    fail("bad_input", e.message);
  }
  if (typeof input?.images_to === "string" && /^\.bird_[a-z_]+\.json$/.test(input.images_to))
    imagesTo = path.join(path.dirname(path.resolve(file)), input.images_to);
  if (!input?.doc?.code || typeof input?.frame?.html !== "string" || typeof input?.frame?.csp !== "string")
    fail("bad_input", "doc, frame.html and frame.csp are required");
  input.widths = (Array.isArray(input.widths) ? input.widths : [360, 1280]).filter((w) => HEIGHT[w]).slice(0, 3);
  if (!input.widths.length) input.widths = [360, 1280];
  const budget = Math.min(14, Math.max(3, Number(input.budget_s) || 12)) * 1000;
  const deadline = started + budget;
  // the service kills the whole run at its own deadline; this one answers first with what it has
  const guard = setTimeout(() => {
    out.timed_out = true;
    emit();
    process.exit(0);
  }, budget + 300);
  guard.unref();
  const { cc, files, web } = await loadBundler(input.bundler).catch((e) => fail("bundler", e.message));
  const b = cc.bundle(input.doc);
  if (!b?.previewable || !b.html) fail("not_previewable", "this code has no page to show");
  out.external = (b.external || []).map((x) => String(x.name).slice(0, 80)).slice(0, 8);
  const html = withProbe(b.html, COLLECT + PROBE);
  // Keep the entire observation window for delayed scripts, even when there is no button.
  input.scripted = /<script\b|\son\w+\s*=|<iframe\b/i.test(b.html);
  const libs = libsFor(b, files, web);
  let pw;
  try {
    pw = require(process.env.BIRD_PLAYWRIGHT || "playwright-core");
  } catch (e) {
    fail("no_browser", "playwright-core is not installed");
  }
  const exe = process.env.BIRD_CHROMIUM || "/usr/bin/chromium";
  // Flags (docs/RUNNER.md « Vérifier une page »): no Chromium sandbox of its own (it cannot start as « root » of the
  // session's user namespace; the session's namespaces, user and limits are the boundary), no network anywhere
  // (every host name resolves to nothing, no proxy, no background service, WebRTC limited to a proxy that does not
  // exist), shared memory in the run's own /tmp, software GL only.
  const args = CHROMIUM_ARGS;
  let browser;
  try {
    browser = await timed("launch", () => pw.chromium.launch({ executablePath: exe, args, headless: true, timeout: 8000,
      env: { ...process.env, HOME: os.tmpdir() } }));
  } catch (e) {
    fail("no_browser", `chromium did not start: ${String(e.message || e).split("\n")[0]}`);
  }
  // a blank page of its own reads the screenshots (no route needed: it asks for nothing)
  const actx = await browser.newContext();
  await actx.route("**/*", (r) => r.abort());
  const analysis = await actx.newPage();
  for (const w of input.widths) {
    if (Date.now() > deadline - 1500) {
      out.timed_out = true;
      break;
    }
    try {
      await checkWidth(browser, analysis, input, html, libs, w, cc, deadline);
    } catch (e) {
      out.widths[w] = out.widths[w] || { rendered: false, painted: null, overflow_px: null, error: String(e.message || e).split("\n")[0].slice(0, 160) };
      if (/Timeout|timed out/i.test(String(e.message))) out.timed_out = true;
    }
  }
  // the acceptance checks, each on a fresh load (the time left is shared; one not reached is said « not run »)
  const accept = Array.isArray(input.accept) ? input.accept.slice(0, 6) : [];
  for (const [i, check] of accept.entries()) {
    const left = deadline - Date.now();
    if (left < 1800) {
      out.accept.push({ name: String(check.name || "").slice(0, 80), pass: false, ran: false, why: "not run: the check's time was spent", timeout: true, facts: {} });
      continue;
    }
    const until = Math.min(deadline, Date.now() + Math.max(1800, left / (accept.length - i)) + 400);
    // a site of several pages: a check may name the page it plays on (« commande.html »); only an HTML file the
    // document holds (the bundler's own linkedPage), built as the preview builds it when a link is followed
    let pageHtml = html;
    if (typeof check.page === "string" && check.page) {
      const name = cc.linkedPage(input.doc, check.page);
      const other = name ? cc.bundle(input.doc, { page: name }) : null;
      if (!other?.html) {
        const pages = (input.doc?.code?.files || []).map((f) => String(f.name)).filter((n) => /\.html?$/i.test(n)).slice(0, 8);
        out.accept.push({ name: String(check.name || "").slice(0, 80), pass: false, ran: false,
          why: `no HTML page « ${check.page.slice(0, 60)} » in the project (its pages: ${pages.join(", ")})`, facts: {} });
        continue;
      }
      pageHtml = withProbe(other.html, COLLECT + PROBE);
    }
    out.accept.push(await acceptOne(browser, input, pageHtml, libs, cc, check, until));
  }
  const rows = input.widths.map((w) => out.widths[w]).filter(Boolean);
  out.rendered = rows.length === input.widths.length && rows.every((r) => r.rendered);
  out.fits_360 = out.widths[360] ? out.widths[360].overflow_px != null && out.widths[360].overflow_px <= 1 : null;
  out.handlers_ok = out.clicks.errors === 0;
  clearTimeout(guard);
  emit();
  await Promise.race([browser.close().catch(() => {}), new Promise((r) => setTimeout(r, 1500))]);
  process.exit(0);
})().catch((e) => fail("check_failed", String(e && e.message || e).split("\n")[0]));
