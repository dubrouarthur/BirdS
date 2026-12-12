// The review stays with this answer in memory. Only the user's notes enter the composer.
import { h, state, button, icon, t } from "./core.js";
import { reviewFor, reviewName, selectForReview } from "./made-data.js";
import { mediaUrl } from "./previews.js";
import { heading } from "./native-ribbon.js";

const drafts = new WeakMap();
let current;
const ordered = notes => [...notes].filter(([,v]) => v.trim()).sort(([a],[b]) => a-b);

// Replace only a request we prepared for this exact file, leaving any surrounding
// chat text intact. Never overwrite a hand-edited block or another file's request.
export function withReview(text, request, prepared) {
  if (prepared && text.includes(prepared)) return text.replace(prepared, () => request);
  return [text, request].filter(Boolean).join("\n\n");
}
export function reviewText(name, notes, slides, en) {
  const unit = slides ? (en ? "Slide" : "Diapositive") : "Page";
  // 0 is a document-wide instruction. Never infer a first page from a missing preview.
  const lines = ordered(notes)
    .map(([n,v]) => (n ? unit+" "+n+" — " : "")+v.trim());
  if (!lines.length) return "";
  return [(en ? "Edit" : "Modifie")+' « '+name+' ».', ...lines, en ?
    "Preserve the rest and return a new editable version." :
    "Conserve le reste et fournis une nouvelle version modifiable."].join("\n");
}

// Keep the native render and its original page numbers. A legacy layout can contain
// logos, charts and pictures too, none of which represent the whole slide.
export function reviewPages(p, slides) {
  const rows = slides ? p?.slides : p?.pages;
  if (!Array.isArray(rows) || p.excerpt || p.rendered === false || (slides && !p.rendered)) return [];
  return rows.map((pg,i) => {
    const shot = slides ? (pg?.shapes?.length === 1 && pg.shapes[0]) : pg;
    return { n:i+1, url:mediaUrl(p.media, shot?.img), text:shot?.alt || pg?.title || "" };
  }).filter(x => x.url);
}

