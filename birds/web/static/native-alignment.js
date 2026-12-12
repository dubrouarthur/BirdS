import { sheet } from "./lazy.js";

// Align within the selection's bounding box in slide coordinates, never against the page.
const actions = ["left","center","right","top","middle","bottom"];
export function alignObjects(items, action) {
  const i=actions.indexOf(action);
  if(i<0 || items.length<2 || items.some(b=>b.table || b.page!==items[0].page) ||
     new Set(items.map(b=>b.id)).size!==items.length) return [];
  const [axis,size]=i<3 ? ["x","w"] : ["y","h"];
  const lo=Math.min(...items.map(b=>b[axis]));
  const hi=Math.max(...items.map(b=>b[axis]+b[size]));
  const changes=[];
  for(const b of items) {
    const at=lo+(hi-lo-b[size])*(i%3)/2;
    if(!Number.isFinite(at) || b[size]<=0 || at < -1e-8 || at+b[size]>1+1e-8) return [];
    if(Math.abs(at-b[axis])>1e-10) changes.push({id:b.id,[axis]:Math.min(1-b[size],Math.max(0,at))});
  }
  return changes;
}

export function alignmentTools({h,L,box,controls,info,stage,nodes,current,place,select,selected,apply}) {
  sheet("native-alignment.css").catch(()=>{});
  const chosen=new Set(), hits=new Map();
  const title=L("Sélection multiple","Select multiple objects");
  const toggle=h("button",{class:"na-toggle",type:"button",title:title+L(" · Maj + clic"," · Shift + click"),
    "aria-label":title,"aria-pressed":"false",text:L("Sélection","Select"),onclick:()=>{
      if(hits.size) stop(); else start([selected()]);
    }});
  const group=(label,offset,labels)=>h("optgroup",{label},
    labels.map((text,i)=>h("option",{value:actions[offset+i],text})));
  const menu=h("select",{class:"na-align",hidden:true,"aria-label":L("Aligner les objets","Align objects"),
    onchange:()=>{
      const ids=[...chosen];
      apply(ids,alignObjects(ids.map(current),menu.value));
      menu.value="";
      update();
    }},h("option",{value:"",disabled:true,selected:true,text:L("Aligner","Align")}),
    group(L("Horizontalement","Horizontally"),0,L(["À gauche","Au centre","À droite"],["Left","Center","Right"])),
    group(L("Verticalement","Vertically"),3,L(["En haut","Au milieu","En bas"],["Top","Middle","Bottom"])));
  controls.append(toggle,menu);
  function update() {
    menu.disabled=chosen.size<2;
    info.textContent=menu.disabled ?
      L("Sélectionnez au moins deux objets.","Select at least two objects.") :
      chosen.size+L(" objets · Alignement sur la sélection"," objects · Align within selection");
    for (const [id,hit] of hits) {
      hit.setAttribute("aria-pressed",String(chosen.has(id)));
      place(hit,current(id));
    }
  }
  function pick(id) {
    if(chosen.has(id)) chosen.delete(id); else chosen.add(id);
    update();
  }
  // Keep the text, tables and resize handles intact but inert. Real buttons support Tab and Space
  // and a touch gesture can't accidentally edit a cell or drag a neighbouring shape.
  function start(ids) {
    const slide=stage.querySelector(".ne-slide");
    if(!slide || hits.size || toggle.hidden) return;
    if(controls.classList.contains("nr-inserting")) box.querySelector(".ne-edit").click();
    for(const [id,node] of nodes) {
      if(node.parentNode!==slide) continue;
      const b=current(id);
      const name=L("Objet ","Object ")+(hits.size+1)+(b.text ? " · "+b.text.slice(0,70) : "");
      const hit=h("button",{type:"button",class:"na-hit","aria-label":name,onclick:()=>pick(id)});
      hits.set(id,hit);
      node.inert=true;
      slide.append(hit);
    }
    if(!hits.size) return;
    for(const id of ids) {
      const root=id && (current(id).table || id);
      if(hits.has(root)) chosen.add(root);
    }
    select(null);
    toggle.textContent=L("Terminé","Done");
    toggle.setAttribute("aria-label",toggle.textContent);
    toggle.setAttribute("aria-pressed","true");
    controls.classList.add("na-selecting");
    menu.hidden=false;
    update();
    toggle.focus({preventScroll:true});
  }
  function stop() {
    if(!hits.size) return;
    for(const [id,hit] of hits) {
      nodes.get(id).inert=false;
      hit.remove();
    }
    chosen.clear(); hits.clear();
    controls.classList.remove("na-selecting");
    menu.hidden=true;
    toggle.setAttribute("aria-pressed","false");
    toggle.setAttribute("aria-label",title);
    toggle.textContent=L("Sélection","Select");
    select(null);
  }
  const events=new AbortController();
  const listen=(el,event,handler)=>el.addEventListener(event,handler,{capture:true,signal:events.signal});
  listen(stage,"pointerdown",e=>{
    if(hits.size || !e.shiftKey || e.button!==0 || !e.isPrimary || e.target.closest(".ne-move,.ne-resize")) return;
    const target=e.target.closest(".ne-slide > .ne-block");
    if(!target) return;
    for(const [id,node] of nodes) if(node===target && id!==selected()){
      e.preventDefault(); e.stopPropagation();
      start([selected(),id]);
      return;
    }
  });
  listen(box,"keydown",e=>{
    if(e.key!=="Escape" || !hits.size) return;
    e.stopImmediatePropagation(); e.preventDefault();
    stop(); toggle.focus({preventScroll:true});
  });
  listen(box,"click",e=>{
    if(hits.size && e.target.closest(".nr-tab,.nc-ask,.nc-text")) stop();
  });
  function ready() {
    toggle.hidden=stage.querySelectorAll(".ne-slide > .ne-block").length<2;
  }
  return {start,stop,ready,dispose:()=>events.abort()};
}
