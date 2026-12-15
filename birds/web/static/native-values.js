// The server checks every link to the embedded workbook before exposing this command.
// Keep a single undo entry for all series. Only change the current slide on Apply.
import { h } from "./core.js";
import { sheet } from "./lazy.js";

export function numberOf(text,fr,min=-1e12,max=1e12) {
  const clean=text.trim().replace(/^\u2212/,"-");
  // No ambiguous thousand separators or implicit conversion of blank cells to zero.
  if (!(fr ? /^[+-]?\d+(?:[,.]\d+)?$/ : /^[+-]?\d+(?:\.\d+)?$/).test(clean)) return null;
  const raw=clean.replace(",",".");
  const value=Number(raw);
  if (!Number.isFinite(value) || value<min || value>max ||
      raw.replace(/[.+-]/g,"").replace(/^0+|0+$/g,"").length>15 ||
      (!value && /[1-9]/.test(raw))) return null;
  return value;
}

// A spreadsheet clipboard is row-major TSV. Validate the whole range
// before touching any cell. A rejected paste must not partially apply.
export function pastedRange(text,rows,cols,fr,min,max) {
  if (text.length>22000) return null;
  const data=text.replace(/\r\n?/g,"\n").replace(/\n$/,"").split("\n").map(line=>line.split("\t"));
  if (data.length>rows || data[0].length>cols || data.some(row=>row.length!==data[0].length)) return null;
  if (data.some(row=>row.some(v=>v.length>40 || numberOf(v,fr,min,max)===null))) return null;
  return data;
}

export async function editValues(block, L, apply, trigger) {
  await sheet("native-values.css");
  if (!trigger.isConnected) return;
  const {series,labels,kind,unit}=block.chart;
  const fr=L(true,false);
  const title=L("Données du graphique","Chart data")+(unit?" · "+unit:"");
  const dialog=h("dialog",{class:"nv-grid","aria-label":title});
  const cancel=h("button",{type:"button",class:"btn-quiet",text:L("Annuler","Cancel"),onclick:()=>dialog.close()});
  const save=h("button",{class:"btn-primary",type:"submit",text:L("Appliquer","Apply")});
  const error=h("div",{role:"alert"});
  const format=n=>n.toLocaleString(fr?"fr":"en",{useGrouping:false,maximumSignificantDigits:15});
  const values=block.chartValues || series.map(s=>s.values);
  const name=(s,j)=>{
    const label=s.name || L("Série ","Series ")+(j+1);
    return unit && !label.endsWith("("+unit+")") ? label+" ("+unit+")" : label;
  };
  const cells=series.map(()=>[]);
  const table=h("table",{},
    h("thead",{},h("tr",{},h("th",{scope:"col",text:L("Catégorie","Category")}),
      series.map((s,j)=>h("th",{scope:"col",text:name(s,j)})))),
    h("tbody",{},labels.map((label,i)=>{
      const row=label || String(i+1);
      return h("tr",{},h("th",{scope:"row",text:row}),series.map((s,j)=>{
        const input=h("input",{inputmode:"decimal",type:"text","aria-label":row+" · "+name(s,j),
          value:format(values[j][i]),autocomplete:"off",maxlength:40,
          oninput:()=>{input.removeAttribute("aria-invalid");error.textContent="";}});
        input.onpaste=e=>{
          const text=e.clipboardData?.getData("text/plain");
          if (!text || !/[\t\n\r]/.test(text)) return;
          e.preventDefault();
          const data=pastedRange(text,labels.length-i,series.length-j,fr,block.chartMin,block.chartMax);
          if (!data) {
            error.textContent=L("Vérifiez les nombres et la taille de la plage. Rien n’a été collé.",
              "Check the numbers and the range size. Nothing was pasted.");
            return;
          }
          data.forEach((row,r)=>row.forEach((v,c)=>{
            const target=cells[j+c][i+r];
            target.value=v.trim();
            target.removeAttribute("aria-invalid");
          }));
          error.textContent="";
        };
        cells[j].push(input);
        return h("td",{},input);
      }));
    })));
  const form=h("form",{},
    h("h2",{text:title}),h("p",{text:L(
      "Saisissez les valeurs ou collez une plage du tableur. Le classeur intégré sera mis à jour. Vérifiez les chiffres cités dans le texte.",
      "Type values or paste a range from a spreadsheet. The embedded workbook will update. Check numbers quoted in slide text separately.")}),
    h("div",{class:"nv-scroll"},table),error,h("footer",{},cancel,save));
  form.onsubmit=e=>{
    e.preventDefault();
    let bad;
    const next=cells.map((col,j)=>col.map((field,i)=>{
      if (field.value===format(values[j][i])) return values[j][i];
      const v=numberOf(field.value,fr,block.chartMin,block.chartMax);
      if (v===null) {field.setAttribute("aria-invalid","true");bad??=field;}
      return v;
    }));
    if (bad) {
      error.textContent=block.chartMin===0 ? L("Entrez un nombre positif ou nul.","Enter zero or a positive number.") :
        block.chartMax===0 ? L("Entrez un nombre négatif ou nul.","Enter zero or a negative number.") :
        L("Entrez un nombre sans séparateur de milliers, avec 15 chiffres significatifs au maximum.",
          "Enter a number without thousands separators, up to 15 significant digits.");
      bad.focus();return;
    }
    if (["pie","doughnut"].includes(kind) && !next[0].some(n=>n>0)) {
      error.textContent=L("Une valeur au moins doit être positive.","At least one value must be positive.");
      cells[0][0].focus();return;
    }
    dialog.close();
    if (JSON.stringify(next)!==JSON.stringify(values))
      apply(next.every((col,j)=>col.every((v,i)=>series[j].values[i]===v)) ? undefined : next);
  };
  dialog.addEventListener("close",()=>{dialog.remove();trigger.focus({preventScroll:true});},{once:true});
  dialog.addEventListener("keydown",e=>e.stopPropagation());
  dialog.append(form);
  document.body.append(dialog);
  dialog.showModal();
  cells[0][0].select();
}
