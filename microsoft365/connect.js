// Standalone, top-level Bird page. SSO returns to this exact same-origin path.
// Keep only the public request in this browser tab across the provider redirect.
const $=id=>document.getElementById(id);
const slot="bird.office.request";
const providers=new Map([["google","Google"],["azure","Microsoft"],["apple","Apple"]]);
const outcome=new URLSearchParams(location.search).get("signin");
let input=location.hash.slice(1);
try{
  if(!input && outcome)input=sessionStorage.getItem(slot) || "";
  sessionStorage.removeItem(slot);
}catch{}
history.replaceState(null,"",location.pathname);
const match=/^(word|excel|powerpoint)\.(fr|en)\.(\d{10})\.([0-9a-f]{64})$/.exec(input);
const [,host,lang,rawTime,challenge]=match || [];
const app={word:"Word",excel:"Excel",powerpoint:"PowerPoint"}[host];
const started=Number(rawTime);
const en=lang?lang==="en":navigator.language.startsWith("en");
const tr=(a,b)=>en?b:a;
document.documentElement.lang=en?"en":"fr";
const controller=new AbortController();
let timer;
function show(title,message,detail=""){
  $("heading").textContent=title;
  document.title=title+" · Bird";
  $("lead").textContent=message;
  $("detail").textContent=detail;
  $("check").hidden=true;
  $("actions").replaceChildren();
}
function finish(){
  clearTimeout(timer);
  controller.abort();
}
function expired(){
  finish();
  show(tr("Reprenez dans Office","Start again in Office"),
    tr("Ouvrez le complément et choisissez « Se connecter à Bird » pour lancer une nouvelle connexion.",
      "Open the add-in and choose “Sign in to Bird” to start a new connection."));
}
function action(label,fn,secondary=false){
  const button=document.createElement("button");
  button.type="button";
  button.textContent=label;
  button.onclick=fn;
  if(secondary)button.className="secondary";
  $("actions").append(button);
}
function cancel(){
  finish();
  show(tr("Connexion annulée","Connection cancelled"),
    tr("Fermez cette page, puis cliquez sur Annuler dans le complément.","Close this page, then choose Cancel in the add-in."));
}
function failed(){
  if(controller.signal.aborted)return;
  show(tr("Connexion interrompue","Connection interrupted"),
    tr("Vérifiez votre connexion ou utilisez « Avec un code » dans Office.",
      "Check your connection or choose “Use a code” in Office."));
  action(tr("Réessayer","Try again"),identify);
}
async function post(step,extra={}){
  const response=await fetch("/api/microsoft365/pair/"+step,{
    method:"POST",mode:"same-origin",credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal,
    headers:{"X-Bird-Office":"1","Content-Type":"application/json"},
    body:JSON.stringify({host,started,challenge,...extra}),
  });
  if(response.status===410){expired();return}
  if(!response.ok)throw Error();
  const data=await response.json();
  if(!controller.signal.aborted)return data;
}
async function approve(confirmation){
  for(const button of $("actions").children)button.disabled=true;
  try{
    const reply=await post("approve",{confirmation});
    if(!reply)return;
    if(reply.status!=="approved")throw Error();
    finish();
    show(tr("Retournez dans ","Return to ")+app,
      tr("Accord enregistré. Le complément terminera la connexion dans quelques secondes. Vous pouvez fermer cette page.",
        "Approved. The add-in will finish connecting in a few seconds. You can close this page."));
  }catch{failed()}
}
async function identify(){
  const title=tr("Associer Bird à ","Connect Bird to ")+app;
  show(title,tr("Vérification du compte…","Checking your account…"));
  try{
    const result=await post("identify");
    if(!result)return;
    const {email,confirmation}=result;
    if(Array.isArray(result.providers)){
      show(tr("Connexion à Bird","Sign in to Bird"),outcome && outcome!=="ok"
        ?tr("Connexion interrompue. Réessayez pour continuer.","Sign-in interrupted. Try again to continue.")
        :tr("Connectez-vous pour utiliser Bird dans ","Sign in to use Bird in ")+app+".");
      for(const [id,name] of providers){
        if(!result.providers.includes(id))continue;
        action(tr("Continuer avec ","Continue with ")+name,()=>{
          try{sessionStorage.setItem(slot,input)}catch{return failed()}
          location.assign("/api/auth/sso/"+id+"?next="+encodeURIComponent("/microsoft365/connect.html"));
        });
      }
      if(!$("actions").childElementCount)return failed();
    }else{
      if(!email || !/^[0-9a-f]{64}$/.test(confirmation))throw Error();
      show(title,email,tr("Accès de 15 minutes. Aucun document n’est transmis à la connexion.",
        "Access lasts 15 minutes. No document is sent when you connect."));
      $("number").textContent=String(parseInt(challenge.slice(0,8),16)%1000000).padStart(6,"0");
      $("warning").textContent=tr("Vérifiez que ce numéro figure dans votre complément. Refusez toute demande initiée par un tiers.",
        "Check that this number appears in your add-in. Decline any request started by someone else.");
      $("check").hidden=false;
      action(tr("Confirmer la connexion","Confirm connection"),()=>approve(confirmation));
    }
    action(tr("Annuler","Cancel"),cancel,true);
  }catch{failed()}
}
if(!match || Date.now()<(started-60)*1000 || Date.now()>=(started+180)*1000)expired();
else{
  timer=setTimeout(expired,(started+180)*1000-Date.now());
  identify();
}
window.addEventListener("pagehide",finish);
window.addEventListener("pageshow",event=>{if(event.persisted)expired()});
