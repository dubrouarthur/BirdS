// Our own checks of a page Bird delivered, for the multi-turn measure (scripts/multiturn_code_eval.py): the page is
// built by the preview's own bundler (birds/web/static/canvas-code.js), put in the preview frame's document
// (canvas_web.FRAME_HTML) under its CSP, with Bird's three.js copies, exactly as deploy/runner/check_page.cjs does;
// then each probe of the journey plays its steps on a fresh load and reads what the browser holds. Nothing is judged
// by eye and nothing comes from the model: the probes are the measure's, fixed in evals/multiturn_code/journeys.json.
//   node scripts/multiturn_probe.cjs input.json > out.json
// input: {frame: {html, csp}, doc: {kind: "code", code: {files: [...]}}, probes: [{name, steps: [...], ok: "expr"}]}
// steps: {do: "wait", ms} | {do: "press", key, times, gap} | {do: "hold", key, ms} | {do: "click", text: "regex"}
//        | {do: "js", code: "<expression, may be async>", as: "name"} | {do: "dark"}
// ``ok`` is a JavaScript expression over ``v`` (the values the steps stored) and ``e`` (the page's errors).
// The hook put first in the page records downloads (blobs, anchors with « download », data: links) and, on a page
// that imports three.js, the scene drawn last and the objects added to it (window.__mt).
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");

const ROOT = path.resolve(__dirname, "..");
const { PROBE, watch, withProbe, CHROMIUM_ARGS } = require(path.join(ROOT, "deploy", "runner", "page_probe.cjs"));
const FRAME_URL = "https://preview.bird.invalid/canvas/frame";
const WEB = path.join(ROOT, "birds", "web", "static");
const NET_LINE = /net::ERR_BLOCKED_BY_CLIENT|Failed to load resource|Not allowed to load local resource/;
const errs = (o) => [...new Set([...o.seen.errors, ...o.msgs].map((x) => String(x).slice(0, 300)))].filter((x) => !NET_LINE.test(x));

