// Two independent browser contexts, as for Office on desktop. No shared cookie,
// popup opener or external network. The authorization exchange has API tests.
const {chromium}=require("playwright");
const {pane,view}=require("./ms365.spec.js");
const assert=require("node:assert/strict");
const path=require("node:path");
const crypto=require("node:crypto");
const base="https://www.askbird.io", root=base+"/microsoft365/";
const api=base+"/api/microsoft365/pair/";
const folder=path.resolve(__dirname,"../../microsoft365");
const code="bo1_synthetic."+"X".repeat(43);

async function scenario(browser,lang,host,width,login){
  const fr=lang==="fr";
  const {p,state,requests,errors}=await pane(browser,base,host,width,lang,"normal",true);
  const external=await browser.newPage({locale:lang,hasTouch:fr,viewport:{width:fr?320:1024,height:740},
    colorScheme:fr?"dark":"light",serviceWorkers:"block"});
  p.setDefaultTimeout(16000);
  external.setDefaultTimeout(16000);
  const name=host+"-"+lang;
  const draft="Version locale 42";
  let logged=!login, approved=false, taken=false, challenge, attempts=0;
  external.on("pageerror",err=>errors.push(err.message));
  await external.route("**/*",route=>{
    const req=route.request(), url=new URL(req.url());
    assert.equal(url.origin,base);
    if(url.pathname==="/api/auth/sso/google"){
      assert.equal(url.searchParams.get("next"),"/microsoft365/connect.html");
      assert.ok(!req.url().includes(challenge));
      logged=true;
      // Playwright routes only the first request of an HTTP redirect chain.
      // Model the provider return as a new navigation so it stays intercepted.
      return route.fulfill({contentType:"text/html",body:
        '<script>location.replace("/microsoft365/connect.html?signin=ok")</script>'});
    }
    if(req.url().startsWith(api)){
      const body=req.postDataJSON();
      assert.equal(req.method(),"POST");
      assert.equal(req.headers()["x-bird-office"],"1");
      assert.equal(body.challenge,challenge);
      assert.equal(body.host,host.toLowerCase());
      assert.ok(!body.verifier && !body.instruction);
      if(req.url()===api+"identify")
        return route.fulfill({json:logged?{email:"demo@example.invalid",confirmation:"a".repeat(64)}:{providers:["google"]}});
      assert.equal(req.url(),api+"approve");
      assert.equal(body.confirmation,"a".repeat(64));
      assert.ok(logged && !approved);
      approved=true;
      return route.fulfill({json:{status:"approved"}});
    }
    if(url.pathname==="/microsoft365/mark.svg")
      return route.fulfill({path:path.resolve(folder,"../birds/web/static/brand/mark.svg")});
    if(/^\/microsoft365\/connect\.(js|css|html)$/.test(url.pathname))
      return route.fulfill({path:path.join(folder,path.basename(url.pathname))});
    errors.push(req.url());return route.abort();
  });
  await p.evaluate(()=>{Office.context.ui={openBrowserWindow(url){window.opened=url}}});
  await p.route(api+"claim",route=>{
    const req=route.request(), body=req.postDataJSON();
    assert.equal(req.headers()["x-bird-office"],"1");
    assert.deepEqual(Object.keys(body).sort(),["host","started","verifier"]);
    assert.equal(crypto.createHash("sha256").update(body.verifier).digest("hex"),challenge);
    attempts++;
    if(approved && !taken){
      taken=true;
      return route.fulfill({json:{status:"ready",code,expires_in:30}});
    }
    return route.fulfill({json:{status:"pending"}});
  });
  await p.fill("#goal",draft);
  await view(p,name+"-start");
  await p.focus("#pair");
  await p.keyboard.press("Enter");
  await p.waitForSelector("#pair-stop:visible");
  const first=await p.evaluate(()=>window.opened);
  await p.click("#pair-stop");
  assert.equal(await p.inputValue("#goal"),draft);
  assert.ok(await p.isEnabled("#plan"));
  if(fr)await p.tap("#pair");else await p.click("#pair");
  const url=await p.evaluate(()=>window.opened);
  assert.notEqual(url,first);
  challenge=new URL(url).hash.split(".").at(-1);
  assert.match(challenge,/^[a-f0-9]{64}$/);
  assert.equal(url.split("#")[0],root+"connect.html");
  assert.ok(await p.isDisabled("#plan"));
  await view(p,name+"-pending");
  await external.goto(url);
  if(login){
    const google=external.getByRole("button",{name:/Google/});
    await google.waitFor();
    await view(external,name+"-provider");
    await google.click();
  }
  await external.waitForSelector("#check:visible");
  assert.equal(external.url(),root+"connect.html");
  assert.equal(await external.textContent("#number"),await p.textContent("#pair-number"));
  assert.equal(approved,false);
  await view(external,name+"-consent");
  const confirm=external.getByRole("button",{name:/Confirm/});
  if(fr)await confirm.tap();else {await confirm.focus();await external.keyboard.press("Enter")}
  await external.getByText(/Retournez dans|Return to/).waitFor();
  await p.waitForSelector("#access.linked");
  assert.ok(attempts && taken);
  assert.equal(await p.inputValue("#code"),"");
  assert.equal(await p.inputValue("#goal"),draft);
  assert.equal(requests.length,0);
  assert.deepEqual(await p.evaluate(()=>[localStorage.length,sessionStorage.length,window.reads,window.writes]),[0,0,0,[]]);
  assert.deepEqual(await external.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
  await view(p,name+"-connected");
  state.reply={json:{engine:"qwen-code",message:"OK",actions:[]}};
  await p.click("#plan");
  await p.waitForFunction(()=>!document.querySelector("#goal").disabled);
  assert.equal(requests.length,1);
  assert.equal(requests[0].headers["x-bird-office-code"],code);
  assert.ok(!JSON.stringify(requests[0].body).includes(code));
  await p.click("#forget");
  assert.ok(await p.isVisible("#pair"));
  assert.deepEqual(errors,[]);
  await external.close();
  await p.close();
  console.log(name,"independent browser, explicit consent, draft retained, single user request");
}

(async()=>{
  const browser=await chromium.launch();
  try{
    await scenario(browser,"fr","Excel",320,true);
    await scenario(browser,"en","Word",420,false);
  }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
