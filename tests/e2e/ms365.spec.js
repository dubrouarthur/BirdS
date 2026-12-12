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

async function pane(browser,origin,host,width,language="fr-FR"){
  const loopback=serveLocal && origin===local;
  const p=await browser.newPage({serviceWorkers:"block",viewport:{width,height:780},ignoreHTTPSErrors:loopback,
    hasTouch:width<=320,colorScheme:host==="Excel"?"dark":"light"});
  p.setDefaultTimeout(5000);
  const root=origin+"/microsoft365/", requests=[],errors=[];
  const state={reply:origin===local?{json:{text:suggestion}}:valid};
  p.on("pageerror",err=>errors.push(err.message));
  await p.route("**/*",route=>{
    const req=route.request(), url=req.url();
    if (url==="https://appsforoffice.microsoft.com/lib/1/hosted/office.js") {
      return route.fulfill({contentType:"text/javascript",body:
        "window.Office={DocumentMode:{ReadOnly:0,ReadWrite:1},context:{displayLanguage:'"+language+"',"+
        "document:{mode:1},requirements:{isSetSupported:(name,version)=>{window.checks.push([name,version]);return window.supported}}},"+
        "HostType:{Word:'Word',PowerPoint:'PowerPoint',Excel:'Excel'},onReady:cb=>cb({host:'"+host+"'})};"+
        "window."+host+"={run(){throw Error('unexpected document access')}};"+
        "window.writes=[]; window.reads=0; window.checks=[]; window.supported=true;"});
    }
    if (url===root+host.toLowerCase()+".js") return route.fulfill({contentType:"text/javascript",
      body:"export async function read"+host+"(){window.reads++;return {text:window.input??'"+sample+"',target:'Sélection "+host+
        "',async apply(text){if(window.changed)throw new Error('changed');window.writes.push(text);return text}}}"});
    if (url===root+host.toLowerCase()+"-actions.js") return route.fulfill({contentType:"text/javascript",
      body:"export async function prepare"+host+"(actions){ window.prepared=actions;"+
        "if(window.preparationError)throw Error(window.preparationError);"+
        "return async()=>{if(window.applyError)throw Error(window.applyError);window.writes.push(actions)};}"});
    if (url===(origin===local?root+"propose":origin+"/api/microsoft365/agent") || url===hosted+"/api/microsoft365/plan"){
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
    if (/^(index\.html|panel\.css|(panel|powerpoint|word|excel|action-preview)\.js)$/.test(asset))
      return route.fulfill({path:path.join(folder,asset),contentType:mime[asset.split(".")[1]]});
    if (asset==="mark.svg") return route.fulfill({path:path.join(folder,"../birds/web/static/brand/mark.svg"),contentType:"image/svg+xml"});
    errors.push(url); return route.abort();
  });
  const page=await p.goto(root);
  if (loopback) assert.equal(page.headers()["cache-control"],"no-store");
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
async function exercise(browser,origin,host,width){
  const {p,requests,errors}=await pane(browser,origin,host,width);
  const online=origin===hosted;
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
    [{status:429,body:""},/busy/i],
    [{status:503,json:{detail:{code:"paused",message:"sensitive detail"}}},/paused/i],
    [{status:503,json:{detail:{code:"waking"}}},/starting/i],
    [{status:503,json:{detail:{code:"unavailable"}}},/unavailable/i],
    [{status:403,json:{detail:{code:"access"}}},/denied/i],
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
const actionReply=list=>({json:{engine:"qwen-code",actions:list}});
async function exercisePlan(browser,host,width){
  const {p,requests,state,errors}=await pane(browser,hosted,host,width);
  state.reply=actionReply(actions[host]);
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
  assert.equal(requests[0].url,hosted+"/api/microsoft365/plan");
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
  await p.getByText(/Modifications relues/).waitFor();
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
  assert.match(await p.textContent("#action-privacy"),en?/Sending is disabled/:/Envoi désactivé/);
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
    await p.getByText(/No applicable actions/).waitFor();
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

(async()=>{
  const browser=await chromium.launch();
  try {
    for (const origin of [local,hosted])
      for (const [host,width] of [["Word",360],["Excel",320],["PowerPoint",460]]) await exercise(browser,origin,host,width);
    for (const [host,width] of [["Excel",320],["Word",360],["PowerPoint",320]]) await exercisePlan(browser,host,width);
    for (const [host,version,language] of [["Word","1.6","fr-FR"],["Excel","1.16","en-US"],["PowerPoint","1.10","fr-FR"]])
      await checkRequirements(browser,host,version,language);
    await planEdges(browser);
    await edgeCases(browser);
  } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