const HOOK = `<script>(function(){var M=window.__mt={blobs:[],links:[],adds:0,scene:null,camera:null};
var cu=URL.createObjectURL;URL.createObjectURL=function(b){var r={type:String(b&&b.type||""),size:b&&b.size||0,text:""};
if(M.blobs.length<20)M.blobs.push(r);try{if(b&&b.text)b.text().then(function(t){r.text=String(t).slice(0,400)})}catch(e){}
return cu.apply(URL,arguments)};
function rec(a){try{if(a&&a.tagName==="A"&&(a.hasAttribute("download")||/^(data|blob):/.test(a.getAttribute("href")||""))
&&M.links.length<20)M.links.push({download:String(a.getAttribute("download")||""),href:String(a.getAttribute("href")||"").slice(0,400)})}catch(e){}}
var ac=HTMLAnchorElement.prototype.click;HTMLAnchorElement.prototype.click=function(){rec(this);
if(this.hasAttribute("download"))return;return ac.apply(this,arguments)};
var de=EventTarget.prototype.dispatchEvent;EventTarget.prototype.dispatchEvent=function(ev){if(ev&&ev.type==="click")rec(this);
return de.apply(this,arguments)};
document.addEventListener("click",function(ev){var a=ev.target&&ev.target.closest&&ev.target.closest("a");if(a)rec(a)},true);
M.meshes=function(){var n=0;if(M.scene)M.scene.traverse(function(o){if(o.isMesh&&o.visible)n++});return n};
M.mark=function(){var s={};if(M.scene)M.scene.children.forEach(function(o){s[o.uuid]=[o.position.x,o.position.y,o.position.z]});
M._mark={objs:s,cam:M.camera?[M.camera.position.x,M.camera.position.y,M.camera.position.z]:null};return Object.keys(s).length};
function d(a,b){return Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])}
M.moved=function(){var m=M._mark||{objs:{}},out=[],cam=0;if(M.scene)M.scene.children.forEach(function(o){var p=m.objs[o.uuid];
if(p&&d(p,[o.position.x,o.position.y,o.position.z])>0.05)out.push({id:o.uuid,name:o.name||"",from:p,to:[o.position.x,o.position.y,o.position.z]})});
if(m.cam&&M.camera)cam=d(m.cam,[M.camera.position.x,M.camera.position.y,M.camera.position.z]);return {objs:out,cam:cam}};
M.chase=function(){var m=M._mark||{objs:{}};if(!M.scene)return null;var kids=M.scene.children.filter(function(o){return m.objs[o.uuid]});
var mv=M.moved().objs,ids={};mv.forEach(function(x){ids[x.id]=1});
var named=kids.filter(function(o){return /car|player|voiture|joueur|vehicle|hero/i.test(o.name||"")&&!/enemy|ennemi|mechant|bad|police|cop/i.test(o.name||"")})[0];
var still=kids.filter(function(o){return !ids[o.uuid]&&(o.isMesh||o.isGroup)});var cam=M.camera;
var pl=named||null;if(!pl&&cam){var best=1e9;still.forEach(function(o){var dd=d([o.position.x,o.position.y,o.position.z],[cam.position.x,cam.position.y,cam.position.z]);
if(dd<best&&dd>0.5){best=dd;pl=o}})}if(!pl)return null;var P=[pl.position.x,pl.position.y,pl.position.z],a=[];
mv.forEach(function(x){if(x.id===pl.uuid)return;var d0=d(x.from,m.objs[pl.uuid]||P),d1=d(x.to,P);a.push(d1-d0)});
return {player:pl.name||pl.type,moving:a.length,closer:a.filter(function(x){return x<-0.2}).length,further:a.filter(function(x){return x>0.2}).length}};
M.lum=function(el){var c=getComputedStyle(el).backgroundColor.match(/[\\d.]+/g)||[];if(c.length>3&&+c[3]===0)return null;
if(c.length<3)return null;var f=function(x){x/=255;return x<=0.03928?x/12.92:Math.pow((x+0.055)/1.055,2.4)};
return 0.2126*f(+c[0])+0.7152*f(+c[1])+0.0722*f(+c[2])};
M.bg=function(){var els=[document.body,document.documentElement].concat([].slice.call(document.querySelectorAll("body > *")).slice(0,4));
for(var i=0;i<els.length;i++){var l=els[i]&&M.lum(els[i]);if(l!=null)return l}return 1};
M.visible=function(el){var r=el.getBoundingClientRect(),s=getComputedStyle(el);return r.width>2&&r.height>2&&s.visibility!=="hidden"&&s.display!=="none"&&+s.opacity>0.05};
M.text=function(){return (document.body&&document.body.innerText||"")};
M.find=function(rx){rx=new RegExp(rx,"i");var c=[].slice.call(document.querySelectorAll("button,[role=button],a,input[type=button],input[type=submit],label,summary,[onclick]"));
return c.filter(function(el){var t=(el.innerText||el.value||"")+" "+(el.getAttribute("aria-label")||"")+" "+(el.getAttribute("title")||"")+" "+(el.id||"");
return rx.test(t)&&M.visible(el)})[0]||null};
M.set=function(el,v){var p=Object.getPrototypeOf(el),d=Object.getOwnPropertyDescriptor(p,"value");if(d&&d.set)d.set.call(el,v);else el.value=v;
el.dispatchEvent(new Event("input",{bubbles:true}));el.dispatchEvent(new Event("change",{bubbles:true}))};
M.addEntry=function(amount,label){var ins=[].slice.call(document.querySelectorAll("input,select,textarea")).filter(M.visible);var did=[];
var num=ins.filter(function(i){return i.type==="number"||/montant|amount|prix|price|somme|valeur|value/i.test((i.name||"")+(i.id||"")+(i.placeholder||"")+(i.getAttribute("aria-label")||""))})[0];
if(num){M.set(num,String(amount));did.push("amount")}
var txt=ins.filter(function(i){return i!==num&&(i.type==="text"||i.tagName==="TEXTAREA"||i.type==="")&&!/search|recherche|filtr/i.test((i.name||"")+(i.id||"")+(i.placeholder||""))})[0];
if(txt){M.set(txt,label);did.push("label")}
ins.filter(function(i){return i.tagName==="SELECT"}).forEach(function(s){if(/filtr|filter|mois|month|p[ée]riode/i.test((s.name||"")+(s.id||"")+(s.getAttribute("aria-label")||"")))return;
var o=[].slice.call(s.options).filter(function(o){return o.value&&!o.disabled});
var ex=o.filter(function(x){return /d[ée]pense|expense|sortie|d[ée]bit/i.test(x.text+" "+x.value)})[0];if(o.length){s.value=(ex||o[Math.min(1,o.length-1)]).value;
s.dispatchEvent(new Event("change",{bubbles:true}));did.push("select")}});
ins.filter(function(i){return i.type==="date"&&!i.value}).forEach(function(i){M.set(i,new Date().toISOString().slice(0,10));did.push("date")});
var rad=ins.filter(function(i){return i.type==="radio"&&/d[ée]pense|expense|sortie/i.test((i.value||"")+(i.id||"")+((i.labels&&i.labels[0]&&i.labels[0].innerText)||""))})[0];
if(rad){rad.click();did.push("radio")}
var form=num&&num.form;var btn=(form&&form.querySelector("button[type=submit],button:not([type]),input[type=submit]"))||M.find("ajout|ajouter|add|enregistr|valider|save|\\\\+");
if(btn){btn.click();did.push("click")}else if(form&&form.requestSubmit){form.requestSubmit();did.push("submit")}return did.join(",")};
})();</scr` + `ipt>`;

