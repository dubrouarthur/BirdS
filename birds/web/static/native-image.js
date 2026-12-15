// Only Save sends the image.
import {button, h} from "./core.js";

export function pictureAction({info,L,b,active,change,edits,pictures,nodes}) {
  const title=L("Remplacer l’image","Replace image");
  const hint=L("PNG ou JPEG · 512 Ko max.","PNG or JPEG · 512 KB max.");
  const note=h("span",{text:hint});
  const fail=text=>{
    note.textContent=text;
    note.style.color="var(--danger-ink)";
  };
  const input=h("input",{type:"file",accept:"image/png,image/jpeg",hidden:true,"aria-label":title});
  const action=button("btn-outline btn-small ne-picture","image",title,()=>input.click());
  input.onchange=async()=>{
    const file=input.files[0];
    input.value="";
    if(!file || !active()) return;
    if(file.size>512*1024 || !/^image\/(?:png|jpeg)$/.test(file.type))
      return fail(hint);
    const url=URL.createObjectURL(file);
    try {
      const photo=new Image();
      photo.src=url;
      await photo.decode();
      const {naturalWidth:w,naturalHeight:h}=photo;
      if(w*h>12000000 || Math.max(w,h)>16000)
        return fail(L("Choisissez une image de 12 Mpx maximum.","Choose an image up to 12 MP."));
      const imageData=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result);
        reader.onerror=reject;
        reader.readAsDataURL(file);
      });
      if(!active() || !action.isConnected) return;
      const batch=new Map(edits);
      batch.set(b.id,{...batch.get(b.id),imageData});
      const changes=Array.from(batch,([id,edit])=>({id,...edit}));
      if(changes.filter(p=>p.imageData).length>4 || new Blob([JSON.stringify(changes)]).size>800000)
        return fail(L("Enregistrez vos modifications avant de remplacer cette image.",
          "Save your edits before replacing this image."));
      if(!pictures.has(imageData)) pictures.set(imageData,url);
      change({imageData});
      action.focus({preventScroll:true});
    } catch {
      if(active()) fail(L("Image illisible. Choisissez un PNG ou JPEG.","Unreadable image. Choose a PNG or JPEG."));
    } finally {
      if(![...pictures.values()].includes(url)) URL.revokeObjectURL(url);
    }
  };
  const refocus=info.querySelector(".ne-picture")===document.activeElement;
  info.replaceChildren(input,action," ",note);
  if(b.imageData){
    const marker=/wikimedia commons|public domain|domaine public|CC BY|©|^crédits? photo|^photo credit|^illustration générée|^AI.generated illustration/i;
    const credits=Array.from(nodes.values(),n=>n.querySelector(".ne-text")).filter(f=>f && marker.test(f.textContent));
    note.textContent=L("Vérifiez la légende et le crédit.","Check caption and credit.");
    if(credits.length===1)
      note.replaceChildren(button("btn-small btn-quiet",null,L("Vérifier le crédit","Review credit"),()=>{
        if(active()) credits[0].focus();
      }));
  }
  if(refocus) action.focus({preventScroll:true});
}
