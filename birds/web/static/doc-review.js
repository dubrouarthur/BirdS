// The review stays with this answer in memory. Only the user's notes enter the composer.
import { h, state, button } from "./core.js";
import { mediaUrl } from "./previews.js";

const drafts = new WeakMap();
export function reviewText(name, notes, slides, en) {
  const unit = slides ? (en ? "Slide" : "Diapositive") : "Page";
  const lines = [...notes].filter(([,v]) => v.trim()).sort(([a],[b]) => a-b).map(([n,v]) => unit+" "+n+" — "+v.trim());
  if (!lines.length) return "";
  return [(en ? "Edit" : "Modifie")+' « '+name+' ».', ...lines, en ?
    "Preserve the rest and return a new editable version." :
    "Conserve le reste et fournis une nouvelle version modifiable."].join("\n");
}

export function openReview(file, save, conv) {
  if (conv !== state.conv) return;
  const p = file.preview, slides = p.kind === "slides", en = state.prefs.lang === "en";
  const L = (fr, eng) => en ? eng : fr;
  const pages = (slides ? p.slides : p.pages).map((pg,i) => {
    const shot = slides ? pg.shapes?.find(s => s.img) : pg;
    return { n:i+1, url:mediaUrl(p.media, shot?.img), text:shot?.alt || pg.title || "" };
  }).filter(x => x.url);
  if (!pages.length) return;
  const draft = drafts.get(file) || {at:0, notes:new Map()};
  const {notes} = draft;
  drafts.set(file, draft);
  const title = p.title || file.name;
  const box = h("dialog",{class:"dr", "aria-label":title});
  const btn = (label, fn, cls="btn-quiet") => button(cls+" btn-small", null, label, fn);
  const unit = slides ? L("Diapositive","Slide") : "Page";
  const image = h("img",{});
  const stage = h("div",{class:"dr-stage",tabindex:0},image);
  const count = h("strong",{"aria-live":"polite"});
  const note = h("textarea",{rows:4,maxlength:1200,placeholder:L("Que faut-il changer ici ?","What should change here?")});
  const warning = h("small",{role:"status"});
  const apply = btn(L("Préparer la demande","Prepare request"),()=>{
    const input = document.getElementById("composer-input");
    if (!input || input.disabled || state.conv !== conv) {
      warning.textContent = L("La conversation est indisponible.","Conversation unavailable.");
      return;
    }
    const value = [input.value, reviewText(file.name, notes, slides, en)].filter(Boolean).join("\n\n");
    if (input.maxLength > 0 && value.length > input.maxLength) {
      warning.textContent = L("Raccourcissez les consignes.","Shorten the instructions.");
      return;
    }
    box.close();
    input.value = value;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus();
    input.setSelectionRange(value.length,value.length);
    drafts.delete(file);
  },"btn-primary");
  let at = 0;
  const tabs = pages.map(({n,url})=>h("button",{type:"button","aria-label":unit+" "+n},
    h("img",{src:url,alt:"",loading:"lazy"}), h("span",{text:n})));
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
      L("Consignes en brouillon","Draft instructions")+" · "+notes.size;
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
    count.textContent = unit+" "+pg.n+" / "+(p.total || pages.length);
    image.src = pg.url;
    image.alt = pg.text || count.textContent;
    note.value = notes.get(pg.n) || "";
    note.setAttribute("aria-label",count.textContent);
    prev.disabled = at === 0;
    next.disabled = at === pages.length-1;
    tabs.forEach((b,j)=>b.setAttribute("aria-current",String(at===j)));
    tabs[at].scrollIntoView({block:"nearest",inline:"nearest"});
    stage.scrollTo(0,0);
    refresh();
  }
  tabs.forEach((b,i)=>b.onclick=()=>go(i));
  note.oninput = ()=>{
    const n = pages[at].n;
    if (note.value.trim()) notes.set(n,note.value); else notes.delete(n);
    refresh();
  };
  const presets = [[L("Alléger","Shorten"),L("Raccourcis le texte sans perdre les chiffres.","Shorten the text and retain the figures.")],
    [L("Mise en page","Layout"),L("Clarifie la hiérarchie et corrige les alignements.","Improve hierarchy and alignment.")],
    [L("Relire","Proofread"),L("Corrige les fautes en gardant mon ton.","Proofread while keeping my tone.")]];
  box.append(h("header",{},h("strong",{text:title}),save && btn(L("Télécharger","Download"),save),
    btn(L("Fermer","Close"),()=>box.close(),"btn-outline")),rail,stage,
    h("aside",{},h("div",{},prev,count,next,zoom),
      p.total>pages.length && h("small",{class:"dr-part",text:L("Aperçu partiel","Partial preview")}),
      h("div",{},presets.map(([label,txt])=>btn(label,()=>{
        note.value = [note.value,txt].filter(Boolean).join(" ").slice(0,1200);
        note.oninput(); note.focus();
      },"btn-outline"))),note,warning,apply));
  box.onkeydown = e=>{
    if (e.target === note || e.altKey || e.ctrlKey || e.metaKey) return;
    if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); go(at+(e.key==="ArrowLeft"?-1:1)); }
  };
  box.onclose = ()=>box.remove();
  document.body.append(box);
  box.showModal();
  go(draft.at);
}
