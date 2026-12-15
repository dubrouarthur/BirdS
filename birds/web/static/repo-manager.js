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
  const title=l("Mes dépôts Bird","My Bird repositories");
  const hint=l("Rechercher par nom ou branche","Search by name or branch");
  const search=h("input",{type:"search",placeholder:hint,"aria-label":hint,autocomplete:"off"});
  const body=row("body"), usage=row("progress");
  const live=h("p",{class:"rm-live",role:"status"});
  const xbtn=(ic,text,fn)=>button("btn-quiet btn-icon rm-tool",ic,text,fn);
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
  const focusTarget=matchMedia("(pointer:fine)").matches?search:refresh;
  let items=[], busy=false, totals={}, pending;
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
    totals=data.usage||{};
    pending=data.pending;
    showUsage();
    for(const r of items) {
      const t=fromState(r);
      if(t) entries.set(t.id,t);
    }
    draw();
    status(note);
    return focusTarget;
  }
  function showUsage(){
    const {count=items.length,max_count,bytes,max_bytes}=totals;
    const used=[
      (max_count?count+" / "+max_count:count)+" "+(count===1?l("dépôt","repository"):l("dépôts","repositories")),
      Number.isFinite(bytes)?fmtBytes(bytes)+(max_bytes?" / "+fmtBytes(max_bytes):""):"",
      pending?pending+l(" en préparation"," in progress"):""
    ].filter(Boolean).join(" · ");
    usage.replaceChildren(used);
    if(max_bytes) usage.append(h("progress",{max:max_bytes,value:bytes,"aria-label":l("Stockage utilisé","Storage used")}));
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
    const project=r.project;
    const name=entry?.name || r.name || l("Ancien dépôt ","Legacy repository ")+(r.code||"");
    const action=(ic,text,fn,cls="btn-quiet")=>button(cls,ic,text,fn);
    const chosen=r.project && state.conv?.repo?.id===r.project;
    const details=[
      items.some(i=>i!==r && i.name===r.name)?r.code:null,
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
    const wait=()=>status(l("Attendez la fin de la réponse.","Wait for the reply to finish."),true);
    const del=l("Supprimer","Delete");
    const remove=button("btn-quiet rm-danger","trash",del,()=>r.name?confirmDelete(r):identify(true),
      {"aria-label":del+" "+name,"aria-haspopup":"dialog"});
    const identify=ask=>run(l("Identification…","Identifying…"),async()=>{
      const found=await request("identify",{ref:r.ref});
      if (!found?.name || !found.ref) throw Error();
      return ask?confirmDelete(found):replace(found);
    });
    if (!r.name) {
      summary.append(action("",l("Identifier","Identify"),()=>identify(false),"btn-outline rm-open"),remove);
      return box;
    }
    if (!entry) box.append(h("small",{text:l("Export disponible. Pour modifier ce dépôt, rouvrez la conversation d’origine.",
      "Export available. To edit this repository, reopen the original chat.")}));
    const withChat=()=>run(l("Ouverture…","Opening…"),async()=>{
      if (state.busy) return wait();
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
      const open=button("btn-outline rm-open","",label,()=>{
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
        action("download","Git bundle",()=>exportAs("bundle"))));
      extra.scrollIntoView({block:"nearest"});
    });
    more.setAttribute("aria-expanded","false");
    summary.append(more,remove);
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
    function confirmDelete(repo){
      if (chosen && state.busy) return wait();
      status();
      const cancel=action("",l("Annuler","Cancel"),()=>ask.close(),"btn-outline");
      cancel.autofocus=true;
      const erase=action("",del,()=>{
        ask.close();
        run(l("Suppression…","Deleting…"),async()=>{
          if (chosen && state.busy) return wait();
          const result=await request("delete",{ref:repo.ref,confirm:true});
          if(result.ok!==true) throw Error();
          items=items.filter(i=>i!==r);
          if(totals.count) totals.count--;
          if(Number.isFinite(totals.bytes)) totals.bytes=Math.max(0,totals.bytes-(r.bytes||0));
          showUsage();
          draw();
          if(project) { entries.delete(project); change(project,null); }
          status(result.archive_removed===false?
            l("Dépôt retiré du compte. Effacement de l’archive non confirmé.","Repository removed from the account. Archive deletion is unconfirmed."):
            l("Dépôt supprimé.","Repository deleted."),result.archive_removed===false);
          return focusTarget;
        });
      },"btn-danger-solid");
      const ask=h("dialog",{class:"modal rm-check",role:"alertdialog","aria-labelledby":"rm-what","aria-describedby":"rm-why"},
        h("h2",{id:"rm-what",text:l("Supprimer « "+repo.name+" » ?","Delete “"+repo.name+"”?")}),
        h("div",{id:"rm-why"},row("meta",details),
          h("p",{text:l("Les fichiers et l’historique Git seront définitivement supprimés de Bird.",
            "Files and Git history will be permanently deleted from Bird.")}),
          repo.source?.kind==="github" && l("Le dépôt GitHub restera intact.","The GitHub repository will be unchanged.")),
        row("actions",erase,cancel));
      ask.onclose=()=>{ ask.remove(); if(!busy && active()) remove.focus(); };
      dlg.append(ask);
      ask.showModal();
      cancel.focus();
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
