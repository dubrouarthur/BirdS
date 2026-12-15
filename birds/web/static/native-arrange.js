import { sheet } from "./lazy.js";

const EPS=1e-9;
function valid(rows) {
  return rows.length>=2 && new Set(rows.map(b=>b.id)).size===rows.length &&
    rows.every(b=>b.page===rows[0].page && !b.table &&
      [b.x,b.y,b.w,b.h].every(Number.isFinite) && b.w>0 && b.h>0 && b.x>=0 && b.y>=0 &&
      b.x+b.w<=1+EPS && b.y+b.h<=1+EPS);
}

export const actions = ["left","center","right","top","middle","bottom","gx","gy","gxy","w","h","wh"];
export function alignObjects(rows, action) {
  const i=actions.indexOf(action);
  if(i<0 || !valid(rows)) return [];
  if(i>=9) {
    if(rows.some(b=>b.kind!=="text" && !(b.kind==="shape" && b.preset))) return [];
    const ref=rows[0], keys=[...action];
    const patch=Object.fromEntries(keys.map(k=>[k,ref[k]]));
    if(!valid(rows.map(b=>({...b,...patch})))) return [];
    return rows.filter(b=>keys.some(k=>Math.abs(b[k]-ref[k])>EPS)).map(b=>({id:b.id,...patch}));
  }
  const low=k=>Math.min(...rows.map(b=>b[k]));
  const high=(k,s)=>Math.max(...rows.map(b=>b[k]+b[s]));
  const delta=(k,s)=>(1-low(k)-high(k,s))/2;
  if(i>=6) return translate(rows,i===7?0:delta("x","w"),i===6?0:delta("y","h"));
  const [axis,size]=i<3 ? "xw" : "yh";
  const lo=low(axis),hi=high(axis,size);
  const changes=[];
  for(const b of rows) {
    const at=lo+(hi-lo-b[size])*(i%3)/2;
    if(Math.abs(at-b[axis])>1e-10) changes.push({id:b.id,[axis]:Math.min(1-b[size],Math.max(0,at))});
  }
  return changes;
}

// Fix the outside edges. Don't manufacture overlaps when the selection is too narrow.
export function distribute(rows,axis) {
  if (!valid(rows) || rows.length<3 || !["x","y"].includes(axis)) return [];
  const size=axis==="x"?"w":"h";
  const sorted=[...rows].sort((a,b)=>a[axis]-b[axis]);
  const last=sorted.at(-1),end=last[axis]+last[size];
  if (sorted.some(b=>b[axis]+b[size]>end+EPS)) return [];
  const span=end-sorted[0][axis];
  const gap=(span-sorted.reduce((sum,b)=>sum+b[size],0))/(rows.length-1);
  if (gap < -EPS) return [];
  const changes=[];
  let at=sorted[0][axis];
  for (const b of sorted) {
    if (b!==last && Math.abs(at-b[axis])>EPS) changes.push({id:b.id,[axis]:at});
    at+=b[size]+gap;
  }
  return changes;
}

// A single clamped delta for all objects keeps the original gaps at every edge.
export function translate(rows,dx,dy) {
  if (!valid(rows) || !Number.isFinite(dx) || !Number.isFinite(dy)) return [];
  const clamp=(d,axis,size)=>Math.min(...rows.map(b=>1-b[axis]-b[size]),
    Math.max(d,...rows.map(b=>-b[axis])));
  dx=clamp(dx,"x","w");
  dy=clamp(dy,"y","h");
  const x=Math.abs(dx)>EPS, y=Math.abs(dy)>EPS;
  return !x && !y ? [] : rows.map(b=>({id:b.id,...(x?{x:b.x+dx}:{}),...(y?{y:b.y+dy}:{})}));
}

