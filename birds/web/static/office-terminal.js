import {button,h,icon} from "./core.js";
import {installCommand} from "./office-command.js";

// Keep the command visible on demand. The clipboard and the preview use exactly the same line.
export function terminal({key,L,status,steps,footer,step,home,zip,script}){
  const win=key==="windows", shell=win?"Windows PowerShell":"Terminal";
  const command=installCommand(key);
  const field=h("textarea",{readonly:true,spellcheck:false,rows:5,"aria-label":L("Commande pour ","Command for ")+shell});
  field.value=command;
  const inspect=h("details",{},h("summary",{text:L("Voir la commande","View command")}),
    h("p",{text:L("La commande vérifie l’empreinte SHA-256 avant de lancer le script.",
      "The command checks the SHA-256 hash before running the script.")}),field);
  const copy=button("btn-primary","copy",L("Copier la commande","Copy command"),async()=>{
    try{
      await navigator.clipboard.writeText(command);
      if(!copy.isConnected)return;
      status.textContent=L("Commande copiée. Collez-la dans "+shell+" et appuyez sur Entrée.",
        "Command copied. Paste into "+shell+" and press Return.");
      status.scrollIntoView({block:"nearest"});
    }catch{
      if(!copy.isConnected)return;
      inspect.open=true;
      field.focus();
      field.select();
      status.textContent=L("Copiez la ligne sélectionnée.","Copy the selected line.");
    }
  });
  steps.replaceChildren(
    step(L("Fermez Office","Quit Office"),win?
      L("Enregistrez vos documents et quittez les applications.",
        "Save your documents and quit the apps."):
      L("Ouvrez chaque application une fois, enregistrez puis quittez avec ⌘Q.",
        "Open each app once, save and quit with ⌘Q.")),
    step(L("Ouvrez ","Open ")+shell,L("Collez la commande, appuyez sur Entrée puis tapez 1.",
      "Paste the command, press Return, then enter 1.")),
    step(L("Relancez Office","Restart Office"),home));
  const manual=h("details",{},h("summary",{text:L("Installer avec le ZIP","Install from ZIP")}),
    h("p",{text:L("Décompressez l’archive, ouvrez "+script+" et choisissez 1.",
      "Extract the archive, open "+script+" and choose 1.")}),zip);
  const source=h("div",{class:"oi-command"},h("div",{},icon("terminal",17),
    h("code",{text:"www.askbird.io/office/"+(win?"windows.ps1":"mac")})),copy);
  footer.replaceChildren(source,h("small",{text:L("Script non signé, sans droits administrateur. Si votre poste le bloque, choisissez Web.",
    "Unsigned script. No admin rights needed. If blocked, choose Web.")}),inspect,manual);
}
