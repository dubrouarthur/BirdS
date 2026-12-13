// A conversation belongs to one open task pane. No workbook or chat data goes into web storage.
import {captureRange,verifyRange} from "./excel-context.js";
import {renderReply} from "./chat-reply.js";
import {budgetTable,previewActions,rateDecimals,sumExcel} from "./action-preview.js";

const glyphs={
  add:"M12 5v14M5 12h14",send:"M12 19V5m-6 6 6-6 6 6",stop:"M6 6h12v12H6z",
  table:"M3 5h18v14H3zM3 10h18M10 10v9",range:"M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5M9 9h6v6H9z",
  trend:"M3 18l6-7 4 3 8-9m-6 0h6v6",sum:"M18 5H6l7 7-7 7h12",
  close:"m6 6 12 12M6 18 18 6", arrow:"M6 18 18 6M7 6h11v11",
  clock:"M3 11a9 9 0 1 1 2.4 7.1M3 5v6h6M12 7v5l3 2",
  talk:"M5 4h14q2 0 2 2v10q0 2-2 2H9l-5 3V6q0-2 1-2Z",
  pen:"M14 5l5 5M3 21l5-1L21 7l-4-4L4 16z",
  text:"M4 7V4h16v3M12 5v15M9 20h6",slide:"M2 4h20v13H2zM12 17v4M7 21h10",
};
function node(tag,cls,text){
  const el=document.createElement(tag);
  if(cls)el.className=cls;
  if(text)el.textContent=text;
  return el;
}
function icon(name){
  const ns="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  path.setAttribute("d",glyphs[name]);svg.append(path);return svg;
}
function control(el,name,label){
  el.replaceChildren(icon(name));el.title=label;el.setAttribute("aria-label",label);return el;
}

// Use the very geometry the adapter will write. Native fonts and autofit
// still depend on the Office host, so the complete copy stays available.
function slideSample({w,h},slide){
  const frame=node("div","ec-slide");
  frame.setAttribute("aria-hidden","true");
  frame.style.aspectRatio=w+" / "+h;
  frame.style.backgroundColor=slide.background;
  for(const part of slide.parts){
    const shape=node("span","",part.text);
    const {left,top,width,height}=part.rect;
    Object.assign(shape.style,{left:left/w*100+"%",top:top/h*100+"%",width:width/w*100+"%",height:height/h*100+"%"});
    if(part.kind){
      shape.style.backgroundColor=part.color;
      if(part.kind==="Parallelogram")shape.style.clipPath="polygon(20% 0,100% 0,80% 100%,0 100%)";
    }else{
      shape.style.color=part.color;
      shape.style.fontSize=part.size/w*100+"cqw";
      shape.style.fontWeight=part.bold?"700":"400";
      shape.style.textAlign=part.alignment.toLowerCase();
      shape.style.justifyContent=({Top:"start",Middle:"center",Bottom:"end"})[part.vertical];
    }
    frame.append(shape);
  }
  return frame;
}

