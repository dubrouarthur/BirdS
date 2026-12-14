// Real task pane with synthetic documents, Office.js and model responses.
// All external URLs (including Microsoft) are intercepted. With the optional
// development certificates, use serve.py for loopback static assets only.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const path=require("node:path");
const fs=require("node:fs");
const local="https://localhost:3000", hosted="https://www.askbird.io";
const sample="Réunion prévue le 12 juin", suggestion="Réunion du 12 juin";
const folder=path.resolve(__dirname,"../../microsoft365");
const mime={html:"text/html",js:"text/javascript",css:"text/css"};
const valid={json:{engine:"qwen-code",proposal:suggestion}};
const serveLocal=!!(process.env.BIRD_OFFICE_CERT && process.env.BIRD_OFFICE_KEY);

async function pane(browser,origin,host,width,language="fr-FR",boot="normal",chat=false,nativeAdapter=false){
  const loopback=serveLocal && origin===local;
  const p=await browser.newPage({serviceWorkers:"block",viewport:{width,height:780},ignoreHTTPSErrors:loopback,
    locale:language,hasTouch:width<=320,colorScheme:(host==="Excel"||nativeAdapter)&&width<=320?"dark":"light"});
  if (boot!=="normal") await p.clock.install();
  p.setDefaultTimeout(5000);
  const root=origin+"/microsoft365/", requests=[],errors=[];
  const state={reply:origin===local?{json:{text:suggestion}}:valid,boot,loads:0};
  p.on("pageerror",err=>errors.push(err.message));
  await p.route("**/*",route=>{
    const req=route.request(), url=req.url();
    if (url==="https://appsforoffice.microsoft.com/lib/1/hosted/office.js") {
      state.loads++;
      if (state.boot==="blocked") return route.abort("blockedbyclient");
      const onReady={
        late:"cb=>{window.ready=cb;return new Promise(()=>{})}",
        reject:"()=>Promise.reject(Error('internal detail'))",
        throwing:"()=>{throw Error('internal detail')}",
        outside:"cb=>cb({host:null})",
      }[state.boot] || "cb=>cb({host:'"+host+"'})";
      const serve=()=>route.fulfill({contentType:"text/javascript",body:
        "window.Office={DocumentMode:{ReadOnly:0,ReadWrite:1},context:{displayLanguage:'"+language+"',"+
        "document:{mode:1},requirements:{isSetSupported:(name,version)=>{window.checks.push([name,version]);return window.supported}}},"+
        "HostType:{Word:'Word',PowerPoint:'PowerPoint',Excel:'Excel'},onReady:"+onReady+"};"+
        "window."+host+"={run(){throw Error('unexpected document access')}};"+
        "window.writes=[]; window.reads=0; window.checks=[]; window.supported=true;"});
      if (state.boot==="slow") return new Promise(resolve=>{state.release=()=>resolve(serve())});
      return serve();
    }
    if (url===root+host.toLowerCase()+".js") return route.fulfill({contentType:"text/javascript",
      body:"export async function read"+host+"(){window.reads++;return {text:window.input??'"+sample+"',target:'Sélection "+host+
        "',async verify(){if(window.changed)throw new Error('changed')},"+
        "async apply(text){if(window.changed)throw new Error('changed');window.writes.push(text);return text}}}"});
    if(nativeAdapter && url===root+"test-host.js") return route.fulfill({contentType:mime.js,
      path:path.resolve(__dirname,"../js/ms365-"+host.toLowerCase()+"-host.mjs")});
    if(nativeAdapter && url===root+host.toLowerCase()+"-actions.js") return route.fulfill({contentType:mime.js,
      path:path.join(folder,host.toLowerCase()+"-actions.js")});
    if (url===root+host.toLowerCase()+"-actions.js") return route.fulfill({contentType:"text/javascript",
      body:"export async function prepare"+host+"(actions){ window.prepared=actions;"+
        "if(window.preparationError)throw Error(window.preparationError);"+
        "const apply=async()=>{if(window.applyError)throw Error(window.applyError);window.writes.push(actions)};"+
        "apply.revise=next=>{actions=next};return apply;}"});
    if(nativeAdapter && url===root+"excel-context.js")return route.fulfill({contentType:mime.js,path:path.join(folder,"excel-context.js")});
    if (url===root+"excel-context.js") return route.fulfill({contentType:"text/javascript",body:
      "export async function captureExcelTarget(){return {}}"+
      "export async function captureRange(){window.reads++;if(window.refuse)throw Error(window.refuse);"+
      "return {address:'Budget!B2:B3',values:[['42,50 €'],['124 €']]}}"+
      "export async function verifyRange(){if(window.changed)throw Error('changed')}"});
    if (url===(origin===local?root+"propose":origin+"/api/microsoft365/agent") ||
        url===hosted+"/api/microsoft365/plan" || url===hosted+"/api/microsoft365/chat"){
      requests.push({body:req.postDataJSON(),headers:req.headers(),method:req.method(),url});
      if (state.hold) return new Promise(resolve=>{
        state.release=()=>resolve(route.fulfill(state.reply).catch(()=>{}));
        state.notified?.();
      });
      return route.fulfill(state.reply);
    }
    const asset=url.startsWith(root)?url.slice(root.length)||"index.html":"";
    if (loopback && req.method()==="GET" && /^(index\.html|panel\.css|mark\.svg|(panel|powerpoint|word|excel)\.js)$/.test(asset))
      return route.continue();
    if (/^(index\.html|panel\.css|(panel|pair|powerpoint|word|excel|office-chat|chat-reply|action-preview)\.js)$/.test(asset))
      return route.fulfill({path:path.join(folder,asset),contentType:mime[asset.split(".")[1]]});
    if (asset==="mark.svg") return route.fulfill({path:path.join(folder,"../birds/web/static/brand/mark.svg"),contentType:"image/svg+xml"});
    errors.push(url); return route.abort();
  });
  const page=await p.goto(root,{waitUntil:boot==="slow"?"domcontentloaded":"load"});
  if (loopback) assert.equal(page.headers()["cache-control"],"no-store");
  if (boot!=="normal") return {p,requests,state,errors};
  if(origin===hosted){
    await p.waitForSelector("#goal:visible");
    if(chat)return {p,requests,state,errors};
    await p.click("#rewrite-tab");
  }
  await p.waitForSelector("#read:enabled");
  assert.equal(await p.evaluate(()=>window.reads),0);
  assert.equal(requests.length,0);
  return {p,requests,state,errors};
}
async function view(p,name){
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
  if (!process.env.SHOTS) return;
  fs.mkdirSync(process.env.SHOTS,{recursive:true});
  await p.screenshot({path:path.join(process.env.SHOTS,"microsoft-"+name+".png"),fullPage:true});
}
async function exerciseStartup(browser){
  for (const [mode,language,message] of [
    ["blocked","fr-FR",/Impossible de charger Office\.js/],
    ["slow","en-US",/Office\.js is taking a while/],
    ["late","fr-FR",/l’application ne répond pas encore/],
    ["reject","en-US",/failed to initialize/],
    ["throwing","fr-FR",/initialisation du complément a échoué/],
    ["outside","en-US",/Open a document in Word/],
  ]){
    const {p,state,requests,errors}=await pane(browser,hosted,"Excel",320,language,mode);
    await p.clock.fastForward(13000);
    await p.locator("#guide").filter({hasText:message}).waitFor();
    assert.ok(await p.isDisabled("#read"));
    assert.equal(await p.isVisible("#retry"),mode!=="outside");
    assert.ok(!(await p.innerText("body")).includes("internal detail"));
    await view(p,"startup-"+mode);
    if (mode==="slow") state.release();
    if (mode==="late") await p.evaluate(()=>{window.ready({host:"Excel"});window.ready({host:"Excel"})});
    if (mode==="blocked"){
      assert.match(await p.innerText("#guide"),/appsforoffice\.microsoft\.com/);
      state.boot="normal";
      await Promise.all([p.waitForEvent("load"),p.click("#retry")]);
      assert.equal(state.loads,2);
    }
    if (["blocked","slow","late"].includes(mode)){
      await p.click("#rewrite-tab");
      await p.waitForSelector("#read:enabled");
      await p.clock.fastForward(13000);
      assert.ok(await p.isHidden("#retry"));
      assert.equal(await p.locator("#intent option").count(),4);
      assert.equal(await p.locator("#examples button").count(),2);
      await p.click("#read");
      await p.waitForSelector("#source:visible");
      assert.equal(await p.evaluate(()=>window.reads),1);
    }
    assert.equal(requests.length,0);
    assert.deepEqual(errors,[]);
    await p.close();
  }
  console.log("Office startup: CDN blocked or slow, retry, late or rejected onReady and no host OK");
}
async function exercise(browser,origin,host,width){
  const {p,requests,errors,state}=await pane(browser,origin,host,width);
  const online=origin===hosted;
  if(online && host==="Word")state.reply={json:{engine:"bird-shared",proposal:suggestion}};
  assert.equal(await p.isVisible("#modes"),online);
  if (width<=320) await p.tap("#read"); else await p.press("#read","Enter");
  await p.waitForSelector("#ask:enabled");
  assert.equal(requests.length,0);
  await p.selectOption("#intent","shorten");
  await p.click("#ask");
  await p.waitForFunction(value=>document.querySelector("#proposal").value===value,suggestion);
  assert.equal(requests.length,1);
  const [{body,headers,method}]=requests;
  assert.equal(method,"POST");
  assert.equal(headers.authorization,undefined);
  assert.equal(headers.referer,undefined);
  if (!online) {
    assert.deepEqual(body,{text:sample,intent:"shorten"});
    assert.equal(headers["x-bird-office"],"1");
  } else {
    assert.equal(headers["x-bird-office"],"1");
    assert.equal(headers["x-bird-office-code"],undefined);
    assert.deepEqual(body,{host:host.toLowerCase(),selection:sample,lang:"fr",
      instruction:"Raccourcis en gardant les informations essentielles."});
    assert.ok((await p.textContent("#privacy")).includes("Compte Bird requis"));
  }
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await view(p,(online?"public-":"local-")+host);
  await p.click("#reset");
  await p.keyboard.press("Escape");
  assert.equal(await p.inputValue("#proposal"),suggestion);
  assert.equal(await p.evaluate(()=>document.activeElement.id),"reset");
  await p.evaluate(()=>window.changed=true);
  await p.click("#apply");
  await p.getByText(/La sélection a changé/).waitFor();
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  assert.equal(await p.inputValue("#proposal"),suggestion);
  assert.ok(await p.isDisabled("#apply"));
  await p.click("#reset");
  await p.click("#continue");
  await p.evaluate(()=>window.changed=false);
  await p.click("#read");
  await p.fill("#proposal","Réunion le 12 juin");
  await p.click("#apply");
  await p.getByText(/Modification relue/).waitFor();
  assert.deepEqual(await p.evaluate(()=>window.writes),["Réunion le 12 juin"]);
  assert.equal(await p.inputValue("#proposal"),"");
  assert.equal(requests.length,1);
  assert.deepEqual(await p.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
  assert.deepEqual(errors,[]);
  console.log(host,width,online?"hosted contract":"private pilot","preview, selection conflict, explicit apply OK");
  await p.close();
}

async function restrictedPlan(browser){
  for (const [width,language,message] of [[320,"fr-FR",/Votre offre n’inclut pas Bird/],
    [400,"en-US",/Your plan doesn’t include Bird/]]){
    const {p,state,errors,requests}=await pane(browser,hosted,"Excel",width,language,"normal",true);
    state.reply={status:403,json:{detail:{code:"plan_restricted",message:"private detail"}}};
    const draft=language==="fr-FR"?"Prépare mon budget.":"Prepare my budget.";
    await p.fill("#goal",draft);
    await p.press("#goal","Enter");
    await p.locator("#status").filter({hasText:message}).waitFor();
    assert.equal(requests.length,1);
    assert.equal(await p.inputValue("#goal"),draft);
    assert.ok(!(await p.innerText("body")).includes("private detail"));
    let count=1;
    for (const [status,code,fr,en] of [
      [503,"monthly_unavailable",/vérifier votre consommation du mois/,/check your monthly usage/],
      [409,"cloud_price_changed",/Votre offre a changé/,/Your plan changed/],
      [429,"monthly_limit_reached",/Limite mensuelle/,/Monthly limit/],
    ]){
      state.reply={status,json:{detail:{code,message:"private detail"}}};
      await p.press("#goal","Enter");
      await p.locator("#status").filter({hasText:language==="fr-FR"?fr:en}).waitFor();
      assert.equal(requests.length,++count);
      assert.equal(await p.inputValue("#goal"),draft);
      assert.ok(!(await p.innerText("body")).includes("private detail"));
    }
    assert.deepEqual(await p.evaluate(()=>window.writes),[]);
    assert.deepEqual(errors,[]);
    await view(p,"restricted-plan-"+width);
    await p.close();
  }
}

async function edgeCases(browser){
  const {p,requests,state,errors}=await pane(browser,hosted,"Excel",320,"en-US");
  await p.evaluate(()=>window.input="two\nlines");
  await p.tap("#read");
  await p.getByText(/Select plain text/).waitFor();
  await p.evaluate(()=>window.input=undefined);
  await p.tap("#read");
  await p.fill("#proposal","My draft");
  await p.tap("#ask");
  await p.tap("#cancel");
  assert.equal(requests.length,0);
  let count=0;
  const invalid=proposal=>({json:{engine:"qwen-code",proposal}});
  for (const [reply,message] of [
    [{status:429,json:{detail:{code:"quota_reached",message:"sensitive detail"}}},/daily limit/i],
    [{status:429,json:{detail:{code:"monthly_limit_reached",message:"sensitive detail"}}},/monthly limit/i],
    [{status:503,json:{detail:{code:"monthly_unavailable",message:"sensitive detail"}}},/check your monthly usage/i],
    [{status:409,json:{detail:{code:"cloud_price_changed"}}},/your plan changed/i],
    [{status:429,body:""},/busy/i],
    [{status:503,json:{detail:{code:"paused",message:"sensitive detail"}}},/paused/i],
    [{status:503,json:{detail:{code:"waking"}}},/starting/i],
    [{status:503,json:{detail:{code:"unavailable"}}},/unavailable/i],
    [{status:403,json:{detail:{code:"access"}}},/denied/i],
    [{status:403,json:{detail:{code:"plan_restricted"}}},/your plan doesn’t include/i],
    [{status:409,json:{detail:{code:"changed"}}},/selection changed/i],
    [{json:{proposal:"wrong engine",engine:"unknown"}},/incomplete/i],
    [{json:{proposal:"missing engine"}},/incomplete/i],
    [invalid("two\nlines"),/incomplete/i],
    [invalid("x".repeat(2001)),/incomplete/i],
    [invalid("=4+3"),/incomplete/i],
    [invalid("＋4+3"),/incomplete/i],
    [invalid(null),/incomplete/i],
    [{status:307,headers:{Location:"https://other.invalid/"},body:""},/unavailable/i],
  ]){
    state.reply=reply;
    await p.tap("#ask"); await p.tap("#continue");
    await p.locator("#status").filter({hasText:message}).waitFor();
    assert.equal(requests.length,++count);
    assert.equal(await p.inputValue("#proposal"),"My draft");
    assert.ok(!(await p.textContent("body")).includes("sensitive detail"));
    assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  }
  await view(p,"hosted-error");
  await p.fill("#proposal","=1+2");
  assert.ok(await p.isDisabled("#apply"));
  await p.fill("#proposal","My draft");
  await p.selectOption("#intent","custom");
  await p.click("#ask"); await p.click("#continue");
  await p.getByText(/Enter a single-line request/).waitFor();
  assert.equal(requests.length,count);
  await p.fill("#instruction","Make it warmer");
  state.hold=true;
  const held=new Promise(resolve=>state.notified=resolve);
  await p.click("#ask"); await p.click("#continue");
  await held;
  await p.waitForSelector("#stop:visible");
  await p.click("#stop");
  await p.getByText(/Request cancelled/).waitFor();
  state.release();
  assert.equal(requests.length,++count);
  assert.deepEqual(requests.at(-1).body,{host:"excel",selection:sample,instruction:"Make it warmer",lang:"en"});
  assert.equal(await p.inputValue("#proposal"),"My draft");
  state.hold=false;
  state.reply={status:401,json:{detail:{code:"access"}}};
  await p.click("#ask"); await p.click("#continue");
  await p.waitForSelector("#access:visible");
  assert.equal(requests.length,++count);
  assert.equal(await p.getAttribute("#signin","href"),hosted+"/?office=1");
  assert.equal(await p.getAttribute("#code","type"),"password");
  assert.equal(await p.getAttribute("#code","autocomplete"),"off");
  await view(p,"hosted-pairing");
  await p.click("#manual");
  for (const value of ["bird_sk_synthetic","x".repeat(513),"bo1_not a valid code"]){
    await p.fill("#code",value);
    await p.click("#ask"); await p.click("#continue");
    await p.getByText(/Paste a temporary code/).waitFor();
    assert.equal(await p.inputValue("#code"),"");
    assert.equal(requests.length,count);
  }
  const code="bo1_synthetic."+"X".repeat(43);
  await p.fill("#code",code);
  await p.click("#ask"); await p.click("#continue");
  await p.waitForSelector("#ask:enabled");
  assert.equal(await p.inputValue("#code"),"");
  assert.equal(requests.length,++count);
  state.reply=valid;
  await p.fill("#code",code);
  assert.equal(requests.length,count);
  await p.click("#ask"); await p.click("#continue");
  await p.waitForFunction(value=>document.querySelector("#proposal").value===value,suggestion);
  assert.equal(requests.length,++count);
  assert.equal(requests.at(-1).headers["x-bird-office-code"],code);
  assert.ok(!JSON.stringify(requests.at(-1).body).includes(code));
  assert.ok(await p.getByText("Bird account linked").isVisible());
  await view(p,"hosted-linked");
  assert.deepEqual(await p.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await p.click("#forget");
  assert.equal(await p.inputValue("#code"),"");
  await p.click("#manual");
  await p.fill("#code",code);
  await p.evaluate(()=>window.dispatchEvent(new Event("pagehide")));
  assert.equal(await p.inputValue("#proposal"),"");
  assert.equal(await p.textContent("#source"),"");
  assert.equal(await p.inputValue("#instruction"),"");
  assert.equal(await p.inputValue("#code"),"");
  assert.deepEqual(errors,[]);
  await p.close();
  const foreign=await pane(browser,"https://preview.invalid","Word",360);
  await foreign.p.click("#read");
  await foreign.p.click("#ask");
  await foreign.p.getByText(/Accès à Bird refusé/).waitFor();
  assert.deepEqual(foreign.requests,[]);
  assert.deepEqual(foreign.errors,[]);
  await foreign.p.close();
  console.log("invalid input, quota, pause, wrong engine, pairing, abort, redirect, origin and privacy OK");
}
const rows=[["Poste","Euros"],["Train",42.50],["Hôtel",124]];
const actions={
  Excel:[
    {op:"add_sheet",name:"Budget"},
    {op:"write_table",sheet:"Budget",address:"A1",rows},
    {op:"format_range",sheet:"Budget",address:"A1:B1",style:"header"},
    {op:"sum",sheet:"Budget",address:"B4",source:"B2:B3"},
    {op:"format_range",sheet:"Budget",address:"B2:B4",style:"currency"},
  ],
  Word:[
    {op:"format_selection",style:"bold"},
    {op:"append_text",style:"heading1",text:"Déplacements 2027"},
    {op:"append_table",rows},
  ],
  PowerPoint:[
    {op:"align_shape",position:"center"},
    {op:"add_textbox",text:"Montant validé",style:"caption"},
    {op:"add_slide",title:"Déplacements 2027",body:"Le train est prioritaire.",style:"content"},
  ],
};
const actionReply=list=>({json:{engine:"qwen-code",actions:list,message:list.length?"Voici ma proposition.":""}});
async function exercisePlan(browser,host,width){
  const {p,requests,state,errors}=await pane(browser,hosted,host,width);
  state.reply=actionReply(actions[host]);
  if(host==="PowerPoint")state.reply.json.engine="bird-shared";
  await p.click("#read");
  await p.fill("#proposal","Mon texte privé");
  await p.press("#rewrite-tab","ArrowRight");
  await p.waitForSelector("#goal:visible");
  assert.equal(await p.getAttribute("#actions-tab","aria-selected"),"true");
  assert.ok(await p.isDisabled("#plan"));
  await p.click("#examples-label");
  await p.locator("#examples button").first().click();
  assert.ok(await p.inputValue("#goal"));
  assert.equal(requests.length,0);
  const instruction={
    Excel:"Crée une feuille Budget avec un en-tête bleu, train à 42,50 €, hôtel à 124 € et total en euros.",
    Word:"Mets la sélection en gras et ajoute un tableau Déplacements 2027, train à 42,50 € et hôtel à 124 €.",
    PowerPoint:"Centre la forme, ajoute la légende Montant validé et une diapo Déplacements 2027 sur la priorité au train.",
  }[host];
  await p.fill("#goal",instruction);
  await p.click("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  assert.equal(requests.length,1);
  assert.equal(requests[0].url,hosted+"/api/microsoft365/chat");
  assert.equal(requests[0].headers["x-bird-office"],"1");
  assert.deepEqual(requests[0].body,{host:host.toLowerCase(),lang:"fr",instruction});
  assert.deepEqual(await p.evaluate(()=>window.prepared),actions[host]);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  assert.equal(await p.locator("#steps li").count(),actions[host].length);
  const values=await p.innerText("#steps");
  if (host!=="PowerPoint") assert.deepEqual(await p.locator("#steps td").allTextContents(),rows.flat().map(String));
  if (host==="Excel") for (const word of ["Budget","A1:B1","B2:B3","B4","B2:B4","euros"]) assert.ok(values.includes(word));
  if (host==="Word") for (const word of ["Gras","Déplacements 2027","Titre 1"]) assert.ok(values.includes(word));
  if (host==="PowerPoint") for (const word of ["Au centre","Montant validé","Déplacements 2027","Le train est prioritaire."]) assert.ok(values.includes(word));
  await view(p,"actions-"+host);
  await p.fill("#goal",instruction+" !");
  assert.ok(await p.isHidden("#preview"));
  assert.ok(await p.isDisabled("#apply-plan"));
  assert.equal(await p.locator("#steps li").count(),0);
  await p.click("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  await p.click("#examples-label");
  await p.locator("#examples button").last().click();
  await p.keyboard.press("Escape");
  assert.ok(await p.isHidden("#preview"));
  assert.equal(await p.inputValue("#goal"),instruction+" !");
  await p.click("#plan");
  await p.click("#discard-plan");
  assert.equal(await p.inputValue("#goal"),instruction+" !");
  assert.ok(await p.isHidden("#preview"));
  await p.click("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  await p.click("#rewrite-tab");
  assert.equal(await p.inputValue("#proposal"),"Mon texte privé");
  await p.click("#actions-tab");
  assert.ok(await p.isHidden("#preview"));
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await p.click("#plan");
  await p.click("#apply-plan");
  await p.getByText(/Appliqué et vérifié/).waitFor();
  assert.deepEqual(await p.evaluate(()=>window.writes),[actions[host]]);
  assert.ok(await p.isDisabled("#apply-plan"));
  assert.equal(await p.inputValue("#goal"),"");
  assert.deepEqual(errors,[]);
  await p.close();
  console.log(host,"action preview, values, draft preservation, cancellation and explicit application OK");
}
async function checkRequirements(browser,host,version,language){
  const {p,requests,errors}=await pane(browser,hosted,host,320,language);
  const en=language==="en-US";
  await p.evaluate(()=>window.supported=false);
  await p.tap("#actions-tab");
  await p.fill("#goal","Prépare un budget.");
  assert.ok(await p.isDisabled("#plan"));
  assert.match(await p.textContent("#action-guide"),en?/version does not support/:/version d’Office/);
  assert.match(await p.textContent("#action-privacy"),en?/Sending is disabled. No usage recorded/:/Envoi désactivé. Aucune consommation/);
  assert.deepEqual(await p.evaluate(()=>window.checks.at(-1)),[host+"Api",version]);
  await view(p,"unsupported-"+host);
  // The host can become writable again while the task pane remains open.
  await p.evaluate(()=>{window.supported=true;window.dispatchEvent(new Event("focus"))});
  assert.ok(await p.isEnabled("#plan"));
  assert.match(await p.textContent("#action-privacy"),en?/Bird receives/:/Bird reçoit/);
  // Mode can also change after entering the tab but just before the click.
  await p.evaluate(()=>Office.context.document.mode=Office.DocumentMode.ReadOnly);
  await p.click("#plan");
  assert.ok(await p.isDisabled("#plan"));
  assert.match(await p.textContent("#action-guide"),en?/read-only/:/lecture seule/);
  assert.equal(await p.inputValue("#goal"),"Prépare un budget.");
  await p.evaluate(()=>{
    Office.context.document.mode=Office.DocumentMode.ReadWrite;
    Office.context.requirements.isSetSupported=()=>{throw Error("host detail")};
    window.dispatchEvent(new Event("focus"));
  });
  assert.ok(await p.isDisabled("#plan"));
  assert.ok(!(await p.textContent("body")).includes("host detail"));
  await p.evaluate(name=>{
    Office.context.requirements.isSetSupported=()=>true;
    window[name].run=undefined;
    window.dispatchEvent(new Event("focus"));
  },host);
  assert.ok(await p.isDisabled("#plan"));
  assert.deepEqual(await p.evaluate(()=>[window.reads,window.writes]),[0,[]]);
  assert.equal(requests.length,0);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log(host,version,"missing API or read-only host blocks actions before any request OK");
}
async function planEdges(browser){
  const {p,requests,state,errors}=await pane(browser,hosted,"Excel",320,"en-US");
  await p.tap("#actions-tab");
  const instruction="Create a budget.";
  await p.fill("#goal",instruction);
  state.reply={status:401,json:{detail:{code:"access"}}};
  await p.tap("#plan");
  await p.waitForSelector("#access:visible");
  assert.equal(requests.length,1);
  const code="bo1_synthetic."+"X".repeat(43);
  await p.tap("#manual");
  await p.fill("#code",code);
  state.reply=actionReply(actions.Excel);
  await p.tap("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  assert.equal(requests.at(-1).headers["x-bird-office-code"],code);
  assert.deepEqual(requests.at(-1).body,{host:"excel",lang:"en",instruction});
  await p.tap("#forget");
  assert.ok(await p.isHidden("#preview"));
  assert.ok(await p.isEnabled("#plan"));
  for (const reply of [
    actionReply([]),actionReply(actions.Word),actionReply([...actions.Excel,...actions.Excel]),
    actionReply([{op:"add_sheet",name:"Budget",extra:"not shown"}]),
    {json:{engine:"other",actions:actions.Excel}},
  ]){
    state.reply=reply;
    await p.tap("#plan");
    await p.getByText(/Bird could not verify/).waitFor();
    assert.ok(await p.isHidden("#preview"));
    assert.ok(await p.isDisabled("#apply-plan"));
  }
  state.reply=actionReply(actions.Excel);
  await p.evaluate(()=>window.preparationError="unsupported");
  await p.tap("#plan");
  await p.getByText(/actions are unavailable/).waitFor();
  assert.ok(await p.isHidden("#preview"));
  await p.evaluate(()=>window.preparationError="");
  for (const [error,message] of [["changed",/document changed/],["verify",/Some changes may have been applied/]]){
    await p.evaluate(value=>window.applyError=value,error);
    await p.tap("#plan"); await p.tap("#apply-plan");
    await p.getByText(message).waitFor();
    assert.ok(await p.isHidden("#preview"));
    assert.equal(await p.inputValue("#goal"),instruction);
  }
  state.hold=true;
  const held=new Promise(resolve=>state.notified=resolve);
  await p.tap("#plan");
  await held;
  await p.tap("#plan-stop");
  await p.getByText(/Request cancelled/).waitFor();
  state.release();
  assert.ok(await p.isHidden("#preview"));
  assert.equal(await p.inputValue("#goal"),instruction);
  assert.deepEqual(await p.evaluate(()=>[window.reads,window.writes]),[0,[]]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("actions no-selection path, pairing, refusal, changed target, verify and abort OK");
}

async function testChat(browser,width){
  const {p,state,errors,requests}=await pane(browser,hosted,"Excel",width,"fr-FR","normal",true);
  const engine=width===320?"bird-shared":"qwen-code";
  assert.equal(await p.evaluate(()=>window.reads),0);
  assert.equal(requests.length,0);
  await view(p,"chat-"+width);
  await p.click(".ec-attach");
  await p.getByText("Budget!B2:B3",{exact:true}).waitFor();
  assert.equal(requests.length,0);
  const instruction="Quel est le total ?";
  const message="La somme des deux dépenses est de 166,50 €.";
  await p.fill("#goal",instruction);
  state.reply={json:{engine,message,actions:[]}};
  await p.press("#goal","Enter");
  await p.locator(".ec-reply").waitFor();
  assert.deepEqual(requests[0].body,{host:"excel",lang:"fr",instruction,
    selection:{address:"Budget!B2:B3",values:[["42,50 €"],["124 €"]]}});
  assert.equal(await p.inputValue("#goal"),"");
  assert.ok(await p.isHidden("#preview"));
  const followup="Ajoute le total en B4.";
  await p.fill("#goal",followup);
  state.reply={json:{engine,message:"Je propose une formule de somme dans la cellule B4.",actions:[actions.Excel[3]]}};
  await p.click("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  assert.deepEqual(requests[1].body.history,[{role:"user",content:instruction},{role:"assistant",content:message}]);
  assert.match(await p.innerText("#steps"),/B4/);
  assert.equal(await p.locator(".ec-reply .ec-cell").last().innerText(),"B4");
  assert.ok(await p.evaluate(()=>document.querySelector("#apply-plan").getBoundingClientRect().bottom<=
    document.querySelector(".ec-composer").getBoundingClientRect().top));
  await p.click(".ec-jump");
  assert.equal(await p.locator(".ec-history button").count(),2);
  await p.keyboard.press("Escape");
  assert.ok(await p.isHidden(".ec-history"));
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await view(p,"conversation-"+width);
  await p.evaluate(()=>window.changed=true);
  await p.click("#apply-plan");
  await p.getByText(/document a changé/).waitFor();
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await p.click("#plan");
  await p.getByText(/document a changé/).waitFor();
  assert.equal(requests.length,2);
  await p.click(".ec-attachment button");
  await p.click(".ec-new");
  await p.click("#continue");
  assert.equal(await p.locator(".ec-turn").count(),0);
  assert.equal(await p.inputValue("#goal"),"");
  await p.fill("#goal","Comment fonctionne une somme ?");
  state.reply={json:{engine:"qwen-code",message:"Explication de la somme.",actions:[]}};
  await p.press("#goal","Enter");
  await p.locator(".ec-reply").waitFor();
  assert.equal(requests.at(-1).body.history,undefined);
  assert.equal(requests.at(-1).body.selection,undefined);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Excel chat",width,"range, follow-up, preview, stale data and clear OK");
}

async function textChat(browser,host){
  const {p,state,errors,requests}=await pane(browser,hosted,host,340,"fr-FR","normal",true);
  assert.equal(await p.evaluate(()=>window.reads),0);
  assert.ok(await p.isVisible("#goal"));
  await p.click(".ec-attach");
  await p.waitForSelector(".ec-attachment:visible");
  const instruction="Résume cette sélection.\nGarde les dates.";
  await p.fill("#goal",instruction);
  state.reply={json:{engine:"qwen-code",message:"Prochaine réunion\n- Date à retenir\n- Réserver une salle\n\n| Étape | Date |\n| --- | --- |\n| Réunion | 12 juin |",actions:[]}};
  await p.press("#goal","Enter");
  await p.waitForSelector(".ec-table td");
  assert.deepEqual(requests[0].body,{host:host.toLowerCase(),lang:"fr",instruction,selection:sample});
  assert.equal(await p.locator(".ec-reply li").count(),2);
  assert.equal(await p.locator(".ec-reply th").count(),2);
  await view(p,"answer-"+host);
  await p.evaluate(()=>window.changed=true);
  await p.fill("#goal","Reprends la date dans un titre.");
  await p.click("#plan");
  await p.getByText(/document a changé/).waitFor();
  assert.equal(requests.length,1);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log(host,"chat, explicit selection, bullets, table and stale target OK");
}

function ratesBudget(fr){
  const sheet=fr?"Consommation":"Usage";
  const rows=[[fr?"Poste":"Item",fr?"Montant (€)":"Amount (€)"],
    [fr?"Heures pleines":"Peak",0.01],[fr?"Heures creuses":"Off-peak",0.075]];
  return [
    {op:"add_sheet",name:sheet},{op:"write_table",sheet,address:"A1",rows},
    {op:"write_table",sheet,address:"A4",rows:[["Total"]]},
    {op:"sum",sheet,address:"B4",source:"B2:B3"},
    ...[["A1:B1","header"],["B2:B4","currency"],["A4:B4","bold"],["A1:B4","autofit"]]
      .map(([address,style])=>({op:"format_range",sheet,address,style})),
  ];
}
async function preciseBudget(browser,width,fr){
  const {p,state,errors}=await pane(browser,hosted,"Excel",width,fr?"fr-FR":"en-US","normal",true);
  const actions=ratesBudget(fr);
  state.reply={json:{engine:"qwen-code",message:fr?"Je conserve les deux tarifs.":"Both rates are preserved.",actions}};
  const prompt=fr?"Compare 0,01 € et 0,075 € dans une feuille.":"Compare €0.01 and €0.075 in a worksheet.";
  await p.fill("#goal",prompt);
  if(width===320) await p.tap("#plan"); else await p.press("#goal","Enter");
  await p.waitForSelector("#apply-plan:enabled");
  const table=p.locator("#preview .ec-budget");
  const amounts=await table.locator("td:last-child").allTextContents();
  await view(p,"precision-"+(fr?"fr":"en")+"-"+width);
  assert.equal(amounts.length,3);
  assert.match(amounts[1],/0[.,]075/);
  assert.match(amounts[2],/0[.,]09/);
  assert.match(await table.innerText(),fr?/avant arrondi/:/before rounding/);
  assert.ok(await table.evaluate(el=>el.clientWidth>=el.scrollWidth));
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  if(width===320) await p.tap("#apply-plan"); else await p.press("#apply-plan","Enter");
  await p.waitForSelector(".ec-result:not(:empty)");
  assert.deepEqual(await p.evaluate(()=>window.writes),[actions]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Budget precision",width,fr?"fr":"en","source values, total and explicit approval OK");
}

async function revisedBudgetHistory(browser,width,fr){
  const {p,state,errors,requests}=await pane(browser,hosted,"Excel",width,fr?"fr-FR":"en-US","normal",true);
  const prompt=fr?"Compare deux tarifs.":"Compare two rates.";
  const actions=ratesBudget(fr);
  state.reply=actionReply(actions);
  await p.fill("#goal",prompt);
  await p.press("#goal","Enter");
  const cell=p.locator('#preview [data-edit="1-1-1"]');
  const edit=async value=>{
    await cell.click();
    await p.fill("dialog.ec-edit textarea",value);
    await p.click("dialog.ec-edit .primary");
    await p.locator("dialog.ec-edit").waitFor({state:"detached"});
  };
  await edit(fr?"0,0000004":"0.0000004");
  if(fr){
    await p.evaluate(()=>window.applyError="changed");
    await p.click("#apply-plan");
    await p.getByText(/document a changé/).waitFor();
    await p.evaluate(()=>window.applyError="");
  }else await p.click("#discard-plan");
  assert.equal(await p.inputValue("#goal"),prompt);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  const local=p.locator(".ec-local").first();
  await local.locator("summary").click();
  assert.equal(await local.locator("button").count(),0);
  await view(p,"local-budget-"+width);
  await p.press("#goal","Enter");
  await cell.waitFor();
  assert.match(requests.at(-1).body.history.at(-1).content,fr?/non appliquée/:/not applied/);
  assert.doesNotMatch(JSON.stringify(requests.at(-1).body),/0000004|4e-7|write_table/);
  assert.match(await local.innerText(),/0[.,]0000004/);
  assert.equal(await local.getByText("Total",{exact:true}).count(),1);
  assert.match(await cell.innerText(),/0[.,]01/);
  await edit("0.123456789");
  // Replacing a preview by a newly attached selection must not send local values.
  await p.click(".ec-attach");
  await p.waitForSelector(".ec-attachment:visible");
  await p.waitForSelector("#preview",{state:"hidden"});
  await p.fill("#goal",fr?"Vérifie la sélection.":"Check the selection.");
  state.reply={json:{engine:"qwen-code",message:"OK",actions:[]}};
  await p.press("#goal","Enter");
  await p.getByText("OK",{exact:true}).waitFor();
  assert.equal(requests.length,3);
  const followup=requests.at(-1).body;
  assert.equal(followup.selection.address,"Budget!B2:B3");
  assert.match(followup.history.at(-1).content,fr?/non appliquée/:/not applied/);
  assert.doesNotMatch(JSON.stringify(followup),/123456789|0000004|4e-7|write_table/);
  assert.match(await local.innerText(),/0[.,]0000004/);
  assert.match(await p.locator(".ec-local").last().textContent(),/0[.,]123456789/);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Budget",width,"exact local rates, cancelled or stale draft, second preview and private follow-up OK");
}

async function longBudgetHistory(browser,oversized){
  const {p,state,errors,requests}=await pane(browser,hosted,"Excel",320,oversized?"fr-FR":"en-US","normal",true);
  const sheet="Voyage", headers=["Poste","Montant (€)"];
  const rows=Array.from({length:48},(_,n)=>[(oversized?"Déplacement pour une formation à distance du site ":"Déplacement en train n° ")+(n+1),n+1]);
  const plan=[
    {op:"add_sheet",name:sheet},{op:"write_table",sheet,address:"A1",rows:[headers,...rows]},
    {op:"write_table",sheet,address:"A50",rows:[["Total"]]},
    {op:"sum",sheet,address:"B50",source:"B2:B49"},
    ...[["A1:B1","header"],["B2:B50","currency"],["A50:B50","bold"],["A1:B50","autofit"]]
      .map(([address,style])=>({op:"format_range",sheet,address,style})),
  ];
  assert.ok(JSON.stringify(plan).length>2000);
  state.reply={json:{engine:"qwen-code",message:"Voici les 48 trajets.",actions:plan}};
  await p.fill("#goal","Prépare une feuille de frais de voyage.");
  await p.press("#goal","Enter");
  await p.waitForSelector("#apply-plan:enabled");
  await p.tap("#apply-plan");
  await p.waitForSelector(".ec-result:not(:empty)");
  state.reply={json:{engine:"qwen-code",message:"Voyage",actions:[]}};
  await p.fill("#goal","Quel est le nom de la feuille ?");
  await p.press("#goal","Enter");
  await p.locator(".ec-turn").nth(1).locator(".ec-reply").waitFor();
  const history=requests[1].body.history[1].content;
  assert.ok(history.length<=2000 && !history.endsWith("…"),"never send a truncated plan");
  if(oversized){
    assert.match(history,/Appliqué et vérifié dans Excel/);
    assert.match(history,/sélection/);
    assert.doesNotMatch(history,/Déplacement|write_table/);
  }else{
    assert.match(history,/Applied and checked in Excel/);
    assert.deepEqual(JSON.parse(history.split("\n").at(-1)),[{op:"create_budget",name:sheet,headers,rows}]);
  }
  assert.deepEqual(await p.evaluate(()=>window.writes),[plan]);
  assert.deepEqual(errors,[]);
  await p.close();
}

// The user changes worksheet while a follow-up is still at the agent. Its
// response must not be approved against the newly active sheet by accident.
async function cancelExcelRead(browser,width,lang){
  const fr=lang==="fr";
  const {p,state,requests,errors}=await pane(browser,hosted,"Excel",width,fr?"fr-FR":"en-US","normal",true,true);
  const press=selector=>width<=320?p.tap(selector):p.press(selector,"Enter");
  await p.clock.install();
  await p.evaluate(async()=>{
    const {host}=await import("./test-host.js");
    window.book=host();
    const run=Excel.run;
    let reads=0;
    window.held=[];
    // Hold the first two captures, then the third turn's read-only preview check.
    Excel.run=fn=>[1,2,4].includes(++reads)
      ? new Promise(resolve=>window.held.push(()=>resolve(run(fn)))) : run(fn);
  });
  const draft=fr?"Écris un titre en A1.":"Write a title in A1.";
  const answer=title=>({json:{engine:"qwen-code",message:title,
    actions:[{op:"write_table",sheet:"",address:"A1",rows:[[title]]}]}});
  state.reply=answer("Old");
  await p.fill("#goal",draft);
  for(const n of [1,2,3]){
    await press("#plan");
    await p.waitForFunction(count=>window.held.length===count,n);
    if(n===2)await p.clock.fastForward(115001);
    else await press("#plan-stop");
    await p.waitForSelector("#goal:enabled");
    assert.equal(await p.inputValue("#goal"),draft);
    assert.match(await p.innerText("#status"),n===2?/indisponible|unavailable/:(fr?/Demande annulée/:/Request cancelled/));
    assert.equal(requests.length,n===3?1:0);
    assert.ok(await p.isHidden("#preview"));
  }
  await view(p,"excel-stop-"+lang);
  const next=fr?"Écris Budget en A1.":"Write Budget in A1.";
  state.reply=answer("Budget");
  await p.fill("#goal",next);
  await press("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  await p.evaluate(()=>{for(const release of window.held.reverse())release()});
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.equal(await p.evaluate(()=>window.book.cell(0,0).value),"Budget");
  assert.deepEqual(requests.map(r=>r.body),[{host:"excel",lang,instruction:draft},{host:"excel",lang,instruction:next}]);
  assert.deepEqual(errors,[]);
  await p.close();
}

async function switchWhileThinking(browser,width,lang){
  const fr=lang==="fr";
  const {p,state,requests,errors}=await pane(browser,hosted,"Excel",width,fr?"fr-FR":"en-US","normal",true,true);
  const press=selector=>width<=320?p.tap(selector):p.press(selector,"Enter");
  await p.evaluate(async()=>{
    const {host}=await import("./test-host.js");
    const excel=window.book=host();
    excel.active.name="Private ledger";
    excel.state.sheets.push(excel.sheet("Private notes"));
  });
  const first=fr?"Propose un titre pour mon suivi.":"Suggest a title for my tracker.";
  const title=fr?"Mes dépenses":"My spending";
  const instruction=fr?"Écris ce titre en A1.":"Write this title in A1.";
  state.reply={json:{engine:"qwen-code",message:title,actions:[]}};
  await p.fill("#goal",first);
  await press("#plan");
  await p.getByText(title,{exact:true}).waitFor();
  state.reply={json:{engine:"qwen-code",message:"OK",actions:[{op:"write_table",sheet:"",address:"A1",rows:[[title]]}]}};
  state.hold=true;
  const pending=new Promise(resolve=>state.notified=resolve);
  await p.fill("#goal",instruction);
  await press("#plan");
  await pending;
  await p.evaluate(()=>{window.book.state.active=window.book.state.sheets[1]});
  state.hold=false;
  await state.release();
  await p.waitForSelector("#goal:enabled");
  await view(p,"excel-switch-"+lang);
  if(await p.isEnabled("#apply-plan")){
    await press("#apply-plan");
    await p.waitForSelector("#goal:enabled");
  }
  assert.deepEqual(await p.evaluate(()=>window.book.state.writes),[],"the follow-up cannot write to the new sheet");
  assert.ok(await p.isHidden("#preview"));
  assert.ok(await p.isDisabled("#apply-plan"));
  assert.match(await p.innerText("#status"),fr?/a changé.*feuille active/:/changed.*active worksheet/);
  assert.equal(await p.inputValue("#goal"),instruction);

  // Retry on the intended sheet. No workbook identifier or rejected proposal
  // may leave the pane or replace the conversation's previous response.
  await p.evaluate(()=>{window.book.state.active=window.book.active});
  await press("#plan");
  await p.waitForSelector("#apply-plan:enabled");
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.deepEqual(await p.evaluate(()=>window.book.state.sheets.map(s=>window.book.cell(0,0,s).value)),[title,""]);
  const followup={host:"excel",lang,instruction,history:[{role:"user",content:first},{role:"assistant",content:title}]};
  assert.deepEqual(requests.map(r=>r.body),[{host:"excel",lang,instruction:first},followup,followup]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Excel",width,lang,"held follow-up, changed sheet, private retry OK");
}

// Real Excel adapter, queued synthetic host. Only the follow-up may reach the mock server.
async function budgetShares(browser,width,lang){
  const fr=lang==="fr";
  const {p,state,requests,errors}=await pane(browser,hosted,"Excel",width,fr?"fr-FR":"en-US","normal",true,true);
  const press=selector=>width<=320?p.tap(selector):p.press(selector,"Enter");
  await p.evaluate(async()=>{
    const {budgetHost}=await import("./test-host.js");
    window.budget=budgetHost();
  });
  const writes=()=>p.evaluate(()=>window.budget.state.writes);
  const snapshot=()=>p.evaluate(()=>Array.from({length:9},(_,r)=>
    [0,1,2].map(c=>({...window.budget.cell(r,c)}))));
  const before=await snapshot();
  const prompt=fr?"calcule le % du budget en colonne c":"Calculate the percentage of the budget in column C";
  const submit=async()=>{
    await p.fill("#goal",prompt);
    await press("#plan");
    await p.waitForSelector("#goal:enabled");
    assert.deepEqual(requests,[],"no remote request for a local calculation");
  };
  await submit();
  assert.ok(await p.isEnabled("#apply-plan"),await p.innerText("#status"));
  assert.equal(await p.innerText("#apply-plan"),fr?"Appliquer les 7 formules":"Apply 7 formulas");
  const steps=await p.innerText("#steps");
  for(const ref of ["Budget","C2:C8","B2:B8","B9"])assert.ok(steps.includes(ref),steps);
  const amounts=[20,30,100,40,40,80,10];
  const rates=["6.25","9.38","31.25","12.50","12.50","25.00","3.13"];
  const cells=await p.locator("#steps tbody td").allTextContents();
  assert.deepEqual(cells.map(v=>v.replace(/\s/g,"")),rates.flatMap((rate,i)=>[
    "C"+(i+2),"=B"+(i+2)+"/$B$9",(fr?rate.replace(".",","):rate)+"%",
  ]));
  assert.deepEqual(await writes(),[]);
  assert.deepEqual(await snapshot(),before);
  await view(p,"shares-preview-"+lang);
  await press("#discard-plan");
  assert.equal(await p.inputValue("#goal"),prompt);
  assert.deepEqual(await writes(),[]);

  // Neither pre-existing data nor edits made after preview may be overwritten.
  await p.evaluate(()=>window.budget.cell(4,2).value="Private note");
  await submit();
  assert.ok(await p.isHidden("#preview"));
  assert.match(await p.innerText("#status"),fr?/contient déjà/:/already contains/);
  assert.deepEqual(await writes(),[]);
  await p.evaluate(()=>window.budget.cell(4,2).value="");
  await submit();
  await p.evaluate(()=>window.budget.cell(4,2).value="New note");
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.deepEqual(await writes(),[]);
  assert.equal((await snapshot())[4][2].value,"New note");
  assert.equal(await p.inputValue("#goal"),prompt);
  assert.match(await p.innerText("#status"),fr?/a changé/:/changed/);
  assert.ok(await p.isHidden("#preview"));
  await p.evaluate(()=>window.budget.cell(4,2).value="");

  await submit();
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.deepEqual(requests,[]);
  const expected=structuredClone(before);
  for(const [i,n] of amounts.entries())Object.assign(expected[i+1][2],{
    formula:"=B"+(i+2)+"/$B$9",number:"0.00%",value:n/320,
  });
  assert.deepEqual(await snapshot(),expected,"write only C2:C8 and keep the total and title intact");
  assert.deepEqual((await writes()).sort(),["calculate","formula","number"]);
  assert.match(await p.locator(".ec-result").last().innerText(),fr?/Appliqué et vérifié dans Excel/:/Applied and checked in Excel/);
  assert.ok(await p.isHidden("#preview"));
  await view(p,"shares-applied-"+lang);
  const instruction=fr?"Comment fonctionne une formule ?":"How does a formula work?";
  state.reply={json:{engine:"qwen-code",message:"OK",actions:[]}};
  await p.fill("#goal",instruction);
  await p.press("#goal","Enter");
  await p.getByText("OK",{exact:true}).waitFor();
  assert.equal(requests.length,1);
  assert.deepEqual(requests[0].body,{host:"excel",lang,instruction});
  assert.deepEqual(await p.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Budget shares",width,lang,"local preview, discard, conflicts, formulas and private follow-up OK");
}

// Edit the very same cover with the native adapter. A synthetic PNG exercises the
// actual file picker and image decoder without sharing a local photo or path.
async function styleCover(browser,width,lang){
  const fr=lang==="fr";
  const {p,state,requests,errors}=await pane(browser,hosted,"PowerPoint",width,fr?"fr-FR":"en-US","normal",true,true);
  const press=selector=>width<=320?p.tap(selector):p.press(selector,"Enter");
  const prompt=fr?"je veux que la slide soit orange avec une police de texte Georgia, et la photo d'une paire de Jumping Hermès":
    "Make the slide orange with Georgia font and a photo of a pair of Hermès Jumping boots";
  const photo=await p.evaluate(async()=>{
    const {mock}=await import("./test-host.js");
    const {preparePowerPoint}=await import("./powerpoint-actions.js");
    const h=window.deck=mock();
    const create=await preparePowerPoint([{op:"add_slide",style:"cover",title:"Bottes Jumping",body:"Private test collection"}]);
    await create();
    h.writes=[];
    const canvas=document.createElement("canvas");
    canvas.width=120;canvas.height=80;
    const ctx=canvas.getContext("2d");
    ctx.fillStyle="#F6EBDB";ctx.fillRect(0,0,120,80);
    ctx.fillStyle="#593927";
    for (const x of [25,65]) {ctx.fillRect(x,12,16,52);ctx.fillRect(x,54,30,10)}
    return canvas.toDataURL("image/png").split(",")[1];
  });
  const writes=()=>p.evaluate(()=>window.deck.writes);
  const slides=()=>p.evaluate(()=>window.deck.doc.slides);
  const original=await slides();
  const input=p.locator('#preview input#slide-photo[type="file"]');
  async function pick(buffer){
    const [chooser]=await Promise.all([p.waitForEvent("filechooser"),press("#preview .ec-photo button")]);
    assert.ok(!chooser.isMultiple());
    await chooser.setFiles({name:"private-boots.png",mimeType:"image/png",buffer});
  }
  const choose=async(retry=false)=>{
    await p.fill("#goal",prompt);
    await press("#plan");
    await input.waitFor({state:"attached"});
    await p.waitForSelector("#goal:enabled");
    assert.ok(await p.isDisabled("#apply-plan"),"must await a local picture");
    assert.equal(await p.innerText("#preview-title"),fr?"Diapositive 3":"Slide 3");
    assert.match(await p.innerText("#preview"),/#C44D00/);
    assert.match(await p.innerText("#preview"),/Georgia/);
    assert.deepEqual(await writes(),[]);
    assert.deepEqual(requests,[]);
    if(retry)await view(p,"slide-photo-pending-"+lang);
    await pick(Buffer.from(photo,"base64"));
    await p.waitForSelector("#apply-plan:enabled");
    assert.ok(await p.isVisible("#preview .ec-photo canvas"));
    if (retry){
      // Replacing a valid picture with a malformed file must revoke the earlier approval.
      await pick(Buffer.from("not a PNG"));
      await p.locator("#status").filter({hasText:/PNG/}).waitFor();
      assert.ok(await p.isDisabled("#apply-plan"));
      assert.ok(await p.isHidden("#preview .ec-photo canvas"));
      await pick(Buffer.from(photo,"base64"));
      await p.waitForSelector("#apply-plan:enabled");
      await view(p,"slide-photo-ready-"+lang);
    }
    assert.deepEqual(await writes(),[]);
    assert.deepEqual(await slides(),original);
  };
  await choose();
  // Changing slides after selecting a file must never retarget the proposed edit.
  await p.evaluate(()=>{window.deck.selected=["240"]});
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.deepEqual(await writes(),[]);
  assert.deepEqual(await slides(),original);
  assert.match(await p.innerText("#status"),fr?/a changé/:/changed/);
  assert.equal(await p.inputValue("#goal"),prompt);
  await p.evaluate(()=>{window.deck.selected=[window.deck.doc.slides.at(-1).id]});
  await press(".ec-new");
  await press("#continue");
  await choose(true);
  // A repeated click while PowerPoint is busy must not insert another shape.
  await p.locator("#apply-plan").evaluate(btn=>btn.addEventListener("click",()=>queueMicrotask(()=>btn.click()),{once:true}));
  await press("#apply-plan");
  await p.waitForSelector("#goal:enabled");
  assert.ok(await p.isHidden("#preview"));
  assert.deepEqual(requests,[]);
  const final=await slides(), cover=final.at(-1);
  assert.equal(final.length,original.length);
  assert.deepEqual(final.slice(0,-1),original.slice(0,-1));
  assert.equal(cover.id,original.at(-1).id);
  assert.equal(cover.background.color,"#C44D00");
  const expected=original.at(-1).shapes;
  for (const shape of expected) if(shape.frame.range.text)shape.frame.range.font.name="Georgia";
  assert.deepEqual(cover.shapes.slice(0,-1),expected,"keep every original shape and all text");
  const picture=cover.shapes.at(-1);
  assert.equal(picture.fill.base64,photo);
  assert.ok(Math.abs(picture.width/picture.height-1.5)<.001);
  const ops=await writes();
  for (const op of ["photo","bg","addShape"]) assert.equal(ops.filter(s=>s===op).length,1,op);
  assert.match(await p.locator(".ec-result").last().innerText(),fr?/Appliqué et vérifié dans PowerPoint/:/Applied and checked in PowerPoint/);
  await view(p,"slide-photo-applied-"+lang);
  const instruction=fr?"Comment présenter un produit ?":"How should I present a product?";
  state.reply={json:{engine:"qwen-code",message:"OK",actions:[]}};
  await p.fill("#goal",instruction);
  await p.press("#goal","Enter");
  await p.getByText("OK",{exact:true}).waitFor();
  assert.deepEqual(requests.map(r=>r.body),[{host:"powerpoint",lang,instruction}]);
  assert.deepEqual(await p.evaluate(()=>[localStorage.length,sessionStorage.length]),[0,0]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("PowerPoint cover",width,lang,"photo, changed slide, single edit and private follow-up OK");
}

async function budgetChat(browser,width){
  const {p,state,errors,requests}=await pane(browser,hosted,"Excel",width,"en-US","normal",true);
  const instruction="cree un budjet courses d'un mois pour une famille de 4";
  const sheet="Courses",rows=[["Poste","Montant (€)"],["Fruits et légumes",0],["Viandes et poissons",0],
    ["Produits laitiers",0],["Épicerie sèche",0],["Boissons",0],["Hygiène et entretien",0],["Divers",0]];
  const plan=[
    {op:"add_sheet",name:sheet},{op:"write_table",sheet,address:"A1",rows},
    {op:"write_table",sheet,address:"A9",rows:[["Total"]]},
    {op:"sum",sheet,address:"B9",source:"B2:B8"},
    ...[["A1:B1","header"],["B2:B9","currency"],["A9:B9","bold"],["A1:B9","autofit"]]
      .map(([address,style])=>({op:"format_range",sheet,address,style})),
  ];
  state.reply={json:{engine:"qwen-code",message:"Voici un budget mensuel pour quatre personnes. Renseignez vos dépenses dans la colonne B. Le total en B9 se mettra à jour.",actions:plan}};
  await p.fill("#goal",instruction);
  await p.press("#goal","Enter");
  await p.waitForSelector("#apply-plan:enabled");
  assert.equal(requests[0].body.instruction,instruction);
  assert.equal(await p.locator(".ec-budget tr").count(),9);
  assert.equal(await p.locator("#steps li").count(),8);
  await view(p,"budget-"+width);
  await p.click(".ec-all summary");
  assert.ok(await p.isVisible("#steps"));
  assert.match(await p.innerText("#steps"),/B2:B8/);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  await p.click("#apply-plan");
  await p.waitForSelector(".ec-result:not(:empty)");
  assert.deepEqual(await p.evaluate(()=>window.writes),[plan]);
  assert.equal(await p.locator(".ec-log .ec-budget tr").count(),9);
  await p.fill("#goal","Où est le total ?");
  state.reply={json:{engine:"qwen-code",message:"Le total sera en B9.",actions:[]}};
  await p.press("#goal","Enter");
  await p.getByText("Le total sera en",{exact:false}).waitFor();
  assert.match(requests.at(-1).body.history[1].content,/Applied and checked in Excel/);
  assert.match(requests.at(-1).body.history[1].content,/B2:B8/);
  assert.deepEqual(await p.evaluate(()=>window.writes),[plan]);
  assert.deepEqual(errors,[]);
  await p.close();
  console.log("Budget",width,"French in English Office, review, apply and follow-up OK");
}

async function revisePreview(browser,host,width,language){
  const {p,state,requests,errors}=await pane(browser,hosted,host,width,language,"normal",true);
  const excel=host==="Excel", ppt=host==="PowerPoint", fr=language==="fr-FR";
  await p.emulateMedia({colorScheme:fr?"light":"dark"});
  const instruction=fr?"Prépare un bilan des trajets.":"Prepare a travel report.";
  const privateText=fr?"Projet Orion":"Project Orion";
  const plan=structuredClone(actions[host]);
  const press=async target=>width===320 ? target.tap() : target.press("Enter");
  state.reply=actionReply(plan);
  await p.fill("#goal",instruction);
  await press(p.locator("#plan"));
  const edit=p.locator(excel?'[data-edit="1-1-1"]':ppt?'[data-edit="2"]':'[data-edit="1"]');
  await press(edit);
  const dialog=p.locator("dialog.ec-edit");
  await dialog.waitFor();
  await p.keyboard.press("Escape");
  await dialog.waitFor({state:"detached"});
  assert.ok(await edit.evaluate(el=>document.activeElement===el));
  await press(edit);
  const input=dialog.locator("textarea").first();
  await input.fill(excel?"=2+2":"");
  await press(dialog.locator(".primary"));
  await dialog.locator('[role="alert"]:not(:empty)').waitFor();
  await input.fill(excel?(fr?"38,25":"38.25"):privateText);
  if(!excel)await dialog.locator("select").selectOption(ppt?"cover":"title");
  await view(p,"revise-"+host+"-"+width);
  await press(dialog.locator(".primary"));
  await dialog.waitFor({state:"detached"});
  assert.equal(requests.length,1);
  assert.deepEqual(await p.evaluate(()=>window.writes),[]);
  assert.ok((await p.innerText("#steps")).includes(excel?"38.25":privateText));
  await press(p.locator("#apply-plan"));
  await p.locator(".ec-result:not(:empty)").waitFor();
  if(excel)plan[1].rows[1][1]=38.25;
  else if(ppt)Object.assign(plan[2],{title:privateText,style:"cover"});
  else Object.assign(plan[1],{text:privateText,style:"title"});
  assert.deepEqual(await p.evaluate(()=>window.writes),[plan]);
  assert.equal(await p.locator(".ec-local button").count(),0);
  await p.fill("#goal","Check");
  state.reply={json:{engine:"qwen-code",message:"Checked.",actions:[]}};
  await p.press("#goal","Enter");
  await p.getByText("Checked.",{exact:true}).waitFor();
  assert.equal(requests.length,2);
  assert.ok(!JSON.stringify(requests.at(-1).body).includes(excel?"38.25":privateText));
  assert.deepEqual(errors,[]);
  await p.close();
  console.log(host,width,"local revision, keyboard, one write and private follow-up OK");
}

module.exports={pane,view,restrictedPlan};
if(require.main===module)(async()=>{
  const browser=await chromium.launch();
  try {
    for (const [width,lang] of [[320,"fr"],[400,"en"]]) await cancelExcelRead(browser,width,lang);
    for (const [width,lang] of [[320,"fr"],[400,"en"]]) await switchWhileThinking(browser,width,lang);
    for (const [width,lang] of [[320,"fr"],[400,"en"]]) await styleCover(browser,width,lang);
    for (const [width,lang] of [[320,"fr"],[400,"en"]]) await budgetShares(browser,width,lang);
    for (const [width,fr] of [[320,true],[400,false]]) await revisedBudgetHistory(browser,width,fr);
    for (const host of ["Word","Excel","PowerPoint"])
      for (const [width,language] of [[320,"fr-FR"],[400,"en-US"]]) await revisePreview(browser,host,width,language);
    for (const oversized of [false,true]) await longBudgetHistory(browser,oversized);
    for (const width of [400,320]) await budgetChat(browser,width);
    for (const width of [400,320]) for (const fr of [true,false]) await preciseBudget(browser,width,fr);
    for (const host of ["Word","PowerPoint"]) await textChat(browser,host);
    for (const width of [400,320]) await testChat(browser,width);
    await restrictedPlan(browser);
    await exerciseStartup(browser);
    for (const origin of [local,hosted])
      for (const [host,width] of [["Word",360],["Excel",320],["PowerPoint",460]]) await exercise(browser,origin,host,width);
    for (const [host,width] of [["Excel",320],["Word",360],["PowerPoint",320]]) await exercisePlan(browser,host,width);
    for (const [host,version,language] of [["Word","1.6","fr-FR"],["Excel","1.16","en-US"],["PowerPoint","1.10","fr-FR"]])
      await checkRequirements(browser,host,version,language);
    await planEdges(browser);
    await edgeCases(browser);
  } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
