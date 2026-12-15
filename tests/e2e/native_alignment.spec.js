// Real PPTX edits through the local demo. Only chat and the initial desktop preview are stubbed.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const { openEditor, saveAndReuse } = require("./native_coedit.spec.js");

function fixture() {
  return execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I","-c",`
import base64, io
from pptx import Presentation
from pptx.util import Inches
doc=Presentation()
slide=doc.slides.add_slide(doc.slide_layouts[6])
for x,y,w,h,label in [(1.1,1.1,3.8,.85,"Bilan 2024"),(2,3.2,5.6,1.15,"Mars · 405 commandes"),(.8,5.8,4.7,.85,"Avril · 413 commandes")]:
    slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h)).text=label
f=io.BytesIO()
doc.save(f)
print(base64.b64encode(f.getvalue()).decode())
`], {
    encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" }
  }).trim();
}

async function check(browser,width,data) {
  const session=await openEditor(browser,width,"pptx",data);
  const { page,panel,title,mobile,source }=session;
  const tap=el=>mobile ? el.tap() : el.click();
  const click=panel.locator(".na-toggle");
  const hits=panel.locator(".na-hit");
  const selected=panel.locator(".na-hit[aria-pressed=true]");
  const menu=panel.locator(".na-align");
  const blocks=panel.locator(".ne-slide > .ne-block");
  const values=()=>blocks.evaluateAll(nodes=>nodes.map(el=>[el.style.left,el.style.top,el.style.width,el.style.height]));
  const initial=await values();
  const shot=async label=>{
    assert.ok(await panel.locator(".ne-tools").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"align-"+width+"-"+label+".png")});
  };
  await tap(title);
  await shot("one");
  if(mobile) {
    await click.tap();
    assert.equal(await selected.count(),1);
    await hits.nth(1).tap();
  } else {
    await blocks.nth(1).click({modifiers:["Shift"]});
  }
  assert.equal(await selected.count(),2);
  assert.equal(await menu.locator("optgroup").count(),4);
  assert.equal(await menu.locator("optgroup option").count(),12);
  await shot("two");
  if(mobile) await hits.last().tap(); else await hits.last().press("Space");
  assert.equal(await selected.count(),3);
  await tap(hits.last());
  assert.equal(await selected.count(),2);
  assert.equal(await panel.locator(".ne-move:visible").count(),0);
  await menu.selectOption("center");
  const changed=await values();
  assert.notEqual(changed[0][0],initial[0][0]);
  assert.notEqual(changed[1][0],initial[1][0]);
  assert.deepEqual(changed[2],initial[2]);
  // A second identical command must not create another history step.
  await menu.selectOption("center");
  await shot("aligned");
  if(mobile) await panel.locator(".nr-history button").first().tap(); else await page.keyboard.press("Control+z");
  assert.deepEqual(await values(),initial);
  assert.ok(await panel.locator(".ne-save").isDisabled());
  assert.equal(await selected.count(),2);
  if(mobile) await panel.locator(".nr-history button").last().tap(); else await page.keyboard.press("Control+y");
  assert.deepEqual(await values(),changed);
  if(mobile) await click.tap(); else await page.keyboard.press("Escape");
  assert.equal(await hits.count(),0);
  assert.ok(await panel.isVisible());
  assert.equal(await blocks.first().evaluate(el=>el.inert),false);
  await tap(click);
  assert.equal(await selected.count(),0);
  await tap(hits.first());
  assert.ok(await menu.isDisabled());
  await tap(click);
  assert.deepEqual(await values(),changed);
  const {saved}=await saveAndReuse(session);
  assert.equal(session.writes[0].edits.length,2);
  for(const entry of session.writes[0].edits) assert.deepEqual(Object.keys(entry).sort(),["id","x"]);
  const [a,b,c]=saved.blocks;
  assert.deepEqual(c,source.blocks[2]);
  assert.ok(Math.abs((a.x+a.w/2)-(b.x+b.w/2))<.00001);
}

async function groupLayout(browser,width,data){
  const session=await openEditor(browser,width,"pptx",data,"Bilan 2024",false);
  const {panel,page,mobile,source}=session;
  const menu=panel.locator(".na-align"), select=panel.locator(".na-toggle");
  const history=panel.locator(".nr-history button");
  const hits=panel.locator(".na-hit");
  const choose=el=>mobile ? el.tap() : el.press("Space");
  const coords=()=>hits.evaluateAll(ns=>ns.map(n=>["left","top","width","height"].map(k=>parseFloat(n.style[k]))));
  await choose(select);
  // Reference order is the pick order, not the OOXML z-order.
  await choose(hits.nth(1));
  await choose(hits.first());
  assert.ok(await hits.nth(1).evaluate(n=>n.hasAttribute("data-first")));
  const initial=await coords();
  await menu.selectOption("wh");
  const sized=await coords();
  assert.deepEqual(sized[0].slice(2),initial[1].slice(2));
  assert.deepEqual(sized[0].slice(0,2),initial[0].slice(0,2));
  assert.deepEqual(sized.slice(1),initial.slice(1));
  assert.ok(await menu.locator('option[value="wh"]').isDisabled());
  await menu.selectOption("gxy");
  assert.ok(await menu.locator('option[value="gxy"]').isDisabled());
  const moved=await coords();
  const close=(a,b)=>assert.ok(Math.abs(a-b)<.001, a+" vs "+b);
  for(const axis of [0,1]){
    close(moved[0][axis]+moved[1][axis]+moved[1][axis+2],100);
    close(moved[1][axis]-moved[0][axis],initial[1][axis]-initial[0][axis]);
  }
  await choose(history.first());
  assert.deepEqual(await coords(),sized);
  await choose(history.first());
  assert.deepEqual(await coords(),initial);
  assert.ok(await panel.locator(".ne-save").isDisabled());
  await choose(history.last());
  await choose(history.last());
  assert.deepEqual(await coords(),moved);
  assert.ok(await panel.locator(".ne-tools").evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"selection-"+width+".png")});
  await choose(select);
  const {saved,source:file}=await saveAndReuse(session);
  assert.deepEqual(saved.blocks[2],source.blocks[2]);
  const actual=JSON.parse(execFileSync(path.resolve(__dirname,"../../.venv/bin/python"),["-IB","-c",`
import base64, io, json, sys
from pptx import Presentation
d=Presentation(io.BytesIO(base64.b64decode(sys.stdin.read())))
w,h=d.slide_width,d.slide_height
print(json.dumps([[s.text,s.left/w,s.top/h,s.width/w,s.height/h] for s in d.slides[0].shapes]))
`],{input:file.content,encoding:"utf8"}));
  assert.deepEqual(actual.map(a=>a[0]),source.blocks.map(b=>b.text));
  actual.forEach((row,i)=>row.slice(1).forEach((value,k)=>close(value*100,moved[i][k])));
}

(async()=>{
  const browser=await chromium.launch();
  try {
    const data=fixture();
    for (const width of [1280,360]) await check(browser,width,data);
    for (const width of [1280,320]) await groupLayout(browser,width,data);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
