// Plan all paragraph changes before editing the document. The DOCX writer retains
// original runs. Only styles the user added since opening this version need rebasing.
export function replacements({nodes,current},rx,value) {
  const changes=[];
  let bytes=0;
  for (const id of nodes.keys()) {
    const b=current(id);
    if (b.kind!=="text" || !b.text) continue;
    const matches=Array.from(b.text.matchAll(rx)).filter(m=>m[0]!==value);
    if (!matches.length) continue;
    // Do not allocate an unbounded string when replacing a single letter.
    let length=b.text.length;
    for (const m of matches) length+=value.length-m[0].length;
    if (length>40000) return null;
    const text=b.text.replace(rx,()=>value);
    if ([...text].length>20000) return null;
    const patch={id,text};
    if (b.inline?.length) {
      // Offsets are UTF-16. A selection ending inside a changed word includes
      // the new word, but the formatting of intervening words must not change.
      function move(pos,end) {
        let delta=0;
        for (const m of matches) {
          if (pos<=m.index) break;
          if (pos<m.index+m[0].length) return m.index+delta+(end?value.length:0);
          delta+=value.length-m[0].length;
        }
        return pos+delta;
      }
      const spans=b.inline.map(s=>({...s,start:move(s.start,false),end:move(s.end,true)}));
      patch.inline=spans.filter(s=>s.start<s.end);
      if(!patch.inline.length) patch.inline=undefined;
    }
    bytes+=new TextEncoder().encode(JSON.stringify(patch)).length+1;
    if(bytes>=800000) return null;
    changes.push(patch);
  }
  return changes;
}
