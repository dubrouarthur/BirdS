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

test("center a selection as a whole, independently of object count or dimensions",()=>{
  const rows=[a,b,c];
  for(const [cmd,dy] of [["gx",0],["gy",.025],["gxy",.025]]){
    const changes=alignObjects(rows,cmd);
    assert.equal(changes.length,dy ? 3 : 0);
    const next=rows.map((r,i)=>{
      const patch=changes[i];
      if(!patch) return r;
      assert.deepEqual(Object.keys(patch),["id","y"]);
      assert.ok(Math.abs(patch.y-r.y-dy)<1e-8);
      return {...r,...patch};
    });
    assert.deepEqual(alignObjects(next,cmd),[]);
  }
  const both=alignObjects([a,c],"gxy");
  assert.equal(both.length,2);
  assert.ok(Math.abs(both[0].x-a.x-.125)<1e-8);
  assert.ok(Math.abs(both[1].y-c.y+.075)<1e-8);
});

test("match width, height or both to the first pick without changing position",()=>{
  const first={...b,kind:"shape",preset:"rect"}, next={...a,kind:"text"};
  for(const cmd of ["w","h","wh"]){
    const [patch]=alignObjects([first,next],cmd);
    assert.deepEqual(patch,{id:next.id,...Object.fromEntries([...cmd].map(k=>[k,first[k]]))});
    assert.deepEqual(alignObjects([first,{...next,...patch}],cmd),[]);
  }
  assert.deepEqual(alignObjects([next,first],"wh"),[{id:first.id,w:next.w,h:next.h}]);
  for(const bad of [{...c,kind:"shape"},{...c,kind:"image"},{...next,id:"edge",x:.8},
    {...next,id:"cell",table:"table"},{...next,id:"other",page:3}])
    assert.deepEqual(alignObjects([first,next,bad],"wh"),[]);
});
