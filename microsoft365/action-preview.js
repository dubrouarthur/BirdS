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
