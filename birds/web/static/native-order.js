// Reorder whole native paragraphs. A group is supplied by Word parsing, never inferred
// from screen geometry: paragraphs cannot escape a table cell or cross a field or break.
export function wordOrder(blocks, edits) {
  const groups = new Map(), order = [];
  for (const b of blocks) {
    if (!b.moveGroup) { order.push(b.id); continue; }
    if (!groups.has(b.moveGroup)) {
      const row = [];
      groups.set(b.moveGroup,row); order.push(row);
    }
    groups.get(b.moveGroup).push(b.id);
  }
  for (const row of groups.values()) {
    const rank = new Map(row.map((id,i)=>[id,edits.get(id)?.rank ?? i]));
    row.sort((a,b)=>rank.get(a)-rank.get(b));
  }
  return order.flat();
}

export function reordered(row, id, index, blocks, edits) {
  const next = row.slice();
  next.splice(row.indexOf(id),1);
  next.splice(index,0,id);
  const patches = new Map(edits);
  const reset = next.every((key,i)=>blocks.get(key).rank===i);
  next.forEach((key,rank)=>{
    const patch = {...edits.get(key)};
    if (reset) delete patch.rank;
    else patch.rank = rank;
    if (Object.keys(patch).length) patches.set(key,patch);
    else patches.delete(key);
  });
  return patches;
}

export function attachGrip(grip, stage, row, id, nodes, move) {
  const start = row.indexOf(id);
  grip.onkeydown = e=>{
    if (!["ArrowUp","ArrowDown","Home","End"].includes(e.key)) return;
    e.preventDefault(); e.stopPropagation();
    const to = e.key==="Home" ? 0 : e.key==="End" ? row.length-1 : start+(e.key==="ArrowUp"?-1:1);
    if (to!==start && to>=0 && to<row.length) move(to);
  };
  grip.onpointerdown = e=>{
    if (e.button!==0 || !e.isPrimary) return;
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    let at = start;
    const mark = ()=>nodes.get(row[at]);
    const clear = ()=>mark()?.classList.remove("ne-before","ne-after");
    grip.onpointermove = ev=>{
      const view = stage.getBoundingClientRect();
      if (ev.clientY<view.top+24) stage.scrollTop-=14;
      if (ev.clientY>view.bottom-24) stage.scrollTop+=14;
      clear();
      const others = row.filter(key=>key!==id);
      at = others.findIndex(key=>{
        const rect = nodes.get(key).getBoundingClientRect();
        return ev.clientY < (rect.top+rect.bottom)/2;
      });
      if (at<0) at = row.length-1;
      if (start!==at) mark().classList.add(start<at ? "ne-after":"ne-before");
    };
    grip.onpointerup = grip.onlostpointercapture = ev=>{
      grip.onpointermove = grip.onpointerup = grip.onlostpointercapture = null;
      clear();
      if (ev.type==="pointerup" && start!==at) move(at);
    };
  };
}
