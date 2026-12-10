// Interactive pages (games, WebGL simulations, shaders, 3D scenes) in the real preview frame of a running Bird server
// (/canvas/frame), the way the canvas runs them: the page bundled by canvas-code.js, three.js and its addons sent from
// Bird's own copies (vendor/three/, canvas-vendor.js), no network. For each page, at 1280 px and at 360 px:
//   renders (the canvas shows something: pixels off its main colour) · JavaScript errors · requests the CSP blocked · the drawing context created (webgl2 / webgl / 2d) ·
//   frames that advance (requestAnimationFrame callbacks run, and the picture changes on its own or once played) ·
//   controls that respond (the page's own handlers run on at least one real input tried, no error on input) ·
//   horizontal overflow · the main canvas visible.
// Nothing is judged by eye: every number comes from the browser (handlers counted, pixels compared).
//   node scripts/creative_check.cjs http://127.0.0.1:9251/ docs.json [shots_dir] > report.json
// docs.json: [{"id", "doc": {code: {files}}, "probe": {"keys": ["ArrowLeft", " "], "drag": true, "click": true,
// "wheel": true, "range": true}}]. Uses the preinstalled Playwright.
const { chromium } = require("playwright");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const STATIC = path.join(__dirname, "..", "birds", "web", "static");
const SIZES = [["desk", 1280, 800], ["m360", 360, 740]];

// runs first in the page: which contexts it creates, how many animation frames run, which input handlers run
const PROBE = `<script>(function(){var W=window,P=W.__probe={ctx:[],raf:0,calls:{},errs:0,els:[]};
var g=P.g=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(t,o){
if(/webgl/.test(t))o=Object.assign({},o,{preserveDrawingBuffer:true});var c=g.call(this,t,o);
if(c&&P.ctx.indexOf(t)<0)P.ctx.push(t);return c};
var r=W.requestAnimationFrame;W.requestAnimationFrame=function(f){return r.call(W,function(t){P.raf++;return f(t)})};
var a=EventTarget.prototype.addEventListener;EventTarget.prototype.addEventListener=function(type,fn,o){
if(typeof fn!=="function")return a.call(this,type,fn,o);if(this instanceof Element&&/^(pointer|mouse|click|touch)/.test(type)&&P.els.indexOf(this)<0)P.els.push(this);var w=function(e){P.calls[type]=(P.calls[type]||0)+1;return fn.apply(this,arguments)};
fn.__p=w;return a.call(this,type,w,o)};var rm=EventTarget.prototype.removeEventListener;
EventTarget.prototype.removeEventListener=function(type,fn,o){return rm.call(this,type,fn&&fn.__p||fn,o)};
})();</scr` + `ipt>`;

// handlers set as properties (window.onkeydown = …, canvas.onpointerdown = …): wrapped once the page has set them
function wrapProps() {
  const P = window.__probe;
  const types = ["keydown", "keyup", "pointerdown", "pointermove", "pointerup", "mousedown", "mousemove", "mouseup",
    "click", "wheel", "input", "change", "touchstart"];
  const els = [window, document, document.body, ...document.querySelectorAll("canvas, input, button")];
  for (const el of els)
    for (const t of types) {
      const f = el && el["on" + t];
      if (typeof f === "function" && !f.__probed) {
        const w = function () { P.calls[t] = (P.calls[t] || 0) + 1; return f.apply(this, arguments); };
        w.__probed = true;
        el["on" + t] = w;
      }
    }
}

async function bundler() {
  return import(path.join(STATIC, "canvas-code.js"));
}

async function libsFor(b) {
  const { THREE_FILES } = await import(path.join(STATIC, "vendor", "three", "manifest.js"));
  const out = {};
  const want = [...(b.vendor || []), ...(b.vendorGlobal ? ["three:global"] : [])];
  for (const spec of want) {
    const f = THREE_FILES[spec]?.[0];
    if (f) out[spec] = fs.readFileSync(path.join(STATIC, "vendor", "three", f), "utf8");
  }
  return out;
}

function withProbe(html) {
  const m = html.match(/<head\b[^>]*>/i) || html.match(/<html\b[^>]*>/i) || html.match(/^\s*<!doctype[^>]*>/i);
  return m ? html.slice(0, m.index + m[0].length) + PROBE + html.slice(m.index + m[0].length) : PROBE + html;
}

