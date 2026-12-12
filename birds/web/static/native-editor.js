// A direct editor on the inspected file, in the same panel as review notes.
// Send only changed fields. Replacing a whole slide or run tree would lose native components.
import { h, state, activeMode, toast, button, icon } from "./core.js";
import { runAskPayload } from "./chatux.js";
import { nextOfficeName } from "./made-data.js";
import { keepGenerated } from "./keep.js";
import { wordOrder, reordered, attachGrip } from "./native-order.js";

export async function inspect({name,data}, edits = [], sha256) {
  const {lang,access} = state.prefs, mode = activeMode();
  const response = await fetch("/api/office/native", {
    method:"POST", headers:{"Content-Type":"application/json","X-Bird-Lang":lang,"X-Bird-Mode":mode,
      ...(mode !== "demo" && access ? {"X-Bird-Access":access} : {})},
    body:JSON.stringify({name,data,lang,edits,sha256,runner_ask:runAskPayload().runner_ask}),
  });
  if (!response.ok) throw Object.assign(new Error("office"), {status:response.status});
  return response.json();
}

const fit = (v, min, max) => Math.min(max, Math.max(min, v));
const added = b => b.id.startsWith("new:");
function place(node,b) {
  Object.assign(node.style,{left:b.x*100+"%",top:b.y*100+"%",width:b.w*100+"%",height:b.h*100+"%"});
}

