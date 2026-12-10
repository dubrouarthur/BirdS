// Bird Runner's look at a site (POST /v1/look-site, runner.py, v7): a public page that Bird's SERVER fetched through
// its egress guard (HTML + its same-site stylesheets, inlined) is drawn here in headless Chromium, offline and
// WITHOUT the site's own scripts, to see how it is designed: screenshots at 360 and 1280 px, and the design facts
// the browser itself computes (colours weighted by the area they paint, fonts weighted by the text they set, type
// scale, spacing, radius, shadows, layout, components). Runs inside the session's sandbox (same user, namespaces,
// limits and absence of network as /v1/exec and /v1/check-page), started by the service:
//   node look_site.cjs <input.json>        -> one JSON object in <input>.out (the screenshots are too large for
//                                             stdout, which the service clips), a short line on stdout
// input: {html, base, widths: [360, 1280], budget_s, quality}
// The page is answered from memory at a fake address under a CSP that allows nothing but its inline styles and
// data: pictures; JavaScript is off in the page (only Bird's own measuring code runs, through the driver); every
// request the page makes (pictures, fonts, frames) is refused and counted. Its text is data: Bird reads facts from it,
// never instructions. docs/LOOK_AT_SITE.md.
"use strict";
const fs = require("fs");
const os = require("os");
const { CHROMIUM_ARGS } = require("./page_probe.cjs");

const SITE_URL = "https://site.bird.invalid/"; // never resolved: answered from memory (route)
const CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src 'none'; " +
  "script-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'";
const HEIGHT = { 360: 740, 1280: 800 };
const MODEL_SHOT_H = 2000; // the tall view of the page sent to the model (1280 px wide, cut at this height)
const SHOT_BYTES = 900_000; // one JPEG, base64 excluded
const started = Date.now();
const out = { ok: true, widths: {}, shots: {}, facts: null, blocked: 0, timed_out: false };

function emit(extra = {}) {
  out.duration_ms = Date.now() - started;
  const full = JSON.stringify({ ...out, ...extra });
  try {
    fs.writeFileSync(`${process.argv[2]}.out`, full, { mode: 0o600 });
    process.stdout.write(JSON.stringify({ ok: out.ok, file: true, bytes: full.length }) + "\n");
  } catch (e) {
    fail("look_failed", `the result could not be written: ${e.message}`);
  }
}

function fail(code, message) {
  process.stdout.write(JSON.stringify({ ok: false, error: code, message: String(message).slice(0, 300) }) + "\n");
  process.exit(0);
}

