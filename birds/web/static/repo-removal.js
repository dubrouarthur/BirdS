import {button,h} from "./core.js";

// Operate on the exact signed revisions shown before confirmation. Never
// replace a stale ref or automatically retry an ambiguous request.
export function confirmRemoval({dlg,l,trigger,single,targets,pending,active,run,status,focusTarget,refreshList,erase}) {
  const n=targets.length;
  const name=single?.repo.name;
  const title=single?l("Supprimer « "+name+" » ?","Delete “"+name+"”?"):
    l("Supprimer tous les dépôts locaux ?","Delete all local repositories?");
  const label=single?l("Supprimer","Delete"):l("Tout supprimer","Delete all");
  const cancel=button("btn-outline","",l("Annuler","Cancel"),()=>ask.close(),{autofocus:true});
  const confirm=button("btn-danger-solid","",label,()=>{
    if(!active() || !ask.open) return;
    ask.close();
    run(l("Suppression…","Deleting…"),remove);
  },{disabled:!single});
  const check=h("input",{type:"checkbox",onchange:()=>{confirm.disabled=!check.checked;}});
  const ask=h("dialog",{class:"modal rm-check",role:"alertdialog","aria-labelledby":"rm-what","aria-describedby":"rm-why"},
    h("h2",{id:"rm-what",text:title}),
    h("div",{id:"rm-why"},
      single && h("div",{class:"rm-meta",text:single.details}),
      h("p",{text:l("Les fichiers et l’historique Git seront définitivement supprimés de Bird.",
        "Files and Git history will be permanently deleted from Bird.")}),
      single?single.repo.source?.kind==="github" && l("Le dépôt GitHub restera intact.","The GitHub repository will be unchanged."):
        h("p",{text:l("Vos conversations et les originaux sur GitHub seront conservés.",
          "Your chats and the original GitHub repositories will be kept.")}),
      !single && !!pending && h("p",{text:l("Les dépôts en préparation sont exclus.","Repositories being created are excluded.")})),
    !single && h("label",{class:"rm-ack"},check,l("Je confirme la suppression de toute la liste","I confirm deletion of the entire list")+" ("+n+")"),
    h("div",{class:"rm-actions"},confirm,cancel));
  ask.onclose=()=>{ask.remove();if(active() && !trigger.disabled) trigger.focus();};
  dlg.append(ask);
  ask.showModal();
  cancel.focus();

  async function remove(){
    let count=0, unconfirmed=0;
    for(const r of targets){
      if(!active()) return;
      if(!single) status(l("Suppression","Deleting")+" · "+(count+1)+" / "+n);
      try {
        const result=await erase(r);
        if(!result) return focusTarget;
        count++;
        if(result.archive_removed===false) unconfirmed++;
      } catch(e) {
        if(single || e.status===401 || e.status===412 || !active()) throw e;
        // Stop the batch at the first conflict or network error.
        break;
      }
    }
    const progress=l("Suppressions confirmées","Deletions confirmed")+" · "+count+" / "+n;
    const archive=l("Effacement de l’archive non confirmé.","Archive deletion is unconfirmed.");
    if(single) status(unconfirmed?l("Dépôt retiré du compte. ","Repository removed from the account. ")+archive:
      l("Dépôt supprimé.","Repository deleted."),!!unconfirmed);
    else {
      const note=progress+(unconfirmed?" · "+archive+" ("+unconfirmed+")":"");
      try { await refreshList(); }
      catch(e) {
        if(!active() || e.status===401 || e.status===412) throw e;
        status(note+" · "+l("Actualisez la liste.","Refresh the list."),true);
        return focusTarget;
      }
      status(note+(count<n?" · "+l("Suppression interrompue. Vérifiez la liste restante.",
        "Deletion interrupted. Review the remaining list."):""),count<n || !!unconfirmed);
    }
    return focusTarget;
  }
}
