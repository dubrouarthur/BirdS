// The system browser can use Bird's first-party Google / Microsoft session.
// Only the public challenge travels in its fragment. The verifier never leaves
// this pane except in the body of a same-origin claim. No opener or storage.
function hex(bytes){
  return Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
}
async function proof(){
  const verifier=hex(crypto.getRandomValues(new Uint8Array(32)));
  const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier));
  return {verifier,challenge:hex(new Uint8Array(digest))};
}
export function openBrowser(event,url){
  try{
    Office.context.ui.openBrowserWindow(url);
    event.preventDefault();
  }catch{ /* use the ordinary noopener link during the same user gesture */ }
}

export function pairing({$,tr,app,lang,refresh,receive}){
  let current=null, next;
  const link=$("pair");
  const unavailable=tr("Connexion indisponible. Réessayez ou utilisez un code.",
    "Connection unavailable. Try again or use a code.");
  const expired=tr("Connexion expirée. Réessayez depuis Office.","Sign-in expired. Start again in Office.");
  function manual(show){
    $("manual-fields").hidden=!show;
    $("manual").setAttribute("aria-expanded",String(show));
  }
  $("manual").onclick=()=>{
    manual($("manual-fields").hidden);
    if(!$("manual-fields").hidden)$("signin").focus();
  };
  function prepare(){
    next=null;
    proof().then(p=>{next=p},()=>manual(true));
  }
  prepare();
  function end(message=""){
    if(current){
      clearTimeout(current.timer);
      clearTimeout(current.deadline);
      current.abort.abort();
      current=null;
      prepare();
    }
    $("pair-status").textContent=message;
    $("pair-actions").hidden=false;
    $("pair-wait").hidden=true;
    $("pair-number").textContent="";
  }
  $("pair-stop").onclick=()=>{end();refresh();link.focus()};
  function fail(message){
    end(message);
    manual(true);
    refresh();
    link.focus();
  }
  async function poll(attempt){
    if(current!==attempt)return;
    const {body,abort}=attempt;
    const start=Date.now();
    if(start>=attempt.until)return fail(expired);
    try{
      const response=await fetch("/api/microsoft365/pair/claim",{
        method:"POST",mode:"same-origin",credentials:"same-origin",cache:"no-store",redirect:"error",
        headers:{"Content-Type":"application/json","X-Bird-Office":"1"},
        body:JSON.stringify(body),signal:abort.signal,
      });
      if(current!==attempt)return;
      if(response.status===410)return fail(expired);
      if(response.status===401)return fail(tr("Vérifiez que le même compte Bird est ouvert dans Office et le navigateur.",
        "Check that Office and your browser use the same Bird account."));
      if(!response.ok)throw Error();
      const {status,code,expires_in:ttl}=await response.json();
      if(current!==attempt)return;
      if(status==="pending"){
        attempt.misses=0;
        attempt.timer=setTimeout(()=>poll(attempt),5000);
        return;
      }
      const remaining=ttl*1000-(Date.now()-start);
      if(status!=="ready" || typeof code!=="string" || !/^bo1_[\w-]{1,464}\.[\w-]{43}$/.test(code)
        || !Number.isInteger(ttl) || ttl>900 || remaining<=0)return fail(unavailable);
      if(Date.now()>=attempt.until)return fail(expired);
      end();
      receive(code,remaining);
    }catch{
      if(current!==attempt)return;
      if(++attempt.misses>=3)return fail(unavailable);
      attempt.timer=setTimeout(()=>poll(attempt),5000);
    }
  }
  link.onclick=event=>{
    if(current || link.getAttribute("aria-disabled")==="true"){
      event.preventDefault();
      return;
    }
    if(!next){
      event.preventDefault();
      return fail(unavailable);
    }
    const {verifier,challenge}=next;
    next=null;
    const started=Math.floor(Date.now()/1000);
    const url=new URL("./connect.html",location.href);
    url.hash=[app,lang,started,challenge].join(".");
    link.href=url.href;
    openBrowser(event,url.href);
    const attempt=current={body:{host:app,started,verifier},until:(started+180)*1000,
      abort:new AbortController(),misses:0};
    manual(false);
    $("pair-status").textContent="";
    $("pair-number").textContent=String(parseInt(challenge.slice(0,8),16)%1000000).padStart(6,"0");
    $("pair-actions").hidden=true;
    $("pair-wait").hidden=false;
    refresh();
    $("pair-stop").focus();
    attempt.timer=setTimeout(()=>poll(attempt),2400);
    attempt.deadline=setTimeout(()=>{if(current===attempt)fail(expired)},attempt.until-Date.now());
  };
  return {waiting:()=>!!current,end,manual};
}
