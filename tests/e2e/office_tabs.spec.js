// Two tabs, one conversation and real DOCX/PPTX. Only the chat response and one lost request are simulated.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(root.hostname));

function office(files) {
  return JSON.parse(execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-I", "-c", `
import base64, json, io, sys
from docx import Document
from pptx import Presentation
files = json.load(sys.stdin)
def encoded(name, doc):
    data = io.BytesIO()
    doc.save(data)
    return dict(name=name, data=base64.b64encode(data.getvalue()).decode())
if not files:
    d, p = Document(), Presentation()
    d.add_heading("Rapport annuel", 0)
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "Titre"
    print(json.dumps([encoded("Rapport.docx", d), encoded("Slides.pptx", p)]))
else:
    def read(f):
        src = io.BytesIO(base64.b64decode(f['data']))
        if f['name'].endswith('.pptx'):
            return Presentation(src).slides[0].shapes.title.text
        return Document(src).paragraphs[0].text
    print(json.dumps({f['name']: read(f) for f in files}))
`], { input: JSON.stringify(files), encoding: "utf8" }));
}

const card = (p,name) => p.locator('.file-card[data-file="'+name+'"]');
const open = async (p,name,text) => {
  await card(p,name).locator('[data-act="open-office"]').click();
  await p.locator(".ne-text").first().fill(text);
};
const saved = async (p,name) => {
  await card(p,name).waitFor({state:"attached"});
  await p.locator(".ne-save:disabled").waitFor();
};
const stored = p => p.evaluate(() => JSON.parse(localStorage.getItem("bird.conv." +
  localStorage.getItem("bird.current"))).turns.find(t => t.files?.length).files);

(async () => {
  const b = await chromium.launch();
  try {
    const ctx = await b.newContext({viewport:{width:1480,height:910}, locale:"fr-FR",serviceWorkers:"block"});
    const errors = [], prompts = [];
    let sends = 0, fail = true, consent = false;
    const files = office(null);
    await ctx.addInitScript(() => localStorage.setItem("bird.prefs", JSON.stringify({lang:"fr",welcomed:true})));
    await ctx.route("**/*",route => {
      const url = new URL(route.request().url());
      if (url.origin !== root.origin) return route.abort();
      if (url.pathname === "/api/office/native" && fail && route.request().postDataJSON().edits.length) {
        fail = false;
        return route.abort("internetdisconnected");
      }
      if (url.pathname !== "/api/chat") return route.continue();
      const frames = [{type:"answer", content:"Voici le bilan.",stop_reason:"answer",files:sends++ ? [] : files},
        {type:"final"},{type:"done"}];
      return route.fulfill({ contentType:"text/event-stream",
        body:frames.map(e=>"data: "+JSON.stringify(e)+"\n\n").join("") });
    });
    async function tab() {
      const p = await ctx.newPage();
      p.setDefaultTimeout(15000);
      p.on("pageerror", e => errors.push(e.message));
      p.on("dialog", d => {
        prompts.push(d.message());
        return consent ? d.accept() : d.dismiss();
      });
      await p.goto(root.href,{waitUntil:"networkidle"});
      return p;
    }
    const a = await tab();
    await a.fill("#composer-input","Crée un rapport et une présentation.");
    await a.press("#composer-input","Control+Enter");
    await open(a,"Rapport.docx","Version A");
    const other = await tab();
    await open(other,"Slides.pptx","Version B");
    await a.locator(".ne-save").click();
    await a.locator(".ne-info").filter({hasText:/impossible/}).waitFor();
    assert.equal(await a.locator(".ne-text").first().innerText(),"Version A");
    await a.locator(".ne-save").click();
    await saved(a,"Rapport-v2.docx");
    await other.locator(".ne-save").click();
    await saved(other,"Slides-v2.pptx");
    const expected = {"Rapport.docx":"Rapport annuel","Slides.pptx":"Titre",
      "Rapport-v2.docx":"Version A","Slides-v2.pptx":"Version B"};
    assert.deepEqual(office(await stored(other)),expected);
    assert.deepEqual(prompts,[]);
    // The other tab saved a different file. Its update must not dismiss our clean editor.
    await card(a,"Slides-v2.pptx").waitFor({state:"attached"});
    assert.equal(await a.locator("dialog.dr[open] .ne-text").first().innerText(),"Version A");
    await other.locator(".ne-close").click();
    await open(other,"Rapport-v2.docx","Titre de l’autre onglet");
    await a.locator(".ne-text").first().fill("Titre du premier onglet");
    await a.locator(".ne-save").click();
    await saved(a,"Rapport-v3.docx");
    const conflict = other.waitForEvent("dialog");
    await other.locator(".ne-save").click();
    await conflict;
    await other.locator(".ne-close:enabled").waitFor();
    assert.equal(prompts.length,1);
    assert.match(prompts[0],/Rapport-v4.docx/);
    assert.equal(await other.locator(".ne-text").first().innerText(),"Titre de l’autre onglet");
    expected["Rapport-v3.docx"]="Titre du premier onglet";
    assert.deepEqual(office(await stored(a)),expected);
    consent=true;
    await other.locator(".ne-save").click();
    await saved(other,"Rapport-v4.docx");
    expected["Rapport-v4.docx"]="Titre de l’autre onglet";
    await a.fill("#composer-input","Merci");
    await a.press("#composer-input","Control+Enter");
    await a.waitForFunction(()=>document.querySelectorAll(".turn-bird").length===2 && !document.querySelector('.turn-bird[aria-busy="true"]'));
    await a.reload({waitUntil:"networkidle"});
    await card(a,"Rapport-v4.docx").waitFor();
    assert.deepEqual(office(await stored(a)),expected);
    assert.equal(prompts.length,2);
    // An inline revision can fit in RAM but fail to persist. Never announce success then.
    await open(a,"Rapport-v4.docx","Télécharger avant de quitter");
    await a.evaluate(() => {
      const set = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key,value) {
        if (key.startsWith("bird.conv.")) throw new DOMException("Full", "QuotaExceededError");
        return set.call(this,key,value);
      };
    });
    await a.locator(".ne-save").click();
    await a.locator("#toasts").getByText(/Stockage indisponible/).waitFor();
    await saved(a,"Rapport-v5.docx");
    assert.deepEqual(office(await stored(a)),expected);
    assert.deepEqual(errors,[]);
    console.log("Office tab revisions, declined and accepted conflict, offline retry and stale chat save passed");
  } finally { await b.close(); }
})().catch(err=>{ console.error(err); process.exitCode=1; });