// three.js pages: the scene drawn last and the objects added to it, read through Bird's own copy (the page's import map)
const THREE_HOOK = `<script type="module">import * as T from "three";const M=window.__mt;
const a=T.Object3D.prototype.add;T.Object3D.prototype.add=function(...o){M.adds+=o.length;return a.apply(this,o)};
const u=T.Scene.prototype.updateMatrixWorld||T.Object3D.prototype.updateMatrixWorld;
T.Scene.prototype.updateMatrixWorld=function(f){M.scene=this;return u.call(this,f)};
const pc=T.Camera.prototype.updateMatrixWorld||T.Object3D.prototype.updateMatrixWorld;
T.Camera.prototype.updateMatrixWorld=function(f){if(!M.camera||this.isPerspectiveCamera)M.camera=this;return pc.call(this,f)};
</scr` + `ipt>`;

async function loadBundler() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "bird-mt-"));
  fs.mkdirSync(path.join(dir, "vendor", "three"), { recursive: true });
  fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
  for (const [name, rel] of [["canvas-code.js", "canvas-code.js"], ["canvas-vendor.js", "canvas-vendor.js"],
    ["vendor/three/manifest.js", "vendor/three/manifest.js"]])
    fs.writeFileSync(path.join(dir, name), fs.readFileSync(path.join(WEB, rel), "utf8"));
  const cc = await import(path.join(dir, "canvas-code.js"));
  const mf = await import(path.join(dir, "vendor", "three", "manifest.js"));
  return { cc, files: mf.THREE_FILES || {} };
}

function libsFor(b, files) {
  const libs = {};
  for (const spec of [...(b.vendor || []), ...(b.vendorGlobal ? ["three:global"] : [])]) {
    const rel = files[spec]?.[0];
    if (rel) libs[spec] = fs.readFileSync(path.join(WEB, "vendor", "three", rel), "utf8");
  }
  return libs;
}

function withHooks(html, three) {
  let out = withProbe(html, PROBE + HOOK);
  if (three) {
    const i = out.indexOf('data-bird-vendor="map"');
    if (i >= 0) {
      const at = out.indexOf("</script>", i) + 9;
      out = out.slice(0, at) + THREE_HOOK + out.slice(at);
    }
  }
  return out;
}