export async function openReview(file, save, conv, hooks = {}, inspected = null) {
  if (conv !== state.conv) return;
  const opener = document.activeElement;
  const active = document.querySelector("dialog.dr[open]");
  if (active) {
    if (current===file) return active.querySelector(".dr-stage").focus();
    active.querySelector(".ne-close").click();
  }
  const {canvas} = await (await import("./lazy.js")).load();
  if (conv !== state.conv || document.querySelector("dialog.dr[open]")) return;
  const href = new URL("./doc-review.css", import.meta.url).href;
  if (!document.querySelector('link[href="' + href + '"]'))
    document.head.append(h("link", { rel:"stylesheet", href }));
  const p = file.preview || {}, en = state.prefs.lang === "en";
  const slides = /\.pptx$/i.test(file.name) || (p.kind === "slides" && !/\.docx$/i.test(file.name));
  const L = (fr, eng) => en ? eng : fr;
  const pages = reviewPages(p, slides);
  const total = Math.max(Number(p.total) || 0, pages.at(-1)?.n || 0);
  const native = /\.(docx|pptx)$/i.test(file.name);
  const upload = hooks.upload;
  const pending = () => reviewFor(conv, document.getElementById("composer-input")?.value)?.file === file;
  const saved = drafts.get(file);
  if (saved?.prepared && !saved.dirty && !pending()) drafts.delete(file);
  const draft = drafts.get(file) || {notes:new Map(), positions:new Map()};
  const {notes} = draft;
  drafts.set(file, draft);
  const title = p.title || file.name;
  // The transport can give a homonym a temporary alias. Show the real filename and
  // the same answer number as in Deliverables, so two editions stay distinguishable.
  const answers = (conv?.turns || []).filter(t => t.role === "assistant");
  const n = answers.findIndex(t => t.files?.includes(file)) + 1;
  const subtitle = [n && t("cx.deliv.answer",{n}), file.name !== title && file.name].filter(Boolean).join(" · ");
  const box = h("dialog",{class:pages.length ? "dr dr-side" : "dr dr-side dr-no-pages", "aria-label":title});
  let slot, editor;
  const btn = (label, fn, cls="btn-quiet") => button(cls+" btn-small", null, label, fn);
  const unit = slides ? L("Diapositive","Slide") : "Page";
  const stage = h("div",{class:"dr-stage",tabindex:0});
  const empty = h("div",{class:"dr-empty"},
    h("strong",{text:L("Aperçu indisponible","Preview unavailable")}),
    h("p",{text:save
      ? L("Téléchargez l’original pour le consulter. Indiquez à Bird le passage à modifier.",
          "Download the original to view it. Tell Bird which part to change.")
      : L("Ce fichier n’est plus disponible.","This file is no longer available.")}));
  const whole = slides ? L("Toute la présentation","Entire presentation") : L("Tout le document","Entire document");
  const label = n => n ? unit+" "+n : whole;
  const count = pages.length ? h("select",{class:"dr-page", "aria-label":L("Aller à","Go to")+" · "+unit},
    pages.map(({n},i)=>h("option",{value:i,text:label(n)+" / "+total}))) : h("strong",{text:whole});
  count.onchange = ()=>go(count.selectedIndex);
  const note = h("textarea",{rows:5,maxlength:1200,placeholder:L(
    "Ex. Remplace « 2024 » par « 2025 » dans le titre. Garde sa mise en page.",
    "E.g. Replace “2024” with “2025” in the title. Keep its layout.")});
  const warning = h("small",{role:"status",class:"dr-warning"});
  const apply = btn(draft.prepared && pending() ? L("Actualiser le chat","Update in chat") : L("Ajouter au chat","Add to chat"),()=>{
    const input = document.getElementById("composer-input");
    if (!input || input.disabled || state.conv !== conv) {
      warning.textContent = L("La conversation est indisponible.","Conversation unavailable.");
      return;
    }
    const request = upload
      ? [L("Modifie le fichier joint","Edit the attached file")+" « "+file.name+" ».", ...ordered(notes).map(([,v])=>v.trim())].join("\n")
      : reviewText(native ? reviewName(conv, file) : file.name, notes, slides, en);
    const value = withReview(input.value, request, pending() && draft.prepared);
    if (native && reviewFor(conv, value)?.multiple) {
      warning.textContent = L("Envoyez ou retirez d’abord la demande déjà dans le chat.",
        "Send or clear the review already in the chat first.");
      return;
    }
    if (input.maxLength > 0 && value.length > input.maxLength) {
      warning.textContent = L("Raccourcissez les consignes.","Shorten the instructions.");
      return;
    }
    if (native && !upload) selectForReview(conv, file, request);
    // Keep an editable copy until the user actually sends the request in chat.
    if (native && reviewFor(conv, value)?.file === file) {
      draft.prepared = request;
      draft.dirty = false;
    } else drafts.delete(file);
    close();
    input.value = value;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus();
    input.setSelectionRange(value.length,value.length);
  },"btn-primary");
  let at = -1;
  const tabs = pages.map(({n,url})=>h("button",{type:"button","aria-label":unit+" "+n},
    h("img",{src:url,alt:"",loading:"lazy",onerror:e=>e.currentTarget.remove()}), h("span",{text:n})));
  const rail = h("nav",{"aria-label":L("Aperçus","Previews")},tabs);
  const nav = (label,delta)=>button("btn-outline btn-icon btn-small","chevron",label,()=>go(at+delta));
  const prev = nav(L(unit+" précédente","Previous "+unit.toLowerCase()),-1);
  const next = nav(L(unit+" suivante","Next "+unit.toLowerCase()),1);
  const zoom = btn("150 %",()=>{
    draft.zoom = !draft.zoom;
    setZoom();
  });
  zoom.title = "Zoom";
  function setZoom() {
    stage.classList.toggle("dr-zoom", !!draft.zoom);
    zoom.textContent = draft.zoom ? "100 %" : "150 %";
    zoom.setAttribute("aria-pressed",String(!!draft.zoom));
  }
  setZoom();
  const list = h("section",{class:"dr-index",id:"dr-index",hidden:true,"aria-label":L("Consignes","Instructions")});
  const browse = button("btn-quiet btn-small dr-browse","chevron","",()=>showList(list.hidden),
    {"aria-controls":list.id,"aria-expanded":"false"});
  function showList(open, focus = true){
    box.classList.toggle("dr-browsing",open);
    list.hidden = !open;
    browse.setAttribute("aria-expanded",String(open));
    if (!open) {
      if (focus) browse.focus();
      return;
    }
    list.replaceChildren(...ordered(notes).map(([n,text])=>{
      const current = n === draft.page;
      return h("button",{type:"button","aria-current":String(current),onclick:()=>{
        showList(false,false);
        go(pages.findIndex(pg=>pg.n===n));
        note.focus({preventScroll:true});
      }}, h("strong",{text:label(n)}),h("span",{text:text.trim()}));
    }));
    (list.querySelector('[aria-current="true"]') || list.firstChild)?.focus();
  }
  function refresh(){
    apply.disabled = !notes.size || !file.data;
    warning.textContent = !file.data ? L("Fichier indisponible","File unavailable") : "";
    browse.disabled = !notes.size;
    browse.querySelector("span").textContent = notes.size
      ? notes.size+" "+(notes.size===1 ? L("consigne","note") : L("consignes","notes"))
      : L("À relire avant envoi","Review before sending");
    tabs.forEach((b,i)=>{
      const n = pages[i].n;
      if (b.classList.contains("dr-mark") === notes.has(n)) return;
      b.classList.toggle("dr-mark",notes.has(n));
      b.setAttribute("aria-label",label(n)+(notes.has(n)?L(", annotée",", annotated"):""));
    });
  }
  function remember(){
    if (at < 0) return;
    draft.positions.set(draft.page, {x:stage.scrollLeft,y:stage.scrollTop,top:note.scrollTop,
      start:note.selectionStart,end:note.selectionEnd});
  }
  function close(){
    if (editor && !editor.canLeave()) return;
    remember(); // a closed dialog no longer has a scrollable viewport
    slot.close();
  }
  function go(i){
    remember();
    if (!list.hidden) showList(false,false);
    at = Math.max(0,Math.min(pages.length-1,i));
    const pg = pages[at];
    draft.page = pg?.n || 0;
    if (pg) count.selectedIndex = at;
    const pos = draft.positions.get(draft.page);
    zoom.disabled = !pg;
    stage.replaceChildren(pg ? h("img",{src:pg.url,alt:pg.text || label(pg.n),onload:e=>{
      if (pos && stage.contains(e.currentTarget)) stage.scrollTo(pos.x,pos.y);
    },onerror:e=>{
      if (stage.contains(e.currentTarget)) {
        stage.replaceChildren(empty);
        zoom.disabled = true;
      }
    }}) : empty);
    note.value = notes.get(draft.page) || "";
    note.setAttribute("aria-label",L("Consignes","Instructions")+" · "+label(draft.page));
    note.setSelectionRange(pos?.start ?? note.value.length, pos?.end ?? note.value.length);
    note.scrollTop = pos?.top || 0;
    prev.disabled = at === 0;
    next.disabled = at === pages.length-1;
    tabs.forEach((b,j)=>b.setAttribute("aria-current",String(at===j)));
    tabs[at]?.scrollIntoView({block:"nearest",inline:"nearest"});
    stage.scrollTo(0,0);
    refresh();
    editor?.page(pg);
  }
  tabs.forEach((b,i)=>b.onclick=()=>go(i));
  note.oninput = ()=>{
    draft.dirty = true;
    const n = pages[at]?.n || 0;
    const size = notes.size;
    if (note.value.trim()) notes.set(n,note.value); else notes.delete(n);
    if (notes.size !== size || warning.textContent) refresh();
  };
  const presets = [[L("Alléger","Shorten"),L("Raccourcis le texte sans perdre les chiffres.","Shorten the text and retain the figures.")],
    [L("Mise en page","Layout"),L("Clarifie la hiérarchie et corrige les alignements.","Improve hierarchy and alignment.")],
    [L("Relire","Proofread"),L("Corrige les fautes en gardant mon ton.","Proofread while keeping my tone.")]];
  const controls = file.data ? [
      h("div",{class:"dr-presets"},presets.map(([label,txt])=>btn(label,()=>{
        const value = [note.value,txt].filter(Boolean).join(" ");
        if (value.length > note.maxLength) {
          warning.textContent = L("Raccourcissez les consignes.","Shorten the instructions.");
          return;
        }
        note.value = value;
        note.oninput(); note.focus();
      },"btn-outline"))),note,list,warning,h("div",{class:"dr-actions"},browse,apply)] : [warning];
  // Keep the very same dialog, including the native editor's undo stack and selection.
  const narrow = matchMedia("(max-width: 1000px)");
  const expand = L("Plein écran","Full screen");
  const size = button("btn-quiet btn-icon dr-size","expand",expand,()=>resize(!full),
    {onmousedown:e=>e.preventDefault()});
  let full = false;
  function resize(on) {
    if (full === on || (on && narrow.matches)) return;
    const active = document.activeElement;
    const sel = document.getSelection();
    const range = active?.isContentEditable && active.contains(sel?.anchorNode)
      ? [sel.anchorNode,sel.anchorOffset,sel.focusNode,sel.focusOffset] : null;
    const scroll = [stage.scrollLeft,stage.scrollTop];
    // showModal makes the chat and the divider inert while this dialog occupies the viewport.
    box.close();
    if (on) box.showModal();
    else box.open = true;
    full = on;
    size.title = on ? L("Afficher à côté du chat","Show beside the chat") : expand;
    size.setAttribute("aria-label",size.title);
    size.replaceChildren(icon(on?"split":"expand"));
    (box.contains(active) && !(active === size && narrow.matches) ? active : box.querySelector(".ne-close"))
      .focus({preventScroll:true});
    if (range) sel.setBaseAndExtent(...range);
    stage.scrollTo(...scroll);
    if (active?.isContentEditable) active.scrollIntoView({block:"nearest"});
  }
  const fit = () => { if (narrow.matches) resize(false); };
  box.append(h("header",{class:"wb-vtop"},...heading(file,title,subtitle,slides,L),
    save && button("btn-quiet btn-icon dr-download","download",L("Télécharger","Download"),save),
    native && !!file.data && size,
    button("btn-quiet btn-icon ne-close","cross",L("Fermer","Close"),close)));
  if (pages.length) box.append(rail);
  box.append(stage,h("aside",{},
    h("div",{},pages.length ? [prev,count,next,zoom] : count),
    pages.length > 0 && total > pages.length && h("small",{class:"dr-part",text:L("Aperçu partiel","Partial preview")}),
    controls));
  box.onkeydown = e=>{
    if (e.key === "Escape") {
      e.preventDefault();
      if (full) resize(false);
      else if (!list.hidden) showList(false);
      else close();
      return;
    }
    if (editor?.key(e) || !pages.length || e.target === note || e.target === count || e.altKey || e.ctrlKey || e.metaKey) return;
    if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); go(at+(e.key==="ArrowLeft"?-1:1)); }
  };
  box.oncancel = e=>{ e.preventDefault(); resize(false); };
  // The same resizable panel as the grid. Desktop chat remains usable while editing.
  box.open = true;
  slot = canvas.host({ node:box, label:title, opener,
    onClose:()=>{ current=null; hooks.markOffice?.(null); narrow.removeEventListener("change",fit); editor?.dispose(); box.open = false; },
    onConversation:()=>{ if (state.conv !== conv) slot.close(false); },
  });
  current=file;
  hooks.markOffice?.(file);
  go(pages.findIndex(pg=>pg.n===draft.page));
  box.querySelector(".ne-close").focus({preventScroll:true});
  narrow.addEventListener("change",fit);
  if (native && hooks.full) resize(true);
  const turn = upload ? conv.turns[conv.turns.indexOf(upload.user)+1] : answers[n-1];
  if (!native || !file.data?.startsWith("UEs") || turn?.role !== "assistant" || turn.shared || turn.hidden || !hooks.onChange) return;
  const ready = () => slot.here() && state.conv === conv && conv.turns.includes(turn) &&
    (upload ? conv.attachments.includes(upload.att) && upload.att.content === file.data &&
      conv.turns[conv.turns.indexOf(turn)-1] === upload.user : turn.files.includes(file));
  const status = h("small",{class:"ne-status",role:"status",text:L("Ouverture…","Opening…")});
  box.querySelector(".dr-title").append(status);
  try {
    const m = await import("./native-editor.js");
    if (!ready()) return;
    const source = inspected || await m.inspect(file);
    if (!ready()) return;
    if (slides) stage.style.setProperty("--dr-aspect",String(source.aspect || 16/9));
    editor = m.mount({ box, stage, file, conv, turn, source, slides, L, status, draft, pages, ready,
      activePage:()=>pages[at], go, onSave:(next, result,nextDraft)=>{
        drafts.set(next,nextDraft);
        drafts.delete(file);
        slot.close(false);
        hooks.onChange(turn);
        openReview(next, hooks.download(next), conv, {...hooks,upload:null,full}, result);
      } });
  } catch {
    if (ready()) status.textContent = L("Édition directe indisponible","Direct editing unavailable");
  }
}
