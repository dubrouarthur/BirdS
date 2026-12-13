// Find and replace in a real DOCX. The two chat answers alone are simulated.
const {chromium}=require("playwright");
const {openEditor,saveAndReuse}=require("./native_coedit.spec.js");
const assert=require("node:assert/strict");
const path=require("node:path");
const fs=require("node:fs");
const {execFileSync}=require("node:child_process");
const python=path.resolve(__dirname,"../../.venv/bin/python");
const run=(code,input="")=>execFileSync(python,["-I","-c",code],{input,encoding:"utf8",
  env:{PATH:process.env.PATH,LANG:"C.UTF-8"}}).trim();
const data=run(`
import io, base64
from docx import Document
from docx.shared import Pt
d=Document()
p=d.add_heading("Carnet des îles",0)
p.runs[0].font.name="Georgia"
p.runs[0].font.size=Pt(28)
d.add_heading("Itinéraire",1)
p=d.add_paragraph()
p.add_run("Visite des ").italic=True
p.add_run("Îles").bold=True
p.add_run(" au printemps.")
d.add_paragraph("Voyage en mer. Cap sur les îles. Les îles sont accessibles en bateau.")
d.add_page_break()
d.add_heading("Les traversées",1)
t=d.add_table(rows=3,cols=2)
t.style="Table Grid"
for row, values in zip(t.rows,[("Cap","Départ"),("Îles","08 h 30"),("Port","09 h 15")]):
    for cell,val in zip(row.cells,values):
        cell.text=val
d.add_paragraph("Prix par adulte (A+B) · 18 €")
buf=io.BytesIO()
d.save(buf)
print(base64.b64encode(buf.getvalue()).decode())
`);
async function exercise(browser,width){
  const session=await openEditor(browser,width,"docx",data,"Carnet des îles",false);
  const {panel,page,title,mobile,writes}=session;
  const shot=async label=>{
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"find-"+width+"-"+label+".png")});
  };
  const button=panel.locator(".nw-find");
  const bar=panel.locator(".nw-search");
  const query=bar.locator("input").first(),by=bar.locator("input").last();
  const index=bar.locator('[role=status]');
  const click=async locator=>mobile?locator.tap():locator.click();
  const cell=panel.locator(".ne-grid .ne-text").nth(2);
  await page.evaluate(()=>document.fonts.ready);
  await shot("start");
  await button.waitFor({timeout:3500});
  assert.equal(await button.getAttribute("aria-label"),mobile?"Rechercher et remplacer":"Find and replace");
  if(mobile)await click(button);
  else {
    await title.focus();
    await title.press("Control+End");
    for(let i=0;i<4;i++)await title.press("Shift+ArrowLeft");
    await title.press("Control+f");
    assert.equal(await query.inputValue(),"îles");
  }
  await query.fill("ÎLES");
  assert.equal(await index.textContent(),"1 / 5");
  const all=bar.locator(".nw-all");
  const original=await panel.locator(".ne-text").allTextContents();
  await by.fill("$& · caps");
  await click(all);
  assert.deepEqual(await panel.locator(".ne-text").allTextContents(),
    original.map(text=>text.replace(/îles/giu,()=>"$& · caps")));
  assert.equal(writes.length,0);
  if(mobile){
    await panel.locator(".nr-history button").first().tap();
    assert.ok(await panel.locator(".dr-stage").evaluate(el=>document.activeElement===el));
  }else await page.keyboard.press("Control+z");
  assert.deepEqual(await panel.locator(".ne-text").allTextContents(),original);
  assert.ok(await panel.locator(".ne-save").isDisabled());
  await click(button);
  await query.fill("ÎLES");
  await query.press("Enter");
  assert.equal(await index.textContent(),"2 / 5");
  await query.press("Shift+Enter");
  assert.equal(await index.textContent(),"1 / 5");
  assert.ok(await panel.locator(".ne-save").isDisabled());
  await click(bar.locator(".nw-prev"));
  assert.equal(await index.textContent(),"5 / 5");
  await by.fill("Grottes");
  await shot("cell");
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  assert.ok(await bar.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  assert.ok(await cell.evaluate(el=>{
    const r=el.getBoundingClientRect(),view=el.closest(".dr-stage").getBoundingClientRect();
    return r.top>=view.top && r.bottom<=view.bottom;
  }));
  await click(bar.locator(".nw-replace"));
  assert.equal(await cell.textContent(),"Grottes");
  assert.equal(await index.textContent(),"1 / 4");
  await by.press("Escape");
  assert.ok(await panel.isVisible() && !await bar.isVisible());
  await page.keyboard.press("Control+z");
  assert.equal(await cell.textContent(),"Îles");
  await page.keyboard.press("Control+y");
  assert.equal(await cell.textContent(),"Grottes");
  await click(button);
  await query.fill("A+B");
  assert.equal(await index.textContent(),"1 / 1");
  await query.fill("Manquant");
  assert.ok(await bar.locator(".nw-replace").isDisabled());
  await query.fill("îles");
  await click(bar.locator(".nw-next"));
  await by.fill("Criques");
  await shot("result");
  await by.press("Enter");
  assert.equal(await index.textContent(),"2 / 3");
  await by.press("Escape");
  assert.equal(await page.evaluate(()=>getSelection().toString()),"îles");
  await click(button);
  await query.fill("îles");
  await query.press("Enter");
  await by.fill("petites îles");
  await by.press("Enter");
  assert.equal(await index.textContent(),"3 / 3");
  await by.press("Escape");
  assert.equal(writes.length,0);
  await click(button);
  await query.fill("îles");
  await by.fill("baies");
  await click(all);
  assert.equal(await title.textContent(),"Carnet des baies");
  await click(button);
  await query.fill("baies");
  await by.fill("baies");
  assert.ok(await all.isDisabled());
  await by.press("Escape");
  await page.keyboard.press("Control+z");
  assert.equal(await title.textContent(),"Carnet des îles");
  assert.equal(await cell.textContent(),"Grottes");
  await page.keyboard.press("Control+y");
  assert.equal(await title.textContent(),"Carnet des baies");
  const {source}=await saveAndReuse(session);
  if(process.env.SHOTS)fs.writeFileSync(path.join(process.env.SHOTS,"islands-"+width+".docx"),Buffer.from(source.content,"base64"));
  assert.equal(run(`
import sys, io, base64
from docx import Document
d=Document(io.BytesIO(base64.b64decode(sys.stdin.read())))
assert d.paragraphs[0].text=="Carnet des baies"
assert d.paragraphs[2].text=="Visite des Criques au printemps."
assert d.paragraphs[2].runs[0].italic
assert "".join(r.text for r in d.paragraphs[2].runs if r.bold)=="Criques"
assert d.paragraphs[3].text=="Voyage en mer. Cap sur les petites baies. Les baies sont accessibles en bateau."
assert d.tables[0].cell(1,0).text=="Grottes"
assert d.tables[0].cell(1,1).text=="08 h 30"
print("ok")
`,source.content),"ok");
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [320,1280])await exercise(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
