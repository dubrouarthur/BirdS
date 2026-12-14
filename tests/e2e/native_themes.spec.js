// Real BirdDeck export and native revision. Only the chat delivery is simulated.
const {chromium}=require("playwright");
const {execFileSync}=require("node:child_process");
const path=require("node:path");
const assert=require("node:assert/strict");
const {openEditor}=require("./native_coedit.spec.js");
const python=path.resolve(__dirname,"../../.venv/bin/python");
const file=execFileSync(python,["-IB","-c",`
import sys,tempfile,base64,pathlib
sys.path.insert(0,sys.argv[1])
from birds.canvas import birddeck
with tempfile.TemporaryDirectory() as root:
    d=birddeck.Deck("La fabrique",theme="prism",folder=root)
    d.cover(kicker="Production",notes="Conserver")
    d.bullets("Les objectifs",["Concevoir les modèles.","Former les techniciens."],notes="Budget")
    d.save(sources_slide=False)
    print(base64.b64encode((pathlib.Path(root)/"out.pptx").read_bytes()).decode())
`,path.resolve(__dirname,"../..")],{encoding:"utf8"}).trim();

async function check(browser,width){
  const {panel,page,mobile,source,writes,errors}=await openEditor(browser,width,"pptx",file,"La fabrique",false);
  assert.equal(source.theme,"prism");
  const tap=target=>mobile?target.tap():target.click();
  const open=panel.locator(".nt-open");
  const dialog=panel.locator(".nt-dialog[open]");
  const apply=dialog.locator(".btn-primary");
  const choices=dialog.getByRole("radio");
  await tap(open);
  assert.equal(await choices.count(),19);
  assert.ok(await apply.isDisabled());
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  assert.ok(await open.evaluate(n=>document.activeElement===n));
  assert.equal(writes.length,0);
  await tap(open);
  await tap(dialog.locator('input[value="atlas"]'));
  assert.ok(await apply.isEnabled());
  assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1&&el.getBoundingClientRect().bottom<=innerHeight+1));
  assert.ok(await panel.locator(".ne-mode").evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"theme-"+width+".png")});
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith("/api/office/native") &&
    r.request().postDataJSON().edits?.length),tap(apply)]);
  assert.equal(response.status(),200);
  assert.deepEqual(writes[0].edits,[{id:"deck",theme:"atlas"}]);
  const saved=await response.json();
  assert.equal(saved.theme,"atlas");
  assert.notEqual(saved.sha256,source.sha256);
  assert.equal(saved.blocks.length,source.blocks.length);
  const reopened=execFileSync(python,["-IB","-c",`
import sys, io, base64
from pptx import Presentation
p=Presentation(io.BytesIO(base64.b64decode(sys.stdin.read())))
assert [s.notes_slide.notes_text_frame.text for s in p.slides]==["Conserver","Budget"]
assert any(s.has_text_frame and s.text=="La fabrique" for s in p.slides[0].shapes)
print("OK")
`],{encoding:"utf8",input:saved.data});
  assert.equal(reopened.trim(),"OK");
  await panel.locator(".wb-ver").filter({hasText:"v2"}).waitFor();
  await open.waitFor();
  await tap(open);
  assert.equal(await dialog.locator("input:checked").inputValue(),"atlas");
  assert.deepEqual(errors,[]);
  console.log("native theme",width,"OK");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const width of [1366,360])await check(browser,width)}
  finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
