// An unsent attachment. Reading a deck needs a separate, explicit choice.
import { activeMode, h, state } from "./core.js";

export function offer(dialog,doc) {
  const {conv,prefs:{lang}}=state, {name,content}=doc;
  const L=(fr,en)=>lang==="fr"?fr:en;
  const allowed=()=>dialog.open && dialog.isConnected && state.view==="chat" && state.conv===conv &&
    conv?.attachments?.includes(doc) && !doc.sent && !doc.lost && !conv.temp &&
    doc.name===name && doc.content===content && doc.encoding==="base64" && content?.startsWith("UEs") &&
    window.isSecureContext && state.health?.modes?.server && !state.health.bird_local && activeMode()==="server" &&
    (!state.prefs.mode || state.prefs.mode==="server") && !conv.turns.some(t=>t.mode==="local" || t.mode==="user");
  if (!allowed()) return;
  const note=dialog.querySelector(".cx-dialog-text");
  note.textContent=L("Pour afficher le texte et les graphiques, ce fichier sera envoyé à Bird. Aucun message ne sera envoyé.",
    "This file will be sent to Bird to preview text and charts. No chat message will be sent.");
  note.id="cx-file-notice";
  const status=h("p",{class:"cx-dialog-sub",role:"status"});
  const action=h("button",{type:"button",class:"btn btn-primary","aria-describedby":note.id,text:L("Afficher les diapositives","Preview slides")});
  dialog.append(status,h("div",{class:"cx-dialog-acts"},action));
  action.onclick=async()=>{
    if (action.disabled) return;
    if (!allowed()) return dialog.close();
    action.disabled=true;
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),25000);
    dialog.addEventListener("close",()=>controller.abort(),{once:true});
    status.textContent=L("Ouverture…","Opening…");
    try {
      // Only this attachment. No model, conversation, edits, credentials or automatic redirects.
      const res=await fetch(new URL("/api/office/native",location.origin),{
        method:"POST",mode:"same-origin",credentials:"omit",redirect:"error",cache:"no-store",
        signal:controller.signal,headers:{"Content-Type":"application/json","X-Bird-Mode":"server"},
        body:JSON.stringify({name,data:content,lang,edits:[]}),
      });
      if (!res.ok) throw new Error();
      const {kind,total,blocks,aspect}=await res.json();
      if (kind!=="slides" || !Array.isArray(blocks) || !Number.isInteger(total) || total<1 || total>1000) throw new Error();
      const charts=blocks.some(b=>b.chart) && await import("./native-chart.js");
      if (!allowed()) return dialog.close();
      const title=L("Diapositive","Slide");
      const select=h("select",{"aria-label":title},Array.from({length:total},(_,i)=>
        h("option",{value:i+1,text:(i+1)+" / "+total})));
      const move=(d,label)=>h("button",{type:"button",class:"btn btn-outline","aria-label":label,
        text:d<0?"←":"→",onclick:()=>{select.selectedIndex+=d;draw();}});
      const prev=move(-1,L("Précédente","Previous")), next=move(1,L("Suivante","Next"));
      const body=h("section",{tabindex:"0","aria-label":L("Contenu","Content")});
      Object.assign(body.style,{maxHeight:"54dvh",overflow:"auto",overflowWrap:"anywhere"});
      function draw() {
        const n=select.selectedIndex+1;
        prev.disabled=n===1; next.disabled=n===total;
        status.textContent=title+" "+n+" / "+total;
        body.replaceChildren();
        for (const b of blocks) {
          if (b.page!==n) continue;
          if (b.kind==="text" && b.text) body.append(h(body.childElementCount?"p":"h3",{text:b.text,dir:"auto"}));
          if (b.label==="chart") {
            const graph=h("div",{role:"img"});
            if (b.chart) charts.plot(graph,b,aspect,lang);
            body.append(graph.childElementCount ? graph : h("p",{text:L("Graphique indisponible","Chart unavailable")}));
          }
        }
        if (!body.childElementCount) body.append(h("p",{text:L("Aucun texte ou graphique à afficher.","No text or charts to show.")}));
        body.scrollTop=0;
      }
      select.onchange=draw;
      draw();
      status.className="sr-only";
      note.textContent=L("Aperçu simplifié du texte et des graphiques","Simplified text and chart preview");
      action.parentElement.replaceChildren(prev,select,next);
      dialog.append(body);
      select.focus();
    } catch {
      if (!allowed()) return dialog.close();
      status.textContent=L("Aperçu indisponible. Le fichier reste joint.","Preview unavailable. The file is still attached.");
      action.disabled=false;
      action.focus();
    } finally { clearTimeout(timeout); }
  };
}
