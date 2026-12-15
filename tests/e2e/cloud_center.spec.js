// The real Settings page, synthetic accounts, no external traffic or actual VMs.
const {chromium} = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname,"../../birds/web/static");
const project = "cp_"+"b".repeat(32);
const name = "Atelier Boréal";
const remote = "cp_"+"e".repeat(32);
const script = "npm ci\nnpm run test";
const instructions = "Prépare le rapport du mois après les tests.";

async function run(browser, width, lang) {
  const phone=width<640;
  const page=await browser.newPage({viewport:{width,height:phone?780:930}, locale:lang,
    isMobile:phone,hasTouch:phone,colorScheme:phone?"dark":"light"});
  page.setDefaultTimeout(14000);
  const errors=[], sent=[], cloud=[];
  let user="first@example.test", packages=true, projects=0, deny=true;
  const env={revision:"v1",ports:[3000],variables:["REGION"],secrets:[],secret_storage:true,
    setup:"",instructions:"",public_web:{mode:"ask",hosts:[],max_hosts:8},package_access:true};
  page.on("pageerror", e=>errors.push(e.message));
  await page.addInitScript(lang=>{
    localStorage.setItem("bird.prefs",JSON.stringify({lang,welcomed:true}));
    localStorage.setItem("bird.repos",JSON.stringify([{id:"cp_"+"c".repeat(32),name:"Previous tenant"}]));
    document.addEventListener("bird:cloud-settings",()=>window.cloudUpdates=(window.cloudUpdates||0)+1);
  },lang);
  await page.route("**/*",r=>{
    const req=r.request(),url=new URL(req.url()),p=url.pathname;
    if(url.origin!=="http://bird.test") return r.abort();
    if(p==="/") return r.fulfill({path:path.join(root,"index.html")});
    if(p.startsWith("/static/")){
      const file=path.resolve(root,p.slice(8));
      if(file.startsWith(root+path.sep)&&fs.existsSync(file)) return r.fulfill({path:file});
      return r.abort();
    }
    const ok=json=>r.fulfill({json});
    if(p==="/api/health") return ok({modes:{server:true},default_mode:"server",model_state:"ready",
      accounts:true,session_panel:"1",limits:{}});
    if(p==="/api/auth/me") return ok({enabled:true,account:{email:user,tier:"pro"}});
    if(["/api/session/cloud","/api/session/environment","/api/code/project/new","/api/code/project/list"].includes(p)){
      for(const k of ["x-bird-token","x-bird-endpoint","x-bird-model"]) if(k in req.headers()) errors.push(k);
      const body=req.postDataJSON();
      if(p==="/api/code/project/list") {
        return ok({projects: projects && user.startsWith("first") ?
          [{project:remote,name:"Archive distante",branch:"main"},{project,name,branch:"main"}] : []});
      }
      if(req.method()!=="POST") errors.push(p);
      if(p==="/api/session/cloud"){
        if ("packages" in body){ cloud.push(body); packages=body.packages; }
        return ok(user.startsWith("first")?{private_chat:true,projects:true,packages}:{private_chat:false,projects:true});
      }
      if(p==="/api/code/project/new"){
        projects++;
        assert.equal(body.name,name);
        assert.equal(body.files[0].path,"README.md");
        return ok({project,name,branch:"main"});
      }
      if (body.project===remote) return ok({...env,public_web:{mode:"hosts",hosts:["example.org"],max_hosts:8}});
      assert.equal(body.project,project);
      if(body.revision){
        sent.push(body);
        if(deny) return r.fulfill({status:400,json:{detail:{code:"invalid_setup",trace:"PRIVATE_ERROR"}}});
        Object.assign(env,{ports:body.ports,setup:body.setup,instructions:body.instructions,revision:"v2"});
      }
      return ok(env);
    }
    return ok({});
  });
  const locate=s=>page.locator(s);
  const press=s=>phone?locate(s).tap():locate(s).click();
  const back=()=>phone?press("#btn-back"):page.goBack();
  const shot=async label=>{
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await page.evaluate(()=>[...document.querySelectorAll(".cl-root,.ec-dialog,.ec-body,.ec-box,.ec-edit")].every(e=>e.scrollWidth<=e.clientWidth+1)));
    if(process.env.SHOTS) await page.screenshot({path:path.join(process.env.SHOTS,"cloud-"+width+"-"+label+".png"),animations:"disabled",caret:"hide"});
  };
  await page.goto("http://bird.test/#reglages-environnement");
  const sw='#cloud-settings [role=switch]';
  await locate(sw+'[aria-checked=true]').waitFor();
  assert.equal(await locate("#cl-project option").count(),0);
  assert.equal(projects,0);
  await shot("home");
  await press(sw);
  await locate(sw+'[aria-checked=false]').waitFor();
  assert.deepEqual(cloud,[{packages:false,previous:true}]);
  await locate(".cl-create input").fill(name);
  await press(".cl-create button");
  const dlg=".ec-dialog";
  await locate(dlg).waitFor();
  assert.equal(projects,1);
  await press("#ec-scripts summary");
  const setup=locate("#ec-scripts textarea").first(), notes=locate("#ec-scripts textarea").last();
  assert.equal(await locate("#ec-scripts .ec-count").first().innerText(),"0 / 4000");
  await setup.fill(script);
  await notes.fill(instructions);
  await shot("scripts");
  await press("#ec-ports summary");
  await locate("#ec-ports input").fill("5173, 3000");
  await shot("ports");
  const save=".ec-dialog button[type=submit]";
  await press(save);
  await locate("#sp-web-error").waitFor();
  assert.doesNotMatch(await locate(dlg).innerText(),/PRIVATE_ERROR/);
  assert.ok(await setup.evaluate(el=>el===document.activeElement));
  deny=false;
  await setup.fill(script);
  await press(save);
  await locate(dlg).waitFor({state:"detached"});
  assert.equal(sent.length,2);
  assert.deepEqual(sent[1],{project,revision:"v1",setup:script,instructions,ports:[5173,3000]});
  assert.equal(await page.evaluate(()=>window.cloudUpdates),2);
  // The new project can be picked from chat. Neither the name nor the project key goes to disk.
  await back();
  await press("#rp-button");
  assert.doesNotMatch(await locate("#rp-menu").innerText(),/Previous tenant/);
  await press('[data-repo="'+project+'"]');
  await locate("#rp-menu").waitFor({state:"hidden"});
  assert.match(await locate("#rp-button").getAttribute("aria-label"),/Boréal/);
  if (phone) {
    await page.evaluate(async () => (await import("/static/repo-picker.js")).rememberRepo({
      project:"cp_"+"d".repeat(32),name:"Second project",branch:"main",
    }));
    await press("#rp-button");
    await press('[data-repo^="cp_d"]');
    assert.match(await locate("#rp-button").getAttribute("aria-label"),/Second project/);
  }
  await page.evaluate(()=>document.getElementById("nav-settings").click());
  if(!phone) await press('[data-set-section="cloud"]');
  else if(await locate(".set-layout.is-list").count()) await press('[data-set-section="cloud"]');
  await locate("#cl-project").waitFor();
  assert.match(await locate("#cl-project").innerText(),/Atelier Boréal/);
  await page.waitForFunction(()=>document.querySelector("#cl-project")?.options.length===2);
  const projectPicker = locate("#cl-project");
  assert.match(await projectPicker.innerText(),/Archive distante/);
  await projectPicker.selectOption({label:"Archive distante · main"});
  await shot("access");
  const keys = '[data-cloud="secrets"]';
  await press(keys);
  const entry = "#ec-secrets";
  await locate(entry+"[open]").waitFor();
  await press(entry+" .ec-add");
  await locate(entry+' input[type=url]').fill("https://api.example.org/report");
  await locate(entry+' input[type=password]').fill("synthetic-value");
  await locate(entry+" [role=status]").filter({hasText:"api.example.org"}).waitFor();
  assert.doesNotMatch(await locate(entry).innerText(),/synthetic-value/);
  await press(entry+" .ec-example button");
  await locate("#ec-network[open]").waitFor();
  await locate("#sp-web-hosts").fill("api.example.org");
  await press(entry+" summary");
  assert.ok(await locate(entry+" .ec-example").isHidden());
  await press(".sp-web-actions button[type=button]");
  assert.equal(sent.length,2);
  // Focus is restored by the dialog's native close event, dispatched after the tap.
  await locate(dlg).waitFor({state:"detached"});
  assert.ok(await locate(keys).evaluate(el=>el===document.activeElement));
  await press('[data-cloud="network"]');
  await locate("#ec-network[open]").waitFor();
  assert.equal(await locate("#sp-web-hosts").inputValue(),"example.org");
  await press(".sp-web-actions button[type=button]");
  await projectPicker.selectOption({label:name+" · main"});
  await press("#cl-project + button");
  await press("#ec-scripts summary");
  assert.equal(await setup.inputValue(),script);
  assert.equal(await notes.inputValue(),instructions);
  const ref=await notes.elementHandle();
  const noDisk=async()=>assert.ok(await page.evaluate(terms=>{
    const text=JSON.stringify([localStorage,sessionStorage]);
    return terms.every(t=>!text.includes(t));
  },[project,name,"Archive distante",remote,"synthetic-value","Second project","cp_"+"d".repeat(32),"npm ci",instructions]));
  await noDisk();
  user="second@example.test";
  await page.evaluate(async ()=>(await import("/static/account.js")).loadAccount(true));
  await locate(dlg).waitFor({state:"detached"});
  await locate(".cl-create input").waitFor();
  await page.waitForFunction(async()=>!(await import("/static/chat-memory.js")).sessionChats.has("cloud-project"));
  assert.equal(await ref.evaluate(el=>el.value),"");
  assert.equal(await locate("#cl-project option").count(),0);
  assert.equal(await locate(sw).count(),0);
  assert.doesNotMatch(await locate(".cl-root").innerText(),/Boréal|Previous tenant/);
  await back();
  await press("#rp-button");
  assert.equal(await locate('[data-repo="'+project+'"]').count(),0);
  assert.doesNotMatch(await locate("#rp-menu").innerText(),/Previous tenant|Second project/);
  assert.doesNotMatch(await locate("#rp-button").getAttribute("aria-label"),/Boréal|Second project/);
  assert.equal(projects,1);
  await noDisk();
  assert.deepEqual(errors,[]);
  console.log("OK",width,lang,"cloud settings, private project scripts, ports, retry, account isolation");
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.BROWSER_PATH||undefined});
  try{for(const [width,lang] of [[1280,"fr"],[320,"en"]]) await run(browser,width,lang);}
  finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