const hash = (buf) => crypto.createHash("sha1").update(buf).digest("hex");

async function run(browser, base, html, libs, [tag, w, h], spec, shots, id) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, hasTouch: false });
  const page = await ctx.newPage();
  const errors = [];
  const blocked = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 300)));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const s = m.text();
    if (/Content Security Policy|Refused to (load|connect|frame|apply)/i.test(s)) blocked.push(s.slice(0, 200));
    else errors.push(s.slice(0, 300));
  });
  await page.goto(new URL("canvas/frame", base).href);
  await page.evaluate(([h2, l]) => window.postMessage({ bird: "render", html: h2, libs: l }, "*"), [html, libs]);
  await page.waitForTimeout(2200);
  const state = () => page.evaluate(() => {
    const P = window.__probe || { ctx: [], raf: 0, calls: {} };
    const area = (c) => c.getBoundingClientRect().width * c.getBoundingClientRect().height;
    const el = [...document.querySelectorAll("canvas")].sort((a, b) => area(b) - area(a))[0];
    const big = el && el.getBoundingClientRect();
    // what the canvas actually shows: the share of its pixels away from its dominant colour (a blank or one-colour
    // canvas is near 0); WebGL contexts keep their drawing buffer (forced in PROBE) so it can be read back here
    let painted = null;
    if (el && el.width && el.height && P.g) {
      try {
        const k = document.createElement("canvas");
        k.width = k.height = 128;
        const c2 = P.g.call(k, "2d", { willReadFrequently: true });
        c2.drawImage(el, 0, 0, 128, 128);
        const px = c2.getImageData(0, 0, 128, 128).data;
        const n = {};
        for (let i = 0; i < px.length; i += 4) {
          const key = (px[i] >> 4) * 256 + (px[i + 1] >> 4) * 16 + (px[i + 2] >> 4);
          n[key] = (n[key] || 0) + 1;
        }
        painted = 1 - Math.max(...Object.values(n)) / 16384;
      } catch (e) { painted = null; }
    }
    const se = document.scrollingElement || document.documentElement;
    return {
      ctx: P.ctx.slice(), raf: P.raf, calls: { ...P.calls },
      canvas: big ? { w: Math.round(big.width), h: Math.round(big.height), left: Math.round(big.left), top: Math.round(big.top) } : null,
      overflow: se.scrollWidth > window.innerWidth + 1,
      text: (document.body?.innerText || "").trim().length,
      painted,
      // a page without a canvas: the first visible element that listens to the pointer (a card, a bar, a button)
      target: (() => {
        for (const e of P.els || []) {
          const r = e.isConnected && e.getBoundingClientRect();
          if (r && r.width > 4 && r.height > 4 && r.top < innerHeight && r.left < innerWidth && r.bottom > 0)
            return { x: r.left + Math.min(r.width, innerWidth - r.left) / 2, y: r.top + Math.min(r.height, innerHeight - r.top) / 2 };
        }
        return null;
      })(),
    };
  });
  const s0 = await state();
  const shotA = await page.screenshot();
  await page.waitForTimeout(600);
  const shotB = await page.screenshot();
  await page.evaluate(wrapProps).catch(() => {});
  const s1 = await state();
  const before = { ...s1.calls };
  const n0 = errors.length;
  // the inputs a person gives: keys held, a drag over the main canvas (or the page), a click, a wheel turn, sliders
  const cx = s1.canvas ? s1.canvas.left + Math.min(s1.canvas.w, w) / 2 : s1.target ? s1.target.x : w / 2;
  const cy = s1.canvas ? Math.max(10, s1.canvas.top + Math.min(s1.canvas.h, h) / 2) : s1.target ? s1.target.y : h / 2;
  const tried = [];
  if (spec.keys?.length) {
    await page.mouse.click(cx, cy).catch(() => {});
    for (const k of spec.keys) {
      await page.keyboard.down(k).catch(() => {});
      await page.waitForTimeout(160);
      await page.keyboard.up(k).catch(() => {});
    }
    tried.push("keys");
  }
  if (spec.drag) {
    await page.mouse.move(cx - 60, cy);
    await page.mouse.down();
    for (let i = 0; i < 8; i++) await page.mouse.move(cx - 60 + i * 15, cy + i * 4);
    await page.mouse.up();
    tried.push("drag");
  }
  if (spec.click) {
    await page.mouse.click(cx + 20, cy - 10);
    tried.push("click");
  }
  if (spec.wheel) {
    await page.mouse.move(cx, cy);
    await page.mouse.wheel(0, 240);
    tried.push("wheel");
  }
  let ranges = 0;
  if (spec.range) {
    ranges = await page.evaluate(() => {
      const rs = [...document.querySelectorAll('input[type="range"]')];
      for (const r of rs) {
        r.value = String(Number(r.max || 100) * 0.8);
        r.dispatchEvent(new Event("input", { bubbles: true }));
        r.dispatchEvent(new Event("change", { bubbles: true }));
      }
      return rs.length;
    });
    tried.push("range");
  }
  await page.waitForTimeout(500);
  const s2 = await state();
  const shotC = await page.screenshot();
  const delta = (types) => types.reduce((n, t) => n + ((s2.calls[t] || 0) - (before[t] || 0)), 0);
  const responds = {
    keys: spec.keys?.length ? delta(["keydown", "keyup", "keypress"]) > 0 : null,
    drag: spec.drag ? delta(["pointerdown", "pointermove", "mousedown", "mousemove", "pointerup", "mouseup"]) > 0 : null,
    click: spec.click ? delta(["click", "pointerdown", "mousedown"]) > 0 : null,
    wheel: spec.wheel ? delta(["wheel"]) > 0 : null,
    range: spec.range ? ranges > 0 && delta(["input", "change"]) > 0 : null,
  };
  if (shots) {
    fs.mkdirSync(shots, { recursive: true });
    await page.screenshot({ path: path.join(shots, `${id}-${tag}.png`) });
  }
  await ctx.close();
  return {
    // a canvas page renders when its canvas shows something, at once or once played (pixels off its main colour: a
    // blank or one-colour canvas is 0); a page without canvas, when it shows text
    renders: s1.canvas ? (s1.painted === null ? true : Math.max(s1.painted, s2.painted || 0) > 0) : s0.text > 0,
    painted: s1.painted === null ? null : Math.round(s1.painted * 1000) / 1000,
    errors: [...new Set(errors)],
    errorsOnInput: errors.length - n0,
    blocked,
    context: s1.ctx.includes("webgl2") ? "webgl2" : s1.ctx.find((c) => /webgl/.test(c)) || s1.ctx[0] || null,
    frames: s1.raf - s0.raf,
    // frames advance and the picture moves, on its own or once played (a game that waits for its first key)
    animates: s1.raf > s0.raf && (hash(shotA) !== hash(shotB) || hash(shotB) !== hash(shotC)),
    responds,
    overflow: s1.overflow,
    canvas: s1.canvas,
    tried,
  };
}

