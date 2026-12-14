import {readExcel} from "./excel.js";
import {openBrowser,pairing} from "./pair.js";
import {captureExcelTarget} from "./excel-context.js";
import {officeChat} from "./office-chat.js";
import {budgetColumn,sharesPreview,slideFormat} from "./action-preview.js";
import {readWord} from "./word.js";
import {readPowerPoint} from "./powerpoint.js";

const instructions={
  clarify:["Reformule plus clairement.","Rewrite more clearly."],
  shorten:["Raccourcis en gardant les informations essentielles.","Shorten while keeping the key information."],
  correct:["Corrige seulement les fautes d’orthographe et de grammaire.","Fix only spelling and grammar."],
};
function validLine(text,max=2000){
  return typeof text==="string" && text.length<=max && !!text.trim() &&
    !/[\p{C}\u2028\u2029\ufffc]/u.test(text);
}

// Decode only a local raster selected for this preview. Nothing goes into history.
async function localPicture(file,canvas){
  if(!file || !/^image\/(?:png|jpeg)$/.test(file.type) || file.size>3*1024*1024)throw new Error("photo");
  const url=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result);
    reader.onerror=reader.onabort=()=>reject(new Error("photo"));
    reader.readAsDataURL(file);
  });
  const base64=url.split(",")[1];
  if(!/^(?:iVBORw0KGgo|\/9j\/)/.test(base64))throw new Error("photo");
  const bitmap=await createImageBitmap(file);
  try{
    const {width,height}=bitmap;
    if(width>4096 || height>4096)throw new Error("photo");
    const ratio=Math.min(192/width,132/height,1);
    canvas.width=Math.max(1,Math.round(width*ratio));
    canvas.height=Math.max(1,Math.round(height*ratio));
    canvas.getContext("2d").drawImage(bitmap,0,0,canvas.width,canvas.height);
    return {base64,width,height};
  }finally{bitmap.close()}
}