export function mount({ box, stage, conv, turn, source, file, slides, L, status, draft, pages, activePage, go, ready, onSave }) {
  const {blocks,sha256} = source, data = file.data;
  const byId = new Map(blocks.map(b=>[b.id,b]));
  const edits = draft.sha === sha256 ? draft.edits : new Map();
  draft.sha = sha256;
  draft.edits = edits;
  const original = id => byId.get(id) || {id,kind:"text"};
  const current = id => ({...original(id),...edits.get(id)});
  let page = draft.slide || activePage()?.n || 1, selected, editing = false, saving = false;
  const undo = [], redo = [];
  let typing = null;
  const aside = box.querySelector("aside"), rail = box.querySelector("nav"), download = box.querySelector(".dr-download");
  const total = Math.max(source.total || 1,...blocks.map(b=>b.page),...pages.map(p=>p.n));
  const btn = (label,fn,cls="",icon) => button("btn-small btn-quiet "+cls,icon,label,fn);
  const edit = btn(L("Modifier","Edit"),()=>mode(true),"ne-edit","edit");
  const review = btn(L("Demander à Bird","Ask Bird"),()=>mode(false),"ne-review");
  const save = button("btn-primary btn-small ne-save",null,L("Enregistrer","Save"),persist);
  const add = btn(slides ? L("Zone de texte","Text box") : L("Paragraphe","Paragraph"),insert,"ne-add","plus");
  const format = (key,short,label) => h("button",{type:"button",class:"ne-"+key,title:label,"aria-label":label,
    text:short,onclick:()=>change({[key]:!current(selected)[key]})});
  const bold = format("bold",L("G","B"),L("Gras","Bold")), italic = format("italic","I",L("Italique","Italic"));
  const size = h("input",{type:"number",min:1,max:400,step:.5,placeholder:"pt","aria-label":L("Taille en points","Size in points"),
    onchange:()=>size.checkValidity() && size.value ? change({size:Number(size.value)}) : refresh()});
  const color = h("input",{type:"color","aria-label":L("Couleur","Color"),onchange:()=>change({color:color.value})});
  const history = (from,to,label,symbol) => h("button",{type:"button",text:symbol,title:label,"aria-label":label,onclick:()=>{
    if (!from.length) return;
    typing = null;
    const {id,before,n,order} = from.pop();
    if (order) {
      to.push({id,order:new Map(edits),n});
      restore(order);
    } else {
      to.push({id,before:edits.get(id),n});
      if (before) edits.set(id,before); else edits.delete(id);
    }
    page = n;
    draw();
    select(id);
  }});
  const back = history(undo,redo,L("Annuler","Undo"),"↶"), forward = history(redo,undo,L("Rétablir","Redo"),"↷");
  const controls = h("div",{class:"ne-tools"},back,forward,bold,italic,size,color,add);
  const selectPage = h("select",{"aria-label":L("Diapositive","Slide"),onchange:()=>{
    page = Number(selectPage.value); draw();
  }},Array.from({length:slides ? total : 0},(_,i)=>h("option",{value:i+1,text:L("Diapo ","Slide ")+(i+1)+" / "+total})));
  const modeBar = h("div",{class:"ne-mode"},slides && selectPage,edit,review,save);
  const top = h("div",{class:"ne-top"},modeBar,controls);
  const info = h("div",{class:"ne-info",role:"status"});
  box.querySelector("header").after(top);
  box.append(info);
  const nodes = new Map();
  // A flattened preview still contains the original object. Never leave it
  // behind a moved copy. Undo can restore the rendered preview immediately.
  function geometry(dragging=false) {
    if (!slides) return;
    const surface = stage.querySelector(".ne-slide"), image = surface?.querySelector(":scope > img");
    if (!image) return;
    image.hidden = dragging || Array.from(edits).some(([id,b]) =>
      byId.get(id)?.page===page && ["x","y","w","h"].some(k=>k in b));
    surface.classList.toggle("ne-shot",!image.hidden);
  }
  function restore(snapshot) {
    edits.clear();
    snapshot.forEach((v,k)=>edits.set(k,v));
  }
  function moveParagraph(row,id,to) {
    if (saving) return;
    const scroll = stage.scrollTop;
    undo.push({id,n:page,order:new Map(edits)});
    if (undo.length > 100) undo.shift();
    redo.length = 0;
    restore(reordered(row,id,to,byId,edits));
    draw(); select(id);
    stage.scrollTop = scroll;
    nodes.get(id)?.querySelector(".ne-move")?.focus({preventScroll:true});
    nodes.get(id)?.scrollIntoView({block:"nearest"});
  }
  function select(id){
    nodes.get(selected)?.classList.remove("ne-active");
    selected = nodes.has(id) ? id : null;
    nodes.get(selected)?.classList.add("ne-active");
    refresh();
  }
  function refresh(){
    const dirty = edits.size > 0;
    box.toggleAttribute("data-modified",dirty);
    save.disabled = !dirty || saving;
    review.disabled = dirty || saving;
    if (download) download.disabled = dirty || saving;
    back.disabled = !undo.length;
    forward.disabled = !redo.length;
    status.textContent = dirty ? L("Modifications en attente","Unsaved edits") :
      (slides ? L("Présentation","Presentation") : L("Document","Document"));
    const b = selected && current(selected);
    for (const f of [bold,italic,size,color]) f.disabled = b?.kind !== "text";
    bold.setAttribute("aria-pressed",String(!!b?.bold));
    italic.setAttribute("aria-pressed",String(!!b?.italic));
    color.value = b?.color || "#182536";
    size.value = b?.size || "";
    info.textContent = dirty ? L("Enregistrer crée une version et conserve l’original.","Save creates a new version and keeps the original.") :
      slides ? L("Sélectionnez un objet pour le modifier ou le déplacer.","Select an object to edit or move it.") :
        L("Vue simplifiée · Sélectionnez un paragraphe pour le modifier ou le déplacer.",
          "Simplified view · Select a paragraph to edit or move it.");
  }
  function change(patch, typingText = false){
    if (!selected || saving) return;
    const id = selected, before = edits.get(id), base = original(id);
    if (!typingText || typing !== id) {
      undo.push({id,before,n:page});
      if (undo.length > 100) undo.shift();
    }
    typing = typingText ? id : null;
    redo.length = 0;
    const next = {...before,...patch};
    for (const key of Object.keys(next)) if (key !== "rank" && next[key] === base[key]) delete next[key];
    if (Object.keys(next).length) edits.set(id,next); else edits.delete(id);
    paint(nodes.get(id),current(id));
    if (slides && !typingText) geometry();
    refresh();
  }
  function paint(node,b){
    if (b.table) {
      // Cells live inside their table. Scaling the parent must not edit their XML twice.
      const parent = byId.get(b.table);
      place(node,{x:(b.x-parent.x)/parent.w,y:(b.y-parent.y)/parent.h,w:b.w/parent.w,h:b.h/parent.h});
    } else if (slides) place(node,b);
    node.classList.toggle("ne-changed",edits.has(b.id));
    const input = node.querySelector(":scope > textarea");
    if (!input) return;
    const heading = /title|heading|titre/i.test(b.style || "");
    Object.assign(input.style,{fontWeight:b.bold ?? heading ? "700" : "400",fontStyle:b.italic ? "italic":"normal",
      color:b.color || "#182536",fontSize:slides ? "clamp(12px,"+((b.size || 18)*100/(source.widthPt || 960))+"cqw,76px)" :
        fit((b.size || (heading ? 18 : 12))*1.28,14,64)+"px"});
    input.style.backgroundColor = "";
    if (b.color) {
      const [r,g,blue] = b.color.slice(1).match(/../g).map(s=>parseInt(s,16));
      input.style.backgroundColor = r*.299 + g*.587 + blue*.114 > 153 ? "#1f2c43" : "";
    }
    if (!slides) { input.style.height = "auto"; input.style.height = input.scrollHeight+3+"px"; }
  }
  function handle(node,id,resize){
    const label = resize ? L("Redimensionner","Resize") : L("Déplacer","Move");
    const grip = h("button",{type:"button",title:label,"aria-label":label,
      class:resize ? "ne-resize":"ne-move"},resize ? icon("expand") : "✥");
    const delta = (b,dx,dy) => resize ? {w:fit(b.w+dx,.015,1-b.x),h:fit(b.h+dy,.015,1-b.y)} :
      {x:fit(b.x+dx,0,1-b.w),y:fit(b.y+dy,0,1-b.h)};
    grip.onkeydown = e=>{
      if (!/^Arrow/.test(e.key)) return;
      e.stopPropagation(); e.preventDefault(); select(id);
      const d = e.shiftKey ? .05 : .005;
      change(delta(current(id),e.key==="ArrowLeft"?-d:e.key==="ArrowRight"?d:0,
        e.key==="ArrowUp"?-d:e.key==="ArrowDown"?d:0));
    };
    grip.onpointerdown = e=>{
      if (!e.isPrimary || e.button !== 0) return;
      e.preventDefault(); select(id);
      const b = current(id), rect = node.parentElement.getBoundingClientRect();
      let patch;
      grip.setPointerCapture(e.pointerId);
      grip.onpointermove = m=>{
        if (!patch) geometry(true);
        patch = delta(b,(m.clientX-e.clientX)/rect.width,(m.clientY-e.clientY)/rect.height);
        place(node,{...b,...patch});
      };
      grip.onpointerup = grip.onlostpointercapture = ev=>{
        grip.onpointermove = grip.onlostpointercapture = grip.onpointerup = null;
        if (ev.type === "pointerup" && patch) change(patch);
        else { place(node,b); geometry(); }
      };
    };
    node.append(grip);
  }
  function draw(){
    selected = null; typing = null; nodes.clear();
    draft.slide = page;
    selectPage.value = page;
    const shot = slides && pages.find(p=>p.n===page);
    const surface = h("div",{class:slides?"ne-slide":"ne-paper"});
    if (slides) surface.style.aspectRatio = String(source.aspect || 16/9);
    if (shot) {
      const img = h("img",{src:shot.url,alt:"",onload:()=>surface.style.aspectRatio = img.naturalWidth+"/"+img.naturalHeight,
        onerror:()=>{ img.remove(); surface.classList.remove("ne-shot"); }});
      surface.append(img);
      surface.classList.add("ne-shot");
    }
    stage.replaceChildren(surface);
    const ids = slides ? blocks.filter(b=>b.page===page).map(b=>b.id) : wordOrder(blocks,edits);
    const groups = new Map();
    if (!slides) for (const id of ids) {
      const g = byId.get(id).moveGroup;
      if (!g) continue;
      if (!groups.has(g)) groups.set(g,[]);
      groups.get(g).push(id);
    }
    for (const [id,b] of edits) if (!byId.has(id) && (!slides || b.page===page)) {
      if (b.after && ids.includes(b.after)) {
        let i = ids.indexOf(b.after)+1;
        while (edits.get(ids[i])?.after === b.after) i++;
        ids.splice(i,0,id);
      } else ids.push(id);
    }
    for (const id of ids) {
      const b = current(id);
      const activate = e=>{ if(e.target.closest(".ne-block") === node) select(id); };
      const node = h("div",{class:"ne-block",onfocusin:activate,onpointerdown:activate});
      if (b.table) node.classList.add("ne-cell");
      if (b.label==="table") node.classList.add("ne-table");
      const thumb = b.thumb || b.thumbnail;
      if (thumb && /^data:image\/(?:png|jpeg);base64,/.test(thumb)) {
        node.append(h("img",{class:"ne-thumbnail",src:thumb,alt:"Image",tabindex:b.kind==="image"?0:null}));
      }
      if (b.kind === "text") {
        const input = h("textarea",{class:"ne-text",rows:1,maxlength:slides ? 10000 : 20000,
          "aria-label":L("Texte","Text")+" "+(nodes.size+1),oninput:()=>change({text:input.value},true),onblur:()=>typing=null});
        input.value = b.text;
        node.append(input);
      } else if (!node.childElementCount) {
        const label = {chart:L("Graphique","Chart"),table:L("Tableau","Table"),group:L("Groupe","Group")}[b.label];
        const object = h("button",{type:"button",class:"ne-object",text:b.kind==="image"?"Image":label || L("Objet","Object")});
        if (b.preset && /^#[a-f0-9]{6}$/i.test(b.fill)) {
          object.style.background = b.fill;
          object.style.borderRadius = b.preset==="ellipse" ? "50%" : b.preset==="roundRect" ? "12px" : "0";
          object.setAttribute("aria-label",L("Forme","Shape")); object.textContent = "";
        }
        node.append(object);
      }
      if (slides && !b.table) { handle(node,id,false); handle(node,id,true); }
      if (b.moveGroup && groups.has(b.moveGroup)) {
        const row = groups.get(b.moveGroup);
        const label = L("Déplacer · flèches haut et bas","Move · up/down arrows");
        const grip = h("button",{class:"ne-move",type:"button","aria-label":label,title:label},"⠿");
        attachGrip(grip,stage,row,id,nodes,to=>moveParagraph(row,id,to));
        node.append(grip);
      }
      nodes.set(id,node);
      (nodes.get(b.table) || surface).append(node);
      paint(node,b);
    }
    geometry();
    stage.scrollTop = 0;
    refresh();
  }
  function insert(){
    const id = "new:"+crypto.randomUUID();
    const text = L("Nouveau texte","New text");
    const anchor = selected && (added(current(selected)) ? current(selected).after : selected);
    const patch = slides ? {text,page,x:.14,y:.42,w:.65,h:.17,size:18} : {text,...(anchor ? {after:anchor}:{})};
    undo.push({id,n:page}); redo.length = 0;
    edits.set(id,patch);
    const scroll = stage.scrollTop;
    draw(); stage.scrollTop = scroll;
    const input = nodes.get(id).querySelector("textarea");
    input.focus(); input.select();
  }
  function mode(on){
    editing = on;
    box.classList.toggle("ne-editing",on);
    if (rail) rail.hidden = on;
    aside.hidden = on;
    controls.hidden = info.hidden = save.hidden = !on;
    edit.hidden = on;
    review.hidden = !on;
    selectPage.hidden = !on;
    if (on) {
      page = activePage()?.n || page;
      draw();
    } else {
      const i = pages.findIndex(p=>p.n===page);
      go(Math.max(i,0));
      nodes.clear();
      if (!pages.length) aside.querySelector("textarea")?.focus({preventScroll:true});
    }
  }
  async function persist(){
    if (saving || !edits.size || !ready()) return;
    const name = nextOfficeName(conv,file);
    if (!name || edits.size > 200) {
      info.textContent = L("Limite atteinte · 200 objets par version, 99 versions.","Limit reached · 200 objects per version, 99 versions.");
      return;
    }
    if (state.busy) return toast(L("Attendez la fin de la réponse.","Wait for the reply to finish."));
    const valid = () => ready() && !state.busy && file.data === data && name === nextOfficeName(conv,file);
    saving = true;
    const close = box.querySelector(".ne-close");
    close.disabled = stage.inert = top.inert = true;
    info.textContent = L("Enregistrement…","Saving…");
    try {
      const result = await inspect(file,Array.from(edits,([id,patch])=>({id,...patch})),sha256);
      if (!valid() || !result.data) throw new Error("changed");
      const next = {name,mime:file.mime,nativeEdit:true,data:result.data,size:Math.floor(result.data.length*3/4)-((result.data.match(/=+$/)||[""])[0].length),
        ...(result.preview ? {preview:result.preview} : {})};
      const kept = await keepGenerated(conv,turn,next);
      if (!valid()) throw new Error("changed");
      turn.files.unshift(next);
      edits.clear();
      onSave(next,result);
      toast(!kept && !conv.temp ? L("Téléchargez cette version avant de quitter la page.","Download this version before leaving.") :
        L("Version créée · ","Version created · ")+name);
    } catch (e) {
      if (ready()) info.textContent = e.status===422 ? L("Modification non prise en charge. Vérifiez le texte ajouté.","Unsupported edit. Check the inserted text.") :
        L("Enregistrement impossible. Vos modifications restent ici.","Could not save. Your edits are still here.");
    } finally { saving = close.disabled = stage.inert = top.inert = false; }
  }
  // Click a native slide preview to start editing the object under the pointer.
  // Word pagination depends on the renderer. Do not guess its paragraph from a pixel.
  stage.addEventListener("click",event=>{
    if (editing || event.target.tagName !== "IMG") return;
    const r = event.target.getBoundingClientRect();
    const x = (event.clientX-r.left)/r.width, y = (event.clientY-r.top)/r.height;
    mode(true);
    if (!slides) return;
    const hit = blocks.findLast(b=>b.page===page && b.x<=x && b.x+b.w>=x && b.y<=y && b.y+b.h>=y);
    if (hit) nodes.get(hit.id)?.querySelector("textarea,button,[tabindex]")?.focus({preventScroll:true});
  });
  box.classList.add("ne-ready");
  mode(!pages.length || edits.size>0);
  return {
    key(e){
      if (!editing) return false;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="s") { e.preventDefault(); persist(); }
      return true;
    },
    page(pg){ if (pg) page = pg.n; },
    canLeave(){
      if (saving) return false;
      if (edits.size && !window.confirm(L("Fermer sans enregistrer vos modifications ?","Close without saving your changes?"))) return false;
      edits.clear();
      return true;
    },
    dispose(){ nodes.clear(); },
  };
}