async function openPage(browser, input, html, libs, scheme) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: scheme || "light" });
  const page = await ctx.newPage();
  await page.route("**/*", (route) => {
    if (route.request().url() === FRAME_URL)
      return route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: input.frame.html,
        headers: { "Content-Security-Policy": input.frame.csp } });
    return route.abort("blockedbyclient");
  });
  const seen = watch(page);
  const msgs = [];
  page.on("console", (m) => { if (m.type() === "error" && msgs.length < 20) msgs.push(m.text().slice(0, 300)); });
  await page.goto(FRAME_URL);
  await page.evaluate(([h, l]) => window.postMessage({ bird: "render", html: h, libs: l }, "*"), [html, libs]);
  await page.waitForTimeout(1500);
  return { ctx, page, seen, msgs };
}

async function play(page, steps, v) {
  for (const st of steps) {
    try {
      if (st.do === "wait") await page.waitForTimeout(Math.min(5000, st.ms || 500));
      else if (st.do === "press")
        for (let i = 0; i < Math.min(30, st.times || 1); i++) {
          await page.keyboard.press(st.key);
          await page.waitForTimeout(st.gap || 80);
        }
      else if (st.do === "hold") {
        await page.keyboard.down(st.key);
        await page.waitForTimeout(Math.min(5000, st.ms || 800));
        await page.keyboard.up(st.key);
      } else if (st.do === "click") {
        const h = await page.evaluateHandle((rx) => window.__mt.find(rx), st.text);
        const el = h.asElement();
        if (st.as) v[st.as] = !!el;
        if (el) await el.click({ timeout: 1500 }).catch(() => el.evaluate((e) => e.click()));
        await page.waitForTimeout(st.after || 300);
      } else if (st.do === "js") {
        const got = await page.evaluate(`(async () => (${st.code}))()`);
        if (st.as) v[st.as] = got;
      }
    } catch (err) {
      v.__step_errors = [...(v.__step_errors || []), `${st.do}: ${String(err.message || err).split("\n")[0].slice(0, 160)}`];
    }
  }
}

async function main() {
  const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
  const { cc, files } = await loadBundler();
  const b = cc.bundle(input.doc);
  if (!b?.previewable || !b.html) {
    process.stdout.write(JSON.stringify({ ok: false, error: "not_previewable" }) + "\n");
    return;
  }
  const three = (b.vendor || []).some((s) => s === "three" || s.startsWith("three/"));
  const html = withHooks(b.html, three);
  const libs = libsFor(b, files);
  const pw = require(process.env.BIRD_PLAYWRIGHT || "/opt/node-tools/node_modules/playwright-core");
  const exe = process.env.BIRD_CHROMIUM ||
    "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell";
  const browser = await pw.chromium.launch({ executablePath: exe, args: CHROMIUM_ARGS, headless: true });
  const out = { ok: true, three, load: null, probes: [] };
  try {
    const first = await openPage(browser, input, html, libs);
    out.load = {
      errors: errs(first).slice(0, 8),
      webgl: await first.page.evaluate(() => (window.__probe?.ctx || []).some((c) => /webgl/.test(c))),
      raf: await first.page.evaluate(() => window.__probe?.raf || 0),
      text: (await first.page.evaluate(() => window.__mt.text())).slice(0, 600),
      shot: crypto.createHash("sha1").update(await first.page.screenshot()).digest("hex").slice(0, 12),
    };
    if (input.shots) {
      fs.mkdirSync(input.shots, { recursive: true });
      await first.page.screenshot({ path: path.join(input.shots, "load.png") });
    }
    await first.ctx.close();
    for (const pr of input.probes || []) {
      const t0 = Date.now();
      const o = await openPage(browser, input, html, libs, pr.scheme);
      const v = {};
      await play(o.page, pr.steps || [], v);
      const e = errs(o);
      let ok = false;
      try {
        ok = !!new Function("v", "e", `return (${pr.ok});`)(v, e);
      } catch (err) {
        v.__ok_error = String(err.message || err).slice(0, 200);
      }
      if (input.shots) await o.page.screenshot({ path: path.join(input.shots, `${pr.name.replace(/\W+/g, "_")}.png`) });
      out.probes.push({ name: pr.name, turn: pr.turn, ok, v, errors: e.slice(0, 5), ms: Date.now() - t0 });
      await o.ctx.close();
    }
  } catch (err) {
    out.ok = false;
    out.error = String(err.message || err).slice(0, 400);
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(out) + "\n");
}

main();
