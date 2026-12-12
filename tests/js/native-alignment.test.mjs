import { test } from "node:test";
import assert from "node:assert/strict";
import { alignObjects } from "../../birds/web/static/native-alignment.js";

const a=Object.freeze({id:"a",page:1,x:.1,y:.3,w:.2,h:.3});
const b=Object.freeze({id:"b",page:1,x:.6,y:.1,w:.3,h:.1});
const c=Object.freeze({id:"c",page:1,x:.25,y:.75,w:.4,h:.1,label:"table"});
for(const [action,values] of Object.entries({
  left:[.1,.1,.1],center:[.4,.35,.3],right:[.7,.6,.5],
  top:[.1,.1,.1],middle:[.325,.425,.425],bottom:[.55,.75,.75],
})) test(action+" aligns only the requested axis within the group",()=>{
  const axis=["left","center","right"].includes(action)?"x":"y";
  const items=[a,b,c];
  const edits=alignObjects(items,action);
  const changed=items.map((item,i)=>{
    const patch=edits.find(e=>e.id===item.id);
    if(patch) assert.deepEqual(Object.keys(patch),["id",axis]);
    else assert.ok(Math.abs(item[axis]-values[i])<1e-8);
    const updated={...item,...patch};
    assert.ok(Math.abs(updated[axis]-values[i])<1e-8);
    return updated;
  });
  assert.deepEqual(alignObjects(changed,action),[]);
});

test("never move individual cells, mixed pages, duplicates or invalid shapes",()=>{
  for(const rows of [[a],[a,a],[a,{...b,table:c.id}],[a,{...b,page:2}],[a,{...b,w:0}],[a,{...b,x:NaN}]])
    assert.deepEqual(alignObjects(rows,"center"),[]);
  assert.deepEqual(alignObjects([a,b],"unknown"),[]);
});
