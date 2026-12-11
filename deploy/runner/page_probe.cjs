// What a headless check puts first in a page, shared by Bird Runner's page check (deploy/runner/check_page.cjs) and
// the evaluation checker of interactive pages (scripts/creative_check.cjs): which drawing contexts the page creates
// (WebGL keeps its drawing buffer so it can be read back), how many animation frames run, which elements listen to
// the pointer, and how often each input handler runs. Plain CommonJS, no dependency.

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

/** ``html`` with ``probe`` (default: PROBE) right after its head (or html, or doctype) tag, else first. */
function withProbe(html, probe = PROBE) {
  const m = html.match(/<head\b[^>]*>/i) || html.match(/<html\b[^>]*>/i) || html.match(/^\s*<!doctype[^>]*>/i);
  return m ? html.slice(0, m.index + m[0].length) + probe + html.slice(m.index + m[0].length) : probe + html;
}

// a console message the browser writes when the page's CSP refused something (a script, a style, a request)
const CSP_LINE = /Content Security Policy|Refused to (load|connect|frame|apply|execute|create)/i;

/** The page's errors and the CSP's refusals, as the browser reports them (Playwright ``page`` events): uncaught
 * errors and rejections, console.error, CSP lines apart. Returns {errors, blocked} filled as the page runs. */
function watch(page) {
  const errors = [];
  const blocked = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e).slice(0, 300)));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const s = m.text();
    if (CSP_LINE.test(s)) blocked.push(s.slice(0, 200));
    else errors.push(s.slice(0, 300));
  });
  return { errors, blocked };
}

// Chromium's flags for every page Bird Runner opens (check_page.cjs, look_site.cjs; docs/RUNNER.md « Vérifier une
// page »): no Chromium sandbox of its own (it cannot start as « root » of the session's user namespace; the session's
// namespaces, user and limits are the boundary), no network anywhere (every host name resolves to nothing, no proxy,
// no background service, WebRTC limited to a proxy that does not exist), shared memory in the run's own /tmp,
// software GL only.
const CHROMIUM_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--host-resolver-rules=MAP * ~NOTFOUND",
  "--no-proxy-server", "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability",
  "--disable-sync", "--no-pings", "--disable-breakpad", "--disable-crash-reporter", "--no-first-run",
  "--disable-default-apps", "--disable-extensions", "--metrics-recording-only", "--mute-audio",
  "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--webrtc-ip-handling-policy=disable_non_proxied_udp",
  "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
  "--disable-features=MediaRouter,OptimizationHints,Translate,AutofillServerCommunication,InterestFeedContentSuggestions,CertificateTransparencyComponentUpdater"];

module.exports = { PROBE, wrapProps, withProbe, watch, CSP_LINE, CHROMIUM_ARGS };
