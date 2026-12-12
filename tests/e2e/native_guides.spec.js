// Run against the local demo. The file is real, only the chat answer and preview are simulated.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const { openEditor, saveAndReuse } = require("./native_coedit.spec.js");
const python = require("node:path").resolve(__dirname, "../../.venv/bin/python");

function fixture() {
  return execFileSync(python, ["-I", "-c", `
import base64, io
from pptx import Presentation
from pptx.util import Inches
doc = Presentation()
slide = doc.slides.add_slide(doc.slide_layouts[6])
for x,y,w,label in [(1.2,1.5,3,"Bilan 2024"),(6.2,5.1,2.2,"Mars")]:
    slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(.9)).text = label
f = io.BytesIO()
doc.save(f)
print(base64.b64encode(f.getvalue()).decode())
`], { encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" } }).trim();
}

async function check(browser,width,data) {
  const session=await openEditor(browser,width,"pptx",data);
  const { page,panel,title,mobile }=session;
  const block=panel.locator(".ne-slide > .ne-block").first();
  const slide=panel.locator(".ne-slide");
  const handle=panel.locator(".ne-active .ne-move");
  const lines=panel.locator(".ne-guide");
  const client=mobile && await page.context().newCDPSession(page);
  const touch=(type,x,y)=>client.send("Input.dispatchTouchEvent",{
    type:"touch"+type,touchPoints:x===undefined ? [] : [{x,y,id:1}],
  });
  const near=(a,b)=>assert.ok(Math.abs(a-b)<.5,a+" must be near "+b);
  await page.evaluate(()=>document.fonts.ready);
  if (mobile) await title.tap();
  else await title.click();

  async function start() {
    await handle.hover();
    const [g,r,b]=await Promise.all([handle.boundingBox(),slide.boundingBox(),block.boundingBox()]);
    const x=Math.round(g.x+g.width/2),y=Math.round(g.y+g.height/2);
    if (mobile) await touch("Start",x,y);
    else {
      await page.mouse.move(x,y);
      await page.mouse.down();
    }
    return async (left,top)=>{
      // Aim two CSS pixels to the right of, and two above, the intended target.
      const tx=x+Math.round(r.x+r.width*left-b.x)+2;
      const ty=y+Math.round(r.y+r.height*top-b.y)-2;
      if (mobile) await touch("Move",tx,ty);
      else await page.mouse.move(tx,ty,{steps:4});
      await page.waitForFunction(()=>document.querySelector(".ne-guide-x")?.getBoundingClientRect().width===1);
      const [surface,current]=await Promise.all([slide.boundingBox(),block.boundingBox()]);
      near(current.x-surface.x,surface.width*left);
      near(current.y-surface.y,surface.height*top);
      assert.equal(await lines.count(),2);
    };
  }
  const first=await start();
  await first(.35,.44);
  const box=await slide.boundingBox();
  near((await panel.locator(".ne-guide-x").boundingBox()).x-box.x,box.width/2);
  near((await panel.locator(".ne-guide-y").boundingBox()).y-box.y,box.height/2);
  if(process.env.SHOTS)await page.screenshot({path:require("node:path").join(process.env.SHOTS,"guides-"+width+".png")});
  if (mobile) {
    await touch("Cancel");
  } else {
    await page.keyboard.down("Alt");
    assert.equal(await lines.count(),0);
    const diff=(await block.boundingBox()).x-box.x-.35*box.width;
    assert.ok(diff>1 && diff<3,"Alt releases snapping even with a stationary pointer");
    await page.keyboard.up("Alt");
    assert.equal(await lines.count(),2);
    await first(0,.44);
    await page.keyboard.press("Escape");
    await page.mouse.up();
  }
  assert.equal(await lines.count(),0);
  const restored=await slide.boundingBox(),original=await block.boundingBox();
  near(original.x-restored.x,.12*restored.width);
  near(original.y-restored.y,.2*restored.height);
  assert.ok(await panel.locator(".ne-save").isDisabled());
  assert.equal(session.writes.length,0);

  const second=await start();
  await second(.62,.44);
  if (mobile) await touch("End");
  else await page.mouse.up();
  assert.equal(await lines.count(),0);
  const { saved }=await saveAndReuse(session);
  const [changed,other]=saved.blocks;
  assert.equal(session.writes[0].edits.length,1);
  assert.deepEqual(Object.keys(session.writes[0].edits[0]).sort(),["id","x","y"]);
  assert.ok(Math.abs(changed.x-.62)<1e-5 && Math.abs(changed.y-.44)<1e-5);
  assert.deepEqual(other,session.source.blocks[1]);
}

(async()=>{
  const browser=await chromium.launch();
  try {
    const data=fixture();
    for (const width of [1280,360]) await check(browser,width,data);
  } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exitCode=1;});
