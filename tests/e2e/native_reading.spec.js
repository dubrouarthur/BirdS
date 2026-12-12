// A real Word package with sections, emphasis and a table. Only the chat answers are scripted.
const {chromium}=require("playwright");
const {openEditor,saveAndReuse}=require("./native_coedit.spec.js");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {execFileSync}=require("node:child_process");
const python=path.resolve(__dirname,"../../.venv/bin/python");
const run=(code,input="")=>execFileSync(python,["-I","-c",code],{input,encoding:"utf8",
  env:{PATH:process.env.PATH,LANG:"C.UTF-8"}}).trim();
const data=run(`
import io, base64
from docx import Document
from docx.shared import Pt
d=Document()
def heading(title,level):
    p=d.add_heading(title,level)
    r=p.runs[0]
    r.font.name="Georgia"
    r.font.size=Pt(25 if level==0 else 17)
    r.bold=False
heading("Lire le ciel",0)
d.add_paragraph().add_run("Carnet de terrain  ·  Fiche 01").italic=True
heading("Quels indices observer ?",1)
d.add_paragraph("La forme des nuages donne des indices sur les mouvements de l’air. Notez leur altitude, leur couleur et la vitesse à laquelle ils changent.")
for name,desc in [("Cirrus","de longs filaments blancs en altitude."),("Cumulus","des masses claires aux contours nets.")]:
    p=d.add_paragraph(style="List Bullet")
    p.add_run(name).bold=True
    p.add_run(" · "+desc)
heading("Journal des observations",1)
t=d.add_table(rows=3,cols=2)
t.style="Table Grid"
for row, values in zip(t.rows,[("Heure","Observation"),("8 h","Brume sur les collines"),("11 h","Éclaircies à l’ouest")]):
    for cell,val in zip(row.cells,values):
        cell.text=val
t.columns[0].width=Pt(80)
t.columns[1].width=Pt(280)
heading("Comparer deux relevés",1)
d.add_paragraph("À midi, cherchez ce qui a changé depuis le premier relevé. La visibilité s’est-elle améliorée ?")
buf=io.BytesIO()
d.save(buf)
print(base64.b64encode(buf.getvalue()).decode())
`);
async function exercise(browser,width){
  const session=await openEditor(browser,width,"docx",data,"Lire le ciel");
  const {panel,page,title,mobile}=session;
  const shot=async label=>{
    if(!process.env.SHOTS)return;
    fs.mkdirSync(process.env.SHOTS,{recursive:true});
    await page.screenshot({path:path.join(process.env.SHOTS,"reading-"+width+"-"+label+".png")});
  };
  await page.evaluate(()=>document.fonts.ready);
  await panel.locator(".nw-dock").waitFor();
  await shot("start");
  await title.focus();
  await title.press("Control+End");
  for(let i=0;i<4;i++)await title.press("Shift+ArrowLeft");
  if(!mobile)await panel.locator(".nc-format.nc-floating").waitFor();
  assert.equal(await page.evaluate(()=>getSelection().toString()),"ciel");
  await shot("selection");
  await panel.locator(".ne-underline").click();
  assert.equal(await page.evaluate(()=>getSelection().toString()),"ciel");
  const note=panel.locator(".ne-grid .ne-text").last();
  await note.fill("Éclaircies au sud");
  await panel.locator(".nw-spacing").selectOption("1.5");
  await panel.locator(".nw-font").selectOption("Verdana");
  assert.ok(await panel.locator(".nw-table").isDisabled());
  await shot("table");
  assert.ok(await panel.locator(".ne-paper").evaluate(p=>p.scrollHeight<=p.clientHeight+1),
    "long documents stay on the white sheet at narrow widths");
  assert.ok(await panel.locator(".ne-grid").evaluate(grid=>{
    const gap=grid.getBoundingClientRect().right-grid.lastElementChild.getBoundingClientRect().right;
    return Math.abs(gap)<2;
  }),"a small column pinned to minimum width must not leave the last column short");
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  const {source}=await saveAndReuse(session);
  const reopened=run(`
import sys, io, base64
from docx import Document
d=Document(io.BytesIO(base64.b64decode(sys.stdin.read())))
p=d.paragraphs[0]
assert p.text=="Lire le ciel" and "".join(r.text for r in p.runs if r.underline)=="ciel"
assert len(d.tables)==1 and len(d.tables[0].rows)==3
p=d.tables[0].cell(2,1).paragraphs[0]
assert p.text=="Éclaircies au sud" and p.paragraph_format.line_spacing==1.5
assert p.runs[0].font.name=="Verdana"
assert d.paragraphs[1].runs[0].italic
print("ok")
`,source.content);
  assert.equal(reopened,"ok");
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [360,1280])await exercise(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
