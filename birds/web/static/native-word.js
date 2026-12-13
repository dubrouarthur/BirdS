// Word controls apply to the existing native document. No DOM-to-DOCX conversion.
import { h,button } from "./core.js";
import { sheet } from "./lazy.js";

const fonts=["Arial","Aptos","Calibri","Georgia","Times New Roman","Verdana"];
const spacing=[1,1.15,1.5,2];

export function wordBar({box,stage,L,controls,review,insert,change,batch}){
  sheet("native-word.css");
  box.classList.add("nw-doc");
  function menu(key,label,values,convert) {
    return h("select",{class:"nw-"+key,"aria-label":label,title:label,
      onchange:e=>change({[key]:convert(e.target.value)})},
      h("option",{value:"",text:label,disabled:true}),
      values.map(value=>h("option",{value,text:key==="spacing"?"↕ "+String(value).replace(".",L(",",".")):value})));
  }
  const font=menu("font",L("Police","Font"),fonts,String);
  const line=menu("spacing",L("Interligne","Line spacing"),spacing,Number);
  const format=h("div",{class:"nc-format",role:"group","aria-label":L("Style du texte","Text style")});
  for(const name of [".ne-paragraph","input[type=number]",".ne-bold",".ne-italic",".ne-underline","input[type=color]",".ne-alignments"]){
    format.append(controls.querySelector(name));
  }
  controls.append(font,line,format);
  const action=(id,symbol,name,fn)=>button("btn-quiet btn-icon nw-"+id,symbol,name,fn);
  const table=action("table","make_sheet",L("Insérer un tableau","Insert a table"),()=>{
    box.querySelector(".ne-insert-tab").click();
    controls.querySelector(".ne-structure").click();
  });
  const add=action("add","plus",L("Ajouter un paragraphe","Add a paragraph"),()=>{
    box.querySelector(".ne-edit").click(); insert();
  });
  let active;
  const list=(type,label)=>action(type,"menu",label,()=>{
    if(active) change({paragraphStyle:active.paragraphStyle===type?"normal":type});
  });
  const bullets=list("bullet",L("Liste à puces","Bullet list"));
  const numbers=list("number",L("Liste numérotée","Numbered list"));
  const dock=h("div",{class:"nc-dock nw-dock",role:"group","aria-label":L("Rédaction","Writing")},
    add,table,bullets,numbers);
  box.append(dock);
  const home=controls.parentElement.querySelector(".ne-mode");
  const save=home.querySelector(".ne-save");
  let search,disposed;
  import("./native-find.js").then(({wordSearch})=>{
    if(!disposed)search=wordSearch({box,stage,controls,save,L,change,batch,active:()=>active});
  },()=>{}); // The document stays editable if the optional command cannot load.
  let frame,target,span;
  function position(){
    cancelAnimationFrame(frame);
    frame=requestAnimationFrame(()=>{
      if(!span || !target?.isConnected || box.clientWidth<540 || controls.classList.contains("nr-inserting")){
        format.classList.remove("nc-floating"); return;
      }
      const area=stage.getBoundingClientRect(),base=box.getBoundingClientRect();
      const sel=document.getSelection();
      if(!sel.rangeCount || !target.contains(sel.anchorNode))return;
      const r=sel.getRangeAt(0).getBoundingClientRect();
      const y=r.top>area.top+64 ? r.top-59 : r.bottom+12;
      const fits=y>area.top && y+49<area.bottom && r.bottom>area.top && r.top<area.bottom;
      format.classList.toggle("nc-floating",fits);
      if(!fits)return;
      const w=format.offsetWidth;
      const x=Math.max(area.left+8,Math.min(area.right-w-8,r.left+(r.width-w)/2));
      format.style.left=x-base.left+"px";
      format.style.top=y-base.top+"px";
    });
  }
  const observer=new ResizeObserver(position);
  observer.observe(stage);
  stage.addEventListener("scroll",position);
  return {
    paint(input,b) {
      input.style.fontFamily=fonts.includes(b.font) ? b.font+(/Georgia|Times/.test(b.font)?",serif":",Arial,sans-serif") : "";
      input.style.lineHeight=spacing.includes(b.spacing) ? b.spacing : "";
    },
    update(field,b,range){
      target=field;
      span=range;
      active=field && b;
      font.value=active?.font || "";
      line.value=String(active?.spacing || "");
      bullets.disabled=numbers.disabled=font.disabled=line.disabled=!active;
      bullets.setAttribute("aria-pressed",String(active?.paragraphStyle==="bullet"));
      numbers.setAttribute("aria-pressed",String(active?.paragraphStyle==="number"));
      table.disabled=controls.querySelector(".ne-structure").disabled;
      const edit=box.classList.contains("ne-editing");
      search?.sync(edit);
      if(edit && review.parentElement!==dock) dock.append(review);
      if(!edit && review.parentElement!==home) home.insertBefore(review,save);
      position();
    },
    dispose(){
      disposed=true;
      search?.dispose();
      cancelAnimationFrame(frame);
      observer.disconnect();
      stage.removeEventListener("scroll",position);
    }
  };
}
