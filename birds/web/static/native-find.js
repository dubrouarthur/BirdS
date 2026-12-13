import {h,button} from "./core.js";
import {sheet} from "./lazy.js";
import {matcher} from "./canvas-find.js";
import {highlight,rebase} from "./native-text.js";
import {replacements} from "./native-replace.js";

// Mark one occurrence without rewriting editable text or splitting styled runs.
function mark(field,start,end){
  const range=document.createRange(), walker=document.createTreeWalker(field,NodeFilter.SHOW_TEXT);
  let p=0;
  for(let n=walker.nextNode();n;n=walker.nextNode()){
    if(p<=start && start<p+n.length)range.setStart(n,start-p);
    if(p+n.length>=end){
      range.setEnd(n,end-p);
      return range;
    }
    p+=n.length;
  }
}

export function wordSearch({box,stage,controls,save,L,change,batch,active}){
  sheet("native-find.css").catch(()=>{});
  const tool=(name,symbol,label,fn)=>button("btn-quiet btn-icon nw-"+name,symbol,label,fn);
  const label=L("Rechercher et remplacer","Find and replace");
  const toggle=tool("find","search",label,()=>bar.hidden?open():close(true));
  toggle.setAttribute("aria-expanded","false");
  toggle.title=label+" (Ctrl+F)";
  toggle.hidden=!box.classList.contains("ne-editing");
  save.before(toggle);
  const input=(name,action)=>h("input",{"aria-label":name,placeholder:name,autocomplete:"off",spellcheck:"false",oninput:action});
  const query=input(L("Rechercher","Find"),()=>scan(0));
  const by=input(L("Remplacer par","Replace with"),enable);
  const count=h("span",{role:"status"});
  const prev=tool("prev","chevron",L("Précédent","Previous"),()=>scan(index-1));
  const next=tool("next","chevron",L("Suivant","Next"),()=>scan(index+1));
  const cancel=tool("cancel","cross",L("Fermer la recherche","Close search"),()=>close(true));
  const apply=button("btn-small nw-replace",null,L("Remplacer","Replace"),replace);
  const all=button("btn-small btn-quiet nw-all",null,L("Tout","All"),replaceAll);
  all.title=L("Tout remplacer","Replace all");
  all.setAttribute("aria-label",all.title);
  const bar=h("div",{class:"nw-search",role:"search","aria-label":label,hidden:true},
    h("div",{},query,count,prev,next,cancel),h("div",{},by,apply,all));
  controls.before(bar);
  let index=0,hit,writing,total=0,uniform;
  function enable(){
    apply.disabled=!hit || by.value===hit.value;
    all.disabled=total<2 || uniform===by.value;
  }
  function clear(){
    CSS.highlights?.delete("nw-hit");
    hit?.field.classList.remove("nw-mark");
  }
  function scan(at,changed,offset){
    clear();
    const rx=matcher(query.value);
    // Keep an index per paragraph, even when a short query matches every letter.
    const blocks=[];
    uniform=undefined;
    let n=0;
    if(rx)for(const field of stage.querySelectorAll(".ne-text")){
      const text=field.textContent, matches=text.match(rx), size=matches?.length || 0;
      if(size && !n)uniform=matches[0];
      if(matches?.some(m=>m!==uniform))uniform=null;
      // Continue after the new wording, even if it includes the search term.
      if(field===changed)at=n+(text.slice(0,offset).match(rx)?.length || 0);
      if(size)blocks.push({field,base:n});
      n+=size;
    }
    total=n;
    index=n?(at+n)%n:0;
    count.textContent=n?(index+1)+" / "+n:rx?"0 / 0":"";
    prev.disabled=next.disabled=n<2;
    hit=null;
    if(n){
      const block=blocks.findLast(b=>b.base<=index);
      let j=block.base;
      for(const m of block.field.textContent.matchAll(rx)){
        if(j++!==index)continue;
        hit={field:block.field,start:m.index,end:m.index+m[0].length,value:m[0]};
        break;
      }
    }
    enable();
    if(!hit)return;
    const {field,start,end}=hit;
    const range=mark(field,start,end);
    if(CSS.highlights)CSS.highlights.set("nw-hit",new Highlight(range));
    else field.classList.add("nw-mark");
    const r=range.getBoundingClientRect(), view=stage.getBoundingClientRect();
    if(r.top<view.top+8 || r.bottom>view.bottom-8)
      stage.scrollTop+=r.top-view.top-(view.height-r.height)/2;
  }
  function replaceAll(){
    if(!hit || all.disabled)return;
    const patches=replacements(batch,matcher(query.value),by.value);
    if(!patches){
      by.setCustomValidity(L("Le texte obtenu est trop long.","The resulting text is too long."));
      by.reportValidity();
      by.setCustomValidity("");
      return;
    }
    if(batch.apply(null,patches)){
      close(false);
      const field=batch.nodes.get(patches[0].id).querySelector(".ne-text");
      field.focus({preventScroll:true});
      field.scrollIntoView({block:"nearest"});
    }
  }
  function replace(){
    if(apply.disabled || !hit)return;
    const {field,start,end,value}=hit;
    if(!stage.contains(field) || field.textContent.slice(start,end)!==value)return scan(0);
    // Focusing the field selects the block in the native editor. One replacement, one undo.
    writing=true;
    field.focus({preventScroll:true});
    const b=active();
    if(document.activeElement===field && b?.text===field.textContent){
      const text=b.text.slice(0,start)+by.value+b.text.slice(end);
      const inline=rebase(b.inline,b.text,text);
      change({text,inline:inline?.length?inline:undefined});
    }
    writing=false;
    by.focus({preventScroll:true});
    scan(index,field,start+by.value.length);
  }
  function open(){
    if(!bar.hidden){query.select();return}
    const sel=getSelection();
    if(!sel.isCollapsed && stage.contains(sel.anchorNode) && stage.contains(sel.focusNode))
      query.value=sel.toString();
    box.querySelector(".ne-edit").click();
    controls.hidden=true;
    bar.hidden=false;
    toggle.setAttribute("aria-expanded","true");
    query.focus(); query.select();
    scan(0);
  }
  function close(focus){
    clear();
    toggle.setAttribute("aria-expanded","false");
    bar.hidden=true;
    controls.hidden=!box.classList.contains("ne-editing");
    if(focus){
      if(hit && stage.contains(hit.field)){
        hit.field.focus({preventScroll:true});
        highlight(hit.field,hit);
        hit.field.scrollIntoView({block:"nearest"});
      }else toggle.focus();
    }
    hit=null;
  }
  function key(e){
    if(toggle.hidden || controls.parentElement.inert || e.isComposing)return;
    if((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase()==="f")open();
    else if(bar.hidden)return;
    else if(e.key==="Escape")close(true);
    else if(e.key==="Enter" && e.target===query)scan(index+(e.shiftKey?-1:1));
    else if(e.key==="Enter" && e.target===by)replace();
    else return;
    e.preventDefault(); e.stopPropagation();
  }
  function leave(e){
    if(!bar.hidden && !writing && !bar.contains(e.target) && !toggle.contains(e.target))close(false);
  }
  box.addEventListener("keydown",key,true);
  box.addEventListener("focusin",leave);
  box.addEventListener("pointerdown",leave,true);
  return {
    sync(edit){
      toggle.hidden=!edit;
      if(!edit && !bar.hidden)close(false);
    },
    dispose(){
      clear();
      box.removeEventListener("keydown",key,true);
      box.removeEventListener("focusin",leave);
      box.removeEventListener("pointerdown",leave,true);
    }
  };
}
