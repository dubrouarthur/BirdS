import { h, state, activeMode, toast, button, icon, b64ToBytes } from "./core.js";
import { runAskPayload } from "./chatux.js";
import { nextOfficeName } from "./made-data.js";
import { saveRevision, verifiedSize, saveError } from "./native-save.js";
import { wordOrder, reordered, attachGrip } from "./native-order.js";
import { selection, highlight, paintText, rebase, slices, cellParent } from "./native-text.js";
import { layoutTools, paragraph, textLook, navigatorFor } from "./native-layout.js";
import { structure, afterStructure } from "./native-structure.js";
import { paperInk } from "./native-paper.js";
import { ribbon } from "./native-ribbon.js";
import { contextBar } from "./native-context.js";
import { targetBar } from "./native-target.js";
import { guides } from "./native-guides.js";
import { alignmentTools } from "./native-alignment.js";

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

export function mount({ box, stage, created, conv, turn, source, file, slides, L, status, draft, pages, activePage, go, ready, onSave, prepare }) {
  const {blocks,sha256} = source, data = file.data;
  const byId = new Map(blocks.map(b=>[b.id,b]));
  const edits = draft.sha === sha256 ? draft.edits : new Map();
  draft.sha = sha256;
  draft.edits = edits;
  const original = id => byId.get(id) || {id,kind:"text"};
  const current = id => ({...original(id),...edits.get(id)});
  let page = draft.slide || activePage()?.n || 1, selected, editing = false, saving = false;
  const undo = [], redo = [];
  let typing = null, range = null;
  const aside = box.querySelector("aside"), rail = box.querySelector("nav"), download = box.querySelector(".dr-download");
  const total = Math.max(source.total || 1,...blocks.map(b=>b.page),...pages.map(p=>p.n));
  const btn = (label,fn,cls="",icon) => button("btn-small btn-quiet "+cls,icon,label,fn);
  const save = button("btn-primary btn-small ne-save",null,L("Enregistrer","Save"),()=>persist());
  const add = btn(slides ? L("Zone de texte","Text box") : L("Paragraphe","Paragraph"),insert,"ne-add","plus");
  add.title=add.textContent;
  const format = (key,short,label) => h("button",{type:"button",class:"ne-"+key,title:label,"aria-label":label,
    text:short,onclick:()=>style(key,!selectedStyle()[key])});
  const bold = format("bold",L("G","B"),L("Gras","Bold")), italic = format("italic","I",L("Italique","Italic"));
  const underline = format("underline",L("S","U"),L("Souligner","Underline"));
  const size = h("input",{type:"number",min:1,max:400,step:.5,placeholder:"pt","aria-label":L("Taille en points","Size in points"),
    onchange:()=>size.checkValidity() && size.value ? style("size",Number(size.value)) : refresh()});
  const color = h("input",{type:"color","aria-label":L("Couleur","Color"),onchange:()=>style("color",color.value)});
  const history = (from,to,label,symbol) => h("button",{type:"button",text:symbol,title:label,"aria-label":label,onclick:e=>{
    if (saving || !from.length) return;
    typing = null;
    const {id,before,n,order,ids} = from.pop();
    if (order) {
      to.push({id,order:new Map(edits),n,ids});
      restore(order);
    } else {
      to.push({id,before:edits.get(id),n});
      if (before) edits.set(id,before); else edits.delete(id);
    }
    page = n;
    draw();
    if (ids) multi.start(ids);
    else {
      select(id);
      const target=field() || nodes.get(id)?.querySelector("button,[tabindex]") || stage;
      (e.detail ? stage : target).focus({preventScroll:true});
      target.scrollIntoView({block:"nearest"});
    }
  }});
  const back = history(undo,redo,L("Annuler","Undo"),"↶"), forward = history(redo,undo,L("Rétablir","Redo"),"↷");
  const controls = h("div",{class:"ne-tools"},back,forward,bold,italic,underline,size,color,add);
  const layout = layoutTools({L,slides,controls,change,selected:()=>selected && current(selected)});
  const selectPage = h("select",{"aria-label":L("Diapositive","Slide"),onchange:()=>{
    page = Number(selectPage.value); draw();
  }},Array.from({length:slides ? total : 0},(_,i)=>h("option",{value:i+1,text:(i+1)+"/"+total})));
  const {top,review,sync}=ribbon({L,box,controls,save,mode,slides,selectPage,back,forward});
  const structureState=structure({L,slides,controls,top,total,selected:()=>selected && current(selected),
    currentPage:()=>page,save:persist});
  if (slides && (source.theme || source.covers?.length)) import("./native-themes.js").then(m=>m.mountTheme({top,L,source,edits,persist})).catch(()=>{});
  const info = h("div",{class:"ne-info",role:"status"});
  box.querySelector("header").after(top);
  box.append(info);
  const nodes = new Map();
  const pictures = new Map();
  let charts;
  const outline=navigatorFor({box,L,slides,pages,total,source,pictures,jump:target=>{
    if (saving) return;
    if (slides) {
      page=target;
      draw();
      stage.focus({preventScroll:true});
    } else {
      const title=nodes.get(target)?.querySelector(".ne-text");
      title?.focus({preventScroll:true});
      title?.scrollIntoView({block:"center"});
    }
  }});
  let outlineTimer;
  function updateOutline() {
    clearTimeout(outlineTimer);
    const ids=slides ? new Set([...byId.keys(),...edits.keys()]) : nodes.keys();
    outline(Array.from(ids,current),edits,page);
  }
  const context=contextBar({box,stage,slides,selectPage,L,controls,review,total,insert,change,
    batch:{nodes,current,apply}});
  const multi=slides ? alignmentTools({h,L,box,controls,info,stage,nodes,current,place,select,geometry,
    selected:()=>selected,apply}) : null;
  function apply(ids,changes){
    if (saving || !changes.length) return;
    if (new Set([...edits.keys(),...changes.map(b=>b.id)]).size>200) {
      toast(L("Trop de blocs à modifier en une fois. Procédez par étapes.",
        "Too many blocks to edit at once. Make the changes in stages."));
      return;
    }
    undo.push({ids,id:changes[0].id,n:page,order:new Map(edits)});
    if (undo.length>100) undo.shift();
    redo.length=0;
    typing=range=null;
    for (const {id,...patch} of changes) setPatch(id,patch);
    updateOutline(); geometry(); refresh();
    return true;
  }
  const field = () => nodes.get(selected)?.querySelector(":scope > .ne-text");
  targetBar({box,L,review,draft,prepare,get:()=>({b:selected && current(selected),range,field:field()})});
  function rememberRange(){
    const r = selection(field());
    if (r) range = r.start===r.end ? null : r;
  }
  function selectedStyle(){
    if (!selected) return {};
    const b=current(selected);
    if (!range || b.kind!=="text") return b;
    const parts=slices(b,original(selected),edits.get(selected)).filter(p=>p.end>range.start && p.start<range.end);
    const first = {...b,...parts[0]?.style};
    for (const k of ["bold","italic","underline","size","color"])
      if (parts.some(p=>(p.style[k] ?? b[k])!==first[k])) delete first[k];
    return first;
  }
  function style(key,value){
    if (saving || !field()) return;
    const b=current(selected);
    const restoreRange=range;
    if (range) {
      if (b.inline?.length>=500) return toast(L("Enregistrez avant de poursuivre.","Save before continuing."));
      change({inline:[...(b.inline || []),{...range,[key]:value}]});
      field().focus({preventScroll:true});
      highlight(field(),restoreRange);
      range=restoreRange;
    } else {
      const keep = (b.inline || []).map(r=>{const span={...r}; delete span[key]; return span;})
        .filter(r=>Object.keys(r).length>2);
      change({[key]:value,inline:keep.length?keep:undefined});
    }
    refresh();
  }
  controls.addEventListener("pointerdown",e=>{
    rememberRange();
    if (e.target.closest(".ne-bold,.ne-italic,.ne-underline")) e.preventDefault();
  });
  function selectionChanged(){
    if (!editing || !field()?.contains(document.activeElement)) return;
    rememberRange(); refresh();
  }
  document.addEventListener("selectionchange",selectionChanged);
  function beforeUnload(e) {
    if (!saving && !edits.size) return;
    e.preventDefault();
    e.returnValue = true;
  }
  window.addEventListener("beforeunload",beforeUnload);
  // The preview already contains the object being moved.
  function geometry(dragging=false) {
    if (!slides) return;
    const surface = stage.querySelector(".ne-slide"), image = surface?.querySelector(":scope > img");
    if (!image) return;
    image.hidden = dragging || Array.from(edits).some(([id,b]) =>
      byId.get(id)?.page===page && ["x","y","w","h","fill","chartValues","imageData"].some(k=>k in b));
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
    if (id!==selected) range=null;
    nodes.get(selected)?.classList.remove("ne-active");
    selected = nodes.has(id) ? id : null;
    nodes.get(selected)?.classList.add("ne-active");
    refresh();
  }
  function refresh(){
    const dirty = edits.size > 0;
    box.toggleAttribute("data-modified",dirty || saving);
    save.disabled = !dirty || saving;
    review.disabled = dirty || saving;
    if (download) download.disabled = dirty || saving;
    back.disabled = !undo.length;
    forward.disabled = !redo.length;
    status.textContent = dirty ? L("Non enregistré","Unsaved") : created ? L("Version créée","Version created") : "";
    const b = selected && selectedStyle();
    layout(b);
    structureState(b);
    for (const f of [bold,italic,underline,size,color]) {
      f.disabled = b?.kind !== "text";
    }
    bold.setAttribute("aria-pressed",String(!!b?.bold));
    italic.setAttribute("aria-pressed",String(!!b?.italic));
    underline.setAttribute("aria-pressed",String(!!b?.underline));
    context.update(editing && field(),b,range);
    color.value = b?.color || "#182536";
    size.value = b?.size || (!slides && b?.kind==="text" ? textLook(b).point : "");
    const amount=/^[\s€$£(−+-]*\d[\s\d.,€$£%)]*(?:[A-Z]{3})?$/;
    const warn=!slides && [...edits].some(([id,{text}])=>text!=null && original(id).cell &&
      (amount.test(text)||amount.test(original(id).text)));
    const hint=warn ? L("Totaux et graphiques ne se mettent pas à jour automatiquement.","Totals and charts don't update automatically.") :
      dirty ? L("Enregistrer crée une version et conserve l’original.","Save creates a new version and keeps the original.") :
      slides ? L("Sélectionnez un objet pour le modifier ou le déplacer.","Select an object to edit or move it.") :
        L("Vue simplifiée · Sélectionnez un paragraphe pour le modifier ou le déplacer.",
          "Simplified view · Select a paragraph to edit or move it.");
    if (b?.imageEditable && b.thumb && !saving) {
      const active=()=>selected===b.id && editing && !saving && ready();
      import("./native-image.js").then(m=>{
        if(active()) m.pictureAction({info,L,b,active,change,edits,pictures,nodes});
      }).catch(()=>{info.textContent=hint});
    } else if (b?.chart && !saving) {
      const currentChart=()=>selected===b.id && editing && !saving && ready() && current(b.id);
      // When the plot is visible, the first double-click must already
      // have a command for this object, even on a slow connection.
      const show=m=>currentChart() && m.controls({info,currentChart,btn,L,toast,change});
      if (charts) show(charts);
      else import("./native-chart.js").then(show).catch(()=>{});
    } else if(info.textContent!==hint) info.textContent=hint;
  }
  function setPatch(id,patch,typingText=false){
    const base=original(id), next={...edits.get(id),...patch};
    for (const key of Object.keys(next)) {
      if (key !== "rank" && (next[key] === base[key] ||
          (slides && ["x","y"].includes(key) && Math.abs(next[key]-base[key])<1e-10))) delete next[key];
    }
    if (Object.keys(next).length) edits.set(id,next); else edits.delete(id);
    paint(nodes.get(id),current(id),typingText);
  }
  function change(patch, typingText = false){
    if (!selected || saving) return;
    const id = selected, before = edits.get(id);
    if (!typingText || typing !== id) {
      undo.push({id,before,n:page});
      if (undo.length > 100) undo.shift();
    }
    typing = typingText ? id : null;
    redo.length = 0;
    setPatch(id,patch,typingText);
    if (!typingText) updateOutline();
    else if (slides || /^(title|heading)/.test(current(id).paragraphStyle)) {
      clearTimeout(outlineTimer);
      outlineTimer=setTimeout(updateOutline,240);
    }
    if (slides && !typingText) {
      geometry();
      if ("fill" in patch) for (const [k,node] of nodes)
        if (current(k).kind==="text") paint(node,current(k));
    }
    refresh();
  }
  function paint(node,b,typingText=false){
    if (b.table) {
      const parent = byId.get(b.table);
      place(node,{x:(b.x-parent.x)/parent.w,y:(b.y-parent.y)/parent.h,w:b.w/parent.w,h:b.h/parent.h});
    } else if (slides) place(node,b);
    node.classList.toggle("ne-changed",edits.has(b.id));
    const photo=b.imageEditable && node.querySelector(".ne-thumbnail");
    if (photo) {
      photo.src=pictures.get(b.imageData || b.thumb);
      photo.style.objectFit=b.imageData ? "cover" : "";
    }
    if (b.chart) import("./native-chart.js").then(m=>{
      charts=m;
      m.plot(node.querySelector(".ne-object"),b,source.aspect,state.prefs.lang);
    }).catch(()=>{});
    if (b.preset) node.querySelector(".ne-object").style.background=b.fill || "";
    paragraph(node,b);
    const input = node.querySelector(":scope > .ne-text");
    if (!input) return;
    const {heading,point}=textLook(b);
    const pt = n=>slides ? n*100/(source.widthPt || 960)+"cqw" : fit(n*1.28,14,64)+"px";
    if (slides) input.style.alignContent=b.vertical || "";
    Object.assign(input.style,{fontWeight:(b.bold ?? heading) ? "700" : "400",fontStyle:b.italic ? "italic":"normal",
      color:b.color || "#182536",textAlign:b.align || "",fontSize:pt(b.size || (slides ? 18 : point))});
    paperInk(node,input,b,slides && source.backgrounds?.[page],slides && blocks,current);
    context.paint?.(input,b);
    input.style.textDecoration=b.underline && !b.inline?.length && !b.runs?.length ? "underline":"";
    if (!typingText) paintText(input,b,original(b.id),edits.get(b.id),pt);
  }
  function handle(node,id,resize){
    const label = resize ? L("Redimensionner","Resize") : L("Déplacer","Move");
    const grip = h("button",{type:"button",title:resize?label:label+L(" · Alt sans repères"," · Alt for free movement"),"aria-label":label,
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
      const snap = resize ? null : guides(grip,b,rect,nodes,current,e.pointerId);
      grip.onpointermove = m=>{
        if (m.pointerId!==e.pointerId) return;
        if (!patch) geometry(true);
        patch = delta(b,(m.clientX-e.clientX)/rect.width,(m.clientY-e.clientY)/rect.height);
        snap?.move(patch,m);
        place(node,{...b,...patch});
      };
      grip.onpointerup = grip.onlostpointercapture = grip.onpointercancel = ev=>{
        if (ev.pointerId!==e.pointerId) return;
        snap?.end();
        grip.onpointermove = grip.onlostpointercapture = grip.onpointerup = grip.onpointercancel = null;
        if (ev.type === "pointerup" && patch && selected===id && Object.keys(patch).some(k=>patch[k]!==b[k])) change(patch);
        else { place(node,b); geometry(); }
      };
    };
    node.append(grip);
  }
  function draw(){
    multi?.stop();
    selected = null; typing = null; range = null; nodes.clear();
    const tables = new Map();
    draft.slide = page;
    selectPage.value = page;
    const shot = slides && pages.find(p=>p.n===page);
    let surface = h("div",{class:slides?"ne-slide":"ne-paper"}), part;
    if (slides) surface.style.aspectRatio = String(source.aspect || 16/9);
    if (slides && /^#[0-9a-f]{6}$/i.test(source.backgrounds?.[page])) surface.style.backgroundColor = source.backgrounds[page];
    if (shot) {
      const img = h("img",{src:shot.url,alt:"",onload:()=>surface.style.aspectRatio = img.naturalWidth+"/"+img.naturalHeight,
        onerror:()=>{ img.remove(); surface.classList.remove("ne-shot"); }});
      surface.append(img);
      surface.classList.add("ne-shot");
    }
    const sheets=slides?surface:h("div",{class:"ne-pages"},surface);
    stage.replaceChildren(sheets);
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
      const thumb = b.imageData || b.thumb || b.thumbnail;
      if (thumb && /^data:image\/(?:png|jpeg);base64,/.test(thumb)) {
        if (!pictures.has(thumb)) {
          const bytes=b64ToBytes(thumb.split(",")[1]);
          pictures.set(thumb,URL.createObjectURL(new Blob([bytes],{type:thumb.slice(5,thumb.indexOf(";"))})));
        }
        node.append(h("img",{class:"ne-thumbnail",src:pictures.get(thumb),alt:"Image",tabindex:b.kind==="image"?0:null}));
      }
      if (b.kind === "text") {
        const input = h("div",{class:"ne-text",contenteditable:"plaintext-only",role:"textbox","aria-multiline":"true",
          "aria-label":L("Texte","Text")+" "+(nodes.size+1),oninput:()=>{
            const text=input.textContent;
            const before=current(id);
            range=null;
            const inline=rebase(before.inline,before.text,text);
            change({text,inline:inline?.length?inline:undefined},true);
          },onblur:()=>typing=null});
        node.append(input);
      } else if (!node.childElementCount) {
        const label = {chart:L("Aperçu du graphique indisponible","Chart preview unavailable"),table:L("Tableau","Table"),group:L("Groupe","Group")}[b.label];
        const object = h("button",{type:"button",class:"ne-object",text:b.kind==="image"?"Image":label || L("Objet","Object")});
        if (b.preset) {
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
      const cell = b.cell || (b.after && byId.get(b.after)?.cell);
      if (!slides && b.page && !(cell && tables.has(cell.table))) {
        if (part && part!==b.page) {
          surface=h("div",{class:"ne-paper"});
          sheets.append(surface);
        }
        part=b.page;
      }
      (cell ? cellParent(surface,tables,cell) : nodes.get(b.table) || surface).append(node);
      paint(node,b);
    }
    multi?.ready();
    geometry();
    updateOutline();
    stage.scrollTop = 0;
    refresh();
  }
  function insert(){
    if (saving) return;
    const id = "new:"+crypto.randomUUID();
    const text = L("Nouveau texte","New text");
    const anchor = selected && (added(current(selected)) ? current(selected).after : selected);
    const patch = slides ? {text,page,x:.14,y:.42,w:.65,h:.17,size:18} : {text,...(anchor ? {after:anchor}:{})};
    undo.push({id,n:page}); redo.length = 0;
    edits.set(id,patch);
    const scroll = stage.scrollTop;
    draw(); stage.scrollTop = scroll;
    const input = nodes.get(id).querySelector(".ne-text");
    input.focus(); highlight(input,{start:0,end:text.length});
  }
  function mode(on){
    multi?.stop();
    editing = on;
    box.classList.toggle("ne-editing",on);
    if (rail) rail.hidden = on;
    aside.hidden = on;
    controls.hidden = info.hidden = save.hidden = !on;
    sync(on);
    selectPage.hidden = !on;
    if (on) {
      stage.classList.remove("dr-zoom");
      if (!draft.editing) page = activePage()?.n || page;
      draft.editing=false;
      draw();
    } else {
      context.update(false);
      stage.classList.toggle("dr-zoom",!!draft.zoom);
      if (!slides && selected) page=byId.get(selected)?.page || page;
      const i = pages.findIndex(p=>p.n===page);
      go(Math.max(i,0));
      nodes.clear();
      if (!pages.length) aside.querySelector("textarea")?.focus({preventScroll:true});
    }
  }
  async function persist(op){
    if (saving || (!edits.size && !op) || !ready()) return;
    const name = nextOfficeName(conv,file);
    if (!name || edits.size + Number(!!op) > 200) {
      info.textContent = L("Limite atteinte · 200 objets par version, 99 versions.","Limit reached · 200 objects per version, 99 versions.");
      return;
    }
    if (state.busy) return toast(L("Attendez la fin de la réponse.","Wait for the reply to finish."));
    const valid = () => ready() && !state.busy && file.data === data && name === nextOfficeName(conv,file);
    box.setAttribute("data-modified","");
    const close = box.querySelector(".ne-close");
    const lock = on=>{
      saving = close.disabled = stage.inert = top.inert = on;
      for (const el of box.querySelectorAll(".nc-dock,.ne-outline")) el.inert = on;
      save.disabled = on || !edits.size;
    };
    lock(true);
    info.textContent = L("Enregistrement…","Saving…");
    try {
      const batch=Array.from(edits,([id,patch])=>({id,...patch}));
      if (op) batch.push(op);
      const result = await inspect(file,batch,sha256);
      if (!valid()) throw new Error("changed");
      const next = {name,mime:file.mime,nativeEdit:true,data:result.data,size:await verifiedSize(name,result,inspect),
        ...(file.originalUpload ? {originalUpload:file.originalUpload} : {}),
        ...(result.preview ? {preview:result.preview} : {})};
      await saveRevision({conv,turn,file,next,L,valid,commit(kept) {
        edits.clear();
        const stored = onSave(next,result,afterStructure(draft.notes,op,page),kept);
        if ((!kept || stored === false) && !conv.temp)
          toast(L("Stockage indisponible. Téléchargez cette version avant de quitter.",
            "Storage unavailable. Download this version before leaving."),"error",{key:"office-save"});
      }});
      if (ready()) info.textContent = "";
    } catch (e) {
      if (ready()) info.textContent = saveError(e,op,edits,L);
    } finally {
      lock(false);
      box.toggleAttribute("data-modified",edits.size>0);
    }
  }
  // Only slide previews have reliable hit targets.
  stage.addEventListener("click",event=>{
    if (editing || event.target.tagName !== "IMG") return;
    const r = event.target.getBoundingClientRect();
    const x = (event.clientX-r.left)/r.width, y = (event.clientY-r.top)/r.height;
    mode(true);
    if (!slides) return;
    const hit = blocks.findLast(b=>b.page===page && b.x<=x && b.x+b.w>=x && b.y<=y && b.y+b.h>=y);
    if (hit) nodes.get(hit.id)?.querySelector(".ne-text,button,[tabindex]")?.focus({preventScroll:true});
  });
  box.classList.add("ne-ready");
  mode(draft.editing || !draft.dirty || !pages.length || edits.size>0);
  if (draft.inserted) {
    const cell=blocks.find(b=>b.insertedBy===draft.inserted);
    nodes.get(cell?.id)?.querySelector(".ne-text")?.focus();
    draft.inserted=null;
  }
  return {
    key(e){
      if (!editing) return false;
      if (!saving && slides && ["PageUp","PageDown"].includes(e.key) && !e.target.closest("select,input")) {
        e.preventDefault();
        page=fit(page+(e.key==="PageUp"?-1:1),1,total);
        draw(); stage.focus({preventScroll:true});
      }
      if ((e.ctrlKey || e.metaKey) && !e.altKey) {
        const k=e.key.toLowerCase();
        if (k==="s") { e.preventDefault(); persist(); }
        if (e.target.closest("input,select:not(.na-align),textarea")) return true;
        if (["b","i","u"].includes(k) && field()) {
          e.preventDefault(); rememberRange(); ({b:bold,i:italic,u:underline})[k].click();
        }
        if (k==="z" || k==="y") { e.preventDefault(); (k==="y" || e.shiftKey ? forward : back).click(); }
      }
      return true;
    },
    page(pg){ if (pg) page = pg.n; },
    canLeave(){
      if (saving) {
        toast(L("Enregistrement en cours…","Saving…"));
        return false;
      }
      if (edits.size && !window.confirm(L("Fermer sans enregistrer vos modifications ?","Close without saving your changes?"))) return false;
      edits.clear();
      return true;
    },
    dispose(){
      multi?.dispose();
      context.dispose();
      outline.dispose?.();
      clearTimeout(outlineTimer);
      document.removeEventListener("selectionchange",selectionChanged);
      window.removeEventListener("beforeunload",beforeUnload);
      for (const url of pictures.values()) URL.revokeObjectURL(url);
      pictures.clear(); nodes.clear();
    },
  };
}
