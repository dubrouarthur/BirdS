import {installers} from "./office-steps.js";
import {openPanel} from "./account.js";
import {$,button,h,icon,state,t} from "./core.js";
import {sheet} from "./lazy.js";

export async function openOffice(pair){
  await sheet("office-install.css");
  if (document.querySelector("dialog[open]")) return;
  const L=(fr,en)=>state.prefs.lang==="en"?en:fr;
  const link=(text,href)=>h("a",{href,target:"_blank",rel:"noopener noreferrer",text});
  const modal=h("dialog",{id:"office-install",class:"modal","aria-labelledby":"oi-title"});
  const close=button("btn-quiet btn-icon","cross",t("close"),()=>modal.close());
  modal.onclose=()=>{
    modal.remove();
    const nav=$("nav-office");
    (nav.getClientRects().length && getComputedStyle(nav).visibility!=="hidden"?nav:$("btn-menu"))?.focus();
  };
  const title=h("h2",{id:"oi-title",text:pair?L("Code Bird pour Office","Bird code for Office"):
    L("Installer dans Microsoft 365","Install in Microsoft 365")});
  modal.append(h("header",{class:"modal-head"},title,close));
  document.body.append(modal);
  modal.showModal();
  if(pair)return connect(modal,L);
  const manifest="/microsoft365/manifest.xml";
  const download=button("btn-primary","download",L("Télécharger le XML","Download XML"),async()=>{
    download.disabled=true;
    try {
      const r=await fetch(manifest,{cache:"no-store"});
      if(!r.ok) throw Error();
      const xml=await r.text();
      const doc=new DOMParser().parseFromString(xml,"application/xml");
      const source=doc.getElementsByTagNameNS("*","SourceLocation")[0];
      if(source?.getAttribute("DefaultValue")!=="https://www.askbird.io/microsoft365/") throw Error();
      const href=URL.createObjectURL(new Blob([xml],{type:"application/xml"}));
      const a=h("a",{href,download:"bird-microsoft365.xml"});
      modal.append(a); a.click(); a.remove();
      setTimeout(()=>URL.revokeObjectURL(href),30000);
      status.textContent=L("Téléchargement lancé. Terminez dans Office à l’étape 2.",
        "Download started. Finish in Office in step 2.");
    } catch {
      status.textContent=L("Téléchargement impossible. Réessayez dans un instant.","Could not download. Try again shortly.");
    } finally {restore(download)}
  });
  const status=h("p",{class:"oi-status",role:"status"});
  function restore(btn){
    btn.disabled=false;
    if(!modal.open)return;
    if(document.activeElement===document.body) btn.focus({preventScroll:true});
    status.scrollIntoView({block:"nearest"});
  }
  const copy=button("btn-outline btn-small","copy",L("Copier le lien du complément","Copy add-in link"),async()=>{
    const url="https://www.askbird.io"+manifest;
    try {await navigator.clipboard.writeText(url); status.textContent=L("Lien copié.","Link copied.")}
    catch {status.textContent=url}
  });
  const unavailable=state.health?.models_off===true ||
    state.health?.models?.length>0 && !state.health.models.some(m=>m.available);
  const setup=installers({L,modal,status,restore,download,link});
  modal.append(
    h("div",{class:"oi-apps"},[["Word","make_document"],["Excel","make_sheet"],["PowerPoint","make_slides"]]
      .map(([text,name])=>h("span",{},icon(name),text))),
    ...setup,status,
    h("details",{},h("summary",{text:L("Mon organisation bloque l’installation","My organization blocks installation")}),
      h("p",{},L("Votre administrateur peut déployer le complément dans les ","Your admin can deploy the add-in through "),
        link(L("applications intégrées","Integrated apps"),"https://admin.microsoft.com/#/Settings/IntegratedApps"),L(" de Microsoft 365."," in Microsoft 365.")),copy),
    h("p",{class:"oi-privacy",text:L("Office demande l’accès en lecture et écriture. Bird reçoit vos messages récents et le texte sélectionné ou les cellules que vous joignez. Réécrire envoie le passage choisi.",
      "Office requests read and write access. Bird receives recent messages and the selected text or cells you attach. Rewrite sends the selected passage.")}),
    unavailable ? h("p",{class:"oi-off",text:L("Suggestions IA momentanément indisponibles. L’édition manuelle reste accessible.",
      "AI suggestions are temporarily unavailable. Manual editing is still available.")}) : "",
  );
}

function connect(modal,L){
  const task=new AbortController(),status=h("p",{role:"status"}),footer=h("footer");
  modal.append(status,footer);
  modal.addEventListener("close",()=>task.abort());
  function action(label,fn,glyph){
    const btn=button("btn-primary",glyph,label,fn);
    footer.replaceChildren(btn);
    btn.focus();
  }
  async function load(){
    modal.querySelector("button").focus();
    footer.replaceChildren();
    status.textContent=L("Création du code…","Getting your code…");
    const start=Date.now();
    try{
      const r=await fetch("/api/microsoft365/link",{method:"POST",headers:{"X-Bird-Office":"1"},
        cache:"no-store",redirect:"error",signal:task.signal});
      if(!modal.open)return;
      if(r.status===401){
        status.textContent=L("Connectez-vous pour obtenir le code.","Sign in to get your code.");
        return action(t("account.side.join"),()=>{
          modal.close();
          openPanel(()=>openOffice(true));
        });
      }
      if(!r.ok)throw Error();
      const {code,expires_in:ttl}=await r.json();
      if(typeof code!=="string"||!/^bo1_[\w-]{1,464}\.[\w-]{43}$/.test(code)||
        !Number.isInteger(ttl)||ttl<1||ttl>900)throw Error();
      if(!modal.open)return;
      const field=h("textarea",{rows:6,readonly:true,autocomplete:"off",spellcheck:"false",
        "aria-labelledby":"oi-title",onclick:()=>field.select()});
      const end=start+ttl*1000;
      const expire=()=>{
        clearTimeout(timer);
        field.value="";
        field.remove();
        status.textContent=L("Code expiré.","Code expired.");
        action(L("Nouveau code","New code"),load);
      };
      const timer=setTimeout(expire,end-Date.now());
      task.signal.onabort=()=>{clearTimeout(timer);field.value=""};
      field.value=code;
      status.before(field);
      status.textContent=L("Code privé · Valable ","Private code · Valid for ")+Math.ceil(ttl/60)+" min";
      action(t("act.copy"),async()=>{
        if(Date.now()>=end)return expire();
        try{
          await navigator.clipboard.writeText(code);
          if(field.isConnected)status.textContent=t("code.copied")+L(" Collez-le dans Office."," Paste it in Office.");
        }catch{
          if(!field.isConnected)return;
          field.focus();
          field.select();
          status.textContent=L("Copiez le code sélectionné.","Copy the selected code.");
        }
      },"copy");
    }catch{
      if(!modal.open)return;
      status.textContent=L("Code indisponible.","Code unavailable.");
      action(t("turn.retry"),load);
    }
  }
  load();
}
