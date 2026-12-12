// Run on the local demo. Real PPTX, Office API and edits, simulated chat and first desktop preview.
const assert=require("node:assert/strict");
const { chromium }=require("playwright");
const { execFileSync }=require("node:child_process");
const path=require("node:path");
const { openEditor,saveAndReuse }=require("./native_coedit.spec.js");
const python=path.resolve(__dirname,"../../.venv/bin/python");

function deck() {
  return execFileSync(python,["-I","-c",`
import io, base64
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
p = Presentation()
p.slide_width, p.slide_height = Inches(12), Inches(6.75)
for n, title in enumerate(["Bilan 2024","Le projet","En bref","Le plan","Objectifs","Équipe","Étapes","Résultats","Et demain ?"]):
    slide=p.slides.add_slide(p.slide_layouts[6])
    bg=slide.background.fill
    bg.solid()
    bg.fore_color.rgb=RGBColor.from_string(["143853","F5F1E7","113435"][n%3])
    text=slide.shapes.add_textbox(Inches(.8), Inches(2.6), Inches(6), Inches(1.3))
    text.text=title
    run=text.text_frame.paragraphs[0].runs[0]
    run.font.size=Pt(43)
    run.font.bold=True
    run.font.color.rgb=RGBColor.from_string("143853" if n%3==1 else "FFFFFF")
    shape=slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(7), Inches(.8), Inches(4.5), Inches(4.5))
    shape.fill.solid()
    shape.fill.fore_color.rgb=RGBColor.from_string(["90D6D7","FF6F43","DFE7A8"][n%3])
f=io.BytesIO()
p.save(f)
print(base64.b64encode(f.getvalue()).decode())
`],{env:{PATH:process.env.PATH,LANG:"C.UTF-8"},encoding:"utf8"}).trim();
}

async function check(browser,width,data) {
  const session=await openEditor(browser,width,"pptx",data);
  const { page,panel,title,mobile }=session;
  const strip=panel.locator(".nf-strip"), cards=strip.locator("button"), toggle=panel.locator(".nf-toggle");
  const current=strip.locator('[aria-current=true]');
  const click=el=>mobile?el.tap():el.click();
  async function fit(n) {
    await strip.waitFor();
    assert.equal(await current.count(),1);
    assert.equal(await current.locator("b").textContent(),String(n));
    assert.equal(await strip.locator('button[tabindex="0"]').count(),1);
    const [viewport,nav,slide,dock,card]=await Promise.all(
      [panel,strip,panel.locator(".ne-slide"),panel.locator(".nc-dock"),current].map(el=>el.boundingBox()));
    assert.ok(card.x>=nav.x && card.x+card.width<=nav.x+nav.width+1,"selected card in view horizontally");
    assert.ok(card.y>=nav.y && card.y+card.height<=nav.y+nav.height+1,"selected card in view vertically");
    assert.ok(nav.x+nav.width<=slide.x+1 || nav.y>=slide.y+slide.height-1,"no slide overlap");
    assert.ok(dock.x>=viewport.x-1 && dock.x+dock.width<=viewport.x+viewport.width+1,"toolbar fits");
    const label=await panel.locator(".nc-ask .btn-label").boundingBox();
    assert.ok(label.height<25,"the Ask Bird label stays on a single line");
    assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1));
  }
  async function shot(key) {
    if (process.env.SHOTS) await panel.screenshot({path:path.join(process.env.SHOTS,"nav-"+key+".png")});
  }
  await strip.waitFor();
  await page.evaluate(()=>document.fonts.ready);
  await fit(1);
  assert.equal(await cards.count(),9);
  assert.match(await current.getAttribute("aria-label"),mobile?/Diapositive 1 sur 9/:/Slide 1 of 9/);
  if (!mobile) assert.ok(await cards.first().locator("img").evaluate(el=>el.src.startsWith("blob:")&&el.naturalWidth>0));
  assert.equal(await cards.nth(1).locator("em").evaluate(el=>el.style.backgroundColor),"rgb(245, 241, 231)");
  await shot(width);
  await click(cards.nth(1));
  assert.equal(await title.textContent(),"Le projet");
  await fit(2);
  await click(toggle);
  assert.equal(await toggle.getAttribute("aria-expanded"),"false");
  assert.ok(await strip.isHidden());
  await click(toggle);
  await fit(2);
  if (!mobile) {
    await panel.locator(".dr-size").click();
    await fit(2);
    assert.ok(await strip.evaluate(el=>el.scrollHeight>el.clientHeight));
    await shot("full");
    await current.press("End");
    await fit(9);
    assert.equal(await title.textContent(),"Et demain ?");
    await page.keyboard.press("ArrowUp");
    await fit(8);
    await current.press("Home");
    await fit(1);
  } else {
    await click(cards.first());
    await page.setViewportSize({width:320,height:680});
    await fit(1);
    await shot(320);
  }
  await title.fill("Bilan révisé");
  await current.locator("em i").filter({hasText:"Bilan révisé"}).waitFor();
  assert.equal(await current.locator("img").count(),0,"never show stale pixels");
  assert.ok(await current.evaluate(el=>el.hasAttribute("data-edited")));
  await click(panel.locator(".nc-next"));
  await fit(2);
  await click(panel.locator(".nc-play"));
  assert.ok(await strip.isHidden() && await toggle.isHidden());
  await click(panel.locator(".nc-stop"));
  await fit(2);
  await click(cards.first());
  assert.equal(await title.textContent(),"Bilan révisé");
  assert.deepEqual(session.writes,[]);
  const {saved}=await saveAndReuse(session);
  assert.equal(saved.blocks.filter(b=>b.text==="Bilan révisé").length,1);
  assert.equal(session.writes[0].edits.length,1);
}

(async()=>{
  const browser=await chromium.launch();
  try {
    const data=deck();
    for (const width of [1280,360]) await check(browser,width,data);
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
