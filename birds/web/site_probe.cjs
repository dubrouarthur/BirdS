// Final Atelier check of an accepted snapshot. The server supplies the trusted
// preview frame and bundler. Project files only enter the sandboxed renderer.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const rows = [];
const FRAME = "https://preview.bird.invalid/canvas/frame";
const RUNNER = fs.existsSync("/opt/bird-runner/page_probe.cjs")
  ? "/opt/bird-runner" : process.env.BIRD_TEST_RUNNER_DIR || path.resolve(__dirname, "../../deploy/runner");
const widths = [360, 1280];
const deadline = Date.now() + 15900;

function finish() {
  rows.sort((a, b) => a.index - b.index || a.width - b.width);
  fs.writeSync(1, JSON.stringify({ rows }) + "\n");
  process.exit(0);
}
setTimeout(finish, 15900);

async function bundler(sources) {
  // Same three modules as deploy/runner/check_page.cjs. No imports from the project.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "bird-site-"));
  fs.mkdirSync(path.join(dir, "vendor/three"), { recursive: true });
  fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
  for (const name of ["canvas-code.js", "canvas-vendor.js", "vendor/three/manifest.js"])
    fs.writeFileSync(path.join(dir, name), sources[path.basename(name)]);
  return import(path.join(dir, "canvas-code.js"));
}

