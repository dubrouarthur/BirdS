// Structural edits return a new package. Keep the previous revision and remap
// review notes only once the write and the version check have succeeded.
import { h,button } from "./core.js";

export function afterStructure(notes, op, page) {
  const next = new Map();
  const layout=op?.id==="deck" && !op.theme && !op.cover;
  for (const [n,text] of notes) {
    let target=n;
    if (layout) {
      if (op.action!=="move") target=n>op.page ? n+1 : n;
      else if (n===op.page) target=op.to;
      else if (n>op.page && n<=op.to) target--;
      else if (n<op.page && n>=op.to) target++;
    }
    next.set(target,text);
  }
  const n=layout ? op.to ?? op.page+1 : op?.id==="deck" && op.cover ? 1 : page;
  return {notes:next,positions:new Map(),page:n,slide:n,editing:true,inserted:op?.kind==="table"?op.id:null};
}

export function structure({L,slides,controls,top,total,selected,currentPage,save}) {
  const href=new URL("./native-structure.css",import.meta.url).href;
  if (!document.querySelector('link[href="'+href+'"]')) document.head.append(h("link",{rel:"stylesheet",href}));
  const toggle=button("btn-quiet btn-small ne-structure",slides?"make_slides":"make_sheet",slides ? L("Diapo","Slide") : L("Tableau","Table"),
    ()=>menu.hidden ? show() : hide(true),{"aria-expanded":"false","aria-controls":"ne-actions"});
  const menu=h("form",{class:"ne-actions",id:"ne-actions",hidden:true});
  top.append(menu);
  toggle.title=toggle.textContent;
  controls.append(toggle);
  const group=h("div",{role:"group",class:"ne-insert-group","aria-label":L("Insertion","Insert")});
  group.append(controls.querySelector(".ne-add"),toggle);
  controls.append(group);
  controls.setAttribute("role","group");
  controls.setAttribute("aria-label",L("Mise en forme et insertion","Formatting and insertion"));
  const hide=(focus=false)=>{
    menu.hidden=true;
    toggle.setAttribute("aria-expanded","false");
    if (focus) toggle.focus({preventScroll:true});
  };
  menu.onkeydown=e=>{
    if (e.key==="Escape") {e.preventDefault();e.stopPropagation();hide(true)}
  };
  menu.onsubmit=e=>e.preventDefault();
  function show() {
    const b=selected(),page=currentPage();
    const anchor=b?.id.startsWith("new:")?b.after:b?.id;
    toggle.setAttribute("aria-expanded","true");
    menu.hidden=false;
    menu.replaceChildren();
    const run=op=>{hide();save(op)};
    if (slides) {
      const option=(cls,label,action,to,disable)=>button("btn-small btn-outline ne-"+cls,null,label,
        ()=>run({id:"deck",action,page,...(to?{to}:{})}),{disabled:disable});
      menu.append(option("insert",L("Nouvelle diapo","New slide"),"insert",null,total>=200),
        option("duplicate",L("Dupliquer","Duplicate"),"duplicate",null,total>=200),
        option("earlier",L("Avancer","Move earlier"),"move",page-1,page===1),
        option("later",L("Reculer","Move later"),"move",page+1,page===total));
    } else {
      const number=(cls,max,value)=>h("input",{class:"ne-"+cls,type:"number",min:1,max,value,required:true});
      const rows=number("rows",12,3),cols=number("cols",8,2);
      menu.append(h("label",{},L("Lignes","Rows"),rows),h("label",{},L("Colonnes","Columns"),cols),
        h("button",{class:"btn btn-small btn-primary ne-create",type:"submit",
          text:anchor ? L("Insérer après","Insert after") : L("Insérer à la fin","Append")}));
      menu.onsubmit=e=>{
        e.preventDefault();
        if (menu.reportValidity()) run({id:"new:"+crypto.randomUUID(),kind:"table",
          rows:rows.valueAsNumber,cols:cols.valueAsNumber,...(anchor?{after:anchor}:{})});
      };
    }
    menu.append(button("btn-quiet btn-icon","cross",L("Annuler","Cancel"),()=>hide(true)),
      h("small",{text:L("Cette action enregistre une nouvelle version.","This action saves a new version.")}));
    menu.querySelector("input,button:enabled")?.focus({preventScroll:true});
  }
  top.addEventListener("keydown",e=>{
    if (e.key==="Escape" && !menu.hidden) { e.preventDefault(); e.stopPropagation(); hide(true) }
  });
  top.addEventListener("focusout",e=>{if (!menu.hidden && e.relatedTarget && !top.contains(e.relatedTarget)) hide()});
  top.addEventListener("pointerdown",e=>{if (!menu.hidden && !menu.contains(e.target) && !toggle.contains(e.target)) hide()});
  return b=>{toggle.disabled=!!(!slides && (b?.cell || b?.id?.startsWith("new:")))};
}
