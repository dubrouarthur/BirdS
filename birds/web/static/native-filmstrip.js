// Use the original render while it is accurate. With edits or missing renders,
// draw the actual objects in slide coordinates, including embedded pictures.
import { h, b64ToBytes } from "./core.js";
import { sheet } from "./lazy.js";

function sketch(items,pictures,width,drawChart) {
  const part=document.createDocumentFragment();
  for (const b of items) {
    const thumb=b.imageData || b.thumb || b.thumbnail;
    let el;
    if (thumb && /^data:image\/(?:png|jpeg);base64,/.test(thumb)) {
      if (!pictures.has(thumb)) {
        const bytes=b64ToBytes(thumb.split(",")[1]);
        pictures.set(thumb,URL.createObjectURL(new Blob([bytes],{type:thumb.slice(5,thumb.indexOf(";"))})));
      }
      el=h("img",{src:pictures.get(thumb),alt:"",loading:"lazy"});
      if (b.imageData) el.style.objectFit="cover";
    } else if (b.chart) {
      el=h("i");
      drawChart(el,b);
    } else {
      el=h("i",{text:b.text?.slice(0,300)});
      Object.assign(el.style,{backgroundColor:b.fill || "",color:b.color || "#182536",
        borderRadius:b.preset==="ellipse"?"50%":"",fontSize:(b.size||18)*100/width+"cqw",
        fontWeight:b.bold?"bold":"",textAlign:b.align || ""});
    }
    Object.assign(el.style,{left:b.x*100+"%",top:b.y*100+"%",width:b.w*100+"%",height:b.h*100+"%"});
    part.append(el);
  }
  return part;
}

export function filmstrip({box,L,pages,total,source,pictures,jump}){
  const shots=new Map(pages.map(p=>[p.n,p.url]));
  const nav=h("nav",{class:"ne-outline nf-strip",id:"nf-slides","aria-label":L("Diapositives","Slides")});
  nav.style.setProperty("--nf-ratio",String(source.aspect||16/9));
  const toggle=h("button",{class:"nf-toggle",type:"button","aria-controls":nav.id,onclick:()=>{
    nav.hidden=!nav.hidden;
    label();
    if (!nav.hidden) reveal();
  }});
  function label(){
    toggle.title=nav.hidden?L("Afficher les miniatures","Show thumbnails"):L("Masquer les miniatures","Hide thumbnails");
    toggle.setAttribute("aria-label",toggle.title);
    toggle.setAttribute("aria-expanded",String(!nav.hidden));
  }
  function choose(i){
    jump(i+1);
    buttons[i].focus({preventScroll:true});
  }
  const buttons=Array.from({length:total},(_,i)=>h("button",{type:"button",onclick:()=>choose(i)},
    h("b",{text:i+1}),h("em",{"aria-hidden":"true"}),h("small")));
  nav.append(...buttons);
  box.append(nav);
  box.querySelector(".nc-dock").prepend(toggle);
  label();
  let active;
  function reveal(){
    if (nav.clientWidth) active?.scrollIntoView({block:"nearest",inline:"nearest"});
  }
  // Build plots only for thumbnails near the viewport. Keep hidden pages
  // cheap, including during edits to another slide in a long presentation.
  const pending=new WeakMap();
  const plots=new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries) if(isIntersecting){
      plots.unobserve(target);
      const b=pending.get(target);
      import("./native-chart.js").then(m=>{
        if(target.isConnected) m.plot(target,b,source.aspect,L("fr","en"));
      }).catch(()=>{});
    }
  },{root:nav,rootMargin:"200px"});
  const drawChart=(el,b)=>{ pending.set(el,b); plots.observe(el); };
  const observer=new ResizeObserver(reveal);
  observer.observe(nav);
  sheet("native-filmstrip.css");
  nav.onkeydown=e=>{
    const i=buttons.indexOf(e.target);
    const n={ArrowRight:i+1,ArrowDown:i+1,ArrowLeft:i-1,ArrowUp:i-1,Home:0,End:total-1}[e.key];
    if (i<0 || !Number.isInteger(n) || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    if (buttons[n]) choose(n);
  };
  function render(items,edits,page){
    const groups=new Map(),dirty=new Set();
    for (const b of items) {
      if (!groups.has(b.page)) groups.set(b.page,[]);
      groups.get(b.page).push(b);
      if (edits.has(b.id)) dirty.add(b.page);
    }
    buttons.forEach((btn,i)=>{
      const n=i+1,modified=dirty.has(n);
      btn.tabIndex=n===page?0:-1;
      btn.setAttribute("aria-current",String(n===page));
      const frame=btn.querySelector("em"),caption=btn.querySelector("small");
      if (btn.title && modified===btn.hasAttribute("data-edited") && (!modified || n!==page)) return;
      const blocks=groups.get(n)||[];
      const title=blocks.find(b=>b.text?.trim())?.text.slice(0,90) || "";
      const unit=L("Diapositive "+n+" sur ","Slide "+n+" of ")+total;
      btn.toggleAttribute("data-edited",modified);
      caption.textContent=title;
      btn.title=unit+(title?" · "+title:"")+(modified?L(" · Modifiée"," · Edited"):"");
      btn.setAttribute("aria-label",btn.title);
      frame.style.backgroundColor=source.backgrounds?.[n] || "#fff";
      for(const child of frame.children) plots.unobserve(child);
      const fallback=()=>sketch(blocks,pictures,source.widthPt||960,drawChart);
      const src=!modified && shots.get(n);
      frame.replaceChildren(src?h("img",{src,alt:"",loading:"lazy",onerror:e=>{
        if (e.target.parentNode===frame) frame.replaceChildren(fallback());
      }}):fallback());
    });
    if (active!==buttons[page-1]) {
      active=buttons[page-1];
      reveal();
    }
  }
  render.dispose=()=>{observer.disconnect(); plots.disconnect();};
  return render;
}
