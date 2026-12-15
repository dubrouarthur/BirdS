import { sheet } from "./lazy.js";
import { actions, alignObjects, arrange } from "./native-arrange.js";
export { alignObjects };

export function alignmentTools({h,L,box,controls,info,stage,nodes,current,place,select,selected,apply,geometry}) {
  sheet("native-alignment.css").catch(()=>{});
  const chosen=new Set(), hits=new Map();
  const title=L("Sélection multiple","Select multiple objects");
  const toggle=h("button",{class:"na-toggle",type:"button",title:title+L(" · Maj + clic"," · Shift + click"),
    "aria-label":title,"aria-pressed":"false",text:L("Sélection","Select"),onclick:()=>{
      if(hits.size) stop(); else start([selected()]);
    }});
  const group=(label,offset,labels)=>h("optgroup",{label},
    labels.map((text,i)=>h("option",{value:actions[offset+i],text})));
  const menu=h("select",{class:"na-align",hidden:true,"aria-label":L("Aligner ou dimensionner","Align or resize"),
    onchange:()=>{
      const ids=[...chosen];
      apply(ids,alignObjects(ids.map(current),menu.value));
      menu.value="";
      update();
    }},h("option",{value:"",disabled:true,selected:true,text:L("Objets","Arrange")}),
    group(L("Horizontalement","Horizontally"),0,L(["À gauche","Au centre","À droite"],["Left","Center","Right"])),
    group(L("Verticalement","Vertically"),3,L(["En haut","Au milieu","En bas"],["Top","Middle","Bottom"])));
  controls.append(toggle,menu);
  const events=new AbortController();
  const layout=arrange({h,L,menu,group,controls,nodes,current,place,geometry,apply,chosen,hits,update,signal:events.signal});
  function update() {
    layout.refresh();
    menu.disabled=chosen.size<2;
    info.textContent=menu.disabled ?
      L("Sélectionnez au moins deux objets.","Select at least two objects.") :
      chosen.size+L(" objets · Glissez pour les déplacer ensemble"," objects · Drag to move together");
    const first=chosen.values().next().value;
    for (const [id,hit] of hits) {
      hit.toggleAttribute("data-first",id===first);
      hit.setAttribute("aria-pressed",String(chosen.has(id)));
      place(hit,current(id));
    }
  }
  function pick(id) {
    if(chosen.has(id)) chosen.delete(id); else chosen.add(id);
    update();
  }
  // Use keyboard-accessible buttons over inert cells and resize handles.
  function start(ids) {
    const slide=stage.querySelector(".ne-slide");
    if(!slide || hits.size || toggle.hidden) return;
    if(controls.classList.contains("nr-inserting")) box.querySelector(".ne-edit").click();
    for(const [id,node] of nodes) {
      if(node.parentNode!==slide) continue;
      const b=current(id);
      const name=L("Objet ","Object ")+(hits.size+1)+(b.text ? " · "+b.text.slice(0,70) : "");
      const hit=h("button",{type:"button",class:"na-hit","aria-label":name,onclick:()=>pick(id)});
      layout.attach(hit,id);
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
    layout.reset();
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