// One draft at a time. Nothing in this dialog is sent to the agent.
function editProposal(action,cell,tr,commit){
  const dialog=node("dialog","ec-edit");
  const title=node("h2","",tr("Modifier l’aperçu","Edit preview"));
  title.id="ec-edit-title";
  dialog.setAttribute("aria-labelledby",title.id);
  dialog.append(title);
  const fields=[];
  function field(label,initial,options){
    const input=node(options?"select":"textarea");
    if(options)for(const [value,text] of Object.entries(options))input.add(new Option(text,value));
    else input.rows=initial.length>80?5:2;
    input.autocomplete="off";
    input.dir="auto";
    input.value=initial;
    const group=node("label","",label);
    group.append(input);
    dialog.append(group);
    fields.push(input);
    return input;
  }
  let update;
  if(cell){
    const [row,column]=cell;
    const original=action.rows[row][column];
    const numeric=typeof original==="number";
    const label=tr("Ligne ","Row ")+(row+1)+tr(" · Colonne "," · Column ")+(column+1);
    const edit=field(label,String(original));
    if(numeric)edit.inputMode="decimal";
    update=()=>{
      const rows=action.rows.map(r=>r.slice());
      let value=edit.value;
      if(numeric){
        const decimal=value.trim().replace(",",".");
        if(!/^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(decimal) ||
           !Number.isFinite(Number(decimal)) || (Number(decimal)===0 && /[1-9]/.test(decimal.split(/[eE]/)[0])))
          throw new Error("number");
        value=Number(decimal);
      }
      rows[row][column]=value;
      return {...action,rows};
    };
  }else{
    const slide=action.op==="add_slide";
    const styles=slide?
      {cover:tr("Couverture","Cover"),content:tr("Contenu","Content"),highlight:tr("Mise en avant","Highlight")}:
      action.op==="append_text"?
      {title:tr("Titre","Title"),heading1:tr("Titre 1","Heading 1"),heading2:tr("Titre 2","Heading 2"),body:tr("Corps de texte","Body")}:
      {heading:tr("Titre","Heading"),body:tr("Corps de texte","Body"),caption:tr("Légende","Caption")};
    const heading=slide?field(tr("Titre","Title"),action.title):null;
    const text=field(tr("Texte","Text"),slide?action.body:action.text);
    const style=field(slide?tr("Disposition","Layout"):tr("Style","Style"),action.style,styles);
    update=()=>({...action,style:style.value,...(slide?{title:heading.value,body:text.value}:{text:text.value})});
  }
  dialog.append(node("p","note",tr("Seul l’aperçu change. Vos retouches restent ici.",
    "Only the preview changes. Your edits stay here.")));
  const cancel=node("button","",tr("Annuler","Cancel")),save=node("button","primary",tr("Actualiser","Update"));
  const buttons=node("div","row"),warning=node("p","ec-edit-error");
  warning.setAttribute("role","alert");
  buttons.append(cancel,save);dialog.append(warning,buttons);
  dialog.oninput=()=>{warning.textContent=""};
  cancel.onclick=()=>dialog.close();
  save.onclick=()=>{
    try {commit(update());dialog.close()}
    catch(e){
      warning.textContent=fields.some(f=>!f.value.trim())?tr("Renseignez le champ vide.","Fill in the empty field."):
        e.message==="number"?tr("Saisissez un nombre.","Enter a number."):
        cell?tr("Vérifiez la valeur. Les formules ne sont pas acceptées.","Check the value. Formulas are not supported."):
        tr("Vérifiez la longueur du texte et retirez les sauts de ligne.","Check the text length and remove line breaks.");
      fields.find(field=>!field.value.trim() || field.value.includes("\n"))?.focus();
    }
  };
  dialog.onclose=()=>dialog.remove();
  document.body.append(dialog);dialog.showModal();
  fields[0].focus();fields[0].select();
}

// Compact the exact native budget sequence only. Every underlying operation
// remains available in the preview, including its target and unrounded values.
function budgetPreview(actions,tr){
  const table=budgetTable(actions);
  if(!table)return null;
  const [sheet,,,sum]=actions;
  const card=node("div","ec-budget");
  card.append(node("strong","",tr("Nouvelle feuille · ","New worksheet · ")+sheet.name));
  const wrap=node("div","ec-table"),grid=node("table");
  wrap.tabIndex=0;
  const currency={style:"currency",currency:"EUR"};
  const euros=new Intl.NumberFormat(document.documentElement.lang,currency);
  const rates=new Intl.NumberFormat(document.documentElement.lang,{...currency,maximumFractionDigits:20});
  const tiny=new Intl.NumberFormat(document.documentElement.lang,{...currency,notation:"scientific",maximumSignificantDigits:17});
  const rows=table.rows.slice(1);
  const value=sumExcel(rows.map(row=>row[1]));
  if(!Number.isFinite(value))return null;
  let precise=false;
  for(const [i,[category,amount]] of [...table.rows,["Total",value]].entries()){
    const tag=i?"td":"th";
    const tr=grid.insertRow();
    let text=amount;
    if(i===table.rows.length)text=euros.format(Math.abs(amount)<.005?0:amount);
    else if(i){
      text=(rateDecimals(amount)===null?tiny:rates).format(amount);
      if(text!==euros.format(amount))precise=true;
    }
    tr.append(node(tag,"",category),node(tag,"",text));
  }
  wrap.append(grid);
  const note=precise?tr("Somme avant arrondi · ","Sum before rounding · "):tr("Total automatique en ","Automatic total in ");
  card.append(wrap,node("p","note",note+sum.address+" · "+sum.source));
  return card;
}

