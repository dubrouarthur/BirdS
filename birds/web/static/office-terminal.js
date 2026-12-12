import {button,h} from "./core.js";
import {installCommand} from "./office-command.js";

// Keep the command visible on demand. The clipboard and the preview use exactly the same line.
export function terminal({key,L,status,steps,footer,step,home,zip,script}){
  const win=key==="windows", shell=win?"Windows PowerShell":"Terminal";
  const command=installCommand(key);
  const field=h("textarea",{readonly:true,spellcheck:false,rows:5,"aria-label":L("Commande pour ","Command for ")+shell});
  field.value=command;
  const inspect=h("details",{},h("summary",{text:L("Voir la commande","View command")}),
    h("p",{text:L("Elle télécharge le ZIP de www.askbird.io, vérifie les empreintes SHA-256 et ouvre le menu du pilote.",
      "Downloads the ZIP from www.askbird.io, verifies SHA-256 hashes and opens the pilot menu.")}),field);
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
      L("Enregistrez vos documents, puis quittez Word, Excel et PowerPoint.",
        "Save your documents, then quit Word, Excel and PowerPoint."):
      L("Ouvrez chaque application au moins une fois. Enregistrez vos documents et quittez avec ⌘Q.",
        "Open each app at least once. Save your documents and quit with ⌘Q.")),
    step(L("Ouvrez ","Open ")+shell,L("Collez la commande, appuyez sur Entrée puis choisissez 1 pour installer Bird.",
      "Paste the command, press Return, then choose 1 to install Bird.")),
    step(L("Relancez Office","Restart Office"),home));
  const manual=h("details",{},h("summary",{text:L("Installer avec le ZIP","Install from ZIP")}),
    h("p",{text:L("Décompressez l’archive, ouvrez "+script+" et choisissez 1.",
      "Extract the archive, open "+script+" and choose 1.")}),zip);
  footer.replaceChildren(copy,h("small",{text:L("Pilote non signé, sans droits administrateur. Si votre poste le bloque, utilisez Web ou contactez votre administrateur.",
    "Unsigned pilot. No admin rights needed. If blocked, use Web or contact your administrator.")}),
    inspect,manual);
}