export function arrange({h,L,menu,group,controls,nodes,current,place,geometry,apply,chosen,hits,update,signal}) {
  sheet("native-arrange.css").catch(()=>{});
  menu.append(
    group(L("Centrer sur la diapo","Center on slide"),6,L(["En largeur","En hauteur","Les deux axes"],["Horizontally","Vertically","Both axes"])),
    group(L("Comme l’objet nº 1","Match object 1"),9,L(["Largeur","Hauteur","Dimensions"],["Width","Height","Size"])));
  const rows=()=>Array.from(chosen,current);
  const commit=changes=>{
    if (changes.length) apply([...chosen],changes);
    update();
  };
  const button=(axis,title)=>h("button",{type:"button",class:"nd-"+axis,title,"aria-label":title,
    onclick:()=>commit(distribute(rows(),axis))},
    h("span",{"aria-hidden":"true"},[1,2,3].map(()=>h("i"))));
  const across=button("x",L("Espacer horizontalement","Distribute horizontally"));
  const down=button("y",L("Espacer verticalement","Distribute vertically"));
  const tools=h("div",{class:"nd-tools",role:"group",hidden:true,
    "aria-label":L("Espacement régulier","Equal spacing")},
    h("span",{text:L("Espacer","Distribute")}),across,down);
  controls.append(tools);

  // Only preview during a drag. A pointer-up produces one undo step for the whole selection.
  let drag, skipClick;
  function preview(patches) {
    const changes=new Map(patches.map(b=>[b.id,b]));
    for (const b of drag.items) {
      const row={...b,...changes.get(b.id)};
      place(nodes.get(b.id),row);
      place(hits.get(b.id),row);
    }
  }
  function finish(save) {
    if (!drag) return;
    const {hit,pointer,changes,controller}=drag;
    controller.abort();
    if (changes) {
      preview([]);
      geometry();
      hit.classList.remove("nd-drag");
      // A synthesized click after dragging must not deselect the grabbed object.
      skipClick=hit;
    }
    drag=null;
    if (hit.hasPointerCapture(pointer)) hit.releasePointerCapture(pointer);
    if (save && changes) commit(changes);
  }
  function downOn(e,id,hit) {
    if (drag || !e.isPrimary || e.button!==0) return;
    skipClick=null;
    if (chosen.size<2 || !chosen.has(id)) return;
    const items=rows();
    const rect=hit.parentElement.getBoundingClientRect();
    const pointer=e.pointerId,controller=new AbortController();
    drag={items,hit,pointer,controller};
    hit.setPointerCapture(pointer);
    const opts={signal:controller.signal};
    hit.addEventListener("pointermove",m=>{
      if (m.pointerId!==pointer) return;
      const x=m.clientX-e.clientX, y=m.clientY-e.clientY;
      if (!drag.changes && Math.hypot(x,y)<4) return;
      if (!drag.changes) {
        geometry(true);
        hit.classList.add("nd-drag");
      }
      drag.changes=translate(items,x/rect.width,y/rect.height);
      preview(drag.changes);
    },opts);
    for (const name of ["pointerup","lostpointercapture","pointercancel"])
      hit.addEventListener(name,m=>{if(m.pointerId===pointer) finish(name==="pointerup")},opts);
    window.addEventListener("blur",()=>finish(false),opts);
    window.addEventListener("keydown",ev=>{
      if (ev.key==="Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        finish(false);
      }
    },{...opts,capture:true});
  }
  signal.addEventListener("abort",()=>finish(false));
  return {
    attach(hit,id) {
      hit.onpointerdown=e=>downOn(e,id,hit);
      hit.addEventListener("click",e=>{
        if (e.detail && skipClick===hit) e.stopImmediatePropagation();
        skipClick=null;
      },true);
      hit.onkeydown=e=>{
        if (drag || chosen.size<2 || e.ctrlKey || e.metaKey || e.altKey || !chosen.has(id)) return;
        const arrow={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
        if (!arrow) return;
        e.preventDefault();
        e.stopPropagation();
        const d=e.shiftKey ? .05 : .005;
        commit(translate(rows(),d*arrow[0],d*arrow[1]));
      };
    },
    refresh() {
      for(const opt of Array.from(menu.options).slice(7)) opt.disabled=!alignObjects(rows(),opt.value).length;
      tools.hidden=chosen.size<3;
      if (tools.hidden) return;
      across.disabled=!distribute(rows(),"x").length;
      down.disabled=!distribute(rows(),"y").length;
    },
    reset() {finish(false); tools.hidden=true;skipClick=null}
  };
}