// Runs in the page (through the driver: the page's own scripts are off). Everything is counted from computed
// styles and boxes; text is read only to quote a few headings (cut short; the server treats them as data).
function readFacts() {
  const W = innerWidth;
  const H = Math.max(document.documentElement.scrollHeight, innerHeight);
  const vis = (e, r) => {
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(e);
    return cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0.05;
  };
  const rgba = (s) => {
    const m = String(s).match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?/);
    if (!m) return null;
    let a = m[4] == null ? 1 : m[4].endsWith("%") ? parseFloat(m[4]) / 100 : parseFloat(m[4]);
    return { r: Math.round(+m[1]), g: Math.round(+m[2]), b: Math.round(+m[3]), a };
  };
  const hex = (c) => "#" + [c.r, c.g, c.b].map((x) => Math.max(0, Math.min(255, x)).toString(16).padStart(2, "0")).join("");
  const bump = (map, key, n) => { if (key) map[key] = (map[key] || 0) + n; };
  const bg = {}, fg = {}, border = {}, fonts = {}, headFonts = {}, sizes = {}, space = {}, radius = {}, shadows = {};
  const els = [...document.querySelectorAll("body *")].slice(0, 6000);
  const root = getComputedStyle(document.body);
  const pageBg = rgba(root.backgroundColor)?.a > 0.5 ? hex(rgba(root.backgroundColor))
    : rgba(getComputedStyle(document.documentElement).backgroundColor)?.a > 0.5
      ? hex(rgba(getComputedStyle(document.documentElement).backgroundColor)) : "#ffffff";
  bump(bg, pageBg, W * Math.min(H, 4000));
  let buttons = 0, cards = 0, inputs = 0, images = 0, icons = 0, links = 0, lists = 0, tables = 0, forms = 0,
    grids = 0, maxCols = 1, sticky = false, containers = {};
  for (const e of els) {
    if (e.tagName === "IMG" || e.tagName === "PICTURE" || e.tagName === "VIDEO") images++; // a picture refused here too
    const r = e.getBoundingClientRect();
    if (!vis(e, r)) continue;
    const cs = getComputedStyle(e);
    const area = Math.min(r.width, W) * Math.min(r.height, 4000);
    const b = rgba(cs.backgroundColor);
    if (b && b.a > 0.5) bump(bg, hex(b), area);
    const own = [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ");
    if (own.length) {
      const c = rgba(cs.color);
      if (c && c.a > 0.3) bump(fg, hex(c), own.length);
      const fam = cs.fontFamily.split(",")[0].replace(/["']/g, "").trim();
      bump(fonts, fam, own.length);
      if (/^H[1-3]$/.test(e.tagName)) bump(headFonts, fam, (own.length + 20) * parseFloat(cs.fontSize));
      bump(sizes, String(Math.round(parseFloat(cs.fontSize))), own.length);
    }
    const bw = parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth);
    const bc = rgba(cs.borderTopColor);
    if (bw > 0 && bc && bc.a > 0.3 && cs.borderTopStyle !== "none") bump(border, hex(bc), r.width + r.height);
    for (const p of ["paddingTop", "paddingLeft", "marginTop", "marginBottom", "rowGap", "columnGap"]) {
      const v = Math.round(parseFloat(cs[p]));
      if (v > 0 && v <= 160) bump(space, String(v), 1);
    }
    const rad = Math.round(parseFloat(cs.borderTopLeftRadius));
    if (rad > 0) bump(radius, rad >= 999 || rad >= r.height / 2 - 1 ? "pill" : String(rad), 1);
    if (cs.boxShadow && cs.boxShadow !== "none") bump(shadows, cs.boxShadow.slice(0, 120), 1);
    const tag = e.tagName;
    const role = e.getAttribute("role");
    if (tag === "BUTTON" || role === "button" || (tag === "A" && (b?.a > 0.5 || bw > 0) && rad > 0 && r.height < 80)) buttons++;
    else if (tag === "A") links++;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") inputs++;
    if (tag === "FORM") forms++;
    if (cs.backgroundImage && cs.backgroundImage.startsWith("url(")) images++;
    if (tag === "svg" || tag === "SVG") icons++;
    if (tag === "UL" || tag === "OL") lists++;
    if (tag === "TABLE") tables++;
    if ((rad > 0 || (cs.boxShadow && cs.boxShadow !== "none") || bw > 0) && r.width > 140 && r.height > 100 &&
        r.width < W * 0.7 && e.children.length >= 2) cards++;
    if (cs.position === "sticky" || cs.position === "fixed") if (r.top <= 2 && r.width > W * 0.8) sticky = true;
    const kids = [...e.children].filter((k) => { const kr = k.getBoundingClientRect(); return vis(k, kr) && kr.width > 60; });
    if (kids.length >= 3 && (cs.display.includes("grid") || (cs.display.includes("flex") && cs.flexWrap !== "nowrap") ||
        cs.display.includes("flex"))) {
      const top = Math.round(kids[0].getBoundingClientRect().top);
      const row = kids.filter((k) => Math.abs(k.getBoundingClientRect().top - top) < 4).length;
      if (row >= 3 && kids.every((k) => k.getBoundingClientRect().height > 40)) { grids++; maxCols = Math.max(maxCols, Math.min(row, 6)); }
    }
    if (r.width >= 600 && r.width < W - 40 && Math.abs(r.left + r.width / 2 - W / 2) < 4 && cs.marginLeft === cs.marginRight)
      bump(containers, String(Math.round(r.width)), 1);
  }
  const top = (m, n) => Object.entries(m).sort((a, b) => b[1] - a[1]).slice(0, n);
  const total = (m) => Object.values(m).reduce((a, b) => a + b, 0) || 1;
  const q = (sel, n = 6) => [...document.querySelectorAll(sel)].map((h) => (h.innerText || "").replace(/\s+/g, " ").trim())
    .filter(Boolean).slice(0, n).map((s) => s.slice(0, 90));
  const header = document.querySelector("header, [role=banner]");
  const nav = document.querySelector("nav, [role=navigation]");
  const h1 = document.querySelector("h1");
  const sections = document.querySelectorAll("main > section, body > section, main > div > section, section").length;
  return {
    bg: top(bg, 8).map(([k, v]) => [k, Math.round((1000 * v) / total(bg)) / 1000]),
    fg: top(fg, 6).map(([k, v]) => [k, Math.round((1000 * v) / total(fg)) / 1000]),
    border: top(border, 4).map(([k]) => k),
    fonts: top(fonts, 5).map(([k, v]) => [k, Math.round((1000 * v) / total(fonts)) / 1000]),
    heading_font: top(headFonts, 1)[0]?.[0] || null,
    sizes: top(sizes, 10).map(([k, v]) => [Number(k), v]),
    h_sizes: ["h1", "h2", "h3"].map((t) => { const x = document.querySelector(t); return x ? Math.round(parseFloat(getComputedStyle(x).fontSize)) : null; }),
    body_size: Math.round(parseFloat(getComputedStyle(document.querySelector("p") || document.body).fontSize)),
    line_height: getComputedStyle(document.querySelector("p") || document.body).lineHeight,
    space: top(space, 8).map(([k, v]) => [Number(k), v]),
    radius: top(radius, 5).map(([k, v]) => [k, v]),
    shadows: top(shadows, 3).map(([k]) => k),
    layout: { header: !!header, nav: !!nav, nav_links: nav ? nav.querySelectorAll("a").length : 0, sticky,
      hero: !!h1 && h1.getBoundingClientRect().top < innerHeight, sections, grids, max_columns: maxCols,
      footer: !!document.querySelector("footer, [role=contentinfo]"),
      container: Number(top(containers, 1)[0]?.[0] || 0) || null, height: Math.round(H) },
    components: { buttons, links, cards, forms, inputs, images, icons, lists, tables },
    title: (document.title || "").slice(0, 120),
    headings: q("h1, h2", 6),
    text: (document.body?.innerText || "").trim().length,
  };
}

async function look(browser, input, width, deadline) {
  const ctx = await browser.newContext({ viewport: { width, height: HEIGHT[width] || 800 }, javaScriptEnabled: false,
    acceptDownloads: false, serviceWorkers: "block" });
  const page = await ctx.newPage();
  await page.route("**/*", (route) => {
    const u = route.request().url();
    if (u === SITE_URL)
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: input.html,
        headers: { "Content-Security-Policy": CSP, "Cache-Control": "no-store" } });
    out.blocked++;
    // leaving the page (a refresh or a link the page follows by itself): « 204 No Content » keeps the page drawn,
    // where an aborted navigation would replace it by the browser's error page
    if (route.request().isNavigationRequest() && route.request().frame() === page.mainFrame())
      return route.fulfill({ status: 204, body: "" });
    return route.abort("blockedbyclient");
  });
  await page.goto(SITE_URL, { timeout: Math.max(1000, deadline - Date.now() - 1000), waitUntil: "load" });
  await page.waitForTimeout(Math.min(300, Math.max(0, deadline - Date.now() - 2000)));
  const box = await page.evaluate(() => {
    const se = document.scrollingElement || document.documentElement;
    return { overflow: Math.max(0, Math.round(se.scrollWidth - innerWidth)), height: Math.round(se.scrollHeight),
      text: (document.body?.innerText || "").trim().length };
  });
  out.widths[width] = { overflow_px: box.overflow, height: box.height, text: box.text };
  const shot = await page.screenshot({ type: "jpeg", quality: input.quality || 70, timeout: Math.max(1000, deadline - Date.now() - 500) });
  if (shot.length <= SHOT_BYTES) out.shots[width] = shot.toString("base64");
  if (width === 1280) {
    out.facts = await page.evaluate(readFacts);
    if (box.height > HEIGHT[1280] && Date.now() < deadline - 1500) { // taller than the screen: its tall view
      const h = Math.min(MODEL_SHOT_H, Math.max(HEIGHT[1280], box.height));
      const tall = await page.screenshot({ type: "jpeg", quality: 60, fullPage: true,
        clip: { x: 0, y: 0, width: 1280, height: h }, timeout: Math.max(1000, deadline - Date.now() - 500) }).catch(() => null);
      if (tall && tall.length <= SHOT_BYTES) out.shots.tall = tall.toString("base64");
    }
  }
  await ctx.close().catch(() => {});
}

