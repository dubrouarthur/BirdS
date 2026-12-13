// Render every value before allowing the adapter's one-shot write. No model HTML,
// formula strings, inferred values or cut-off rows. Unknown operations fail closed.
function requireValue(condition){
  if (!condition) throw new Error("invalid");
}
function element(tag,text,cls){
  const node=document.createElement(tag);
  if (text!==undefined) node.textContent=text;
  if (cls) node.className=cls;
  return node;
}
function plain(value){
  requireValue(typeof value==="string" && value.trim() && !/[\p{C}\u2028\u2029]/u.test(value));
  return value;
}
function label(choices,key){
  requireValue(typeof key==="string" && Object.hasOwn(choices,key));
  return choices[key];
}

// A local proposal is safe only when the request describes a single current
// slide and every clause is understood. Never infer a new slide from a photo.
export function slideFormat(text){
  if(typeof text!=="string" || text.length>500 || /[\p{C}\u2028\u2029]/u.test(text))return null;
  let prompt=text.normalize("NFKD").toLowerCase().replace(/\p{M}/gu,"").replace(/[’‘]/g,"'")
    .trim().replace(/\s+/g," ").replace(/[.!?]+$/,"").trim()
    .replace(/,? (?:stp|svp|s'il (?:te|vous) plait|please)$/,"")
    .replace(/^(?:(?:peux[- ]tu|pouvez[- ]vous|can you|could you|would you) )?(?:please )?/,"")
    .replace(/["“«] *georgia *["”»]/g,"georgia");
  if(prompt.includes("@") || /\b(?:pas|sans|sauf|ni|ou|ne|non|aucune?|jamais|plutot|sinon|not|never|no|or|without|instead|except|unless|then|puis|ensuite|new|nouvelle?|autre|other|another)\b|n't\b/.test(prompt))return null;

  // Anchor the edit verb before removing the target. An arbitrary example or a
  // question about a slide must not turn into a native write proposal.
  prompt=prompt.replace(/\b(?:la|cette|ma) (?:slide|diapo(?:sitive)?)(?: (?:actuelle|selectionnee|active|en cours))?\b/g,"@")
    .replace(/\b(?:(?:the|this|my) (?:current |selected |active )?|(?:current|selected|active) )slide\b/g,"@");
  if(prompt.split("@").length!==2 || /\b(?:slides?|diapos?(?:itives?)?)\b/.test(prompt))return null;
  const command=/^(je veux que|je voudrais que|mets?|mettre|passe|change|utilise|applique|ajoute|insere|make|turn|set|use|apply|add|insert|put) (.+)$/.exec(prompt);
  if(!command)return null;
  const add=/^(?:ajoute|insere|add|insert)$/.test(command[1]);
  if(add && !/\b(?:sur|a|to|on|in) @/.test(command[2]))return null;
  const spec=command[2].replace(/^(?:(?:sur|on) )?@(?:'s)? (?:soit |avec |with )?/,"")
    .replace(/ (?:de|sur|a|to|of|on|for|in) @(?= |,|$)/,"");
  const parts=spec.split(/ *, *(?:(?:et|and|avec|with) )?| (?:avec|et|and|with) /);
  if(parts.length>3 || (add && parts.length!==1))return null;
  const result={};
  for(const part of parts){
    if(!add && !result.background &&
       /^(?:(?:le |un |la |l'|the |an? )?(?:couleur de fond |fond |arriere-plan |background (?:colou?r )?))?(?:en |a |to )?(?:an? )?orange(?: background)?$/.test(part)){
      result.background="#C44D00";
    }else if(!add && !result.font &&
       /^(?:utilise |use |mets? )?(?:une? |la |le |du |the |a )?(?:(?:police(?: (?:de|du) texte)?|texte|font|typeface) (?:en |a |to )?georgia|georgia (?:font|typeface|text))$/.test(part)){
      result.font="Georgia";
    }else if(!result.photo && !/\b(?:change|delete|move|remove|create|replace|supprime|cree|deplace|remplace|modifie)\b/.test(part) &&
       /^(?:ajoute |insere |add |insert )?(?:une |la |the |an? )?(?:photo|photographie|image|picture)(?:(?: de | des | du | d'| of )[a-z0-9][a-z0-9' -]*)?$/.test(part)){
      result.photo=true;
    }else return null;
  }
  return result;
}

// A narrow local shortcut for an explicit budget and a single target column.
// Questions, compound instructions and other kinds of percentages stay with the agent.
export function budgetColumn(text){
  const prompt=text.normalize("NFKC").toLowerCase().trim().replace(/\s+/g," ")
    .replace(/[.!?]+$/,"").trim().replace(/,? (?:stp|svp|s['’]il (?:te|vous) pla[iî]t|please)$/,"");
  const fr=/^(?:(?:peux[- ]tu|pouvez[- ]vous) )?(?:calcule[rz]?|ajoute[rz]?|affiche[rz]?|mets?) (?:le |les |la )?(?:%|pourcentages?|parts?) du budget(?: total)? (?:en|dans) (?:la )?colonne (a?[a-z])$/;
  const en=/^(?:(?:can you|could you|please) )?(?:calculate|compute|show|add|put) (?:the )?(?:(?:%|percentages?|share) of (?:the )?(?:total )?budget|budget (?:%|percentages?|share)) in column (a?[a-z])$/;
  return (fr.exec(prompt) || en.exec(prompt))?.[1].toUpperCase();
}

// Local, trusted proposal only. The server action allowlist below remains unchanged.
export function sharesPreview({sheet,address,source,denominator,formulas,ratios},lang){
  const li=element("li");
  li.append(element("strong",sheet+" · "+address),element("p",source+" ÷ "+denominator));
  const wrap=element("div",undefined,"data");
  wrap.tabIndex=0;
  const table=element("table");
  table.setAttribute("aria-label",address);
  const head=table.createTHead().insertRow();
  for(const name of lang==="en"?["Cell","Formula","Share"]:["Cellule","Formule","Part"])head.append(element("th",name));
  const body=table.createTBody();
  const percent=new Intl.NumberFormat(lang,{style:"percent",minimumFractionDigits:2,maximumFractionDigits:2});
  const [,col,first]=/^([A-Z]+)(\d+)/.exec(address);
  formulas.forEach((f,i)=>{
    const row=body.insertRow();
    row.append(element("td",col+(Number(first)+i)),element("td",f),element("td",percent.format(ratios[i]),"number"));
  });
  wrap.append(table);
  li.append(wrap);
  return li;
}

// Revising a draft must not rebind it to whatever workbook, range or slide
// is active now. Freeze the scope before Office's first async read. Only
// proposed copy, its own style and values of the same type can change.
export function revisionScope(actions){
  const signature=list=>JSON.stringify(list.map(action=>{
    switch(action.op){
      case "append_text": case "add_textbox": case "add_slide":
        return {op:action.op};
      case "append_table": case "write_table":
        return {...action,rows:action.rows.map(row=>row.map(cell=>typeof cell))};
      default: return action;
    }
  }));
  const original=signature(actions);
  return next=>requireValue(signature(next)===original);
}

// Keep refunds and half-cent ties consistent between the preview and the Excel
// read-back. Never round an input just to fit the fixed-point calculation.
export function sumExcel(values){
  const native=()=>values.reduce((total,n)=>total+n,0);
  if(typeof BigInt!=="function")return native();
  let units=BigInt(0), scale=0;
  for(const n of values){
    const [text,exponent="0"]=String(n).split("e");
    const [whole,fraction=""]=text.split(".");
    const power=Number(exponent)-fraction.length;
    if(power<scale){
      units*=BigInt(10)**BigInt(scale-power);
      scale=power;
    }
    units+=BigInt(whole+fraction)*BigInt(10)**BigInt(power-scale);
  }
  return Number(units+"e"+scale);
}

// Fractional cents must remain readable after closing the full preview.
// Use scientific notation past the portable Intl limit of 20 decimal places.
export function rateDecimals(amount){
  if(!Number.isFinite(amount))return 2;
  const [mantissa,power="0"]=String(amount).split("e");
  const digits=(mantissa.split(".")[1]||"").length-Number(power);
  return digits>20?null:Math.max(2,digits);
}

// Only compact and adapt the exact native budget plan, after validating its actions.
export function budgetTable(actions){
  if(actions.length!==8)return null;
  const [sheet,table,total,sum,header,money,bold,width]=actions;
  if(sheet.op!=="add_sheet" || actions.slice(1).some(a=>a.sheet!==sheet.name) ||
     table.op!=="write_table" || table.address!=="A1" || table.rows.length<2 ||
     table.rows.some(row=>row.length!==2 || typeof row[0]!=="string") ||
     typeof table.rows[0][1]!=="string" || table.rows.slice(1).some(row=>!Number.isFinite(row[1])) ||
     total.op!=="write_table" || JSON.stringify(total.rows)!=='[["Total"]]' ||
     sum.op!=="sum" || actions.slice(4).some(a=>a.op!=="format_range"))return null;
  const end=table.rows.length+1;
  if(total.address!=="A"+end || sum.address!=="B"+end || sum.source!=="B2:B"+(end-1) ||
     header.style!=="header" || header.address!=="A1:B1" ||
     money.style!=="currency" || money.address!=="B2:B"+end ||
     bold.style!=="bold" || bold.address!=="A"+end+":B"+end ||
     width.style!=="autofit" || width.address!=="A1:B"+end)return null;
  return table;
}

export function previewActions(host,actions,lang){
  requireValue(Array.isArray(actions) && actions.length>=1 && actions.length<=8);
  const tr=(fr,en)=>lang==="en"?en:fr;
  const styles={
    title:tr("Titre","Title"), heading1:tr("Titre 1","Heading 1"), heading2:tr("Titre 2","Heading 2"),
    bold:tr("Gras","Bold"), italic:tr("Italique","Italic"), body:tr("Corps de texte","Body"),
  };
  const out=document.createDocumentFragment();
  let firstSheet=true;
  for (const action of actions){
    requireValue(action && typeof action.op==="string");
    const li=element("li");
    function start(title,...fields){
      requireValue(Object.keys(action).length===fields.length+1 && fields.every(k=>Object.hasOwn(action,k)));
      li.append(element("strong",title));
    }
    function note(text){ li.append(element("p",text)) }
    function value(text){
      const p=element("p",plain(text),"value");
      p.dir="auto";
      li.append(p);
    }
    function address(){
      const sheet=action.sheet===""?tr("Feuille active","Active sheet"):plain(action.sheet);
      note(sheet+" · "+plain(action.address));
    }
    function table(rows){
      requireValue(Array.isArray(rows) && rows.length>=1 && rows.length<=50);
      const n=rows[0]?.length;
      requireValue(n>=1 && n<=12);
      const caption=tr("Lignes × colonnes","Rows × columns")+" · "+rows.length+" × "+n;
      note(caption);
      const wrap=element("div",undefined,"data");
      wrap.tabIndex=0;
      const table=element("table");
      table.setAttribute("aria-label",caption);
      for (const row of rows){
        requireValue(Array.isArray(row) && row.length===n);
        const tr=table.insertRow();
        for (const cell of row){
          const td=tr.insertCell();
          if (Number.isFinite(cell)) td.className="number";
          else requireValue(plain(cell).length<=160);
          td.dir="auto";
          td.textContent=String(cell);
        }
      }
      wrap.append(table);
      li.append(wrap);
    }
    switch (host+"/"+action.op){
      case "excel/add_sheet":
        start(tr("Créer une feuille","Create worksheet"),"name");
        value(action.name);
        if (firstSheet) note(tr("Cette feuille sera activée à la fin.","This sheet will be activated at the end."));
        firstSheet=false;
        break;
      case "excel/write_table":
        start(tr("Écrire à partir de cette cellule","Write starting at this cell"),"sheet","address","rows");
        address(); table(action.rows);
        break;
      case "excel/sum":
        start(tr("Insérer la somme","Insert sum"),"sheet","address","source");
        address();
        value(tr("Somme de ","Sum of ")+plain(action.source)+" → "+action.address);
        break;
      case "excel/format_range":
        start(label({
          header:tr("En-tête blanc et gras sur fond bleu nuit","Bold white header on navy"),
          bold:styles.bold, percent:tr("Format pourcentage","Percentage format"),
          currency:tr("Format monétaire en euros","Euro currency format"),
          autofit:tr("Ajuster la largeur des colonnes entières","Fit the width of entire columns"),
        },action.style),"sheet","address","style");
        address();
        break;
      case "word/append_text":
        start(tr("Ajouter à la fin du document","Append to the document"),"style","text");
        note(label(styles,action.style)); value(action.text);
        break;
      case "word/append_table":
        start(tr("Ajouter un tableau à la fin","Append a table"),"rows");
        table(action.rows);
        break;
      case "word/format_selection":
        start(tr("Mettre en forme la sélection","Format the selection"),"style");
        note(label(styles,action.style));
        break;
      case "powerpoint/add_slide":
        start(tr("Ajouter une diapositive à la fin","Append a slide"),"title","body","style");
        note(label({cover:tr("Couverture","Cover"),content:tr("Contenu","Content"),
          highlight:tr("Mise en avant","Highlight")},action.style));
        value(action.title); value(action.body);
        break;
      case "powerpoint/add_textbox":
        start(tr("Insérer une zone de texte","Insert a text box"),"style","text");
        note(tr("Diapositive active","Active slide")+" · "+label({heading:styles.title,body:styles.body,
          caption:tr("Légende","Caption")},action.style));
        value(action.text);
        break;
      case "powerpoint/align_shape":
        start(tr("Aligner la forme sélectionnée","Align the selected shape"),"position");
        note(tr("Diapositive active","Active slide")+" · "+label({left:tr("À gauche","Left"),
          center:tr("Au centre","Center"),right:tr("À droite","Right")},action.position));
        break;
      default: throw new Error("invalid");
    }
    out.append(li);
  }
  return out;
}
