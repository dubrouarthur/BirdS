// Keep offsets in JS UTF-16 units. Plain paste only: Office text is always data,
// never HTML. Edited ranges are sent in the same order the user applied them.
import { shadeCell } from "./native-paper.js";
const props = ["bold","italic","underline","color","size"];

export function rebase(ranges, a, b) {
  if (!ranges?.length || a===b) return ranges;
  let left=0, right=0;
  while (left<a.length && left<b.length && a[left]===b[left]) ++left;
  while (right<a.length-left && right<b.length-left && a[a.length-1-right]===b[b.length-1-right]) ++right;
  const end = a.length-right, delta=b.length-a.length;
  return ranges.map(r=>{
    if (r.end<=left) return r;
    if (r.start>=end) return {...r,start:r.start+delta,end:r.end+delta};
    return {...r,start:Math.min(r.start,left),end:r.end>=end ? r.end+delta : b.length-right};
  }).filter(r=>r.end>r.start);
}

export function slices(b,base,patch) {
  const ranges = rebase(base.runs,base.text,b.text) || [];
  const all = [...ranges,...(b.inline || [])];
  const stops = [...new Set([0,b.text.length,...all.flatMap(r=>[r.start,r.end])])].sort((a,b)=>a-b);
  const out=[];
  for (let i=1;i<stops.length;i++) {
    const start=stops[i-1], end=stops[i];
    const style={};
    const overlay = r=>{
      if (r.start>start || r.end<end) return;
      for (const k of props) if (k in r) style[k]=r[k];
    };
    ranges.forEach(overlay);
    for (const k of props) if (patch && k in patch) delete style[k]; // inherited from the whole paragraph
    b.inline?.forEach(overlay);
    out.push({start,end,style});
  }
  return out;
}

export function selection(el) {
  const sel=el?.ownerDocument.getSelection();
  if (!sel?.rangeCount || !el.contains(sel.anchorNode) || !el.contains(sel.focusNode)) return null;
  const r=sel.getRangeAt(0), left=r.cloneRange();
  left.selectNodeContents(el);
  left.setEnd(r.startContainer,r.startOffset);
  const start=left.toString().length;
  return {start,end:start+r.toString().length};
}

export function highlight(el, {start,end}) {
  const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
  let p=0, first;
  for (let n=walker.nextNode();n;n=walker.nextNode()) {
    if (!first && p+n.length>=start) first=[n,start-p];
    if (first && p+n.length>=end) {
      const r=document.createRange(), sel=window.getSelection();
      r.setStart(...first); r.setEnd(n,end-p);
      sel.removeAllRanges(); sel.addRange(r);
      break;
    }
    p+=n.length;
  }
}

export function paintText(el,b,base,patch,pt) {
  if (!base.runs?.length && !b.inline?.length) {
    el.textContent=b.text;
    return;
  }
  const spans=slices(b,base,patch).map(({start,end,style})=>{
    const span=document.createElement("span");
    span.textContent=b.text.slice(start,end);
    if ("bold" in style) span.style.fontWeight=style.bold ? "700" : "400";
    if ("italic" in style) span.style.fontStyle=style.italic ? "italic":"normal";
    if ("underline" in style || b.underline) span.style.textDecoration=(style.underline ?? b.underline)?"underline":"none";
    if (style.color) span.style.color=style.color;
    if (style.size) span.style.fontSize=pt(style.size);
    return span;
  });
  el.replaceChildren(...spans);
}

// Table coordinates come from the source document; moving a paragraph only
// changes its position inside its own cell. Merges are preserved in the package.
export function cellParent(surface,tables,{table,row,col,span,fill,widths}) {
  if (!tables.has(table)) {
    const grid=document.createElement("div");
    grid.className="ne-grid";
    grid.setAttribute("role","table");
    surface.append(grid);
    tables.set(table,{grid,cells:new Map()});
  }
  const {grid,cells}=tables.get(table);
  const key=row+"-"+col;
  if (!cells.has(key)) {
    const td=document.createElement("div");
    td.setAttribute("role","cell");
    if(!row)td.className="ne-first-row";
    td.style.gridColumn=(col+1)+" / span "+span;
    td.style.gridRow=String(row+1);
    shadeCell(grid,td,fill,widths);
    grid.append(td); cells.set(key,td);
  }
  return cells.get(key);
}
