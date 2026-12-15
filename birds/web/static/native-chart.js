// Draw the chart's own cached data when the rendered slide is not available.
// A full slide image, when present, takes precedence through .ne-shot.
// No formula, external workbook, markup or CSS from the presentation is evaluated.
const palette = ["#1d6683","#d46737","#258472","#78579c","#c49a36","#4874be","#a04e6d","#4e8152"];
const ink = "#223447";
const color = (c,i) => /^#[0-9a-f]{6}$/i.test(c) ? c : palette[i%palette.length];
const trim = (s,n) => s.length > n ? s.slice(0,Math.max(1,n-1))+"…" : s;
function element(parent,tag,attrs={},value) {
  const e = document.createElementNS("http://www.w3.org/2000/svg",tag);
  for (const [key,v] of Object.entries(attrs)) e.setAttribute(key,String(v));
  if (value != null) e.textContent = value;
  parent?.append(e);
  return e;
}

export function plot(button,b,aspect,lang) {
  const {kind,labels,title,format,unit,stacked,percent} = b.chart;
  const series=b.chartValues ? b.chart.series.map((s,j)=>({...s,values:b.chartValues[j]})) : b.chart.series;
  if (!series.length) return;
  const W=640, H=Math.max(245,Math.min(550,Math.round(W*b.h/b.w/(aspect || 16/9))));
  const svg = element(null,"svg",{viewBox:[0,0,W,H].join(" "),width:"100%",height:"100%","aria-hidden":"true",
    "font-family":"Arial,sans-serif",fill:ink});
  const text=(x,y,str,size=16,anchor="middle",weight=400)=>element(svg,"text",
    {x,y,"text-anchor":anchor,"font-size":size,"font-weight":weight},str);
  const line=(x1,y1,x2,y2,strong=false)=>element(svg,"line",{x1,y1,x2,y2,stroke:strong?"#8b9aa8":"#dfe6ed"});
  const nf=new Intl.NumberFormat(lang,{maximumSignificantDigits:5});
  // Axis ticks can stay compact. On a data point, five significant digits
  // would turn 45517.5 into 45518 and even round six-digit integers.
  const amounts=new Intl.NumberFormat(lang,{maximumFractionDigits:4});
  const fmt=(v,axis=false)=>format==="percent" ? nf.format(v*100)+" %" :
    (axis || Math.abs(v)<1 ? nf : amounts).format(v)+(unit?" "+unit:"");
  const parts=[lang==="fr"?"Graphique":"Chart",title].filter(Boolean);
  const point=(tag,attrs,s,i,fill)=>{
    const v=s.values[i], name=[s.name,labels[i] || s.x?.[i],fmt(v)].filter(x=>x!=null && x!=="").join(" · ");
    const node=element(svg,tag,{...attrs,fill,"data-point":i,"data-value":v});
    element(node,"title",{},name);
    parts.push(name);
  };
  const top=title?52:22;
  if(title) text(W/2,29,trim(title,49),21,"middle",600);
  const ring=kind==="pie" || kind==="doughnut";
  if(ring) {
    const s=series[0], total=s.values.reduce((n,v)=>n+(v||0),0);
    const r=Math.min(164,(H-top-16)/2), x=179, y=(H+top-8)/2;
    const polar=t=>[x+r*Math.cos(t),y+r*Math.sin(t)].join(" ");
    let start=-Math.PI/2;
    const n=Math.min(s.values.length,Math.floor((H-top-10)/23));
    s.values.forEach((v,i)=>{
      const fill=color(s.colors?.[i],i);
      if(v>0) {
        const end=start+2*Math.PI*v/total;
        if (v===total) point("circle",{cx:x,cy:y,r},s,i,fill);
        else point("path",{d:"M"+x+" "+y+" L"+polar(start)+" A"+r+" "+r+" 0 "+(v>total/2?1:0)+" 1 "+polar(end)+" Z"},s,i,fill);
        start=end;
      }
      if(i<n){
        const yy=y+6+(i-(n-1)/2)*23;
        element(svg,"circle",{cx:372,cy:yy-6,r:6,fill});
        text(387,yy,trim(labels[i]||String(i+1),15),16,"start");
        text(624,yy,v==null?"—":fmt(v),16,"end",600);
      }
    });
    if(kind==="doughnut") element(svg,"circle",{cx:x,cy:y,r:r*.61,fill:"#fff"});
    if(n<s.values.length) text(388,H-1,"…",15);
  } else {
    const hor=kind==="bar", bars=hor||kind==="column", xy=kind==="scatter"||kind==="bubble";
    const legend=b.chart.legend || series.length>1;
    const n=labels.length;
    // Keep each table column aligned with its category. For dense plots
    // retain the legend and the accessible values instead of clipping cells.
    const table=b.chart.dataTable && ["column","line","area"].includes(kind)
      && !percent && !series[0].x && series.length<=3 && n<=8
      && labels.every(a=>a.length*9+10<496/n)
      && series.every(s=>s.values.every(v=>v==null || fmt(v).length*9+10<496/n));
    const left=hor?153:table?112:99, right=W-32, width=right-left;
    const rows=table?series.length:legend?Math.ceil(series.length/4):0;
    const bottom=H-(hor?36:44)-rows*26, height=bottom-top;
    const sum=labels.map((_,i)=>series.reduce((t,s)=>t+Math.abs(s.values[i]||0),0));
    const pos=labels.map(()=>0), neg=labels.map(()=>0);
    const ranges=series.map(s=>s.values.map((raw,i)=>{
      if(raw==null)return null;
      const v=percent?(sum[i]?raw/sum[i]:0):raw, stack=v<0?neg:pos;
      const base=stacked?stack[i]:0;
      if (stacked) stack[i]+=v;
      return [base,base+v];
    }));
    const nums=ranges.flat(2).filter(Number.isFinite);
    const min=Math.min(0,...nums), max=Math.max(0,...nums);
    const step=10**Math.floor(Math.log10((max-min||1)/4));
    const tick=[1,2,2.5,5,10].map(k=>k*step).find(t=>t*4>=max-min) || step*10;
    const lo=Math.floor(min/tick)*tick, hi=Math.ceil(max/tick)*tick || (min<0?0:tick);
    const scale=v=>hor?left+width*(v-lo)/(hi-lo):bottom-height*(v-lo)/(hi-lo);
    const gap=(hor?height:width)/n;
    const xs=series.flatMap(s=>s.x||[]);
    const x0=Math.min(...xs), x1=Math.max(...xs);
    const axisX=v=>left+8+(width-16)*(x0===x1?.5:(v-x0)/(x1-x0));
    const cat=i=>series[0].x&&!xy?axisX(series[0].x[i]):(hor?top:left)+(i+.5)*gap;
    const tickLabel=v=>percent?nf.format(v*100)+" %":fmt(v,true);
    if(kind==="radar"){
      const r=height*.42,x=W/2,y=top+height/2;
      const at=(i,t)=>[x+r*t*Math.sin(i*2*Math.PI/n),y-r*t*Math.cos(i*2*Math.PI/n)];
      for(const t of [.25,.5,.75,1])element(svg,"polygon",{points:labels.map((_,i)=>at(i,t)).join(" "),fill:"none",stroke:"#d5dee7"});
      labels.forEach((a,i)=>{line(x,y,...at(i,1));text(...at(i,1.21),trim(a,14),14);});
      series.forEach((s,j)=>{
        if(s.values.includes(null))return;
        const p=s.values.map((v,i)=>at(i,(v-lo)/(hi-lo))), fill=color(s.color,j);
        element(svg,"polygon",{points:p.join(" "),fill,"fill-opacity":.1,stroke:fill,"stroke-width":3});
        p.forEach(([cx,cy],i)=>point("circle",{cx,cy,r:4},s,i,fill));
      });
    } else {
      for(let k=0;k<=Math.round((hi-lo)/tick);k++){
        const v=lo+tick*k, p=scale(v);
        if(hor){line(p,top,p,bottom,v===0);text(p,bottom+23,tickLabel(v),14);}
        else {line(left,p,right,p,v===0);text(left-10,p+5,tickLabel(v),14,"end");}
      }
      if(xy){
        const marks=x0===x1?[x0]:Array.from({length:5},(_,i)=>x0+(x1-x0)*i/4);
        marks.forEach(x=>text(axisX(x),bottom+24,nf.format(x),14));
      } else {
        let last=-Infinity;
        labels.forEach((a,i)=>{
          const p=cat(i);
          if(p-last<(hor?18:Math.min(90,Math.max(48,a.length*8))))return;
          last=p;
          if(hor)text(left-10,p+5,trim(a,16),15,"end");
          else text(p,bottom+25,trim(a,Math.max(5,Math.floor(Math.min(124,gap)/9))),15);
        });
      }
      const sizeMax=Math.max(1,...series.flatMap(s=>s.sizes||[]));
      series.forEach((s,j)=>{
        const fill=color(s.color,j);
        if(bars){
          const count=stacked?1:series.length, band=gap*.69/count;
          const bw=Math.min(hor?36:72,band*.94);
          ranges[j].forEach((pair,i)=>{
            if(!pair)return;
            const [a,z]=pair.map(scale),p=cat(i)+(stacked?0:j-(count-1)/2)*band;
            const start=Math.min(a,z),len=Math.abs(z-a);
            const rect=hor?{x:start,y:p-bw/2,width:len,height:bw}:{x:p-bw/2,y:start,width:bw,height:len};
            point("rect",rect,s,i,color(s.colors?.[i]||fill,j));
            if(!table && !hor && !stacked && band>64 && fmt(s.values[i]).length*9<band)
              text(p,z+(s.values[i]>=0?-7:17),fmt(s.values[i]),16,"middle",600);
          });
        } else {
          const group=[];
          const flush=()=>{
            if(group.length>1){
              const points=group.map(([x,y])=>[x,y]);
              if(kind==="area")element(svg,"polygon",{points:points.concat(group.map(([x,,y])=>[x,y]).reverse()).join(" "),fill,"fill-opacity":.33});
              element(svg,"polyline",{points:points.join(" "),stroke:fill,"stroke-width":3,fill:"none"});
            }
            group.length=0;
          };
          ranges[j].forEach((pair,i)=>{
            if(!pair){flush();return;}
            const cx=xy?axisX(s.x[i]):cat(i),cy=scale(pair[1]);
            if(!xy)group.push([cx,cy,scale(pair[0])]);
            point("circle",{cx,cy,r:s.sizes?16*Math.sqrt(s.sizes[i]/sizeMax):4,"fill-opacity":s.sizes?.72:1},s,i,fill);
          });
          flush();
        }
      });
    }
    if(table){
      series.forEach((s,j)=>{
        const y=bottom+52+26*j;
        line(6,y-18,right,y-18);
        element(svg,"rect",{x:8,y:y-10,width:10,height:10,fill:color(s.color,j)});
        text(24,y,trim(s.name||String(j+1),10),14,"start");
        s.values.forEach((v,i)=>{
          if(v!=null)text(cat(i),y,fmt(v),14).setAttribute("data-table-value",v);
        });
      });
    } else if(legend){
      const cell=600/Math.min(series.length,4);
      series.forEach((s,j)=>{
        const x=28+j%4*cell, y=H-11-26*(rows-1-Math.floor(j/4));
        element(svg,"circle",{cx:x,cy:y-5,r:6,fill:color(s.color,j)});
        text(x+13,y,trim(s.name||String(j+1),Math.floor((cell-22)/9)),15,"start");
      });
    }
  }
  button.style.background="#fff";
  button.style.border="none";
  button.classList.add("ne-chart");
  button.setAttribute("aria-label",parts.join(" · "));
  button.replaceChildren(svg);
  if (b.chartEditable && button.tagName==="BUTTON") {
    button.title=lang==="fr"?"Double-clic ou Entrée pour modifier les données":"Double-click or press Enter to edit data";
    button.setAttribute("aria-haspopup","dialog");
    button.onclick=e=>{
      if (e.detail!==2 && e.detail!==0) return;
      const action=button.closest(".dr")?.querySelector(".ne-values");
      if (action?.dataset.chart===b.id) action.click();
    };
  }
}

export function controls({info,currentChart,btn,L,toast,change}) {
  const block=currentChart();
  if (!block.chartEditable) {
    info.textContent=L("Données en lecture seule. Vous pouvez déplacer et redimensionner ce graphique.",
      "Read-only data. You can move and resize this chart.");
    return;
  }
  if (info.firstElementChild?.dataset.chart===block.id) return;
  const action=btn(L("Modifier les données","Edit data"),async()=>{
    if (action.disabled) return;
    action.disabled=true;
    try {
      const m=await import("./native-values.js");
      const b=currentChart();
      if (b) await m.editValues(b,L,values=>{
        if (currentChart()) change({chartValues:values});
      },action);
    } catch {toast(L("Éditeur indisponible.","Editor unavailable."));}
    finally {action.disabled=false;}
  },"ne-values","edit_chart");
  action.classList.replace("btn-quiet","btn-outline");
  action.dataset.chart=block.id;
  info.replaceChildren(action);
}
