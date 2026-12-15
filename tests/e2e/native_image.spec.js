// Local demo, simulated chat delivery. Exercise the real native PPTX route and reopen the saved package.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { openEditor } = require("./native_coedit.spec.js");

function fixture(bytes) {
  const script = `
import base64, io, json, sys
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
raw = sys.stdin.buffer.read()
if raw:
    doc = Presentation(io.BytesIO(raw))
    images = [shape for s in doc.slides for shape in s.shapes if shape.shape_type == 13]
    assert len(images) == 3
    assert [Image.open(io.BytesIO(s.image.blob)).getpixel((0,0)) for s in images] == [(27,135,88),(177,55,47),(177,55,47)]
    assert [s.width for s in images] == [Inches(4)] * 3
    assert images[0].crop_bottom == images[0].crop_top == .375
    assert doc.slides[0].shapes[0].text == "Bilan 2024"
    assert doc.slides[0].shapes[-1].text == "© Atelier"
    assert doc.slides[1].shapes[-1].text == "© Studio"
else:
    def image(size, rgb):
        buffer = io.BytesIO()
        Image.new("RGB",size,rgb).save(buffer,"PNG")
        return buffer.getvalue()
    doc=Presentation()
    red=image((160,80),(177,55,47))
    for page in range(2):
        slide=doc.slides.add_slide(doc.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1),Inches(.6),Inches(8),Inches(.8)).text="Bilan 2024"
        for x in ([.6,5.4] if not page else [.6]):
            slide.shapes.add_picture(io.BytesIO(red),*map(Inches,(x,2.4,4,2)))
        slide.shapes.add_textbox(Inches(1), Inches(5.5), Inches(7), Inches(.8)).text="© Studio"
    out=io.BytesIO()
    doc.save(out)
    print(json.dumps([base64.b64encode(b).decode() for b in (out.getvalue(),image((80,160),(27,135,88)))]))
`;
  const text = execFileSync(path.resolve(__dirname,"../../.venv/bin/python"),["-IB","-c",script],
    { input:bytes || "", encoding:"utf8", env:{ PATH:process.env.PATH, LANG:"C.UTF-8" } });
  if (!bytes) return JSON.parse(text);
}

async function test(browser,width,[data,replacement]) {
  const {page,panel,mobile,lang,writes,errors,sent} = await openEditor(browser,width,"pptx",data,"Bilan 2024",false);
  const click = node => mobile ? node.tap() : node.press("Enter");
  const pictures = panel.locator(".ne-slide img.ne-thumbnail");
  const action = panel.getByRole("button",{name:mobile?"Remplacer l’image":"Replace image"});
  const shot = async label => {
    if (process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,lang+"-"+label+".png")});
  };
  const upload = async buffer => {
    const [chooser]=await Promise.all([page.waitForEvent("filechooser"), click(action)]);
    await chooser.setFiles({ name:"private-name.png", mimeType:"image/png", buffer });
  };
  const red = "177,55,47", green = "27,135,88";
  async function check(image,expected) {
    await image.evaluate(async (el,expected)=>{
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d",{willReadFrequently:true});
      const deadline=performance.now()+4000;
      while(performance.now()<deadline) {
        try {
          await el.decode();
          ctx.drawImage(el,0,0,1,1);
          const rgb=ctx.getImageData(0,0,1,1).data.slice(0,3);
          if(expected.split(",").every((v,i)=>Math.abs(v-rgb[i])<3)) return;
        } catch { }
        await new Promise(resolve=>requestAnimationFrame(resolve));
      }
      throw new Error("Wrong picture");
    },expected);
  }
  try {
    await pictures.nth(1).waitFor();
    if (mobile) await pictures.first().tap(); else await pictures.first().focus();
    await shot("selected");
    await action.waitFor();
    await check(pictures.first(),red);
    await upload(Buffer.from("Not an image"));
    await page.getByText(mobile?/Image illisible/:/Unreadable image/).first().waitFor();
    assert.ok(await panel.locator(".ne-save").isDisabled());
    await upload(Buffer.from(replacement,"base64"));
    await panel.locator(".ne-save:enabled").waitFor();
    await check(pictures.first(),green);
    await check(pictures.nth(1),red);
    await check(panel.locator(".nf-strip em img").first(),green);
    await shot("replaced");
    assert.ok(await panel.evaluate(n=>n.scrollWidth<=n.clientWidth+1));
    await click(panel.getByRole("button",{name:mobile?"Annuler":"Undo",exact:true}).first());
    await check(pictures.first(),red);
    assert.ok(await panel.locator(".ne-save").isDisabled());
    await click(panel.getByRole("button",{name:mobile?"Rétablir":"Redo",exact:true}).first());
    await check(pictures.first(),green);
    assert.equal(writes.length,0);
    const credit=panel.locator(".ne-text").filter({hasText:"© Studio"}).first();
    await click(panel.getByRole("button",{name:mobile?"Vérifier le crédit":"Review credit"}));
    assert.ok(await credit.evaluate(n=>document.activeElement===n));
    await credit.fill("© Atelier");
    await click(panel.locator(".ne-save"));
    await panel.locator(".dr-title strong").filter({hasText:"Rapport-v2.pptx"}).waitFor();
    await click(panel.locator(".ne-close"));
    await panel.waitFor({state:"hidden"});
    const card=page.locator(".turn-bird .file-card");
    assert.equal(await card.count(),1);
    assert.equal(await card.locator(".deck-versions option").count(),2);
    await click(card.locator('[data-act="open-office"]'));
    await pictures.nth(1).waitFor();
    await check(pictures.first(),green);
    await check(pictures.nth(1),red);
    const [download]=await Promise.all([page.waitForEvent("download"),click(panel.locator(".dr-download"))]);
    fixture(fs.readFileSync(await download.path()));
    assert.equal(writes.length,1);
    assert.equal(writes[0].edits.length,2);
    assert.ok(!JSON.stringify(writes).includes("private-name.png"));
    assert.deepEqual(errors,[]);
    assert.equal(sent.length,1);
    console.log("native image",width,lang,"replacement, shared media, undo, save, reopen and download OK");
  } catch(e) { await shot("failure"); throw e; }
  finally {await page.close();}
}
(async()=>{
  const browser=await chromium.launch();
  try { const data=fixture(); for(const width of [360,1280]) await test(browser,width,data); }
  finally { await browser.close(); }
})().catch(err=>{console.error(err); process.exitCode=1;});
