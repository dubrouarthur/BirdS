// Two identical titles. The composer must name the second target, regardless of preview pagination.
const {chromium}=require("playwright");
const {openEditor}=require("./native_coedit.spec.js");
const assert=require("node:assert/strict");
const path=require("node:path");
const {execFileSync}=require("node:child_process");
const python=path.resolve(__dirname,"../../.venv/bin/python");
function fixture(ext){
  return execFileSync(python,["-I","-c",`
import io, base64, sys
from docx import Document
from pptx import Presentation
if sys.argv[1]=="docx":
    file=Document()
    file.add_heading("Bilan 2024",0)
    file.add_paragraph("Premier semestre")
    file.add_heading("Bilan 2024",1).paragraph_format.page_break_before=True
    file.add_paragraph("Deuxième semestre")
else:
    file=Presentation()
    for _ in range(2):
        file.slides.add_slide(file.slide_layouts[5]).shapes.title.text="Bilan 2024"
out=io.BytesIO()
file.save(out)
print(base64.b64encode(out.getvalue()).decode())
`,ext],{encoding:"utf8",env:{PATH:process.env.PATH,LANG:"C.UTF-8"}}).trim();
}

async function check(browser,width,ext) {
  const data=fixture(ext);
  const {panel,page,mobile,send,sent,input,writes,errors}=await openEditor(browser,width,ext,data);
  const deck=ext==="pptx";
  if (deck) await panel.locator(".ne-mode select").selectOption("2");
  const field=panel.locator(".ne-text").filter({hasText:"Bilan 2024"}).last();
  await field.focus();
  await field.press("Control+End");
  for(let i=0;i<4;i++)await field.press("Shift+ArrowLeft");
  const ask=panel.locator(deck?".nc-ask":".ne-review");
  const act=async el=>mobile?el.tap():el.click();
  const bar=panel.locator(".nt-selection");
  const note=bar.locator("textarea");
  await act(ask);
  await bar.waitFor();
  if(deck && mobile) await panel.locator(".nf-strip").waitFor({state:"hidden"});
  assert.equal(await bar.locator("q").textContent(),"2024");
  const instruction=mobile?"Remplace par 2025":"Replace with 2025";
  await note.fill(instruction);
  await note.press("Escape");
  if(deck && mobile) await panel.locator(".nf-strip").waitFor({state:"visible"});
  assert.equal(await panel.isVisible(),true);
  assert.equal(await page.evaluate(()=>getSelection().toString()),"2024");
  await act(ask);
  assert.equal(await note.inputValue(),instruction);
  await page.waitForFunction(()=>{
    const r=document.querySelector(".ne-active .ne-text").getBoundingClientRect();
    const stage=document.querySelector(".dr-stage").getBoundingClientRect();
    return r.top>=stage.top && r.bottom<=stage.bottom;
  });
  assert.ok(await bar.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"selection-"+width+"-"+ext+".png")});
  await act(bar.locator(".btn-primary"));
  await panel.waitFor({state:"hidden"});
  assert.equal(sent.length,1,"Do not send without checking the draft");
  assert.equal(writes.length,0);
  const text=await input.inputValue();
  assert.ok(text.includes(instruction));
  assert.ok(text.includes(deck?"[s2.2]":"[p3]"),text);
  assert.ok(text.includes("7–10"));
  assert.doesNotMatch(text,/Page 1|2024/);
  await send();
  assert.equal(sent[1].messages.at(-1).content,text);
  assert.equal(sent[1].made[0].content,data,"same original file");
  assert.deepEqual(errors,[]);
  console.log("selection",width,ext,"second occurrence, cancel, resume, confirm, send exact version");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const ext of ["docx","pptx"])for(const width of [360,1280])await check(browser,width,ext)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
