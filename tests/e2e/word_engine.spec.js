// Optional, local-only renderer trial with a synthetic document and simulated chat.
// BIRD_WORD_LAB is a scratch npm prefix containing @docx-editor.dev/core 2.44.0 and esbuild 0.28.2.
// No runtime import, user document, model connection or external font request.
const { chromium }=require("playwright");
const { execFileSync }=require("node:child_process");
const { openEditor, coverFixture, saveAndReuse }=require("./native_coedit.spec.js");
const assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path");
const lab=path.resolve(process.env.BIRD_WORD_LAB);
const local=path.join(lab,"node_modules");
const engine=path.join(local,"@docx-editor.dev/core");
assert.equal(require(path.join(engine,"package.json")).version,"2.44.0");
const bundle=require(path.join(local,"esbuild")).buildSync({
  stdin:{contents:'import {createDocxEditor} from "@docx-editor.dev/core"; import "@docx-editor.dev/core/styles/editor.css"; export {createDocxEditor};',resolveDir:lab},
  format:"esm",bundle:true,minify:true,write:false,outfile:"word.js",
});
const files=new Map(bundle.outputFiles.map(f=>[path.basename(f.path),f.contents]));
files.set("harfbuzz.wasm",fs.readFileSync(path.join(engine,"dist/harfbuzz.wasm")));
const before="La CSRD en Europe", after="Calendrier de la CSRD";

async function check(browser,width){
  const data=coverFixture();
  const session=await openEditor(browser,width,"docx",data,"UNION EUROPÉENNE");
  const {page,panel}=session;
  const origin=new URL(page.url()).origin;
  page.on("pageerror",err=>console.error(err.message.slice(0,130)));
  page.on("console",msg=>{ if(msg.type()==="error") console.error(msg.text().slice(0,160)) });
  // The page fixture already denies external network access.
  await page.route(origin+"/__lab__/**",route=>{
    const name=path.basename(new URL(route.request().url()).pathname);
    if(!files.has(name)) return route.abort();
    return route.fulfill({body:Buffer.from(files.get(name)),contentType:{
      "word.js":"application/javascript","word.css":"text/css","harfbuzz.wasm":"application/wasm"
    }[name]});
  });
  const result=await panel.evaluate(async (box,{data,before,after})=>{
    const {createDocxEditor}=await import("/__lab__/word.js");
    const stage=box.querySelector(".dr-stage"), paper=stage.querySelector(".ne-pages");
    const root=document.createElement("div");
    root.style.cssText="flex:1;min-width:0;height:100%;overflow:auto;background:white;color:#151c30;color-scheme:light";
    paper.hidden=true;
    stage.append(root);
    const shadow=root.attachShadow({mode:"open"});
    const css=Object.assign(document.createElement("link"),{rel:"stylesheet",href:"/__lab__/word.css"});
    const loaded=new Promise((yes,no)=>{css.onload=yes;css.onerror=no});
    const surface=document.createElement("div");
    surface.style.cssText="width:100%;height:100%;overflow:auto";
    shadow.append(css,surface);
    await loaded;
    const editor=createDocxEditor({document:Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer});
    await editor.attach(surface);
    for(let i=0;i<100 && !editor.findMatches(before).length;i++) await new Promise(r=>setTimeout(r,60));
    // The title is also printed in the running header on page two.
    const matches=editor.findMatches(before).filter(m=>!m.scope);
    if(matches.length!==1) throw Error("title matches "+matches.length);
    // Fit only after the package is open. Loading it resets the initial zoom.
    editor.setZoomMode({type:"fit",fit:"pageWidth",maxZoom:1});
    const fit=()=>editor.setZoom(Math.max(.1,Math.min(1,(root.clientWidth-24)/794)));
    const observer=new ResizeObserver(fit);
    observer.observe(root); fit();
    const change=await editor.exec({type:"replaceMatch",match:matches[0],text:after});
    if (!editor.findMatches(before).some(m=>m.scope)) throw Error("header overwritten");
    const raw=new Uint8Array(await editor.save());
    // Only the test controls the renderer lifetime. Never save the rewritten
    // package into the conversation without checking its fidelity first.
    window.wordTeardown=()=>{observer.disconnect();editor.destroy();root.remove();paper.hidden=false};
    return {ok:change.ok, matches:editor.findMatches(after).length, bytes:btoa(String.fromCharCode(...raw))};
  }, {data,before,after});
  assert.ok(result.ok && result.matches===1);
  const stats=execFileSync(path.resolve(__dirname,"../../.venv/bin/python"),["-I","-c",`
import io, base64, json, zipfile, sys
from docx import Document
from docx.oxml.ns import qn
a,b=[io.BytesIO(base64.b64decode(x)) for x in sys.stdin.read().splitlines()]
doc=Document(b)
assert doc.tables[0].cell(1,0).text=="Lyon"
assert doc.paragraphs[1].text=="Calendrier de la CSRD"
z1,z2=zipfile.ZipFile(a),zipfile.ZipFile(b)
print(json.dumps(dict(title=doc.paragraphs[1].text, anchors=len(doc.element.findall(".//"+qn("wp:anchor"))),
  missing=list(set(z1.namelist())-set(z2.namelist())),rewritten=sum(z1.read(p)!=z2.read(p) for p in set(z1.namelist()) & set(z2.namelist())))))
`],{input:data+"\n"+result.bytes,encoding:"utf8",env:{PATH:process.env.PATH}});
  const report=JSON.parse(stats);
  console.log(width,report);
  if(process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"engine-"+width+".png")});
  await page.evaluate(()=>window.wordTeardown());
  // Exercise the alternative write path on the ORIGINAL file. One unique title,
  // patched by Bird. No attempt to translate arbitrary rich-text operations.
  const title=panel.locator('[data-cover="title"] .ne-text');
  assert.equal(await title.textContent(),before);
  await title.fill(report.title);
  const {saved}=await saveAndReuse(session);
  assert.equal(saved.blocks.find(b=>b.text===after).cover.fill,"#0B1B3F");
}
(async()=>{
  const browser=await chromium.launch();
  try { for(const w of [1280,360]) await check(browser,w); }
  finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
