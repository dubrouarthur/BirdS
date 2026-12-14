// A full-bleed shape is a background, including while selected. Exercise both
// the rendered slide overlay and the native, object-by-object fallback.
const {chromium}=require("playwright");
const {execFileSync}=require("node:child_process");
const path=require("node:path");
const assert=require("node:assert/strict");
const {openEditor}=require("./native_coedit.spec.js");
const python=path.resolve(__dirname,"../../.venv/bin/python");
const file=execFileSync(python,["-IB","-c",`
from io import BytesIO
from base64 import b64encode
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Inches
d=Presentation()
s=d.slides.add_slide(d.slide_layouts[6])
shape=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,d.slide_width,d.slide_height)
shape.fill.solid()
shape.fill.fore_color.rgb=RGBColor.from_string("143853")
shape.line.fill.background()
s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text="Bilan 2024"
png=BytesIO()
Image.new("RGB",(50,50),"#ffa033").save(png,format="PNG")
s.shapes.add_picture(png, Inches(2), Inches(3), Inches(2), Inches(2))
s.notes_slide.notes_text_frame.text="Conserver"
b=BytesIO()
d.save(b)
print(b64encode(b.getvalue()).decode())
`],{encoding:"utf8"}).trim();

async function check(browser,width){
  const session=await openEditor(browser,width,"pptx",file);
  const {panel,page,title,mobile,writes,errors}=session;
  const slide=panel.locator(".ne-slide"),blocks=slide.locator(":scope > .ne-block");
  const bg=blocks.first(), picture=slide.locator("img.ne-thumbnail").first();
  const tap=async(target,opts)=>mobile?target.tap(opts):target.click(opts);
  const visible=target=>target.evaluate(el=>{
    const r=el.getBoundingClientRect();
    const top=document.elementFromPoint(r.x+r.width*.5,r.y+r.height*.5);
    return top?.closest(".ne-block")===el.closest(".ne-block");
  });
  assert.equal(await blocks.count(),3);
  assert.equal(await slide.evaluate(n=>n.classList.contains("ne-shot")),!mobile);
  await picture.waitFor();
  await slide.scrollIntoViewIfNeeded();
  const r=await slide.boundingBox();
  await tap(bg,{position:{x:r.width*.8,y:r.height*.75}});
  assert.equal(await bg.evaluate(n=>n.classList.contains("ne-active")),true);
  assert.ok(await visible(title),"Selecting the background blocked the title");
  assert.ok(await visible(picture),"Selecting the background blocked the picture");
  if(!mobile) assert.equal(await bg.locator(".ne-object").evaluate(n=>getComputedStyle(n).opacity),"0");
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"layers-"+width+".png")});
  await tap(picture);
  assert.ok(await visible(title));
  await tap(title);
  assert.equal(await panel.locator(".ne-active .ne-text").count(),1);
  assert.equal(writes.length,0);
  assert.ok(await panel.locator(".ne-save").isDisabled());
  await title.fill("Bilan 2025");
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith("/api/office/native") &&
    r.request().postDataJSON().edits?.length),panel.locator(".ne-save").click()]);
  assert.equal(response.status(),200);
  const saved=await response.json();
  assert.equal(writes[0].edits.length,1);
  assert.equal(writes[0].edits[0].text,"Bilan 2025");
  const reopened=execFileSync(python,["-IB","-c",`
import sys, io, base64
from pptx import Presentation
s=Presentation(io.BytesIO(base64.b64decode(sys.stdin.read()))).slides[0]
assert len(s.shapes)==3 and str(s.shapes[0].fill.fore_color.rgb)=="143853"
assert s.shapes[1].text=="Bilan 2025" and s.shapes[2].image.blob
assert s.notes_slide.notes_text_frame.text=="Conserver"
print("OK")
`],{encoding:"utf8",input:saved.data});
  assert.equal(reopened.trim(),"OK");
  assert.deepEqual(errors,[]);
  console.log("native layers",width,"OK");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [1366,360])await check(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
