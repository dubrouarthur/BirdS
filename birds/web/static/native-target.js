import { h,button,toast } from "./core.js";
import { sheet } from "./lazy.js";
import { highlight } from "./native-text.js";

export const ordered = notes => [...notes].filter(([,v]) => v.trim()).sort(([a],[b]) => a-b);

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

// Use the addresses in read_file, never a guessed Word page or the editor's XML hash.
// Only the location enters the instruction. Document text remains untrusted file data.
export function locationOf(b,range,en) {
  const shape=/^s\d+:\d+$/;
  let id=b.mapId;
  if (shape.test(b.id)) id=b.id.replace(":",".");
  if (shape.test(b.table)) id=b.table.replace(":",".")+".r"+(b.row+1)+".c"+(b.col+1);
  if (!/^(?:p\d+|s\d+\.\d+|(?:t\d+|s\d+\.\d+)\.r\d+\.c\d+)$/.test(id)) return "";
  const {start,end}=range;
  if (!(start>=0 && start<end && end<=b.text.length)) return "";
  const count=i=>[...b.text.slice(0,i)].length;
  const span=(count(start)+1)+"–"+count(end);
  return en ? "Only characters "+span+" of ["+id+"]" : "Uniquement les caractères "+span+" de ["+id+"]";
}

export function targetBar({box,L,review,draft,prepare,get}) {
  review.addEventListener("click",event=>{
    const {b,range,field}=get();
    if (!field || !range || !box.classList.contains("ne-editing")) return;
    event.stopImmediatePropagation();
    if(draft.notes.size) return toast(L("Terminez d’abord les consignes déjà préparées pour ce fichier.",
      "Finish the notes already prepared for this file first."));
    const label=locationOf(b,range,L(false,true));
    if(!label) return toast(L("Ce passage ne peut pas être ciblé. Placez le curseur sans sélection pour une demande générale.",
      "This selection cannot be targeted. Click without selecting to review the file."));
    const styled=sheet("native-target.css");
    const quote=b.text.slice(range.start,range.end);
    const input=h("textarea",{rows:2,maxlength:900,"aria-label":L("Consigne pour la sélection","Instruction for selection"),
      placeholder:L("Que faut-il changer dans ce passage ?","What should change in this passage?")});
    const warning=h("small",{role:"status"});
    function close(){
      panel.remove();
      box.removeEventListener("pointerdown",outside,true);
      box.removeEventListener("focusin",outside,true);
    }
    function cancel(){
      close();
      field.focus({preventScroll:true});
      highlight(field,range);
    }
    const outside=e=>{if(!panel.contains(e.target))close()};
    const apply=button("btn-primary btn-small","spark",L("Ajouter au chat","Add to chat"),()=>{
      const msg=label+" — "+input.value.trim();
      prepare(new Map([[0,msg]]),warning);
    });
    const panel=h("section",{class:"nt-selection",onkeydown:e=>{
      e.stopPropagation();
      if(e.key==="Escape"){e.preventDefault();cancel()}
      if(e.key==="Enter" && (e.ctrlKey || e.metaKey)) apply.click();
    }},h("div",{},h("q",{text:quote}),button("btn-icon btn-quiet","cross",L("Annuler","Cancel"),cancel)),
    input,h("div",{},warning,apply));
    if(draft.target?.label===label) input.value=draft.target.value;
    apply.disabled=!input.value.trim();
    input.oninput=()=>{
      draft.target={label,value:input.value};
      apply.disabled=!input.value.trim();
    };
    box.append(panel);
    input.focus({preventScroll:true});
    styled.then(()=>{
      if(panel.isConnected) field.scrollIntoView({block:"center",behavior:"instant"});
    }).catch(()=>{});
    box.addEventListener("pointerdown",outside,true);
    box.addEventListener("focusin",outside,true);
  },true);
}
