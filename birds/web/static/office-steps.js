import {button,h} from "./core.js";

export function installers({L,modal,status,restore,download,link}) {
  const platform=navigator.userAgentData?.platform || navigator.platform;
  const mobile=/Android|iPhone|iPad/.test(navigator.userAgent) || /^Mac/.test(platform) && navigator.maxTouchPoints>1;
  const selected=mobile?"web":/^Win/.test(platform)?"windows":/^Mac/.test(platform)?"mac":"web";
  const choices=h("div",{class:"oi-switch",role:"group","aria-label":L("Votre version d’Office","Your version of Office")});
  const steps=h("ol"),footer=h("footer");
  const step=(title,text)=>h("li",{},h("strong",{text:title}),h("p",{text}));
  const home=L("Accueil → Ouvrir Bird. Si le bouton manque, vérifiez Compléments → Mes compléments et choisissez Bird.",
    "Home → Open Bird. If the button is missing, check Add-ins → My Add-ins and select Bird.");
  function choose(key){
    for(const b of choices.children)b.setAttribute("aria-pressed",String(b.dataset.os===key));
    status.textContent="";
    if(key==="web"){
      steps.replaceChildren(
        step(L("Téléchargez le manifeste","Download the manifest"),L("Gardez le fichier XML pour l’étape suivante.","Keep the XML for the next step.")),
        step(L("Dans Office sur le web, sur ordinateur","In Office on the web, on a computer"),
          L("Ouvrez un document. Dans Accueil → Compléments, cherchez « Charger mon complément » sous Autres paramètres ou Mes compléments. Sélectionnez le XML.",
            "Open a document. In Home → Add-ins, look for Upload My Add-in under More Settings or My Add-ins. Select the XML.")),
        step(L("Ouvrez le volet","Open the pane"),home));
      footer.replaceChildren(download,link(L("Guide Microsoft","Microsoft guide"),
        "https://learn.microsoft.com/"+L("fr-fr","en-us")+"/office/dev/add-ins/testing/sideload-office-add-ins-for-testing"));
      return;
    }
    const win=key==="windows",os=win?"Windows":"Mac",name="Bird-"+os;
    const script=name+(win?".cmd":".command");
    steps.replaceChildren(
      step(L("Quittez les applications Office","Quit the Office apps"),
        L("Enregistrez vos documents, puis fermez Word, Excel et PowerPoint.","Save your documents, then quit Word, Excel and PowerPoint.")),
      step(L("Décompressez le ZIP","Extract the ZIP"),
        L("Ouvrez "+script+" puis choisissez 1 pour installer Bird sur votre compte local. L’option 2 vérifie l’installation et la 3 la retire.",
          "Open "+script+" and choose 1 to install Bird for your local account. Choose 2 to check the installation or 3 to remove it.")),
      step(L("Relancez Office","Restart Office"),home));
    const label=L("Télécharger pour ","Download for ")+os;
    const zip=button("btn-primary","download",label,async()=>{
      zip.disabled=true;
      try{
        const r=await fetch("/microsoft365/"+key+".zip",{redirect:"error",cache:"no-store"});
        if(!r.ok||r.headers.get("content-type")!=="application/zip")throw Error();
        const file=await r.blob();
        if(file.size<100 || file.size>250000 || await file.slice(0,4).text()!=="PK\x03\x04")throw Error();
        if(!modal.open||!zip.isConnected)return;
        const href=URL.createObjectURL(file),a=h("a",{href,download:name+".zip"});
        modal.append(a);a.click();a.remove();
        setTimeout(()=>URL.revokeObjectURL(href),30000);
        status.textContent=L("ZIP téléchargé. Ouvrez le dossier extrait, puis ","ZIP downloaded. Open the extracted folder, then ")+script+".";
      }catch{if(zip.isConnected)status.textContent=L("Téléchargement impossible. Réessayez ou choisissez Web.",
        "Could not download. Try again or choose Web.")}
      finally{if(zip.isConnected)restore(zip)}
    });
    footer.replaceChildren(zip,h("small",{text:L("Pilote local non signé. Si les scripts sont bloqués, choisissez Web ou contactez votre administrateur.",
      "Unsigned local pilot. If scripts are blocked, use Web or contact your administrator.")}));
  }
  for(const [key,name] of [["windows","Windows"],["mac","Mac"],["web","Web"]])
    choices.append(button("btn-quiet btn-small",null,name,()=>choose(key),{"data-os":key}));
  choose(selected);
  return [choices,steps,footer];
}
