// Both operations address the original deck, never an unsaved selection.
import { h,button,toast,state } from "./core.js";
import { sheet } from "./lazy.js";
import { DECK_THEMES,themeNames } from "./personal-data.js";

export async function mountTheme({top,L,source,edits,persist}) {
  const themes=DECK_THEMES.filter(id=>id!=="night");
  const names={auto:"Auto",editorial:L("Éditorial","Editorial"),poster:L("Affiche","Poster"),gallery:L("Galerie","Gallery")};
  const covers=Object.keys(names).filter(id=>Array.isArray(source.covers)&&source.covers.includes(id));
  const colour=themes.includes(source.theme);
  if (!colour&&!covers.length) return;
  await Promise.all([sheet("native-themes.css"),colour&&sheet("canvas.css"),covers.length&&sheet("native-covers.css")]);
  const labels=themeNames("cv",state.prefs.lang);
  const anchor=top.querySelector(".ne-review");
  if (colour) mount("theme",L("Thème","Theme"),themes,
    L("Les couleurs changent sur toutes les diapositives. La mise en page et l’original sont conservés.",
      "Colours change on every slide. The layout and original file are kept."));
  if (covers.length) mount("cover",L("Couverture","Cover"),covers,
    L("Ces croquis illustrent la composition. Seule la première diapositive change.",
      "These sketches illustrate the layout. Only the first slide changes."));

  function mount(key,title,ids,hint) {
    const cover=key==="cover", initial=cover?null:source.theme;
    const open=button("btn-quiet btn-small nr-tab "+(cover?"nt-cover-open":"nt-open"),null,title,()=>{
      if (edits.size) return toast(L("Enregistrez vos modifications avant de continuer.","Save your edits first."));
      let selected=initial;
      const apply=button("btn-primary",null,L("Créer une version","Create version"),()=>{
        if (edits.size || selected===initial) return;
        dialog.close();
        persist({id:"deck",[key]:selected});
      },{disabled:true});
      const options=ids.map(id=>h("label",{class:"nt-swatch "+(cover?"nt-":"cvt-")+id},
        h("input",{type:"radio",name:key,value:id,checked:id===initial,
          onchange:()=>{selected=id;apply.disabled=id===initial;}}),
        h("span",{class:cover?"nt-art":"nt-preview","aria-hidden":"true"},cover?L("Titre","Title"):"Aa"),
        h("span",{text:cover?names[id]:labels["cv.theme."+id]})));
      const dialog=h("dialog",{class:"nt-dialog"+(cover?" nt-cover-dialog":""),"aria-label":title},
        h("strong",{text:title}),h("p",{text:hint}),
        h("div",{class:"nt-grid",role:"radiogroup","aria-label":title},options),
        h("footer",{},button("btn-quiet",null,L("Annuler","Cancel"),()=>dialog.close()),apply));
      dialog.onclose=()=>{dialog.remove();if(open.isConnected)open.focus({preventScroll:true});};
      dialog.onkeydown=e=>e.stopPropagation();
      top.append(dialog);
      dialog.showModal();
      dialog.querySelector(cover?"input":":checked").focus();
    },{"aria-haspopup":"dialog",title});
    anchor.before(open);
  }
}