// History has a 2,000 UTF-16 unit limit per message. A partial list of actions
// can make a follow-up silently drop the last rows or reapply an earlier edit.
function proposalHistory(label,message,actions,tr){
  const prefix=label+" "+message;
  let context="\n"+JSON.stringify(actions);
  if(prefix.length+context.length<=2000)return prefix+context;
  const table=budgetTable(actions);
  if(table){
    const [headers,...rows]=table.rows;
    context="\n"+JSON.stringify([{op:"create_budget",name:actions[0].name,headers,rows}]);
    if(prefix.length+context.length<=2000)return prefix+context;
  }
  if(label.length+context.length<=2000)return label+context;
  const note=tr("Détails omis. Demander la sélection si nécessaire, sans inventer de valeurs.",
    "Details omitted. Ask for the selection if needed, never infer missing values.");
  return (prefix.length+1+note.length<=2000?prefix:label)+"\n"+note;
}

export function officeChat({$,tr,app,host,hint,capture,check,reset}){
  document.body.classList.add("office-chat","in-"+app);
  const excel=app==="excel";
  const section=$("actions"), goal=$("goal"), preview=$("preview");
  const welcome=node("div","ec-start"), cards=node("div","ec-cards");
  const feed=node("div","ec-feed"), log=node("div","ec-log");
  log.setAttribute("role","log");
  log.setAttribute("aria-label",tr("Conversation avec Bird","Conversation with Bird"));
  const newChat=control(node("button","ec-new"),"add",tr("Nouvelle discussion","New chat"));
  const jump=control(node("button","ec-jump"),"clock",tr("Retrouver un message","Find a message"));
  const timeline=node("div","ec-history");
  timeline.hidden=true;
  timeline.id="ec-history";
  jump.setAttribute("aria-controls",timeline.id);
  document.querySelector("header").append($("modes"),jump,newChat,timeline);
  $("modes").prepend($("actions-tab"));
  const mark=node("img"); mark.src="./mark.svg";mark.alt="";
  control($("actions-tab"),"talk",tr("Discussion","Chat"));
  control($("rewrite-tab"),"pen",tr("Réécrire la sélection","Rewrite selection"));
  $("action-title").textContent=tr("Que souhaitez-vous faire ?","What would you like to do?");
  welcome.append(mark,$("action-title"),cards);
  const composer=node("div","ec-composer"),row=node("div","ec-row");
  const attach=node("button","ec-attach"), attachment=node("div","ec-attachment");
  attach.append(icon("range"),tr("Joindre la sélection","Attach selection"));
  const address=node("span");
  const remove=control(node("button"),"close",tr("Retirer la sélection","Remove selection"));
  attachment.append(icon(excel?"table":app==="word"?"text":"slide"),address,remove);
  const help=node("p","ec-privacy");
  const editor=node("div","ec-editor");
  control($("plan"),"send",tr("Envoyer","Send"));
  control($("plan-stop"),"stop",tr("Arrêter","Stop"));
  goal.setAttribute("aria-label",tr("Message à Bird","Message Bird"));
  goal.placeholder=tr("Demandez à Bird…","Ask Bird…");
  const details=$("examples");
  details.querySelector("summary").textContent=tr("Exemples","Examples");
  details.querySelector("summary").title=tr("Exemples de demandes","Prompt examples");
  row.append(attach,details,$("plan"),$("plan-stop"));
  editor.append(attachment,goal,row);
  composer.append(editor,help);
  const alert=node("div","ec-alert");
  alert.append($("action-guide"),$("action-privacy"));
  feed.append(welcome,log,preview);
  section.replaceChildren(alert,feed,composer);
  const status=$("status"),confirm=$("confirm");
  const applied=tr("Appliqué et vérifié dans ","Applied and checked in ")+host+".";
  const summary=node("div","ec-summary"),full=node("details","ec-all");
  full.append(node("summary","",tr("Détail des modifications","Review all changes")));
  $("steps").before(summary,full);
  full.hidden=true;
  let snapshot=null, history=[], pending, last, checking=false, locked=false, hostBlocked=false;
  function showContext(){
    attachment.hidden=!snapshot;
    attach.hidden=!!snapshot;
    address.textContent=snapshot?.address || snapshot?.target || "";
    address.title=snapshot?.text || address.textContent;
    help.textContent=snapshot?tr("Sélection jointe à votre prochain message.","Selection included with your next message."):
      tr("Bird reçoit vos messages récents.","Bird receives your recent messages.");
    help.id="ec-privacy";
    goal.setAttribute("aria-describedby",help.id);
  }
  function sync(busy,blocked,active){
    locked=busy;
    hostBlocked=blocked;
    document.body.classList.toggle("ec-active",active);
    alert.hidden=!blocked;
    if(active && status.parentElement!==feed)feed.append(status,confirm);
    if(!active && status.parentElement===feed)document.querySelector("main").append(status,confirm);
    newChat.hidden=!active;
    jump.hidden=!active || !log.childElementCount;
    jump.disabled=busy||checking;
    if(!active || busy || jump.hidden)closeTimeline();
    remove.disabled=attach.disabled=newChat.disabled=busy||checking;
    attach.disabled ||= !!blocked;
    if(checking) $("plan").disabled=goal.disabled=true;
    for(const button of cards.children)button.disabled=busy||checking;
    showContext();
  }
  function clearSnapshot(){
    if(snapshot)history=[];
    snapshot=null;showContext();
  }
  function update(){
    details.open=false;
    goal.dispatchEvent(new Event("input"));
    goal.focus();
  }
  async function pick(){
    if(locked || checking || hostBlocked)return;
    const generation=epoch;
    checking=true;check();
    try{
      const data=await (excel?captureRange():capture());
      if(generation!==epoch)return;
      snapshot=data;
      update();
    }catch(e){
      if(generation!==epoch)return;
      status.textContent=!excel?hint:e.message==="large"?tr("Sélectionnez jusqu’à 100 cellules avec moins de texte.",
        "Select up to 100 cells with less text."):e.message==="hidden"?
        tr("Sélectionnez seulement des lignes et colonnes visibles.","Select visible rows and columns only."):
        tr("Sélectionnez une seule plage de cellules.","Select one range of cells.");
      status.classList.add("error");
      status.scrollIntoView({block:"nearest"});
    }finally{
      checking=false;check();
      if(snapshot)goal.focus();
    }
  }
  attach.onclick=pick;
  remove.onclick=()=>{clearSnapshot();update()};
  const [first,second]=Array.from(details.querySelectorAll("button"),b=>b.textContent);
  const samples=app==="word"?[
    ["text",tr("Résumer le passage","Summarize selection"),tr("Résume ce passage en trois points.","Summarize this excerpt in three bullets."),true],
    ["table",tr("Préparer un compte rendu","Draft meeting notes"),first],
    ["pen",tr("Mettre le texte en gras","Bold selected text"),second],
  ]:app==="powerpoint"?[
    ["text",tr("Améliorer un titre","Improve a title"),tr("Propose trois titres plus clairs pour ce texte.","Suggest three clearer titles for this text."),true],
    ["slide",tr("Ajouter une diapositive","Add a slide"),first],
    ["range",tr("Centrer une forme","Center a shape"),second],
  ]:[
    ["trend",tr("Analyser une sélection","Analyze a range"),
      tr("Résume les tendances de cette sélection et signale les anomalies.","Summarize trends in this selection and flag anomalies."),true],
    ["table",tr("Créer un budget","Create a budget"),tr("Crée un budget de courses mensuel pour une famille de quatre personnes.","Build a monthly grocery budget for a family of four.")],
    ["sum",tr("Calculer un total","Calculate a total"),
      tr("Dans la feuille active, additionne B2 à B10 en B11 et affiche le total en euros.",
        "In the active sheet, sum B2 through B10 in B11 and display the total in euros.")],
  ];
  for(const [name,title,sample,read] of samples){
    const button=node("button");
    button.append(icon(name),node("span","",title));
    button.onclick=()=>{
      if(!goal.value)goal.value=sample;
      update();
      if(read && !snapshot)pick();
    };
    cards.append(button);
  }
  goal.addEventListener("keydown",event=>{
    if(event.key==="Enter"&&!event.shiftKey&&!event.isComposing){
      event.preventDefault();
      if(!$("plan").hidden)$("plan").click();
    }
  });
  goal.addEventListener("input",()=>{
    goal.style.height="auto";goal.style.height=Math.min(goal.scrollHeight+2,126)+"px";
  });
  details.addEventListener("focusout",e=>{if(!details.contains(e.relatedTarget))details.open=false});
  function closeTimeline(){
    timeline.hidden=true;
    timeline.replaceChildren();
    jump.setAttribute("aria-expanded","false");
  }
  jump.onclick=()=>{
    if(!timeline.hidden){closeTimeline();return}
    timeline.append(node("strong","",tr("Dans cette discussion","In this chat")));
    for(const entry of Array.from(log.children).reverse()){
      const b=node("button","",entry.querySelector(".ec-user").textContent);
      b.onclick=()=>{
        closeTimeline();
        entry.tabIndex=-1;
        entry.focus({preventScroll:true});
        entry.scrollIntoView({block:"start"});
      };
      timeline.append(b);
    }
    timeline.hidden=false;
    jump.setAttribute("aria-expanded","true");
    timeline.querySelector("button")?.focus();
  };
  for(const type of ["pointerdown","focusin"])document.addEventListener(type,e=>{
    if(!timeline.hidden && !timeline.contains(e.target) && !jump.contains(e.target))closeTimeline();
    if(details.open&&!details.contains(e.target))details.open=false;
  });
  document.addEventListener("keydown",event=>{
    if(event.key!=="Escape")return;
    if(!timeline.hidden){closeTimeline();jump.focus()}
    if(details.open){details.open=false;details.querySelector("summary").focus()}
  });
  let epoch=0;
  function forget(){
    closeTimeline();
    epoch++;history=[];snapshot=null;
    last=pending=null;log.replaceChildren();welcome.hidden=false;
    showContext();
  }
  newChat.onclick=()=>reset(()=>{
    forget();goal.value="";update();
  });
  function begin(text){
    pending=node("div","ec-turn");
    if(snapshot)pending.append(node("small","ec-ref",snapshot.address || snapshot.target));
    pending.append(node("p","ec-user",text));
    log.append(pending);welcome.hidden=true;
    feed.scrollTop=feed.scrollHeight;
  }
  function abort(){
    pending?.remove();pending=null;welcome.hidden=!!log.childElementCount;
  }
  async function verify(){
    if(!snapshot)return;
    if(excel)await verifyRange(snapshot);
    else await snapshot.verify();
  }
  function showPlan(actions,apply,focus){
    const card=excel && budgetPreview(actions,tr);
    summary.replaceChildren();
    full.open=false;
    summary.hidden=full.hidden=!card;
    $("review-note").hidden=!!card;
    last.card=card;
    const steps=$("steps");
    if(card){
      $("preview-title").textContent=tr("Aperçu du budget","Budget preview");
      $("apply-plan").textContent=tr("Créer la feuille","Create worksheet");
      full.querySelector("summary").textContent=tr("Vérifier les 8 modifications","Review all 8 changes");
      summary.append(card);
      full.append(steps);
    }else full.after(steps);
    function bind(button,i,cell){
      const key=[i,...(cell||[])].join("-");
      button.dataset.edit=key;
      button.onclick=()=>{
        if(locked || checking || preview.hidden || !button.isConnected)return;
        editProposal(actions[i],cell,tr,updated=>{
          if(!button.isConnected || locked || preview.hidden)throw new Error("changed");
          const next=actions.slice();
          next[i]=updated;
          const fragment=previewActions(app,next,document.documentElement.lang);
          apply.revise(next);
          last.revised=true;
          // A follow-up always closes the previous preview. Only verified
          // application (or an uncertain write) can supersede this status.
          last.assistant.content=tr("Proposition non appliquée. Les retouches sont restées dans le volet.",
            "Proposal not applied. Edits stayed in the task pane.");
          steps.replaceChildren(fragment);
          showPlan(next,apply,key);
        });
      };
    }
    const deck=apply?.slides?.();
    let slide=0;
    actions.forEach((action,i)=>{
      const step=steps.children[i];
      if(action.op==="add_slide" && deck){
        const copy=node("details","ec-copy");
        copy.append(node("summary","",tr("Texte complet","Full text")),...step.querySelectorAll(".value"));
        const proposed=deck.slides[slide++];
        step.append(slideSample(deck,proposed),copy);
        if(proposed.parts.some(part=>part.checkFit))step.append(node("p","note",
          tr("Le texte risque de déborder. Vérifiez la mise en page ou modifiez le texte.",
            "Text may overflow. Check the layout or edit the text.")));
      }
      if(action.op==="append_text")step.querySelector(".value").classList.add("ec-word",action.style);
      if(!apply.revise || typeof HTMLDialogElement==="undefined")return;
      if(["append_text","add_slide","add_textbox"].includes(action.op)){
        const edit=control(node("button","ec-pencil"),"pen",tr("Modifier l’action ","Edit action ")+(i+1));
        step.prepend(edit);bind(edit,i);
      }else if(action.rows && (!card || i===1)){
        const table=(card||step).querySelector("table");
        if(!card)step.querySelector("p").textContent+=tr(" · Cellules modifiables"," · Editable cells");
        for(const [r,row] of action.rows.entries())for(let c=0;c<row.length;c++){
          const item=table.rows[r].cells[c];
          const edit=node("button","ec-cell-edit",item.textContent);
          edit.title=tr("Modifier la cellule","Edit cell");
          edit.setAttribute("aria-label",edit.title+" · "+item.textContent);
          item.replaceChildren(edit);
          bind(edit,i,[r,c]);
        }
      }
    });
    if(card && card.querySelector("button"))card.querySelector(".note").prepend(
      node("span","ec-tip",tr("Sélectionnez une cellule pour la modifier.","Select a cell to edit it.")));
    if(focus){
      const button=preview.querySelector('[data-edit="'+focus+'"]');
      button?.classList.add("ec-updated");
      requestAnimationFrame(()=>button?.focus());
    }else preview.scrollIntoView({block:preview.offsetHeight+24>feed.clientHeight?"start":"nearest"});
  }
  return {
    sync,forget,begin,abort,
    verify,
    revealPreview:showPlan,
    dismissEditor(){
      document.querySelector("dialog.ec-edit[open]")?.close();
      // Keep local corrections in the visible chat even if the host has
      // changed or the next message replaces the proposal. No live controls.
      if(last?.revised && !last.copy && !preview.hidden){
        const copy=node("details","ec-local");
        const body=(last.card||$("steps")).cloneNode(true);
        body.removeAttribute("id");
        for(const button of body.querySelectorAll("button"))button.replaceWith(button.textContent);
        body.querySelector(".ec-tip")?.remove();
        copy.append(node("summary","",tr("Votre version locale","Your local revision")),body);
        last.note.before(copy);
        last.copy=copy;
      }
      summary.replaceChildren();
    },
    async request(body){
      if(snapshot){
        const selected=snapshot;
        await verify();
        if(selected!==snapshot)throw new Error("changed");
        body.selection=excel?selected:selected.text;
      }
      if(history.length)body.history=history.slice(-6);
      return body;
    },
    answer(text,message,actions,local=false){
      const reply=node("div","ec-reply");
      reply.append(renderReply(message,app));
      const note=node("small","ec-result");
      pending.append(reply,note);
      const assistant={role:"assistant",content:message};
      const meta=actions.length?tr("Proposition non appliquée.","Proposal not applied."):"";
      // Include recent proposals for revision, never any raw range/excerpt or Office proxy.
      function record(label){
        assistant.content=proposalHistory(label,message,actions,tr);
      }
      if(meta)record(meta);
      // A local worksheet operation must never become part of a later request.
      if(!local){
        history.push({role:"user",content:text.trim()},assistant);
        if(history.length>6)history.splice(0,2);
      }
      last={assistant,note,record};pending=null;
      while(log.childElementCount>24)log.firstElementChild.remove();
      goal.value="";goal.style.height="";
      reply.scrollIntoView({block:reply.offsetHeight>feed.clientHeight?"start":"nearest"});
    },
    applied(){
      if(last){
        if(last.revised)last.assistant.content=applied+tr(" Modifications locales. Demander la sélection pour relire les valeurs.",
          " Edited locally. Ask for the selection to check the values.");
        else last.record(applied);
        if(last.card){
          last.copy?.remove();
          for(const button of last.card.querySelectorAll("button"))button.replaceWith(button.textContent);
          last.card.querySelector(".ec-tip")?.remove();
          last.note.before(last.card);
        }
        last.note.textContent=applied;
      }
      snapshot=null;showContext();
    },
    uncertain(){
      if(last)last.assistant.content=tr("Application incertaine. Vérifier avant toute nouvelle modification.",
        "Application uncertain. Verify before further edits.");
    },
  };
}
