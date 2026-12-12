// The review stays with this answer in memory. Only the user's notes enter the composer.
import { h, state, button, t } from "./core.js";
import { reviewFor, reviewName, selectForReview } from "./made-data.js";
import { mediaUrl } from "./previews.js";

const drafts = new WeakMap();
export function reviewText(name, notes, slides, en) {
  const unit = slides ? (en ? "Slide" : "Diapositive") : "Page";
  // 0 is a document-wide instruction. Never infer a first page from a missing preview.
  const lines = [...notes].filter(([,v]) => v.trim()).sort(([a],[b]) => a-b)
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

export function openReview(file, save, conv) {
  if (conv !== state.conv) return;
  const p = file.preview || {}, en = state.prefs.lang === "en";
  const slides = /\.pptx$/i.test(file.name) || (p.kind === "slides" && !/\.docx$/i.test(file.name));
  const L = (fr, eng) => en ? eng : fr;
  const pages = reviewPages(p, slides);
  const total = Math.max(Number(p.total) || 0, pages.at(-1)?.n || 0);
  const native = /\.(docx|pptx)$/i.test(file.name);
  const draft = drafts.get(file) || {at:0, notes:new Map()};
  const {notes} = draft;
  drafts.set(file, draft);
  const title = p.title || file.name;
  // The transport can give a homonym a temporary alias. Show the real filename and
  // the same answer number as in Deliverables, so two editions stay distinguishable.
  const answers = (conv?.turns || []).filter(t => t.role === "assistant");
  const n = answers.findIndex(t => t.files?.includes(file)) + 1;
  const subtitle = [n && t("cx.deliv.answer",{n}), file.name !== title && file.name].filter(Boolean).join(" · ");
  const box = h("dialog",{class:pages.length ? "dr" : "dr dr-no-pages", "aria-label":title});
  const btn = (label, fn, cls="btn-quiet") => button(cls+" btn-small", null, label, fn);
  const unit = slides ? L("Diapositive","Slide") : "Page";
  const stage = h("div",{class:"dr-stage",tabindex:0});
  const empty = h("div",{class:"dr-empty"},
    h("strong",{text:L("Aperçu indisponible","Preview unavailable")}),
    h("p",{text:save
      ? L("Téléchargez l’original pour le consulter. Indiquez à Bird le passage à modifier.",
          "Download the original to view it. Tell Bird which part to change.")
      : L("Ce fichier n’est plus disponible.","This file is no longer available.")}));
  const count = h("strong",{"aria-live":"polite"});
  const note = h("textarea",{rows:5,maxlength:1200,placeholder:L(
    "Ex. Remplace « 2024 » par « 2025 » dans le titre. Garde sa mise en page.",
    "E.g. Replace “2024” with “2025” in the title. Keep its layout.")});
  const warning = h("small",{role:"status"});
  const apply = btn(L("Préparer la demande","Prepare request"),()=>{
    const input = document.getElementById("composer-input");
    if (!input || input.disabled || state.conv !== conv) {
      warning.textContent = L("La conversation est indisponible.","Conversation unavailable.");
      return;
    }
    const request = reviewText(native ? reviewName(conv, file) : file.name, notes, slides, en);
    const value = [input.value, request].filter(Boolean).join("\n\n");
    if (native && reviewFor(conv, value)?.multiple) {
      warning.textContent = L("Envoyez ou retirez d’abord la demande déjà dans le chat.",
        "Send or clear the review already in the chat first.");
      return;
    }
    if (input.maxLength > 0 && value.length > input.maxLength) {
      warning.textContent = L("Raccourcissez les consignes.","Shorten the instructions.");
      return;
    }
    if (native) selectForReview(conv, file, request);
    box.close();
    input.value = value;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus();
    input.setSelectionRange(value.length,value.length);
    drafts.delete(file);
  },"btn-primary");
  let at = 0;
  const tabs = pages.map(({n,url})=>h("button",{type:"button","aria-label":unit+" "+n},
    h("img",{src:url,alt:"",loading:"lazy",onerror:e=>e.currentTarget.remove()}), h("span",{text:n})));
  const rail = h("nav",{"aria-label":L("Aperçus","Previews")},tabs);
  const nav = (label,delta)=>button("btn-outline btn-icon btn-small","chevron",label,()=>go(at+delta));
  const prev = nav(L(unit+" précédente","Previous "+unit.toLowerCase()),-1);
  const next = nav(L(unit+" suivante","Next "+unit.toLowerCase()),1);
  const zoom = btn("150 %",()=>{
    const active = stage.classList.toggle("dr-zoom");
    zoom.textContent = active ? "100 %" : "150 %";
    zoom.setAttribute("aria-pressed",String(active));
  });
  zoom.title = "Zoom";
  zoom.setAttribute("aria-pressed","false");
  function refresh(){
    apply.disabled = !notes.size || !file.data;
    warning.textContent = !file.data ? L("Fichier indisponible","File unavailable") :
      notes.size ? L("Consignes en brouillon","Draft instructions")+" · "+notes.size :
      L("À valider dans le chat","Review in the chat before sending");
    tabs.forEach((b,i)=>{
      const n = pages[i].n;
      b.lastChild.textContent = n + (notes.has(n) ? " •" : "");
      b.setAttribute("aria-label",unit+" "+n+(notes.has(n)?L(", annotée",", annotated"):""));
    });
  }
  function go(i){
    at = Math.max(0,Math.min(pages.length-1,i));
    draft.at = at;
    const pg = pages[at];
    count.textContent = pg ? unit+" "+pg.n+" / "+total :
      (slides ? L("Toute la présentation","Entire presentation") : L("Tout le document","Entire document"));
    zoom.disabled = !pg;
    stage.replaceChildren(pg ? h("img",{src:pg.url,alt:pg.text || count.textContent,onerror:e=>{
      if (stage.contains(e.currentTarget)) {
        stage.replaceChildren(empty);
        zoom.disabled = true;
      }
    }}) : empty);
    note.value = notes.get(pg?.n || 0) || "";
    note.setAttribute("aria-label",count.textContent);
    prev.disabled = at === 0;
    next.disabled = at === pages.length-1;
    tabs.forEach((b,j)=>b.setAttribute("aria-current",String(at===j)));
    tabs[at]?.scrollIntoView({block:"nearest",inline:"nearest"});
    stage.scrollTo(0,0);
    refresh();
  }
  tabs.forEach((b,i)=>b.onclick=()=>go(i));
  note.oninput = ()=>{
    const n = pages[at]?.n || 0;
    if (note.value.trim()) notes.set(n,note.value); else notes.delete(n);
    refresh();
  };
  const presets = [[L("Alléger","Shorten"),L("Raccourcis le texte sans perdre les chiffres.","Shorten the text and retain the figures.")],
    [L("Mise en page","Layout"),L("Clarifie la hiérarchie et corrige les alignements.","Improve hierarchy and alignment.")],
    [L("Relire","Proofread"),L("Corrige les fautes en gardant mon ton.","Proofread while keeping my tone.")]];
  const controls = file.data ? [
      h("div",{},presets.map(([label,txt])=>btn(label,()=>{
        const value = [note.value,txt].filter(Boolean).join(" ");
        if (value.length > note.maxLength) {
          warning.textContent = L("Raccourcissez les consignes.","Shorten the instructions.");
          return;
        }
        note.value = value;
        note.oninput(); note.focus();
      },"btn-outline"))),note,warning,apply] : [warning];
  box.append(h("header",{},h("div",{class:"dr-title"},
      h("strong",{text:title,title}), subtitle && h("small",{text:subtitle,title:subtitle})),
    save && btn(L("Télécharger","Download"),save),
    btn(L("Fermer","Close"),()=>box.close(),"btn-outline")));
  if (pages.length) box.append(rail);
  box.append(stage,h("aside",{},
    h("div",{},pages.length ? [prev,count,next,zoom] : count),
    pages.length > 0 && total > pages.length && h("small",{class:"dr-part",text:L("Aperçu partiel","Partial preview")}),
    controls));
  box.onkeydown = e=>{
    if (!pages.length || e.target === note || e.altKey || e.ctrlKey || e.metaKey) return;
    if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); go(at+(e.key==="ArrowLeft"?-1:1)); }
  };
  box.onclose = ()=>box.remove();
  document.body.append(box);
  box.showModal();
  go(draft.at);
}
