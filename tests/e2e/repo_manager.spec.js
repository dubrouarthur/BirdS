// Real front end with local, synthetic responses. Never connect to a real Git host.
const {chromium}=require("playwright");
const fs=require("node:fs");
const path=require("node:path");
const assert=require("node:assert/strict");
const root=path.resolve(__dirname,"../../birds/web/static");
const origin="http://bird.test";
const item=(i,name)=>({name,project:"cp_"+String(i).repeat(32),branch:i===1?"main":"draft",bytes:1500000*i,
  updated:1720000000000,files_count:5,ref:"revision-"+i});
async function run(browser,width,lang){
  const phone=width<640;
  const page=await browser.newPage({viewport:{width,height:phone?710:860},isMobile:phone,hasTouch:phone,
    locale:lang,colorScheme:phone?"dark":"light"});
  const errors=[], deleted=[], sent=[], assets=[];
  let repositories=[{...item(1,"Café Boréal"),source:{kind:"github",full_name:"demo/boreal"}},item(2,"Rapport trimestriel"),
    item(3,"Bilan du programme de transformation "+ "é".repeat(35)),{name:null,project:null,code:"403ca9f244",ref:"legacy",bytes:11000,updated:1740000000000}];
  let conflict=true, pending=false, denial=false, changed="";
  const st=r=>({...r,files:[{path:"index.html",size:21,kind:"file"}],log:[],branches:["main"],head:"a".repeat(40)});
  page.setDefaultTimeout(7500);
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(lang=>{
    if (window!==window.top || location.origin!=="http://bird.test") return;
    localStorage.setItem("bird.prefs",JSON.stringify({welcomed:true,lang}));
    localStorage.setItem("bird.repos",JSON.stringify([{id:"cp_"+"f".repeat(32),name:"Previous tenant"}]));
  },lang);
  await page.route("**/*",async r=>{
    const req=r.request(),url=new URL(req.url()),p=url.pathname;
    if(url.origin!==origin) return r.abort();
    if(p==="/") return r.fulfill({contentType:"text/html",body:fs.readFileSync(path.join(root,"index.html"),"utf8").replace("<html ","<html data-account-history ")});
    if (p.startsWith("/static/")) {
      assets.push(p);
      const file=path.resolve(root,p.slice(8));
      return file.startsWith(root+path.sep)&&fs.existsSync(file)?r.fulfill({path:file}):r.abort();
    }
    const ok=(json,status=200)=>r.fulfill({json,status});
    if(p==="/api/health") return ok({modes:{server:true},default_mode:"server",model_state:"ready",
      accounts:true,session_panel:"1",limits:{}});
    if(p==="/api/auth/me") return ok({enabled:true,account:{email:"testing@example.test",tier:"pro"}});
    if(p==="/api/session/cloud") return ok({private_chat:false,projects:true});
    if(p==="/api/session/environment") return ok({revision:"v1",ports:[3000],variables:[],secrets:[],secret_storage:true,
      public_web:{mode:"ask",hosts:[],max_hosts:8},package_access:true});
    if (!p.startsWith("/api/code/project/")) return ok({});
    const data=req.postDataJSON();
    const op=p.split("/").pop();
    sent.push([op,data]);
    if(req.method()!=="POST"||req.headers()["x-bird-token"]||JSON.stringify(data).includes("cp_ffff")) errors.push("credentials");
    const repo=repositories.find(row=>row.project===data.project);
    if(op==="list"){
      if(denial) return ok({detail:{message:"PRIVATE_ERROR"}},412);
      if(pending) await new Promise(resolve=>setTimeout(resolve,200));
      return ok({projects:repositories,usage:{bytes:9210000,max_bytes:50000000,count:repositories.length,max_count:15}});
    }
    if(op==="identify") return ok({...repositories.at(-1),name:"Ancien dépôt",branch:"main",files_count:6});
    if(op==="rename") {repo.name=data.name;return ok(st(repo));}
    if(op==="delete") {
      deleted.push(data);
      if(data.ref===changed) {
        repositories.find(row=>row.ref===changed).ref="newer";
        return ok({},409);
      }
      if(conflict){conflict=false;return ok({detail:{message:"PRIVATE_ERROR"}},409);}
      repositories=repositories.filter(row=>row.ref!==data.ref);
      return ok({ok:true,archive_removed:data.ref!=="legacy"});
    }
    if(op==="export"||op==="export_by_ref") return r.fulfill({contentType:data.format==="zip"?"application/zip":"application/x-git-bundle",
      headers:{"Content-Disposition":'attachment; filename="Boreal.'+data.format+'"'},body:"fixture"});
    if(op==="state") return ok(st(repo));
    if(op==="files") return ok({files:[{path:"index.html",text:"<h1>Capsule</h1>"}]});
    return ok({});
  });
  const locate=s=>page.locator(s);
  const press=s=>phone?locate(s).tap():locate(s).click();
  const shot=async label=>{
    const failed=await page.evaluate(()=>[...document.querySelectorAll(".rm,.rm-check,.rm-body,.rm-top,.rm-actions,.rm-line")]
      .filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className));
    assert.deepEqual(failed,[]);
    if(process.env.SHOTS) {
      if(phone) await page.waitForTimeout(300); // allow Chromium's transient tap highlight to fade
      await page.screenshot({path:path.join(process.env.SHOTS,`repos-${width}-${lang}-${label}.png`),animations:"disabled",caret:"hide"});
    }
  };
  const chooser=async()=>{
    await press("#rp-button");
    await press('[data-act="rp-manage"]');
    await locate(".rm-card").first().waitFor();
  };
  await page.goto(origin+"/");
  assert.ok(!assets.some(x=>x.includes("repo-manager")));
  await chooser();
  assert.equal(await locate(".rm-card").count(),4);
  assert.equal(await locate(".rm-line .rm-danger").count(),4);
  assert.equal(await page.getByRole("button",{name:(lang==="en"?"Delete":"Supprimer")+" Café Boréal",exact:true}).count(),1);
  if(phone) {
    assert.ok(!await locate(".rm-query input").evaluate(el=>el===document.activeElement));
    assert.ok(await locate(".rm-danger").evaluateAll(buttons=>buttons.every(b=>b.offsetHeight>=44)));
  }
  assert.match(await locate(".rm-progress").innerText(),/4 \/ 15/);
  assert.deepEqual(sent[0],["list",{lang,projects:[]}]);
  await shot("home");
  const search=locate(".rm-query input");
  await search.fill("403ca");
  assert.ok(!await locate(".rm-all").isVisible());
  await press(".rm-danger");
  const prompt=page.getByRole("alertdialog");
  await prompt.waitFor();
  assert.match(await prompt.innerText(),/Ancien dépôt/);
  assert.equal(sent.at(-1)[0],"identify");
  await page.keyboard.press("Escape");
  await prompt.waitFor({state:"detached"});
  assert.equal(deleted.length,0);
  assert.equal(await search.inputValue(),"403ca");
  assert.ok(await locate(".rm-danger").evaluate(el=>el===document.activeElement));
  await press(".rm-line .btn-outline");
  await page.getByText("Ancien dépôt",{exact:true}).waitFor();
  assert.equal(await locate(".rm-line .btn-outline").count(),0);
  await press(".rm-line .btn-icon");
  assert.equal(await locate(".rm-actions button").count(),2);
  const old=page.waitForEvent("download");
  await page.getByText("ZIP",{exact:true}).click();
  await old;
  assert.deepEqual(sent.at(-1),["export_by_ref",{lang,ref:"legacy",format:"zip"}]);
  await search.fill("cafe");
  const more=".rm-line .btn-icon";
  await press(more);
  await press(".rm-actions button:first-child");
  const input=locate(".rm-actions input");
  await input.fill("Atlas 2031");
  await input.press("Enter");
  await page.getByText("Atlas 2031",{exact:true}).waitFor();
  await search.fill("atlas");
  await press(more);
  await shot("export");
  for (const [label,ext] of [["ZIP","zip"],["Git bundle","bundle"]]){
    const got=page.waitForEvent("download");
    await page.getByText(label,{exact:true}).click();
    assert.equal((await got).suggestedFilename(),"Boreal."+ext);
  }
  await press(more);
  if(phone) await press(".rm-danger");
  else await locate(".rm-danger").press("Enter");
  await prompt.waitFor();
  assert.equal(deleted.length,0);
  assert.match(await prompt.innerText(),/Atlas 2031/);
  assert.match(await prompt.innerText(),/GitHub/);
  assert.ok(await locate(".rm-check .btn-outline").evaluate(el=>el===document.activeElement));
  await shot("confirm");
  const firstTap=await locate(".rm-danger").boundingBox();
  const confirmTap=await locate(".rm-check .btn-danger-solid").boundingBox();
  assert.ok(confirmTap.x+confirmTap.width<firstTap.x,"a second tap at the same spot must never confirm");
  if(phone) await press(".rm-check .btn-outline");
  else await page.keyboard.press("Enter");
  await prompt.waitFor({state:"detached"});
  assert.equal(deleted.length,0);
  assert.equal(await search.inputValue(),"atlas");
  await press(".rm-danger");
  await press(".rm-actions .btn-danger-solid");
  await locate(".rm-live.error").waitFor();
  assert.equal(deleted.length,1);
  assert.doesNotMatch(await locate(".rm").innerText(),/PRIVATE_ERROR|Previous tenant/);
  await press(".rm-head .btn:first-of-type");
  await locate(".rm-live.error").waitFor({state:"detached"});
  await press(".rm-danger");
  const reads=sent.filter(([op])=>op==="list").length;
  await press(".rm-actions .btn-danger-solid");
  await locate(".rm-empty").waitFor();
  assert.match(await locate(".rm-live").innerText(),/Dépôt supprimé|Repository deleted/);
  assert.match(await locate(".rm-progress").innerText(),/3 \/ 15/);
  assert.equal(sent.filter(([op])=>op==="list").length,reads);
  assert.deepEqual(deleted,[0,1].map(()=>({lang,ref:"revision-1",confirm:true})));
  await search.fill("rap");
  await press(".rm-line .btn-outline");
  await locate("#cg-tab-files").waitFor();
  assert.match(await locate("#canvas").innerText(),/index.html/);
  assert.match(await locate("#rp-button").getAttribute("aria-label"),/Rapport trimestriel/);
  assert.equal(sent.filter(([op])=>op==="new").length,0);
  assert.doesNotMatch(await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage])),/Rapport trimestriel|Atlas 2031/);
  await press('#canvas [data-k="close"]');
  await page.goto(origin+"/#reglages-environnement");
  await press("#cl-repos");
  await locate(".rm-card").first().waitFor();
  await search.fill("bilan");
  await press(".rm-danger");
  await shot("long");
  await press(".rm-check .btn-outline");
  await prompt.waitFor({state:"detached"});
  await search.fill("403ca");
  await press(".rm-danger");
  await press(".rm-check .btn-danger-solid");
  await locate(".rm-live.error").waitFor();
  assert.match(await locate(".rm-live").innerText(),/archive/i);
  assert.equal(await locate(".rm-card").count(),0);
  assert.deepEqual(deleted.at(-1),{lang,ref:"legacy",confirm:true});
  await search.fill("rap");
  await press(".rm-line .btn-outline");
  await locate(".ec-dialog").waitFor();
  await page.keyboard.press("Escape");
  await press("#cl-repos");
  const batch=async n=>{
    await press(".rm-all");
    await prompt.waitFor();
    assert.match(await prompt.innerText(),/GitHub/);
    assert.ok((await prompt.innerText()).includes("("+n+")"));
    assert.ok(await locate(".rm-check .btn-outline").evaluate(el=>el===document.activeElement));
    assert.ok(await locate(".rm-check .btn-danger-solid").isDisabled());
  };
  await batch(2);
  await shot("all");
  await page.keyboard.press("Escape");
  await prompt.waitFor({state:"detached"});
  const initial=deleted.length;
  await batch(2);
  await press(".rm-ack");
  await press(".rm-check .btn-danger-solid");
  await locate(".rm-empty").waitFor();
  await locate(".rm-live").filter({hasText:"2 / 2"}).waitFor();
  assert.deepEqual(deleted.slice(initial),[2,3].map(i=>({lang,ref:"revision-"+i,confirm:true})));
  assert.ok(!await locate(".rm-all").isVisible());
  repositories=[item(4,"Four"),item(5,"Five"),item(6,"Six")];
  await press(".rm-head .btn:first-of-type");
  await batch(3);
  changed="revision-5";
  repositories.push(item(7,"Created since confirmation"));
  await press(".rm-ack");
  await press(".rm-check .btn-danger-solid");
  await locate(".rm-live.error").filter({hasText:"1 / 3"}).waitFor();
  assert.equal(await locate(".rm-card").count(),3);
  assert.deepEqual(repositories.map(r=>r.ref),["newer","revision-6","revision-7"]);
  await page.keyboard.press("Escape");
  denial=true;
  await press("#cl-repos");
  await locate(".rm-live.error").waitFor();
  assert.equal(await locate(".rm-card").count(),0);
  denial=false;pending=true;
  await press(".rm-head .btn:first-of-type");
  await page.evaluate(()=>document.dispatchEvent(new CustomEvent("bird:account",{detail:{email:"other@example.test"}})));
  await page.waitForTimeout(300);
  assert.equal(await locate(".rm").count(),0);
  assert.deepEqual(errors,[]);
  console.log("OK",width,lang,"list, identify, rename, export, cancel, conflict, delete, open, cloud, other account");
  await page.close();
}
// Verify actual account-bound IDs, exports and the signed delete flow without a live backend.
async function local(browser){
  const {spawn}=require("node:child_process");
  const {once}=require("node:events");
  const {navTo}=require("./nav-ui");
  const socket=require("node:net").createServer().listen(0,"127.0.0.1");
  await once(socket,"listening");
  const port=socket.address().port, url="http://127.0.0.1:"+port;
  await new Promise(resolve=>socket.close(resolve));
  const cwd=path.resolve(__dirname,"../..");
  const dir=fs.mkdtempSync(path.join(require("node:os").tmpdir(),"bird-repos-test-"));
  const env=Object.fromEntries(Object.entries(process.env)
    .filter(([name])=>["PATH","HOME","TMPDIR","LANG","SystemRoot"].includes(name)));
  const server=spawn(process.env.PYTHON||path.join(cwd,".venv/bin/python"),
    ["-IB","tests/fixtures/account_server.py","--port",String(port)],
    {cwd,env:{...env,BIRD_CODE_DIR:dir,BIRD_CODE_STORE:"disk"},stdio:["ignore","ignore","inherit"]});
  const page=await browser.newPage({locale:"fr-FR",viewport:{width:1280,height:840}});
  page.setDefaultTimeout(16000);
  try{
    for(let i=0;i<120;i++){
      if(server.exitCode!==null) throw Error("Account fixture did not start");
      if(await fetch(url+"/api/health").then(r=>r.ok,()=>false)) break;
      await page.waitForTimeout(200);
    }
    await page.route("**/*",route=>new URL(route.request().url()).origin===url?route.continue():route.abort());
    await page.addInitScript(()=>{
      if(window===window.top && location.hostname==="127.0.0.1")
        localStorage.setItem("bird.prefs",JSON.stringify({lang:"fr",welcomed:true}));
    });
    await page.goto(url);
    await navTo(page,"#nav-account");
    await page.fill("#acct-email-panel","depot@example.test");
    await page.click("#account-panel .acct-go");
    await page.fill("#acct-code-panel","123456");
    await page.locator("#account-panel").waitFor({state:"hidden"});
    await page.click("#rp-button");
    await page.click('[data-act="rp-new"]');
    await page.locator("#rp-button").filter({hasText:"Nouveau projet"}).waitFor();
    await page.reload();
    await page.click("#rp-button");
    await page.click('[data-act="rp-manage"]');
    await page.click(".rm-line .btn-icon");
    await page.click(".rm-actions button:first-child");
    await page.fill(".rm-actions input","Atelier ouvert");
    await page.locator(".rm-actions input").press("Enter");
    await page.getByText("Atelier ouvert",{exact:true}).waitFor();
    await page.click(".rm-line .btn-icon");
    for(const [kind,magic] of [["ZIP","PK"],["Git bundle","# v2 git bundle"]]){
      const download=page.waitForEvent("download");
      await page.getByText(kind,{exact:true}).click();
      const bytes=fs.readFileSync(await (await download).path());
      assert.equal(bytes.subarray(0,magic.length).toString(),magic);
    }
    await page.click(".rm-line .btn-outline");
    await page.locator("#cg-tab-files").waitFor();
    assert.match(await page.locator("#canvas").innerText(),/README.md/);
    await page.click('#canvas [data-k="close"]');
    await page.click("#rp-button");
    await page.click('[data-act="rp-manage"]');
    await page.click(".rm-danger");
    await page.getByRole("alertdialog").getByRole("button",{name:"Annuler"}).click();
    assert.equal(await page.locator(".rm-card").count(),1);
    await page.click(".rm-danger");
    await page.getByRole("alertdialog").getByRole("button",{name:"Supprimer"}).click();
    await page.locator(".rm-empty").waitFor();
    const list=await page.request.post(url+"/api/code/project/list",{data:{},headers:{Origin:url}});
    assert.equal(list.status(),200);
    assert.deepEqual((await list.json()).projects,[]);
    for(let i=0;i<2;i++){
      if(i===0) await page.keyboard.press("Escape");
      await page.click("#rp-button");
      await page.click('[data-act="rp-new"]');
      await page.locator('[data-act="rp-new"]').waitFor({state:"hidden"});
    }
    await page.click("#rp-button");
    await page.click('[data-act="rp-manage"]');
    await page.click(".rm-all");
    assert.equal(await page.locator(".rm-card").count(),2);
    await page.click(".rm-ack");
    await page.click(".rm-check .btn-danger-solid");
    await page.locator(".rm-live").filter({hasText:"2 / 2"}).waitFor();
    const empty=await page.request.post(url+"/api/code/project/list",{data:{},headers:{Origin:url}});
    assert.deepEqual((await empty.json()).projects,[]);
    await page.keyboard.press("Escape");
    await page.click("#rp-button");
    assert.doesNotMatch(await page.innerText("#rp-menu"),/Atelier ouvert/);
    console.log("OK local API with isolated store, account reload, real ZIP, Git bundle, open, delete");
  } finally{
    await page.close();
    if(server.exitCode===null){server.kill();await once(server,"exit");}
    fs.rmSync(dir,{force:true,recursive:true});
  }
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try {
    await local(browser);
    for(const [width,lang] of [[1280,"fr"],[320,"en"],[360,"fr"],[1280,"en"]]) await run(browser,width,lang);
  }
  finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
