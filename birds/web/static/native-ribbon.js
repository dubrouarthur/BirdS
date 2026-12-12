// Reuse the workbook frame. A tab changes the controls, never the active file.
import { h,button,icon } from "./core.js";
import { office } from "./made-data.js";

export function heading(file,title,subtitle,slides,L) {
  const href=new URL("./native-ribbon.css",import.meta.url).href;
  if (!document.querySelector('link[href="'+href+'"]')) document.head.append(h("link",{rel:"stylesheet",href}));
  const version=office(file.name).version;
  return [
    h("span",{class:"wb-badge "+(slides?"nr-slide":"nr-doc"),"aria-hidden":"true"},
      icon(slides?"make_slides":"make_document")),
    h("div",{class:"dr-title"},h("strong",{class:"wb-vtitle",text:title,title}),
      subtitle && h("small",{class:"nr-sub",text:subtitle,title:subtitle})),
    version && h("span",{class:"wb-chip wb-ver",text:"v"+version,title:L("Version ","Version ")+version}),
  ];
}

export function ribbon({L,box,controls,save,mode,slides,selectPage,back,forward}) {
  const bar=h("div",{class:"ne-mode",role:"group","aria-label":L("Ruban","Ribbon")});
  const top=h("div",{class:"ne-top"},bar,controls);
  const tab=(cls,name,action,symbol)=>button("btn-quiet btn-small nr-tab "+cls,symbol,name,action,
    {onpointerdown:e=>e.preventDefault(),title:name});
  const home=tab("ne-edit",L("Accueil","Home"),()=>choose(false));
  const insert=tab("ne-insert-tab",L("Insertion","Insert"),()=>choose(true));
  const review=tab("ne-review",L("Avec Bird","Ask Bird"),()=>{
    if (box.classList.contains("ne-editing")) mode(false);
    box.querySelector("aside textarea")?.focus({preventScroll:true});
  },"spark");
  review.setAttribute("aria-label",review.title);
  bar.append(home,insert,review);
  if (slides) bar.append(selectPage);
  bar.append(save);
  const edits=h("div",{class:"wb-fgroup nr-history"},back,forward);
  controls.prepend(edits,h("span",{class:"wb-fsep","aria-hidden":"true"}));
  function choose(inserting) {
    if (!box.classList.contains("ne-editing")) mode(true);
    sync(true,inserting);
  }
  function sync(editing,inserting=false) {
    for (const [btn,on] of [[home,editing&&!inserting],[insert,inserting],[review,!editing]]) {
      btn.setAttribute("aria-pressed",String(on));
    }
    controls.classList.toggle("nr-inserting",inserting);
    if (!inserting) {
      const toggle=controls.querySelector(".ne-structure[aria-expanded=true]");
      if (toggle) toggle.click();
    }
  }
  return {top,review,sync};
}