function validText(host,text){
  if (!validLine(text)) return false;
  if (host!=="excel") return true;
  const start=text.normalize("NFKC").replace(/^[\s\p{Cf}\p{Default_Ignorable_Code_Point}']+/u,"");
  return !!start && !/^[=+\-@]/.test(start);
}

// Agir can run without reading a selection. Check the host before a metered
// request, even if the user has not yet exercised any host-specific API.
const requirements={
  word:["WordApi","1.6","Word"],
  excel:["ExcelApi","1.16","Excel"],
  powerpoint:["PowerPointApi","1.10","PowerPoint"],
};
function actionIssue(app){
  try {
    const [set,version,api]=requirements[app];
    const ctx=Office.context, mode=ctx.document?.mode;
    if (mode!=null && mode!==Office.DocumentMode?.ReadWrite) return "readonly";
    if (ctx.requirements?.isSetSupported(set,version)!==true || typeof globalThis[api]?.run!=="function")
      return "version";
    return null;
  } catch { return "version" }
}

export function agentRequest(host,selection,instruction,lang){
  if (!["word","excel","powerpoint"].includes(host) || !["fr","en"].includes(lang) ||
      !validText(host,selection)) throw new Error("selection");
  if (!validLine(instruction,500)) throw new Error("instruction");
  return {host,selection,instruction,lang};
}

export function planRequest(host,instruction,lang){
  if (!["word","excel","powerpoint"].includes(host) || !["fr","en"].includes(lang)) throw new Error("unsupported");
  if (typeof instruction!=="string" || !validLine(instruction.replaceAll("\n"," "),500)) throw new Error("instruction");
  return {host,instruction,lang};
}

async function prepare(host,actions,excelTarget){
  switch(host){
    case "word": return (await import("./word-actions.js")).prepareWord(actions);
    case "excel": return (await import("./excel-actions.js")).prepareExcel(actions,excelTarget);
    case "powerpoint": return (await import("./powerpoint-actions.js")).preparePowerPoint(actions);
    default: throw new Error("unsupported");
  }
}

function examples(host,tr){
  if (host==="excel") return [
    tr("Crée une feuille Budget avec un tableau de dépenses. Ajoute les colonnes Poste et Euros.",
       "Create a Budget worksheet with a spending table. Add Item and Euros columns."),
    tr("Dans la feuille active, mets A1:B1 en gras et B2:B10 au format euros.",
       "In the active sheet, make A1:B1 bold and format B2:B10 in euros."),
  ];
  if (host==="word") return [
    tr("Ajoute le titre « Compte rendu », puis un tableau avec les colonnes Décision, Responsable et Date.",
       "Append a Meeting notes heading and a table with Decision, Owner and Date columns."),
    tr("Mets le texte sélectionné en gras.","Make the selected text bold."),
  ];
  return [
    tr("Ajoute une diapositive « Prochaines étapes » avec le texte « Planifier un atelier avec l’équipe ».",
       "Add a Next steps slide with the text “Schedule a workshop with the team”."),
    tr("Centre la forme sélectionnée horizontalement.","Center the selected shape horizontally."),
  ];
}

function failure(status,code){
  if (status===401) return "login";
  if (code==="plan_restricted") return "planRestricted";
  if (code==="monthly_limit_reached") return "monthly";
  if (code==="monthly_unavailable") return "monthlyUnavailable";
  if (code==="cloud_price_changed") return "planChanged";
  if (code==="quota_reached") return "quota";
  if (status===429 || ["limited","rate_limited","concurrency_limit","busy"].includes(code)) return "limited";
  if (code==="waking") return "waking";
  if (["endpoint_down","maintenance","paused"].includes(code)) return "paused";
  if (status===403 || code==="access") return "access";
  if (code==="changed") return "changed";
  if (status===422 || code==="invalid") return "invalid";
  return "unavailable";
}

async function officeRequest({request,intent,code,signal,plan}){
  const hosted=location.origin==="https://www.askbird.io";
  if (!hosted && location.origin!=="https://localhost:3000") throw new Error("access");
  if (!hosted && (plan || !Object.hasOwn(instructions,intent) || code)) throw new Error("instruction");
  const headers={"Content-Type":"application/json","X-Bird-Office":"1"};
  if (code) headers["X-Bird-Office-Code"]=code;
  const url=plan?"/api/microsoft365/chat":"/api/microsoft365/agent";
  const response=await fetch(hosted?url:"/microsoft365/propose",{
    method:"POST",mode:"same-origin",credentials:hosted?"same-origin":"omit",
    cache:"no-store",redirect:"error",referrerPolicy:"no-referrer",signal,headers,
    body:JSON.stringify(hosted?request:{intent,text:request.selection}),
  });
  if (!response.ok){
    if (!hosted && response.status===503) throw new Error("unconfigured");
    const error=await response.json().catch(()=>null);
    throw new Error(failure(response.status,error?.detail?.code || error?.code));
  }
  if (response.status!==200 || !response.headers.get("content-type")?.startsWith("application/json"))
    throw new Error("invalid");
  const data=await response.json();
  if (hosted && !["qwen-code","bird-shared"].includes(data?.engine)) throw new Error("invalid");
  if(plan){
    if(typeof data.message!=="string" || !data.message.trim() || data.message.length>2000 ||
      !Array.isArray(data.actions) || data.actions.length>8 || (code && JSON.stringify(data).includes(code)))
      throw new Error("invalid");
    return data;
  }
  const text=hosted?data.proposal:data?.text;
  if (!validText(request.host,text) || (code && text.includes(code))) throw new Error("invalid");
  return text;
}

function mount(host){
  const $=id=>document.getElementById(id);
  const hosted=location.origin==="https://www.askbird.io";
  const en=Office.context?.displayLanguage?.toLowerCase().startsWith("en");
  const tr=(fr,english)=>en?english:fr;
  const entries={
    [Office.HostType.Word]:[readWord,tr("Retravailler un passage","Improve a passage"),
      tr("Sélectionnez du texte dans un seul paragraphe.","Select text within a single paragraph.")],
    [Office.HostType.Excel]:[readExcel,tr("Clarifier un libellé","Improve a label"),
      tr("Sélectionnez une cellule qui contient du texte.","Select one cell containing plain text.")],
    [Office.HostType.PowerPoint]:[readPowerPoint,tr("Affiner une diapositive","Refine a slide"),
      tr("Sélectionnez un titre ou une zone de texte simple.","Select a title or a plain text box.")],
  };
  if (!host || !Object.hasOwn(entries,host)) return false;
  const [capture,heading,hint]=entries[host];
  const app=host.toLowerCase(), lang=en?"en":"fr";
  document.documentElement.lang=lang;
  document.title=tr("Bird pour Microsoft 365","Bird for Microsoft 365");
  const messages={
    selection:tr("Sélectionnez un seul texte simple sur une ligne, de 2 000 caractères maximum.","Select plain text on one line, up to 2,000 characters."),
    login:tr("Connectez votre compte Bird pour demander une proposition.","Connect your Bird account to request a suggestion."),
    code:tr("Collez un code temporaire généré dans Bird.","Paste a temporary code generated in Bird."),
    instruction:tr("Indiquez votre demande sur une ligne de 500 caractères maximum.","Enter a single-line request up to 500 characters."),
    cancelled:tr("Demande annulée. Votre texte est conservé.","Request cancelled. Your draft was kept."),
    changed:tr("La sélection a changé. Copiez votre version avant d’effacer et de relire la sélection.","The selection changed. Copy your draft before clearing it and reading the selection again."),
    unsupported:tr("Cette sélection ou cette version d’Office ne permet pas une modification sûre.","This selection or Office version cannot be edited safely."),
    verify:tr("Vérifiez le résultat dans le document avant toute autre modification.","Check the result in your document before editing again."),
    planRestricted:tr("Votre offre n’inclut pas Bird pour Microsoft\u00a0365.","Your plan doesn’t include Bird for Microsoft\u00a0365."),
    quota:tr("Limite quotidienne atteinte. Vous pouvez encore écrire votre version ici.","Daily limit reached. You can still enter your own version here."),
    monthly:tr("Limite mensuelle atteinte. Votre texte est conservé.","Monthly limit reached. Your text was kept."),
    monthlyUnavailable:tr("Impossible de vérifier votre consommation du mois. Votre texte est conservé. Réessayez plus tard.",
      "Bird can’t check your monthly usage. Your text was kept. Try again later."),
    planChanged:tr("Votre offre a changé. Votre texte est conservé. Renvoyez votre demande.",
      "Your plan changed. Your text was kept. Send your request again."),
    limited:tr("Bird est occupé. Réessayez dans un instant.","Bird is busy. Please try again shortly."),
    paused:tr("Le modèle est en pause. Vous pouvez écrire votre version ici.","The model is paused. You can enter your own version here."),
    waking:tr("Le modèle démarre. Réessayez dans un instant.","The model is starting. Please try again shortly."),
    unavailable:tr("Bird est indisponible. Vous pouvez écrire votre version ici.","Bird is unavailable. You can enter your own version here."),
    unconfigured:tr("Le serveur du pilote n’est pas connecté à Bird.","The pilot server is not connected to Bird."),
    access:tr("Accès à Bird refusé. Vous pouvez écrire votre version ici.","Access to Bird was denied. You can enter your own version here."),
    invalid:tr("La réponse est incomplète ou inadaptée à la sélection. Votre texte est conservé.","The response is incomplete or unsuitable for this selection. Your text was kept."),
  };
  const planMessages={...messages,
    photo:tr("Choisissez un fichier PNG ou JPEG de 3 Mo et 4 096 px maximum. Vérifiez aussi l’espace libre sur la diapositive.",
      "Choose a PNG or JPEG up to 3 MB and 4,096 px. Check the slide has space for it."),
    shareSelection:tr("Sélectionnez la cellule du total calculé par SOMME, juste à gauche de la colonne à remplir, puis renvoyez la demande.",
      "Select the SUM total just left of the column to fill, then send your request again."),
    shareData:tr("Vérifiez les en-têtes et les montants du budget. Les lignes doivent être visibles et le total à jour.",
      "Check the budget headers and amounts. Rows must be visible and the total up to date."),
    shareOccupied:tr("La colonne de destination contient déjà des données. Aucune cellule n’a été modifiée.",
      "The destination column already contains data. No cells were changed."),
    shareZero:tr("Le total est nul. Impossible de calculer des parts du budget.",
      "The total is zero. Budget shares cannot be calculated."),
    instruction:tr("Saisissez une demande de 500 caractères maximum.","Enter a request up to 500 characters."),
    readonly:tr("Le document est en lecture seule. Ouvrez-le en mode modification pour utiliser ces actions.",
      "This document is read-only. Open it in editing mode to use these actions."),
    version:tr("Cette version d’Office ne prend pas en charge ces actions. Mettez Office à jour ou utilisez Microsoft 365 sur le web.",
      "This Office version does not support these actions. Update Office or use Microsoft 365 on the web."),
    changed:app==="excel"
      ? tr("Le document a changé. Vérifiez la feuille active avant de renvoyer votre demande.",
        "The document changed. Check the active worksheet before sending your request again.")
      : tr("Le document a changé. Préparez un nouvel aperçu.","The document changed. Prepare a new preview."),
    unsupported:tr("Ces actions ne sont pas possibles ici. Vérifiez la sélection, la destination et la version d’Office.",
      "These actions are unavailable here. Check your selection, the target and your Office version."),
    verify:tr("Certaines actions ont pu être appliquées. Vérifiez le document avant de recommencer.",
      "Some changes may have been applied. Check the document before trying again."),
    cancelled:tr("Demande annulée. La consigne est conservée.","Request cancelled. Your instruction was kept."),
    invalid:tr("Bird n’a pas pu vérifier cette proposition. Rien n’a été modifié. Votre demande est conservée, vous pouvez la renvoyer.",
      "Bird could not verify this proposal. Nothing changed. Your message is ready to send again."),
    quota:tr("Limite quotidienne atteinte. Réessayez demain.","Daily limit reached. Try again tomorrow."),
    paused:tr("Le modèle est en pause. Réessayez plus tard.","The model is paused. Try again later."),
    unavailable:tr("L’agent est indisponible. Réessayez plus tard.","The agent is unavailable. Try again later."),
    access:tr("Votre compte n’a pas accès à ces actions.","Your account cannot use these actions."),
  };
  if (en){
    for (const [id,label] of Object.entries({read:"Read selection",reset:"Clear","intent-label":"Ask Bird",
      "rewrite-tab":"Rewrite","action-title":"What should Bird do?","goal-label":"Your instruction",
      "examples-label":"See examples",plan:"Prepare actions","plan-stop":"Cancel request","discard-plan":"Cancel",
      "action-privacy":"Bird receives your instruction, language and app name. The document stays on your device.",
      "review-note":"Review each action before applying it to the open document.",
      ask:"Suggest a revision",stop:"Cancel request","access-title":"Sign in to Bird",
      pair:"Sign in to Bird",manual:"Use a code","pair-stop":"Cancel",
      "pair-note":"Check this number in Bird and confirm the connection.",
      signin:"Get a code in Bird","code-label":"Temporary code",forget:"Forget","instruction-label":"Your instruction",
      privacy:"Only the text shown above and your instruction will be sent to Bird.",
      "proposal-label":"Your version",apply:"Replace selection",cancel:"Cancel",continue:"Continue"}))
      $(id).textContent=label;
    ["Clarify","Shorten","Correct spelling and grammar"].forEach((label,i)=>$("intent").options[i].textContent=label);
    $("instruction").placeholder="For example, rewrite this for a customer.";
    $("proposal").placeholder="Enter your own text or ask Bird for a suggestion.";
  }
  if (hosted){
    $("modes").hidden=false;
    $("actions-tab").textContent=tr("Agir dans ","Act in ")+host;
    $("action-guide").textContent={
      excel:tr("Créez une feuille, écrivez un tableau ou mettez des cellules en forme.",
        "Create a worksheet, write a table or format cells."),
      word:tr("Ajoutez du texte ou un tableau, ou mettez la sélection en forme.",
        "Append text or a table, or format your selection."),
      powerpoint:tr("Ajoutez une diapositive, une zone de texte ou alignez une forme.",
        "Add a slide, insert a text box or align a shape."),
    }[app];
    const samples=examples(app,tr);
    $("goal").placeholder=samples[0];
    for (const sample of samples){
      const button=document.createElement("button");
      button.type="button";
      button.textContent=sample;
      button.onclick=()=>confirmDraft(button,tr("Remplacer votre consigne par cet exemple ?","Replace your instruction with this example?"),()=>{
        $("goal").value=sample;
        $("examples").open=false;
        $("goal").dispatchEvent(new Event("input"));
        $("goal").focus();
      },!!$("goal").value || !!prepared);
      $("examples").append(button);
    }
    $("signin").onclick=event=>openBrowser(event,$("signin").href);
    $("intent").add(new Option(tr("Autre consigne…","Custom instruction…"),"custom"));
    $("privacy").textContent=tr(
      "Compte Bird requis. L’agent reçoit le texte affiché, la consigne et le nom de l’application.",
      "Bird account required. The agent receives the text shown above, your instruction and the app name.");
  }
  $("host").textContent=host;
  $("heading").textContent=heading;
  $("guide").textContent=hint+tr(" La lecture reste sur cet appareil."," Reading stays on this device.");

  const accessTitle=$("access-title").textContent, actionGuide=$("action-guide").textContent;
  const actionPrivacy=$("action-privacy").textContent;
  $("action-guide").setAttribute("aria-live","polite");
  let selection, busy=false, spent=false, pending, controller, revision=0, expiry;
  let planning=false, prepared=null, planRevision=0, hostIssue=null, chat, linked=false;
  let connection, grant="";
  function connected(){
    linked=true;
    $("access").classList.add("linked");
    $("access-title").textContent=tr("Compte Bird associé","Bird account linked");
    $("forget").hidden=false;
    connection.manual(false);
  }
  function receive(code,remaining){
    clearTimeout(expiry);
    $("code").value="";
    grant=code;
    expiry=setTimeout(forget,remaining);
    connected();
    status("");
    refresh();
    $(planning?"goal":selection?"ask":"read").focus();
  }
  function invalidate(restore=false){
    if(restore && chat && prepared && !$("goal").value)$("goal").value=prepared.instruction;
    chat?.dismissEditor();
    prepared=null;
    planRevision++;
    $("preview").hidden=true;
    $("steps").replaceChildren();
    $("apply-plan").disabled=true;
  }
  function forget(){
    connection?.end();
    grant="";
    linked=false;
    chat?.forget();
    invalidate(true);
    clearTimeout(expiry);
    $("access").classList.remove("linked");
    $("access-title").textContent=accessTitle;
    $("forget").hidden=true;
    $("code").value="";
    refresh();
  }
  $("forget").onclick=()=>{ forget(); $("pair").focus() };
  $("code").oninput=()=>{
    if(linked)chat?.forget();
    linked=false;
    invalidate();
    clearTimeout(expiry);
    refresh();
    expiry=setTimeout(forget,15*60*1000);
  };
  function status(text,error=false){
    $("status").textContent=text;
    $("status").classList.toggle("error",error);
    if (text) $("status").scrollIntoView({block:"nearest"});
  }
  function refresh(){
    const text=$("proposal").value, locked=busy || !!pending || !!connection?.waiting();
    $("pair").setAttribute("aria-disabled",String(locked));
    $("manual").disabled=locked;
    $("apply").disabled=locked || spent || !selection || !validText(app,text) || text===selection.text;
    $("ask").classList.toggle("secondary",!!text);
    $("read").disabled=locked;
    for (const id of ["ask","intent","proposal","reset"]) $(id).disabled=locked;
    $("ask").disabled=locked || spent;
    $("ask").hidden=!!controller;
    $("stop").hidden=!controller;
    $("custom").hidden=$("intent").value!=="custom";
    $("instruction").disabled=$("code").disabled=locked;
    $("forget").disabled=locked || !linked;
    $("read").hidden=!!selection;
    $("workspace").hidden=!selection;
    $("guide").hidden=!!selection;
    $("confirm").hidden=!pending;
    $("rewrite").hidden=planning;
    $("actions").hidden=!planning;
    $("actions-tab").disabled=$("rewrite-tab").disabled=locked;
    $("goal").disabled=locked;
    for (const button of $("examples").querySelectorAll("button")) button.disabled=locked;
    $("plan").disabled=locked || !!prepared || !$("goal").value.trim() || !!hostIssue;
    $("plan").hidden=!!controller;
    $("plan-stop").hidden=!controller || !planning;
    $("preview").hidden=!prepared;
    $("apply-plan").disabled=locked || !prepared?.apply;
    $("discard-plan").disabled=locked;
    chat?.sync(locked,hostIssue,planning);
  }
  function clear(){
    revision++;
    invalidate();
    controller?.abort();
    pending=selection=null;
    spent=busy=false;
    controller=null;
    $("source").textContent=$("target").textContent=$("proposal").value=$("instruction").value="";
    $("intent").selectedIndex=0;
    status(""); refresh();
  }
  async function perform(label,fn,failure){
    if (busy || pending || connection?.waiting()) return;
    const turn=revision;
    busy=true; refresh(); status(label);
    try { await fn(turn) }
    catch(e) {
      if (turn!==revision) return;
      if (planning) { invalidate(); chat?.abort() }
      const labels=planning?planMessages:messages;
      if (hosted && (e?.message==="login" || e?.message==="code")){
        forget();
        $("access").hidden=false;
        status(messages[e.message],true);
        $("access").scrollIntoView({block:"start"});
      } else status(Object.hasOwn(labels,e?.message)?labels[e.message]:labels[failure],true);
    }
    finally { if (turn===revision){ busy=false; refresh() } }
  }
  // Native confirm() is not supported in every Office webview.
  function confirmDraft(button,question,run,confirm=!!$("proposal").value || (button===$("reset") && !!$("instruction").value)){
    if (busy || pending) return;
    if (!confirm) return run();
    pending={button,run};
    $("question").textContent=question;
    status(""); refresh(); $("cancel").focus();
  }
  $("cancel").onclick=()=>{
    const button=pending?.button;
    if (planning && button!==document.querySelector(".ec-new")) invalidate(true);
    pending=null; refresh(); button?.focus();
  };
  $("continue").onclick=()=>{
    const run=pending?.run;
    pending=null; refresh(); run?.();
  };
  document.addEventListener("keydown",event=>{
    if (event.key==="Escape" && pending){ event.preventDefault(); $("cancel").click() }
  });

  $("read").onclick=()=>perform(tr("Lecture…","Reading…"),async turn=>{
    const value=await capture();
    if (turn!==revision) return;
    if (!validText(app,value?.text)) throw new Error("selection");
    selection=value;
    $("source").textContent=value.text;
    $("target").textContent=value.target;
    status(""); refresh();
  },"unsupported");
  $("reset").onclick=()=>confirmDraft($("reset"),tr("Effacer votre version et la sélection ?","Clear your draft and the selection?"),()=>{
    clear(); $("read").focus();
  });
  $("intent").onchange=()=>{
    refresh();
    if (!$("custom").hidden) $("instruction").focus();
  };
  function checkHost(){
    hostIssue=actionIssue(app);
    if (hostIssue) invalidate(true);
    $("action-guide").textContent=hostIssue?planMessages[hostIssue]:actionGuide;
    $("action-privacy").textContent=hostIssue?tr("Envoi désactivé. Aucune consommation enregistrée.",
      "Sending is disabled. No usage recorded."):actionPrivacy;
    refresh();
  }
  window.addEventListener("focus",()=>{ if (planning && !busy) checkHost() });
  function switchMode(next,focus=true){
    if (!hosted || busy || pending || planning===next) return;
    invalidate(true);
    planning=next;
    if (planning) checkHost();
    for (const [tab,selected] of [[$("actions-tab"),planning],[$("rewrite-tab"),!planning]]){
      tab.setAttribute("aria-selected",String(selected));
      tab.tabIndex=selected?0:-1;
      if (selected && focus) tab.focus();
    }
    status(""); refresh();
  }
  $("actions-tab").onclick=()=>switchMode(true);
  $("rewrite-tab").onclick=()=>switchMode(false);
  $("modes").onkeydown=event=>{
    if (!["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) return;
    event.preventDefault();
    switchMode(event.key==="Home"?true:event.key==="End"?false:!planning);
  };
  $("goal").oninput=()=>{
    invalidate(); status(""); refresh();
  };
  $("discard-plan").onclick=()=>{
    if(chat && prepared && !$("goal").value)$("goal").value=prepared.instruction;
    invalidate(); status(""); refresh(); $("goal").focus();
  };
  $("stop").onclick=$("plan-stop").onclick=()=>controller?.abort();

  async function askAgent(request,turn,intent){
    const code=grant || $("code").value.trim();
    if (code && (code.length>512 || !/^bo1_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{43}$/.test(code) ||
        JSON.stringify(request).includes(code))) throw new Error("code");
    const task=new AbortController();
    controller=task;
    refresh();
    let timedOut=false;
    const timer=setTimeout(()=>{ timedOut=true; task.abort() },115000);
    // Office.js cannot cancel a queued Excel read. Stop waiting for it, without
    // letting a late result send a request or replace the next turn's preview.
    // Never detach an actual write: its outcome must still be checked.
    async function read(pending){
      if(app!=="excel")return pending;
      const {signal}=task;
      let stop;
      const cancelled=new Promise((_,reject)=>{
        stop=()=>reject(new Error("cancelled"));
        if(signal.aborted)stop();
        else signal.addEventListener("abort",stop,{once:true});
      });
      try { return await Promise.race([pending,cancelled]) }
      finally { signal.removeEventListener("abort",stop) }
    }
    try {
      const excelTarget=planning && app==="excel" ? await read(captureExcelTarget(request.selection)) : undefined;
      if(turn!==revision || task.signal.aborted)throw new Error("cancelled");
      const response=await officeRequest({request,intent,code,signal:task.signal,plan:planning});
      if (turn!==revision || task.signal.aborted) throw new Error("cancelled");
      if (code && (grant || $("code").value.trim())===code){
        connected();
      } else if (!code) $("access").hidden=true;
      if (!planning) return response;
      const result=response.actions;
      if(!result.length)return {message:response.message,count:0,actions:result};
      const {previewActions}=await import("./action-preview.js");
      const preview=previewActions(app,result,lang);
      if (task.signal.aborted) throw new Error("cancelled");
      status(tr("Vérification dans ","Checking in ")+host+"…");
      const apply=await read(prepare(app,result,excelTarget));
      if (typeof apply!=="function") throw new Error("unsupported");
      if (task.signal.aborted) throw new Error("cancelled");
      return {apply,preview,count:result.length,message:response.message,actions:result};
    } catch(e) {
      if (task.signal.aborted) throw new Error(timedOut?"unavailable":"cancelled");
      throw e;
    } finally {
      clearTimeout(timer);
      if (controller===task) controller=null;
    }
  }

  async function formatPreview({photo,...style},generation){
    const {prepareFormat}=await import("./powerpoint-actions.js");
    let draft=await prepareFormat(style,null);
    const preview=document.createElement("li"), swatch=document.createElement("span");
    preview.className="ec-style";
    if(style.background){
      swatch.className="ec-swatch";
      swatch.style.backgroundColor=style.background;
      preview.append(swatch,style.background);
    }
    if(style.font){
      const sample=document.createElement("strong");
      sample.textContent=style.font;
      sample.style.fontFamily=style.font;
      preview.append(style.background?" · ":"",sample);
    }
    if(photo){
      const input=document.createElement("input"), choose=document.createElement("button");
      const row=document.createElement("div"), thumb=document.createElement("canvas");
      row.className="ec-photo";
      input.type="file"; input.accept="image/png,image/jpeg"; input.id="slide-photo";
      thumb.hidden=input.hidden=true;
      choose.type="button";
      choose.textContent=tr("Choisir une photo","Choose a photo");
      choose.onclick=()=>input.click();
      input.onchange=async()=>{
        const file=input.files[0];
        if(!file || !prepared || generation!==planRevision || busy || choose.disabled)return;
        const current=prepared;
        current.apply=null;
        thumb.hidden=true; choose.disabled=true; input.value="";
        refresh(); status(tr("Vérification de la photo…","Checking picture…"));
        try {
          const picture=await localPicture(file,thumb);
          if(current!==prepared)return;
          draft=await draft.withPhoto(picture);
          if(current!==prepared)return;
          current.apply=draft.apply;
          thumb.hidden=false;
          choose.textContent=tr("Changer de photo","Change photo");
          status("");
        }catch(e){
          if(current!==prepared)return;
          if(e.message==="changed")invalidate(true);
          status(planMessages[e.message==="changed"?"changed":"photo"],true);
        }finally{
          choose.disabled=false;
          refresh();
        }
      };
      row.append(input,thumb,choose);
      preview.append(row);
    }
    return {actions:[],count:1,preview,apply:photo?null:draft.apply,
      title:tr("Diapositive ","Slide ")+draft.target.slideNumber,
      message:photo?tr("Choisissez la photo exacte à insérer. Elle restera dans PowerPoint.",
        "Choose the exact picture to insert. It stays in PowerPoint."):
        tr("Je modifierai la diapositive sélectionnée en conservant son contenu.",
          "I’ll update the selected slide and keep its content.")};
  }
  $("plan").onclick=()=>perform(tr("Bird réfléchit…","Bird is thinking…"),async turn=>{
    invalidate();
    // The document may have switched to read-only while the pane stayed open.
    checkHost();
    if (hostIssue){ status(""); $("action-guide").scrollIntoView({block:"nearest"}); return }
    const generation=planRevision, goal=$("goal").value;
    const body=planRequest(app,goal.trim(),lang);
    if(chat){
      chat.begin(goal);
      await chat.request(body);
      if(turn!==revision || generation!==planRevision)throw new Error("changed");
    }
    const column=app==="excel" && !body.selection && budgetColumn(body.instruction);
    const design=app==="powerpoint" && slideFormat(body.instruction);
    let result;
    if(design){
      status(tr("Vérification de la diapositive…","Checking slide…"));
      if(body.selection)await chat.verify();
      result=await formatPreview(design,generation);
    }else if(column){
      status(tr("Vérification dans Excel…","Checking in Excel…"));
      const {prepareShares}=await import("./excel-actions.js");
      const shares=await prepareShares(column);
      result={apply:shares.apply,actions:[],count:shares.formulas.length,preview:sharesPreview(shares,lang),
        message:tr("Chaque montant sera divisé par le total sélectionné. Les données restent dans Excel.",
          "Each amount will be divided by the selected total. Your data stays in Excel.")};
    }else result=await askAgent(body,turn);
    if (turn!==revision) return;
    if (generation!==planRevision || goal!==$("goal").value) throw new Error("changed");
    chat.answer(body.instruction,result.message,result.actions,!!(column||design));
    if(!result.count){status("");return}
    prepared={apply:result.apply,goal:$("goal").value,instruction:goal};
    const count=result.count+(column?tr(" formule"," formula"):" action")+(result.count===1?"":"s");
    $("preview-title").textContent=design?result.title:tr("Aperçu","Preview")+" · "+count;
    $("apply-plan").textContent=design?tr("Appliquer","Apply"):
      (column?tr(result.count===1?"Appliquer la ":"Appliquer les ","Apply "):tr("Appliquer ","Apply "))+count;
    $("steps").replaceChildren(result.preview);
    $("examples").open=false;
    status(""); refresh();
    $("preview-title").focus({preventScroll:true});
    chat.revealPreview(result.actions,result.apply);
  },"unavailable");
  $("apply-plan").onclick=()=>perform(tr("Application et relecture…","Applying and checking…"),async turn=>{
    // Consume this exact prepared function before the first write. A failed
    // verification must never leave a second attempt on the same plan.
    const current=prepared;
    invalidate();
    if (!current?.apply || current.goal!==$("goal").value) throw new Error("changed");
    try {
      if(chat)await chat.verify();
      if(turn!==revision)return;
      await current.apply();
    } catch(e) {
      if(chat && turn===revision){
        $("goal").value=current.instruction;
        if(e.message!=="changed")chat.uncertain();
      }
      throw e;
    }
    if (turn!==revision) return;
    $("goal").value="";
    if(chat){chat.applied();status("")}
    else status(tr("Modifications relues dans ","Changes verified in ")+host+".");
  },"verify");
  $("ask").onclick=()=>confirmDraft($("ask"),tr("Remplacer votre version si Bird répond ?","Replace your draft if Bird responds?"),()=>{
    perform(tr("Préparation d’une proposition…","Preparing a suggestion…"),async turn=>{
      const intent=$("intent").value;
      const instruction=intent==="custom"?$("instruction").value.trim():instructions[intent]?.[en?1:0];
      const text=await askAgent(agentRequest(app,selection.text,instruction,lang),turn,intent);
      if (turn!==revision) return;
      $("proposal").value=text;
      status(text===selection.text?tr("Bird propose de garder le texte actuel.","Bird suggests keeping the current text."):
        tr("Relisez la proposition avant de la valider.","Review this suggestion before applying it."));
    },"unavailable");
  });
  $("apply").onclick=()=>perform(tr("Vérification de la sélection…","Checking the selection…"),async turn=>{
    const text=$("proposal").value;
    spent=true;
    const saved=await selection.apply(text);
    if (turn!==revision) return;
    if (saved!==text) throw new Error("verify");
    clear(); status(tr("Modification relue dans ","Change verified in ")+host+".");
    $("read").focus();
  },"verify");
  $("proposal").oninput=()=>{
    const text=$("proposal").value;
    if (!spent) status(text && !validText(app,text)?messages.selection:"",true);
    refresh();
  };
  window.addEventListener("pagehide",()=>{
    forget(); clear(); $("access").hidden=true;
    $("goal").value="";
    $("examples").open=false;
    refresh();
  });
  if(hosted){
    connection=pairing({$,tr,app,lang,refresh,receive});
    $("access").hidden=false;
    chat=officeChat({$,tr,app,host,capture,hint,check:checkHost,reset:run=>confirmDraft(document.querySelector(".ec-new"),
      tr("Effacer la discussion et le brouillon ?","Clear chat and draft?"),run,true)});
    switchMode(true,false);
  }
  refresh();
  return true;
}

// Keep the Microsoft script in <head>, but don't let a stalled CDN block the
// pane's own HTML and recovery controls. A timeout is a notice, not a second
// initialization. A late Office callback can still activate this same pane.
function startOffice(){
  const runtime=document.getElementById("office-runtime");
  const cdn=new URL(runtime.src).hostname;
  const heading=document.getElementById("heading"), guide=document.getElementById("guide");
  const retry=document.getElementById("retry");
  let started=false, mounting=false, mounted=false;
  const timer=setTimeout(()=>show(started?"waiting":"loading"),12000);
  function show(reason){
    if (mounted) return;
    let locale=navigator.language;
    try { locale=window.Office?.context?.displayLanguage || locale } catch { /* not ready */ }
    const en=locale?.toLowerCase().startsWith("en");
    const tr=(fr,english)=>en?english:fr;
    const messages={
      initial:tr("Chargement du complément…","Loading the add-in…"),
      loading:tr("Le chargement d’Office.js prend du temps. Vérifiez votre connexion à Internet.",
        "Office.js is taking a while to load. Check your internet connection."),
      blocked:tr("Impossible de charger Office.js. Vérifiez votre connexion et l’accès à "+cdn+".",
        "Office.js could not load. Check your connection and access to "+cdn+"."),
      waiting:tr("Office.js est chargé, mais l’application ne répond pas encore. Vous pouvez patienter ou réessayer.",
        "Office.js has loaded, but the app has not responded yet. You can wait or try again."),
      failed:tr("L’initialisation du complément a échoué. Réessayez ou rouvrez le document dans Office.",
        "The add-in failed to initialize. Try again or reopen the document in Office."),
      outside:tr("Ouvrez un document dans Word, Excel ou PowerPoint, puis choisissez Bird dans Accueil → Compléments.",
        "Open a document in Word, Excel or PowerPoint, then choose Bird in Home → Add-ins."),
    };
    document.documentElement.lang=en?"en":"fr";
    document.title=tr("Bird pour Microsoft 365","Bird for Microsoft 365");
    heading.textContent=reason==="outside"?tr("Ouvrir Bird dans Office","Open Bird in Office"):
      tr("Connexion à Microsoft 365","Connecting to Microsoft 365");
    guide.textContent=messages[reason];
    retry.textContent=tr("Réessayer","Try again");
    retry.hidden=reason==="initial" || reason==="outside";
    if (reason!=="initial") clearTimeout(timer);
  }
  function ready(info){
    if (mounting || mounted) return;
    if (!info?.host) return show("outside");
    mounting=true;
    try {
      if (!mount(info.host)) return show("outside");
      mounted=true;
      clearTimeout(timer);
      retry.hidden=true;
    } catch { show("failed") }
  }
  function initialize(){
    if (started || mounted) return;
    if (typeof window.Office?.onReady!=="function") return show("blocked");
    started=true;
    try {
      // Office.onReady accepts a callback and can also return a promise.
      // Some builds resolve the promise with no host after the callback.
      Office.onReady(ready)?.then?.(info=>{ if (info) ready(info) },()=>show("failed"));
    } catch { show("failed") }
  }
  show("initial");
  retry.onclick=()=>{ retry.disabled=true; location.reload() };
  runtime.addEventListener("load",initialize,{once:true});
  runtime.addEventListener("error",()=>show("blocked"),{once:true});
  // The script may have already failed before this module was evaluated.
  if (window.Office?.onReady || document.readyState==="complete") initialize();
  else window.addEventListener("load",initialize,{once:true});
}
if (typeof document!=="undefined") startOffice();