(async () => {
  const [base, docsFile, shots] = process.argv.slice(2);
  const docs = JSON.parse(fs.readFileSync(docsFile, "utf8"));
  const cc = await bundler();
  const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const out = [];
  for (const { id, doc, probe } of docs) {
    const b = cc.bundle(doc);
    const html = withProbe(b.html);
    const libs = await libsFor(b);
    const row = { id, vendor: b.vendor || [], vendorGlobal: !!b.vendorGlobal, external: (b.external || []).map((x) => x.name) };
    for (const size of SIZES) row[size[0]] = await run(browser, base, html, libs, size, probe || {}, shots, id);
    const d = row.desk;
    const m = row.m360;
    const responded = Object.values(d.responds).filter((x) => x !== null);
    row.pass = {
      renders: d.renders && m.renders,
      no_js_error: !d.errors.length && !m.errors.length,
      no_csp_block: !d.blocked.length && !m.blocked.length,
      // a page that is not drawn (a dashboard of HTML and SVG, an app: probe.static) needs neither a drawing context
      // nor frames that advance
      context: !!d.context || !!probe?.static,
      frames: d.animates || !!probe?.static,
      // the page answers a person's input (at least one of the inputs tried runs its handlers), without an error
      controls: responded.some(Boolean) && !d.errorsOnInput && !m.errorsOnInput,
      fits_360: !m.overflow && (!m.canvas || m.canvas.w <= 361),
    };
    row.ok = Object.values(row.pass).every(Boolean);
    out.push(row);
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out, null, 1));
})();