// Runs in an isolated Chromium world. Page scripts cannot replace these DOM
// methods or supply a verdict via console, messages or arbitrary page globals.
async function measure(hue, pixels) {
  if (!document.body || document.readyState !== "complete") return null;
  const root = document.scrollingElement;
  const overflow = root.scrollWidth > innerWidth + 1;
  function paint(context, image) {
    context.drawImage(image, 0, 0, context.canvas.width, context.canvas.height);
    return context.getImageData(0, 0, context.canvas.width, context.canvas.height).data;
  }
  function context(w, h) {
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    return canvas.getContext("2d", { willReadFrequently: true });
  }
  function matches(r, g, b) {
    const high = Math.max(r, g, b), low = Math.min(r, g, b), range = high - low;
    if (high < 36 || range < high * 0.12) return false;
    const h = high === r ? (g - b) / range : high === g ? 2 + (b - r) / range : 4 + (r - g) / range;
    return Math.abs((60 * h - hue + 540) % 360 - 180) <= 23;
  }
  async function background() {
    if (hue === null) return true;
    // A computed colour under an opaque overlay and a warm photo on a white
    // site are both insufficient. Check CSS and captured pixels at the same points.
    if (scrollX || scrollY) return false;
    const shot = new Image();
    shot.src = "data:image/png;base64," + pixels;
    await shot.decode();
    const w = shot.naturalWidth, h = shot.naturalHeight;
    const rgba = paint(context(w, h), shot);
    let coverage = 0;
    for (let y = 0; y < 12; y++) for (let x = 0; x < 16; x++) {
      const px = (x + .5) / 16, py = (y + .5) / 12;
      const i = 4 * (Math.floor(py * h) * w + Math.floor(px * w));
      if (!matches(rgba[i], rgba[i + 1], rgba[i + 2])) continue;
      let el = document.elementFromPoint(px * innerWidth, py * innerHeight);
      // A transparent root propagates the body's background to the viewport.
      if (el === root && getComputedStyle(root).backgroundColor === "rgba(0, 0, 0, 0)") el = document.body;
      for (; el; el = el.parentElement) {
        if (el.matches("img,svg,video,canvas,button,input,select")) break;
        const style = getComputedStyle(el);
        if (style.backgroundImage !== "none") break;
        const c = style.backgroundColor.match(/[\d.]+/g)?.map(Number);
        if (!c || c[3] === 0) continue;
        if ((c[3] ?? 1) >= .9 && el.getBoundingClientRect().width >= innerWidth / 2 && matches(...c)) coverage++;
        break;
      }
    }
    return coverage >= 24;
  }
  const visible = el => {
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    for (let p = el; p; p = p.parentElement) {
      const style = getComputedStyle(p);
      if (+style.opacity < .2 || style.filter.includes("opacity(0)")) return false;
    }
    return true;
  };
  function reveal(el) {
    const r = el.getBoundingClientRect();
    scrollTo({ top: scrollY + r.top + (r.height - innerHeight) / 2, left: 0, behavior: "instant" });
  }
  function exposed(el, rect) {
    let n = 0;
    for (const x of [.2, .5, .8]) for (const y of [.2, .5, .8]) {
      const hit = document.elementFromPoint(rect.left + rect.width * x, rect.top + rect.height * y);
      if (el.contains(hit)) n++;
    }
    return n >= 3;
  }
  async function photo(img) {
    if (img.hasAttribute("data-bird-ph") || !visible(img)) return false;
    reveal(img);
    try { await img.decode(); } catch { return false; }
    if (!img.complete || img.naturalWidth < 48 || img.naturalHeight < 48 || img.hasAttribute("data-bird-ph") ||
        !/^data:image\/(?:png|jpe?g|webp|avif|gif);base64,/i.test(img.currentSrc)) return false;
    const r = img.getBoundingClientRect();
    if (r.width < 48 || r.height < 48 || !exposed(img, r)) return false;
    // A transparent or single-colour spacer can decode successfully at any size.
    const rgba = paint(context(16, 16), img);
    let count = 0, min = 255, max = 0;
    for (let i = 0; i < rgba.length; i += 4) {
      if (rgba[i + 3] < 128) continue;
      count++;
      const l = (rgba[i] + 2 * rgba[i + 1] + rgba[i + 2]) / 4;
      max = Math.max(max, l);
      min = Math.min(min, l);
    }
    return count >= 64 && max - min >= 8;
  }
  function readable(el) {
    const style = getComputedStyle(el);
    if (parseFloat(style.fontSize) < 9) return false;
    const rgb = color => color.match(/[\d.]+/g)?.map(Number);
    const text = rgb(style.webkitTextFillColor || style.color);
    if (!text || text[3] < .2) return false;
    // A non-empty text run can still be painted in its own background colour.
    let bg = [255, 255, 255];
    for (let p = el; p; p = p.parentElement) {
      const surface = getComputedStyle(p);
      if (surface.backgroundImage !== "none") return true; // no flat colour to compare
      const color = rgb(surface.backgroundColor);
      if (color && (color[3] ?? 1) >= .9) { bg = color; break; }
    }
    return [0, 1, 2].some(i => Math.abs(text[i] - bg[i]) >= 18);
  }
  function labelled(img) {
    const figure = img.closest("figure");
    const adjacent = (img.closest("picture") || img).nextElementSibling;
    const caption = figure?.querySelector(":scope > figcaption") ||
      (adjacent?.matches("figcaption,.caption,.legende,.légende,[data-caption]") ? adjacent : null) ||
      document.getElementById(img.getAttribute("aria-describedby") || "");
    if (!caption || !visible(caption)) return false;
    reveal(caption);
    // Inspect rendered text runs. A visible wrapper around invisible text, alt
    // attributes and an unrelated heading elsewhere cannot establish a caption.
    const nodes = document.createTreeWalker(caption, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    let text = "";
    while (nodes.nextNode()) {
      const node = nodes.currentNode, parent = node.parentElement;
      if (!node.data.trim() || !visible(parent) || !readable(parent)) continue;
      range.selectNodeContents(node);
      for (const r of range.getClientRects()) {
        if (r.width >= 4 && r.height >= 8 && exposed(parent, r)) {
          text += node.data;
          break;
        }
      }
    }
    return /[\p{L}\p{N}]{2}/u.test(text) &&
      !/^(?:photo|image|caption|légende|placeholder|todo|lorem ipsum)[\s\d.:_-]*$/i.test(text.trim());
  }
  const colour = await background();
  let image = false, caption = false;
  for (const img of [...document.images].slice(0, 48)) {
    if (!await photo(img)) continue;
    image = true;
    if (labelled(img)) { caption = true; break; }
  }
  return { colour, image, caption, overflow };
}

async function inspect(ctx, frame, html, hue, width) {
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Page.enable");
  let loads = 0;
  let loaded;
  const complete = new Promise(resolve => { loaded = resolve; });
  cdp.on("Page.loadEventFired", () => { if (++loads === 2) loaded(); });
  let first = true;
  await ctx.route("**/*", route => {
    if (!first || route.request().url() !== FRAME) return route.abort("blockedbyclient");
    first = false;
    return route.fulfill({ contentType: "text/html; charset=utf-8", body: frame.html, headers: {
      "Content-Security-Policy": frame.csp, "Cache-Control": "no-store",
      "Permissions-Policy": "camera=(), microphone=(), geolocation=(), display-capture=(), usb=(), serial=(), hid=(), bluetooth=(), payment=(), clipboard-read=()",
    } });
  });
  await page.goto(FRAME);
  await page.evaluate(source => window.postMessage({ bird: "render", html: source, libs: {} }, "*"), html);
  await complete;
  await page.waitForTimeout(150);
  const { frameTree } = await cdp.send("Page.getFrameTree");
  if (frameTree.frame.url !== FRAME) return null;
  const { executionContextId } = await cdp.send("Page.createIsolatedWorld", {
    frameId: frameTree.frame.id, worldName: "bird-site",
  });
  const pixels = hue === null ? "" : (await cdp.send("Page.captureScreenshot", {
    format: "png", clip: { x: 0, y: 0, width, height: ctxHeight(width), scale: .25 },
  })).data;
  const { result } = await cdp.send("Runtime.evaluate", {
    contextId: executionContextId, returnByValue: true, awaitPromise: true,
    expression: `(${measure})(${JSON.stringify(hue)},${JSON.stringify(pixels)})`,
  });
  return result.value;
}

const ctxHeight = width => width === 360 ? 740 : 800;
async function main() {
  const raw = fs.readFileSync(process.argv[2], "utf8");
  // The final review uses its own temporary session. Discard its transfer before opening Chromium.
  if (process.argv[2] === "input.json" && process.argv[3] === "--consume") fs.unlinkSync("input.json");
  const { doc, frame, bundler: sources, pages, assets, hue } = JSON.parse(raw);
  if (!Array.isArray(pages) || pages.length > 6 || !pages.length ||
      !(hue === null || (Number.isFinite(hue) && hue >= 0 && hue < 360))) return;
  const cc = await bundler(sources);
  const pictures = new Map(Object.entries(assets || {}));
  const names = cc.filesOf(doc).filter(f => f.lang === "html" && /\.html?$/i.test(f.name)).map(f => f.name);
  const tasks = [];
  for (const [index, name] of pages.entries()) {
    if (!names.includes(name) || pages.indexOf(name) !== index ||
        names.filter(n => n.toLowerCase() === name.toLowerCase()).length !== 1) continue;
    const built = cc.bundle(doc, { page: name, assets: pictures });
    if (!built?.html || built.vendorGlobal || built.vendor?.length) continue;
    for (const width of widths) tasks.push({ index, width, html: built.html });
  }
  if (!tasks.length) return;
  const { CHROMIUM_ARGS } = require(path.join(RUNNER, "page_probe.cjs"));
  const pw = require(process.env.BIRD_PLAYWRIGHT || path.join(RUNNER, "node_modules/playwright-core"));
  const browser = await pw.chromium.launch({ executablePath: process.env.BIRD_CHROMIUM || "/usr/bin/chromium",
    args: CHROMIUM_ARGS, headless: true, timeout: 8000, env: { ...process.env, HOME: os.tmpdir() } });
  async function worker() {
    while (tasks.length && deadline - Date.now() > 500) {
      const { index, width, html } = tasks.shift();
      const ctx = await browser.newContext({ viewport: { width, height: ctxHeight(width) },
        acceptDownloads: false, serviceWorkers: "block" });
      let timer;
      try {
        const row = await Promise.race([inspect(ctx, frame, html, hue, width),
          new Promise(resolve => { timer = setTimeout(resolve, 6000); })]);
        if (row && ["colour", "image", "caption", "overflow"].every(k => typeof row[k] === "boolean"))
          rows.push({ index, width, colour: row.colour, image: row.image, caption: row.caption, overflow: row.overflow });
      } catch { /* an incomplete view is not evidence */ }
      finally {
        clearTimeout(timer);
        await ctx.close().catch(() => {});
      }
    }
  }
  try { await Promise.all([worker(), worker(), worker()]); }
  finally { await browser.close().catch(() => {}); }
}

main().then(finish, finish);
