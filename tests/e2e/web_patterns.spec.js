// SHOTS=/tmp/patterns BROWSER_PATH=/usr/bin/chromium node tests/e2e/web_patterns.spec.js
// Run the actual bilingual skill examples without a server or external requests.
const {chromium}=require(process.env.BIRD_PLAYWRIGHT || "playwright");
const fs=require("node:fs");
const path=require("node:path");
const assert=require("node:assert/strict");

const root=path.join(__dirname,"../..");
const names=["index.html","guide.html","journal.html"];
const origin="https://example.invalid/";
function examples(lang) {
  const skill=fs.readFileSync(path.join(root,"birds/engine/skills","bird-web-patterns."+lang+".md"),"utf8");
  const parts=[...skill.matchAll(/```html\n([\s\S]+?)\n```/g)].map(m=>m[1]);
  assert.equal(parts.length,4);
  const icons=fs.readFileSync(path.join(root,"birds/engine/skills","bird-web-icons."+lang+".md"),"utf8");
  const links=icons.match(/```html\n([\s\S]+?<\/style>)/)[1];
  parts[1]=parts[1].replace("</p>","</p>"+links);
  return names.map((name,i)=>{
    const nav=parts[0].replace('aria-current="page" ',"").replace('href="'+name+'"','href="'+name+'" aria-current="page"');
    const body=nav.replace("</main>",parts[i+1]+"</main>");
    return '<!doctype html><html lang="'+lang+'"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+
      '<style>html{color-scheme:light dark}body{font:1rem/1.5 system-ui;margin:0}main{width:min(90%,68rem);margin:3rem auto}</style>'+body;
  });
}

async function test(browser,lang,width,scheme){
  const pages=examples(lang),errors=[];
  const context=await browser.newContext({hasTouch:width===360,colorScheme:scheme,
    viewport:{width,height:width===360?740:800}});
  const page=await context.newPage();
  page.on("pageerror",error=>errors.push(String(error)));
  await context.route("**/*",route=>{
    const url=route.request().url();
    const i=names.findIndex(name=>url===origin+name);
    if(i<0){errors.push(url);return route.abort()}
    return route.fulfill({body:pages[i],contentType:"text/html; charset=utf-8",
      headers:{"Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'"}});
  });
  const click=async locator=>{
    if(width===360)await locator.tap();
    else {await locator.focus();await page.keyboard.press("Enter")}
  };
  await page.goto(origin+names[0]);
  for(const [i,name] of names.entries()){
    await page.waitForURL(origin+name);
    assert.equal(await page.locator("nav.routes [aria-current]").getAttribute("href"),name);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
      [...document.querySelectorAll("nav a")].every(a=>a.offsetHeight>=44)));
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,[lang,width,scheme,name].join("-")+".png")});
    if(i===0){
      assert.equal(await page.locator(".trails a").count(),2);
      assert.ok(await page.locator(".trails a").evaluateAll(links=>links.every(link=>{
        const svg=link.querySelector('svg[aria-hidden="true"]');
        return link.innerText.trim() && link.offsetHeight>=44 && svg.getBBox().width>0 &&
          svg.getBoundingClientRect().width===22 && getComputedStyle(svg).stroke===getComputedStyle(link).color;
      })));
      await page.keyboard.press("Tab");
      assert.ok(await page.locator(".skip").evaluate(e=>e===document.activeElement&&getComputedStyle(e).clipPath==="none"));
      await page.keyboard.press("Enter");
      await page.waitForSelector("#content:focus");
    }
    if(i===1){
      await click(page.locator('.chapters a[href="#bridge"]'));
      await page.waitForSelector("#bridge:target");
    }
    if(i===2)assert.equal(await page.locator("table caption,th[scope]").count(),6);
    await click(i===0?page.locator(".trails a").first():page.locator("nav.routes a").nth((i+1)%3));
  }
  await page.waitForURL(origin+names[0]);
  assert.deepEqual(errors,[]);
  console.log(lang,width,scheme,"passed");
  await context.close();
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try{
    for(const lang of ["fr","en"])for(const width of [360,1280])for(const scheme of ["light","dark"])
      await test(browser,lang,width,scheme);
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
