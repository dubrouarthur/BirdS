// Paragraph formatting is independent of the selected character range. A slide
// object is positioned in paper coordinates, never in CSS pixels.
import { h } from "./core.js";

export function layoutTools({L,slides,controls,change,selected}) {
  const href = new URL("./native-layout.css",import.meta.url).href;
  if (!document.querySelector('link[href="'+href+'"]'))
    document.head.append(h("link",{rel:"stylesheet",href}));
  const menu = (cls,label,options,apply) => h("select",{class:cls,title:label,"aria-label":label,
    onchange:e=>apply(e.target.value)},Object.entries(options).map(([value,text])=>h("option",{value,text})));
  const style = menu("ne-paragraph",L("Style de paragraphe","Paragraph style"),{
    "":L("Style","Style"),normal:"Normal",title:L("Titre","Title"),heading1:L("Titre 1","Heading 1"),
    heading2:L("Titre 2","Heading 2"),heading3:L("Titre 3","Heading 3"),
    bullet:L("• Puces","• Bullets"),number:L("1. Numéros","1. Numbers")
  },value=>{if (value) change({paragraphStyle:value})});
  style.options[0].disabled=true;
  const alignments = {left:L("Aligner à gauche","Align left"),center:L("Centrer","Center"),
    right:L("Aligner à droite","Align right"),justify:L("Justifier","Justify")};
  const buttons = Object.entries(alignments).map(([align,title])=>h("button",{
    type:"button",class:"ne-align",title,"aria-label":title,"data-align":align,
    onpointerdown:e=>e.preventDefault(), onclick:()=>change({align}),
  },h("span",{"aria-hidden":"true"},[0,1,2,3].map(()=>h("i")))));
  const group=h("div",{role:"group",class:"ne-alignments","aria-label":L("Alignement","Alignment")},buttons);
  const fill=h("input",{type:"color","aria-label":L("Fond de forme","Shape fill"),
    onchange:()=>change({fill:fill.value})});
  const paint=h("label",{class:"ne-paint"},L("Fond","Fill"),fill);
  const arrange=menu("ne-arrange",L("Position sur la diapositive","Position on slide"),{
    "":L("Position","Position"),middle:L("Au centre","Center on slide"),left:L("À gauche","Left"),
    center:L("Centrer en largeur","Center horizontally"),right:L("À droite","Right"),
    top:L("En haut","Top"),half:L("Centrer en hauteur","Center vertically"),bottom:L("En bas","Bottom"),
  },v=>{
    const b=selected();
    if (!v || !b || b.table) return;
    const x=Math.max(0,1-b.w), y=Math.max(0,1-b.h);
    change({middle:{x:x/2,y:y/2},left:{x:0},center:{x:x/2},right:{x},top:{y:0},half:{y:y/2},bottom:{y}}[v]);
  });
  arrange.options[0].disabled=true;
  controls.append(...(slides?[group,paint,arrange]:[style,group]));
  return b=>{
    const text=b?.kind==="text";
    for (const btn of buttons) {
      btn.disabled=!text;
      btn.setAttribute("aria-pressed",String(text && b.align===btn.dataset.align));
    }
    if (!slides) {
      style.disabled=!text;
      style.value=text ? b.paragraphStyle || "normal" : "";
    } else {
      group.hidden=!!b?.preset;
      paint.hidden=!b?.preset;
      fill.value=b?.fill || "#ffffff";
      arrange.value="";
      arrange.hidden=false;
      arrange.disabled=!b || !!b.table;
    }
  };
}

export function paragraph(node,b){
  if (!b.paragraphStyle) return;
  // CSS counters restart after any intervening non-list block.
  node.dataset.paragraph=b.paragraphStyle;
}

export function textLook(b){
  const levels={title:24,heading1:19,heading2:16,heading3:14};
  const size=levels[b.paragraphStyle] || (!b.paragraphStyle && /title|heading|titre/i.test(b.style||"") ? 18 : 0);
  return {heading:!!size,point:size||12};
}

// Edit-time outline. Never display a stale slide preview for a modified page.
export function navigatorFor({box,L,slides,pages,total,jump}) {
  const nav=h("nav",{class:"ne-outline","aria-label":slides?L("Diapositives","Slides"):L("Plan","Outline")});
  const shots=new Map(pages.map(p=>[p.n,p.url]));
  box.append(nav);
  return (items,edits,page)=>{
    const rows=[];
    if (slides) {
      const dirty=new Set(), titles=new Map();
      for (const b of items) {
        if (b.text && !titles.has(b.page)) titles.set(b.page,b.text);
        if (edits.has(b.id)) dirty.add(b.page);
      }
      for (let n=1;n<=total;n++) {
        const title=titles.get(n)?.slice(0,100) || L("Diapositive","Slide");
        const src=!dirty.has(n) && shots.get(n);
        rows.push(h("button",{type:"button",title,"aria-current":String(n===page),onclick:()=>jump(n)},
          src && h("img",{src,alt:"",loading:"lazy"}), h("span",{text:n+" · "+title})));
      }
    } else for (const b of items) {
      if (b.text && /^(title|heading[123])$/.test(b.paragraphStyle))
        rows.push(h("button",{type:"button",text:b.text.slice(0,100),"data-level":b.paragraphStyle,onclick:()=>jump(b.id)}));
    }
    nav.replaceChildren(...rows);
    nav.hidden=rows.length<2;
    const active=nav.querySelector('[aria-current=true]');
    if (active && !nav.hidden) nav.scrollTop=active.offsetTop-nav.clientHeight/2;
  };
}
