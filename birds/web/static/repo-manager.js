import {button, h, icon, fmtBytes, fmtDate, download, state, toast} from "./core.js";
import {sheet,load} from "./lazy.js";
import {fromState} from "./repo-picker-data.js";
import {ownerHeaders} from "./workspace.js";

export async function manage({headers,valid,configure,visible,choose,mine,change}) {
  await sheet("repo-manager.css",1000);
  if (!valid() || document.getElementById("repo-manager")) return;
  const lang=state.prefs.lang==="en"?"en":"fr";
  const l=(fr,en)=>lang==="fr"?fr:en;
  const row=(cls,...parts)=>h("div",{class:"rm-"+cls},parts);
  const title=l("Dépôts Git de Bird","Bird Git repositories");
  const hint=l("Rechercher par nom ou branche","Search by name or branch");
  const search=h("input",{type:"search",placeholder:hint,"aria-label":hint,autocomplete:"off"});
  const body=row("body"), usage=row("progress");
  const live=h("p",{class:"rm-live",role:"status"});
  const xbtn=(ic,text,fn)=>button("btn-quiet btn-icon",ic,text,fn);
  const refresh=xbtn("retry",l("Actualiser","Refresh"),reload);
  const dlg=h("dialog",{class:"modal rm",id:"repo-manager","aria-labelledby":"rm-heading"},
    row("top",row("head",h("h2",{id:"rm-heading",text:title}),refresh,
      xbtn("cross",l("Fermer","Close"),()=>dlg.close())),usage,row("query",icon("search"),search)),
    live,body);
  const active=()=>dlg.open && valid();
  const controller=new AbortController();
  const signal=controller.signal;
  const stop=()=>dlg.close();
  document.addEventListener("bird:account",e=>{ if(e.detail) stop(); },{signal});
  window.addEventListener("hashchange",stop,{signal});
  dlg.onclose=()=>{ controller.abort(); dlg.remove(); };
  document.body.append(dlg);
  dlg.showModal();
  if (matchMedia("(pointer:fine)").matches) search.focus();
  let items=[], busy=false;
  const entries=new Map(mine().map(r=>[r.id,r]));
  async function request(op,payload,raw=false) {
    if (!active()) throw Error();
    const hd=new Headers(headers());
    for (const k of ["X-Bird-Token","X-Bird-Endpoint","X-Bird-Model"]) hd.delete(k);
    hd.set("Content-Type","application/json");
    for (const [k,v] of Object.entries(ownerHeaders())) hd.set(k,v);
    const res=await fetch("/api/code/project/"+op,{method:"POST",headers:hd,body:JSON.stringify({lang,...payload}),
      signal:AbortSignal.any([signal,AbortSignal.timeout(25000)]),cache:"no-store",redirect:"error"});
    if (!res.ok) throw Object.assign(Error(),{status:res.status});
    const result=raw?await res.blob():await res.json();
    if (!active()) throw Error();
    return raw?{res,result}:result;
  }
  function status(text="",error=false) {
    live.textContent=text;
    live.classList.toggle("error",error);
  }
  async function run(label,fn) {
    if (busy || !active()) return;
    busy=body.inert=refresh.disabled=search.readOnly=true;
    status(label);
    let focus;
    try {
      focus=await fn();
    } catch (e) {
      if (!active()) return;
      if (e.status===412 || e.status===401) {
        body.replaceChildren();
        items=[];
        usage.replaceChildren();
        status(l("Reconnectez-vous au compte.","Sign in again."),true);
      } else status([404,409].includes(e.status)?
        l("Le dépôt a changé ou n’existe plus. Actualisez la liste.","The repository has changed or was removed. Refresh the list."):
        l("Action non confirmée. Actualisez la liste avant de réessayer.","Action not confirmed. Refresh the list before trying again."),true);
      focus=refresh;
    } finally {
      busy=body.inert=refresh.disabled=search.readOnly=false;
      if (active()) focus?.focus();
    }
  }
  async function refreshList(note="") {
    const data=await request("list",{projects:[...entries.keys()].slice(0,100)});
    if (!Array.isArray(data.projects)) throw Error();
    items=data.projects;
    const {count=items.length,max_count,bytes,max_bytes}=data.usage||{};
    const used=[
      (max_count?count+" / "+max_count:count)+" "+(count===1?l("dépôt","repository"):l("dépôts","repositories")),
      Number.isFinite(bytes)?fmtBytes(bytes)+(max_bytes?" / "+fmtBytes(max_bytes):""):"",
      data.pending?data.pending+l(" en préparation"," in progress"):""
    ].filter(Boolean).join(" · ");
    usage.replaceChildren(used);
    if(max_bytes) usage.append(h("progress",{max:max_bytes,value:bytes,"aria-label":l("Stockage utilisé","Storage used")}));
    for(const r of items) {
      const t=fromState(r);
      if(t) entries.set(t.id,t);
    }
    draw();
    status(note);
    return search;
  }
  function reload() {return run(l("Chargement…","Loading…"),()=>refreshList());}
  const normalize=s=>s.normalize("NFD").replace(/\p{M}/gu,"").toLowerCase();
  function draw() {
    const q=normalize(search.value.trim());
    const list=items.filter(r=>!q || normalize([r.name,r.code,r.source?.full_name,r.branch].join(" ")).includes(q));
    body.replaceChildren(...list.map(card));
    if(!list.length) body.append(row("empty",q?l("Aucun résultat.","No matches."):
      l("Vos dépôts de code apparaîtront ici dès leur création.","Your code repositories will appear here once created.")));
  }
  search.oninput=()=>{ status(); draw(); };
  function card(r) {
    const entry=r.name && fromState(r);
    const project=entry?.id;
    const name=entry?.name || r.name || l("Ancien dépôt ","Legacy repository ")+(r.code||"");
    const action=(ic,text,fn,cls="btn-quiet")=>button(cls,ic,text,fn);
    const chosen=r.project && state.conv?.repo?.id===r.project;
    const details=[
      r.source?.full_name, r.branch, Number.isInteger(r.files_count)?r.files_count+" "+
        (r.files_count===1?l("fichier","file"):l("fichiers","files")):"",
      Number.isFinite(r.bytes)?fmtBytes(r.bytes):"",r.updated?fmtDate(r.updated):""
    ].filter(Boolean).join(" · ");
    const box=row("card");
    const summary=row("line",h("div",{},
      row("title",icon("branch"),h("b",{text:name})),
      row("meta",chosen?h("strong",{class:"rm-active",text:l("Sélectionné · ","Selected · ")}):null,details)));
    const extra=row("extra");
    box.append(summary,extra);
    const changeView=(...parts)=>extra.replaceChildren(...parts);
    const replace=updated=>{
      if(!updated?.ref) throw Error();
      items[items.indexOf(r)]=updated;
      const next=card(updated);
      box.replaceWith(next);
      status();
      return next.querySelector("button");
    };
    if (!r.name) {
      summary.append(action("",l("Identifier","Identify"),()=>run(l("Identification…","Identifying…"),
        async()=>replace(await request("identify",{ref:r.ref}))),"btn-outline"));
      return box;
    }
    if (!entry) box.append(h("small",{text:l("Export disponible. Pour modifier ce dépôt, rouvrez la conversation d’origine.",
      "Export available. To edit this repository, reopen the original chat.")}));
    const withChat=()=>run(l("Ouverture…","Opening…"),async()=>{
      if (state.busy) return status(l("Attendez la fin de la réponse.","Wait for the reply to finish."),true);
      const st=await request("state",{project});
      const repo=fromState(st);
      if(repo?.id!==project) throw Error();
      if (visible) {
        dlg.close();
        configure(repo);
      } else {
        const {canvas}=await load();
        if (!active()) return;
        const opened=await canvas.openRepo(st,active);
        if (!active()) return;
        dlg.close();
        choose(repo);
        if(opened===false) toast(l("Dépôt sélectionné. Aucun fichier texte à afficher dans le canevas.",
          "Repository selected. No text files available for the canvas."));
      }
    });
    if(entry && (!visible || configure)) {
      const label=visible?l("Configurer","Configure"):l("Ouvrir","Open");
      const open=button("btn-outline","",label,()=>{
        if(visible || !state.conv?.repo || chosen || !state.conv.turns?.length) return withChat();
        const back=action("",l("Annuler","Cancel"),()=>{changeView();open.focus();});
        changeView(row("actions",h("p",{text:l("Utiliser ce dépôt pour la suite de cette conversation ?",
          "Use this repository for the rest of this chat?")}),back,action("",l("Ouvrir et utiliser","Open and use"),withChat,"btn-primary")));
        back.focus();
      },{"aria-label":label+" "+name});
      summary.append(open);
    }
    const more=xbtn("more",l("Actions pour ","Actions for ")+name,()=>{
      status();
      if(extra.childNodes.length) return collapse();
      more.setAttribute("aria-expanded","true");
      changeView(row("actions",entry && action("edit",l("Renommer","Rename"),rename),
        action("download","ZIP",()=>exportAs("zip")),
        action("download","Git bundle",()=>exportAs("bundle")),
        action("trash",l("Supprimer","Delete"),confirmDelete,"btn-quiet rm-danger")));
      extra.scrollIntoView({block:"nearest"});
    });
    more.setAttribute("aria-expanded","false");
    summary.append(more);
    function collapse(){
      more.setAttribute("aria-expanded","false");
      changeView();
      more.focus();
    }
    const cancel=()=>action("",l("Annuler","Cancel"),collapse);
    function rename() {
      const label=l("Nom du dépôt","Repository name");
      const input=h("input",{maxlength:80,required:true,value:name,autocomplete:"off","aria-label":label});
      changeView(h("form",{class:"rm-actions",onsubmit:e=>{
        e.preventDefault();
        if (!input.value.trim() || /[<>]/.test(input.value)) {
          status(l("Saisissez un nom sans chevrons.","Enter a name without angle brackets."),true);
          return input.focus();
        }
        run(l("Enregistrement…","Saving…"),async()=>{
          const p=fromState(await request("rename",{project,name:input.value.trim()}));
          if (p?.id!==project) throw Error();
          entries.set(project,p);
          change(project,p);
          search.value="";
          return refreshList(l("Dépôt renommé.","Repository renamed."));
        });
      }},input,cancel(),button("btn-primary","",l("Enregistrer","Save"),null,{type:"submit"})));
      input.select();
      input.focus();
    }
    function confirmDelete(){
      status();
      const back=cancel();
      changeView(row("actions",h("p",{text:l("Supprimer « "+name+" » et tout son historique Git dans Bird ? Cette action est définitive.",
        "Delete “"+name+"” and its Git history in Bird? This cannot be undone.")}),back,
        action("",l("Confirmer la suppression","Confirm deletion"),()=>run(l("Suppression…","Deleting…"),async()=>{
          const result=await request("delete",{ref:r.ref,confirm:true});
          if(result.ok!==true) throw Error();
          if(project) { entries.delete(project); change(project,null); }
          return refreshList(result.archive_removed===false?
            l("Dépôt retiré du compte. Effacement de l’archive non confirmé.","Repository removed from the account. Archive deletion is unconfirmed."):
            l("Dépôt supprimé.","Repository deleted."));
        }),"btn-danger-solid")));
      back.focus();
      extra.scrollIntoView({block:"nearest"});
    }
    function exportAs(format) {
      run(l("Préparation…","Preparing…"),async()=>{
        const {res,result}=project?await request("export",{project,format},true):
          await request("export_by_ref",{ref:r.ref,format},true);
        if(!result.size || !/^application\/(zip|x-git-bundle)/.test(result.type)) throw Error();
        const file=res.headers.get("Content-Disposition")?.match(/filename="([\w.-]+)"/)?.[1];
        download(file || "bird."+format,result.type,result);
        const n=Number(res.headers.get("X-Bird-Skipped"));
        status(n?l("Fichiers ignorés","Files skipped")+" · "+n:l("Téléchargement lancé.","Download started."),!!n);
        return more;
      });
    }
    return box;
  }
  await reload();
}