(async () => {
  let input;
  try {
    input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
  } catch (e) {
    fail("bad_input", e.message);
  }
  if (typeof input?.html !== "string" || !input.html.trim()) fail("bad_input", "html is required");
  const widths = (Array.isArray(input.widths) ? input.widths : [1280, 360]).filter((w) => HEIGHT[w]);
  // the widest first: the facts and the tall view come from it, the phone view after if time is left
  widths.sort((a, b) => b - a);
  const budget = Math.min(14, Math.max(3, Number(input.budget_s) || 12)) * 1000;
  const deadline = started + budget;
  const guard = setTimeout(() => {
    out.timed_out = true;
    emit();
    process.exit(0);
  }, budget + 300);
  guard.unref();
  let pw;
  try {
    pw = require(process.env.BIRD_PLAYWRIGHT || "playwright-core");
  } catch {
    fail("no_browser", "playwright-core is not installed");
  }
  let browser;
  try {
    browser = await pw.chromium.launch({ executablePath: process.env.BIRD_CHROMIUM || "/usr/bin/chromium",
      args: CHROMIUM_ARGS, headless: true, timeout: 8000, env: { ...process.env, HOME: os.tmpdir() } });
  } catch (e) {
    fail("no_browser", `chromium did not start: ${String(e.message || e).split("\n")[0]}`);
  }
  for (const w of widths) {
    if (Date.now() > deadline - 1500) {
      out.timed_out = true;
      break;
    }
    try {
      await look(browser, input, w, deadline);
    } catch (e) {
      out.widths[w] = out.widths[w] || { error: String(e.message || e).split("\n")[0].slice(0, 160) };
      if (/Timeout|timed out/i.test(String(e.message))) out.timed_out = true;
    }
  }
  clearTimeout(guard);
  emit();
  await Promise.race([browser.close().catch(() => {}), new Promise((r) => setTimeout(r, 1500))]);
  process.exit(0);
})().catch((e) => fail("look_failed", String((e && e.message) || e).split("\n")[0]));
