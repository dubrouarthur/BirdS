import {test} from "node:test";
import assert from "node:assert/strict";
import { distribute, translate } from "../../birds/web/static/native-arrange.js";

const items = [
  {id:"title",page:1,x:.1,y:.3,w:.18,h:.15},
  {id:"table",page:1,x:.38,y:.1,w:.1,h:.12,label:"table"},
  {id:"photo",page:1,x:.7,y:.65,w:.2,h:.24,kind:"image"},
].map(b=>Object.freeze(b));

const close = (x,y) => assert.ok(Math.abs(x-y)<1e-8, x+" != "+y);

test("Spacing uses shape edges, preserves order and fixes both ends", ()=>{
  const [a,b,c]=items;
  const [patch]=distribute([b,c,a],"x");
  assert.deepEqual(Object.keys(patch).sort(),["id","x"]);
  assert.equal(patch.id,b.id);
  close(patch.x-a.x-a.w,c.x-patch.x-b.w);
  const [vertical]=distribute(items,"y");
  assert.equal(vertical.id,a.id);
  close(vertical.y-b.y-b.h,c.y-vertical.y-a.h);
  assert.deepEqual(distribute([a,{...b,...patch},c],"x"),[]);
  assert.deepEqual(distribute([a,{...b,x:.34},{...c,x:.35}],"x"),[]);
});

test("Dragging a selection clamps the whole group to the slide, without squeezing gaps",()=>{
  const changes=translate(items,-3,8);
  assert.equal(changes.length,3);
  changes.forEach((v,i)=>{
    close(v.x,items[i].x-.1);
    close(v.y,items[i].y+.11);
    assert.deepEqual(Object.keys(v).sort(),["id","x","y"]);
  });
  assert.deepEqual(translate(items,0,0),[]);
  assert.deepEqual(translate(items,0,1e-12),[]);
  assert.ok(translate(items,.01,0).every(p=>!("y" in p)));
});

test("Never move cells, ambiguous or incomplete selections, invalid or cross-page coordinates",()=>{
  const [a,b,c]=items;
  for(const rows of [[a],[a,b,b],[a,b,{...c,table:b.id}],[a,b,{...c,page:2}],
    [a,b,{...c,x:NaN}],[a,b,{...c,y:-1}],[a,b,{...c,w:0}]]){
    assert.deepEqual(translate(rows,.3,.2),[]);
    assert.deepEqual(distribute(rows,"x"),[]);
  }
  assert.deepEqual(translate(items,NaN,.3),[]);
  assert.deepEqual(distribute(items,"bad"),[]);
});
