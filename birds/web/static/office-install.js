import {installers} from "./office-steps.js";
import {button, h, icon, state} from "./core.js";
import {sheet} from "./lazy.js";

export async function openOffice(){
  await sheet("office-install.css");
  if (document.querySelector("dialog[open]")) return;
  const L=(fr,en)=>state.prefs.lang==="en"?en:fr;
  const link=(text,href)=>h("a",{href,target:"_blank",rel:"noopener noreferrer",text});
  const modal=h("dialog",{id:"office-install","aria-labelledby":"oi-title"});
  const close=button("btn-quiet btn-icon","cross",L("Fermer","Close"),()=>modal.close());
  modal.onclose=()=>{
    modal.remove();
    const nav=document.getElementById("nav-office");
    (nav.getClientRects().length && getComputedStyle(nav).visibility!=="hidden"?nav:document.getElementById("btn-menu"))?.focus();
  };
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
  const pair=button("btn-outline btn-small","copy",L("Copier un code de connexion","Copy sign-in code"),async()=>{
    pair.disabled=true;
    try {
      const r=await fetch("/api/microsoft365/link",{method:"POST",headers:{"X-Bird-Office":"1"},cache:"no-store",redirect:"error"});
      if(r.status===401){
        status.textContent=L("Connectez-vous à Bird dans le chat, puis revenez ici.","Sign in to Bird in chat, then return here.");
        return;
      }
      if(!r.ok) throw Error();
      const {code}=await r.json();
      if(!/^bo1_[\w.-]{32,508}$/.test(code)||!modal.open) throw Error();
      await navigator.clipboard.writeText(code);
      status.textContent=L("Code copié. Collez-le dans le volet Bird d’Office.","Code copied. Paste it in the Bird pane in Office.");
    } catch {status.textContent=L("Copie impossible. Vérifiez vos autorisations.","Could not copy. Check your permissions.")}
    finally {restore(pair)}
  });
  const copy=button("btn-outline btn-small","copy",L("Copier le lien du complément","Copy add-in link"),async()=>{
    const url="https://www.askbird.io"+manifest;
    try {await navigator.clipboard.writeText(url); status.textContent=L("Lien copié.","Link copied.")}
    catch {status.textContent=url}
  });
  const unavailable=state.health?.models_off===true ||
    state.health?.models?.length>0 && !state.health.models.some(m=>m.available);
  const setup=installers({L,modal,status,restore,download,link});
  modal.append(
    h("header",{},h("span",{class:"oi-mark"},icon("make_document")),
      h("span",{text:L("Complément Bird · Pilote","Bird add-in · Pilot")}),close),
    h("h2",{id:"oi-title",text:L("Installer dans Microsoft 365","Install in Microsoft 365")}),
    h("p",{text:L("Choisissez où vous utilisez Office.",
      "Choose where you use Office.")}),
    h("div",{class:"oi-apps"},[["Word","make_document"],["Excel","make_sheet"],["PowerPoint","make_slides"]]
      .map(([text,name])=>h("span",{},icon(name),text))),
    ...setup,status,
    h("details",{},h("summary",{text:L("Se connecter à Bird dans Office","Sign in to Bird in Office")}),
      h("p",{},L("Si Office vous le demande, ce code autorise les suggestions avec votre compte pendant 15 minutes. Gardez-le privé.",
        "If prompted by Office, use this private code to allow suggestions on your account for 15 minutes.")),pair),
    h("details",{},h("summary",{text:L("Mon organisation bloque l’installation","My organization blocks installation")}),
      h("p",{},L("Votre administrateur peut déployer le complément dans les ","Your admin can deploy the add-in through "),
        link(L("applications intégrées","Integrated apps"),"https://admin.microsoft.com/#/Settings/IntegratedApps"),L(" de Microsoft 365."," in Microsoft 365.")),copy),
    h("p",{class:"oi-privacy",text:L("Office demande l’accès en lecture et écriture. Bird reçoit vos messages récents et le texte sélectionné ou les cellules que vous joignez. Réécrire envoie le passage choisi.",
      "Office requests read and write access. Bird receives recent messages and the selected text or cells you attach. Rewrite sends the selected passage.")}),
    unavailable ? h("p",{class:"oi-off",text:L("Suggestions IA momentanément indisponibles. L’édition manuelle reste accessible.",
      "AI suggestions are temporarily unavailable. Manual editing is still available.")}) : "",
  );
  document.body.append(modal);
  modal.showModal();
}
