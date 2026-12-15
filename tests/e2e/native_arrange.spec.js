// The only simulated response is chat SSE. Read, write and reread the actual PPTX.
const {chromium}=require("playwright");
const {execFileSync}=require("node:child_process");
const fs=require("node:fs");
const path=require("node:path");
const assert=require("node:assert/strict");
const {openEditor,saveAndReuse}=require("./native_coedit.spec.js");
const python=path.resolve(__dirname,"../../.venv/bin/python");
const file=execFileSync(python,["-I","-B","-c",`
import base64, io
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor as RGB
from pptx.util import Inches, Pt
doc=Presentation()
doc.slide_width=Inches(13+1/3)
slide=doc.slides.add_slide(doc.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb=RGB.from_string("FFF9EF")
def text(value,x,y,w,h,pt,ink,strong=False):
    box=slide.shapes.add_textbox(*map(Inches,[x,y,w,h]))
    p=box.text_frame.paragraphs[0]
    p.text=value
    f=p.runs[0].font
    f.size=Pt(pt)
    f.bold=strong
    f.name="Arial"
    f.color.rgb=RGB.from_string(ink)
text("La canopée",.75,1,7.15,1.15,54,"133D37",True)
text("01   Capter la lumière",.85,2.77,6.6,.72,24,"21594C")
text("02   Abriter la faune",.85,3.62,6.6,.72,24,"21594C")
text("03   Protéger le sol",.85,5.55,6.6,.72,24,"21594C")
text("BOTANIQUE    /    04",.8,.4,6,.45,14,"A84420",True)
for x,y,d,c in [(8.4,.84,3.8,"DF652E"),(7.7,2.52,4.2,"17554C"),(9.9,3.72,2.86,"A1C581")]:
    obj=slide.shapes.add_shape(MSO_SHAPE.OVAL,*map(Inches,[x,y,d,d]))
    obj.fill.solid()
    obj.fill.fore_color.rgb=RGB.from_string(c)
    obj.line.fill.background()
out=io.BytesIO()
doc.save(out)
print(base64.b64encode(out.getvalue()).decode())
`],{encoding:"utf8"}).trim();

async function check(browser,width){
  const session=await openEditor(browser,width,"pptx",file,"La canopée",false);
  const {panel,page,mobile,source}=session;
  const tap=target=>mobile?target.tap():target.click();
  const hit=panel.locator(".na-hit"), slide=panel.locator(".ne-slide");
  const selected=panel.locator(".na-hit[aria-pressed=true]");
  const boxes=panel.locator(".ne-slide > .ne-block");
  const coords=()=>boxes.evaluateAll(ns=>ns.slice(1,4).map(n=>[parseFloat(n.style.left),parseFloat(n.style.top)]));
  const shot=async label=>{
    for(const el of [panel,panel.locator(".ne-tools")])
      assert.ok(await el.evaluate(n=>n.scrollWidth<=n.clientWidth+1),label+" "+width);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"arrange-"+width+"-"+label+".png")});
  };
  const initial=await coords();
  await shot("initial");
  if (mobile) {
    // Recreate a slow contextual stylesheet even when served from cache.
    const context = page.locator('link[href$="/native-context.css"]');
    await page.waitForFunction(()=>document.querySelector('link[href$="/native-context.css"]')?.sheet);
    await context.evaluate(el=>{el.sheet.disabled=true});
    try {
      await shot("before-context");
      const stage=await panel.locator(".dr-stage").boundingBox();
      assert.ok(stage.width>=width-2 && stage.x+stage.width<=width+1, JSON.stringify(stage));
    } finally {
      await context.evaluate(el=>{el.sheet.disabled=false});
    }
  }
  const toggle=panel.locator(".na-toggle");
  await tap(toggle);
  for (const i of [1,2,3]) await tap(hit.nth(i));
  assert.equal(await selected.count(),3);
  assert.ok(await panel.locator(".nd-x").isDisabled());
  await shot("selection");
  const space=panel.locator(".nd-y");
  await tap(space);
  const spread=await coords();
  // CSSStyleDeclaration rounds each position to six significant digits.
  assert.ok(Math.abs(spread[0][1]+spread[2][1]-spread[1][1]*2)<.00025,JSON.stringify({initial,spread}));
  assert.deepEqual(spread[0],initial[0]);
  assert.deepEqual(spread[2],initial[2]);
  assert.ok(await space.isDisabled());
  const rect=await slide.boundingBox();
  const first=await selected.first().boundingBox();
  const x=first.x+first.width/2,y=first.y+first.height/2;
  const dx=rect.width*.04,dy=rect.height*.033;
  if(mobile){
    const cdp=await page.context().newCDPSession(page);
    const touch=(type,x,y)=>cdp.send("Input.dispatchTouchEvent",{type,touchPoints:x?[{x,y}]:[]});
    await touch("touchStart",x,y);
    await touch("touchMove",x+dx,y+dy);
    await touch("touchEnd");
    await cdp.detach();
  } else {
    await page.mouse.move(x,y);
    await page.mouse.down();
    await page.mouse.move(x+dx,y+dy,{steps:5});
    assert.notDeepEqual(await coords(),spread);
    await page.keyboard.press("Escape");
    await page.mouse.up();
    assert.deepEqual(await coords(),spread);
    assert.equal(await selected.count(),3);
    await page.mouse.move(x,y);
    await page.mouse.down();
    await page.mouse.move(x+dx,y+dy,{steps:5});
    await page.mouse.up();
  }
  assert.equal(await selected.count(),3);
  const moved=await coords();
  for(let i=0;i<3;i++){
    assert.ok(Math.abs(moved[i][0]-spread[i][0]-4)<.55,JSON.stringify({moved,spread}));
    assert.ok(Math.abs(moved[i][1]-spread[i][1]-3.3)<.65);
  }
  const history=panel.locator(".nr-history button");
  await tap(history.first());
  assert.deepEqual(await coords(),spread);
  await tap(history.last());
  assert.deepEqual(await coords(),moved);
  if(!mobile){
    await selected.first().press("ArrowLeft");
    assert.ok(Math.abs((await coords())[2][0]-moved[2][0]+.5)<.001);
    await page.keyboard.press("Control+z");
    assert.deepEqual(await coords(),moved);
  }
  await shot("group");
  await tap(toggle);
  await shot("final");
  const {saved,source:result}=await saveAndReuse(session);
  assert.equal(session.writes[0].edits.length,3);
  assert.deepEqual(saved.blocks[0],source.blocks[0]);
  assert.deepEqual(saved.blocks.slice(4),source.blocks.slice(4));
  const actual=JSON.parse(execFileSync(python,["-I","-B","-c",`
from pptx import Presentation
import sys, io, json, base64
p=Presentation(io.BytesIO(base64.b64decode(sys.stdin.read())))
print(json.dumps([[s.left/p.slide_width*100,s.top/p.slide_height*100] for s in list(p.slides[0].shapes)[1:4]]))
`],{input:result.content,encoding:"utf8"}));
  assert.ok(moved.flat().every((n,i)=>Math.abs(n-actual.flat()[i])<.001));
  if(process.env.SHOTS) fs.writeFileSync(path.join(process.env.SHOTS,"arrange-"+width+".pptx"),Buffer.from(result.content,"base64"));
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [1280,320])await check(browser,width)}finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
