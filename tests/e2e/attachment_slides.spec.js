// Real loopback Office reader. The demo advertises the hosted mode only for this check.
const assert=require("node:assert/strict");
const { chromium }=require("playwright");
const { execFileSync }=require("node:child_process");
const path=require("node:path");
const base=new URL(process.env.BIRD_URL || "http://127.0.0.1:9241/");
assert.equal(base.hostname,"127.0.0.1");
const filename="Iris.pptx", draft="Ne pas envoyer ce brouillon.";
const bytes=execFileSync(path.resolve(__dirname,"../../.venv/bin/python"),["-IB","-c",[
  "from pptx import Presentation",
  "from pptx.chart.data import CategoryChartData",
  "from pptx.enum.chart import XL_CHART_TYPE",
  "from pptx.util import Inches",
  "import io, sys",
  "doc=Presentation()",
  "doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text='Iris <img src=outside>'",
  "slide=doc.slides.add_slide(doc.slide_layouts[5])",
  "slide.shapes.title.text='Montants par région'",
  "data=CategoryChartData()",
  "data.categories=['Europe','Asia']",
  "data.add_series('Total',[44625,45517.5])",
  "slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,*map(Inches,(.6,1.7,8,4)),data)",
  "out=io.BytesIO();doc.save(out);sys.stdout.buffer.write(out.getvalue())",
].join("\n")],{env:{PATH:process.env.PATH}});
async function check(browser,width){
  const mobile=width===360,lang=mobile?"en":"fr";
  const page=await browser.newPage({viewport:{width,height:mobile?780:900},locale:lang,
    isMobile:mobile,hasTouch:mobile,colorScheme:mobile?"dark":"light",serviceWorkers:"block"});
  page.setDefaultTimeout(7500);
  const errors=[],posts=[];
  let redirect=false;
  page.on("pageerror",e=>errors.push(e.message));
  await page.context().addCookies([{url:base.href,name:"fixture",value:"test"}]);
  await page.addInitScript(lang=>localStorage.setItem("bird.prefs",JSON.stringify({lang,welcomed:true})),lang);
  await page.route("**/*",async route=>{
    const req=route.request(),u=new URL(req.url());
    if (u.origin!==base.origin || u.pathname==="/test-unexpected") {
      errors.push("external or redirected");return route.abort();
    }
    if (u.pathname==="/api/health") {
      const response=await route.fetch(),json=await response.json();
      return route.fulfill({response,json:{...json,default_mode:"server",modes:{server:true}}});
    }
    if (req.method()!=="GET") {
      if (u.pathname!=="/api/office/native" || req.method()!=="POST") {
        errors.push("unexpected write");return route.abort();
      }
      posts.push(req.postDataJSON());
      assert.equal((await req.allHeaders()).cookie,undefined);
      if (redirect) return route.fulfill({status:307,headers:{location:"/test-unexpected"}});
    }
    return route.continue();
  });
  const click=el=>mobile?el.tap():el.press("Enter");
  await page.goto(base.href,{waitUntil:"networkidle"});
  const input=page.locator("#composer-input");
  await input.fill(draft);
  await page.setInputFiles("#file-input",{name:filename,buffer:bytes,
    mimeType:"application/vnd.openxmlformats-officedocument.presentationml.presentation"});
  const card=page.locator(".att-tray [data-att='Iris.pptx']");
  const dialog=page.locator("dialog.cx-preview[open]"),action=dialog.locator(".btn-primary");
  const close=()=>page.keyboard.press("Escape");
  await click(card); await action.waitFor();
  assert.match(await dialog.innerText(),mobile?/sent to Bird/:/envoyé à Bird/);
  assert(!/\bnull\b/.test(await dialog.innerText()));
  if(process.env.SHOTS)await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,"consent-"+width+".png")});
  await close();
  assert.equal(posts.length,0);
  // A change of context while the confirmation is visible invalidates the action.
  for (const mode of ["local","user","secure","temporary"]) {
    await click(card); await action.waitFor();
    await page.evaluate(async mode=>{
      const {state}=await import(new URL("core.js",document.querySelector('script[src*="/app.js"]').src));
      const prev=state.prefs.mode;
      if(mode==="secure")state.health.bird_local=true;
      else if(mode==="temporary")state.conv.temp=true;
      else state.prefs.mode=mode;
      document.querySelector("dialog.cx-preview .btn-primary").click();
      state.prefs.mode=prev;state.health.bird_local=false;state.conv.temp=false;
    },mode);
    await dialog.waitFor({state:"hidden"});
  }
  await click(card); await action.waitFor();
  assert.equal(posts.length,0);
  await click(action);
  const picker=dialog.locator("select");
  await picker.waitFor();
  assert.deepEqual(posts,[{name:filename,data:bytes.toString("base64"),lang,edits:[]}]);
  assert.equal(await dialog.locator("h3").textContent(),"Iris <img src=outside>");
  assert.equal(await dialog.locator("img").count(),0);
  assert.equal(await picker.locator("option").count(),2);
  if (mobile) await dialog.getByRole("button",{name:"Next"}).tap();
  else await picker.press("ArrowDown");
  await dialog.locator(".ne-chart svg [data-value='45517.5']").waitFor();
  assert((await dialog.getByRole("img").getAttribute("aria-label")).includes(mobile?"45,517.5":"45 517,5"));
  assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  if (process.env.SHOTS)await page.screenshot({animations:"disabled",path:path.join(process.env.SHOTS,"slides-"+width+".png")});
  await close();
  assert.equal(await input.inputValue(),draft);
  assert.equal(await card.count(),1);
  redirect=true;
  await click(card);await click(action);
  await dialog.getByRole("status").filter({hasText:mobile?/still attached/:/reste joint/}).waitFor();
  assert.equal(posts.length,2);
  await close();
  assert.equal(await input.inputValue(),draft);
  assert.deepEqual(errors,[]);
  console.log("Attachment preview",lang,width,"consent, private modes, chart, redirect, draft OK");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try {for(const width of [1280,360])await check(browser,width);} finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
