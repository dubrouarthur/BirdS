// Only files recognised by the native reader as a Bird presentation can be recoloured.
// One dedicated revision preserves the existing layout, notes and embedded objects.
import { h,button,toast,state } from "./core.js";
import { sheet } from "./lazy.js";
import { DECK_THEMES,themeNames } from "./personal-data.js";

export async function mountTheme({top,L,source,edits,persist}) {
  const available=DECK_THEMES.filter(id=>id!=="night");
  if (!available.includes(source.theme)) return;
  await Promise.all([sheet("native-themes.css"),sheet("canvas.css")]);
  const labels=themeNames("cv",state.prefs.lang);
  const title=L("Couleurs du thème","Theme colours");
  const open=button("btn-quiet btn-small nr-tab nt-open",null,L("Thème","Theme"),()=>{
    if (edits.size) return toast(L("Enregistrez vos modifications avant de changer de thème.",
      "Save your edits before changing the theme."));
    let selected=source.theme;
    const apply=button("btn-primary",null,L("Créer une version","Create version"),()=>{
      if (edits.size || selected===source.theme) return;
      dialog.close();
      persist({id:"deck",theme:selected});
    },{disabled:true});
    const options=available.map(id=>h("label",{class:"nt-swatch cvt-"+id},
      h("input",{type:"radio",name:"deck-colour",value:id,checked:id===source.theme,
        onchange:()=>{ selected=id; apply.disabled=selected===source.theme; }}),
      h("span",{class:"nt-preview","aria-hidden":"true"},"Aa"),
      h("span",{text:labels["cv.theme."+id]})));
    const dialog=h("dialog",{class:"nt-dialog","aria-label":title},
      h("strong",{text:title}),
      h("p",{text:L("Les couleurs changent sur toutes les diapositives. La mise en page et l’original sont conservés.",
        "Colours change on every slide. The layout and original file are kept.")}),
      h("div",{class:"nt-grid",role:"radiogroup","aria-label":title},options),
      h("footer",{},button("btn-quiet",null,L("Annuler","Cancel"),()=>dialog.close()),apply));
    dialog.onclose=()=>{dialog.remove();if (open.isConnected) open.focus({preventScroll:true});};
    dialog.onkeydown=e=>e.stopPropagation();
    top.append(dialog);
    dialog.showModal();
    dialog.querySelector(":checked").focus();
  },{"aria-haspopup":"dialog",title});
  top.querySelector(".ne-insert-tab").after(open);
}
