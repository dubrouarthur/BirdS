// One editable field. The small slide retains a non-interactive preview.
import { h,button } from "./core.js";
import { sheet } from "./lazy.js";
import { wordBar } from "./native-word.js";

export function contextBar({box,stage,slides,selectPage,L,controls,review,total,insert,change,batch}){
  sheet("native-context.css").catch(()=>{});
  if(!slides) return wordBar({box,stage,L,controls,review,insert,change,batch});
  box.classList.add("nc-deck");
  const tool=(name,symbol,label,action)=>button("btn-quiet btn-icon nc-"+name,symbol,label,action);
  const palette=h("div",{class:"nc-format",role:"group","aria-label":L("Texte","Text")});
  for(const name of ["input[type=number]",".ne-bold",".ne-italic",".ne-underline","input[type=color]",".ne-alignments"]){
    palette.append(controls.querySelector(name));
  }
  const quick=button("btn-quiet btn-small nc-quick","plus",L("Diapositive","Slide"),()=>{
    box.querySelector(".ne-insert-tab").click();
    controls.querySelector(".ne-structure").click();
  });
  quick.setAttribute("aria-label",L("Ajouter une diapositive","Add slide"));
  const play=tool("play","play",L("Présenter","Present"),()=>show(true));
  controls.append(palette,quick,play);
  const copy=h("div",{class:"nc-copy",inert:true,"aria-hidden":"true"});
  let frame,target,presenting=false,expanded=false;
  const previous=tool("previous","chevron",L("Diapositive précédente","Previous slide"),()=>jump(-1));
  const next=tool("next","chevron",L("Diapositive suivante","Next slide"),()=>jump(1));
  const counter=h("span",{class:"nc-count","aria-live":"polite"});
  const text=button("btn-quiet btn-small nc-text","plus",L("Texte","Text"),()=>{
    box.querySelector(".ne-edit").click(); insert();
  });
  const ask=button("btn-quiet btn-small nc-ask","spark",L("Avec Bird","Ask Bird"),()=>review.click());
  const stop=tool("stop","cross",L("Quitter le diaporama","Exit presentation"),()=>show(false));
  const dock=h("div",{class:"nc-dock",role:"group","aria-label":L("Diaporama","Presentation")},
    previous,counter,next,text,ask,stop);
  box.append(dock);
  function jump(direction){
    const value=Number(selectPage.value)+direction;
    if(value<1 || value>total) return;
    selectPage.value=value;
    selectPage.dispatchEvent(new Event("change"));
    if(presenting) stop.focus({preventScroll:true});
  }
  function show(on){
    const size=box.querySelector(".dr-size");
    if(on) {
      expanded=!box.matches(":modal") && !!size?.offsetWidth;
      if(expanded) size.click();
    }
    presenting=on;
    stage.inert=on;
    box.classList.toggle("nc-show",on);
    if(!on && expanded && box.matches(":modal")) size.click();
    (on?stop:play).focus({preventScroll:true});
    position();
  }
  function key(e){
    if(!presenting) return;
    const k=e.key;
    if(k==="Tab"||k==="Enter"||k===" ") return;
    e.stopPropagation();
    e.preventDefault();
    if(k==="Escape") show(false);
    if(k==="ArrowRight"||k==="PageDown") jump(1);
    if(k==="ArrowLeft"||k==="PageUp") jump(-1);
  }
  box.addEventListener("keydown",key,true);
  function position(){
    cancelAnimationFrame(frame);
    frame=requestAnimationFrame(()=>{
      if(target && innerWidth<510 && target===document.activeElement) {
        if(target.nextSibling!==copy) target.after(copy);
        stage.scrollTop=0;
        copy.style.cssText=target.style.cssText;
        copy.replaceChildren(...target.cloneNode(true).childNodes);
      }
      if(presenting || !target?.isConnected || !box.classList.contains("ne-editing") ||
        box.clientWidth<510 || controls.classList.contains("nr-inserting")){
        palette.classList.remove("nc-floating"); return;
      }
      const r=target.getBoundingClientRect(),area=stage.getBoundingClientRect(),base=box.getBoundingClientRect();
      const slide=target.closest(".ne-slide").getBoundingClientRect();
      const y=slide.top>=area.top+68 ? slide.top-61 :
        slide.bottom+65<area.bottom ? slide.bottom+12 :
        r.top>=area.top+82 ? r.top-77 : r.bottom+24;
      const fits=y>=area.top+4 && y+49<area.bottom && r.bottom>area.top && r.top<area.bottom;
      palette.classList.toggle("nc-floating",fits);
      if(!fits)return;
      const w=palette.offsetWidth;
      palette.style.left=Math.max(area.left+6,Math.min(area.right-w-6,r.left+(r.width-w)/2))-base.left+"px";
      palette.style.top=y-base.top+"px";
    });
  }
  const observer=new ResizeObserver(position);
  observer.observe(stage);
  stage.addEventListener("scroll",position);
  return {
    update(field){
      target=field;
      previous.disabled=Number(selectPage.value)<=1;
      next.disabled=Number(selectPage.value)>=total;
      const n=selectPage.value+" / "+total;
      if(counter.textContent!==n) counter.textContent=n;
      ask.disabled=review.disabled;
      palette.classList.toggle("nc-empty",!field);
      position();
    },
    dispose(){
      cancelAnimationFrame(frame);
      observer.disconnect();
      stage.removeEventListener("scroll",position);
      box.removeEventListener("keydown",key,true);
    }
  };
}
