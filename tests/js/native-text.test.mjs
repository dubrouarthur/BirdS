import { test } from "node:test";
import assert from "node:assert/strict";
import { rebase, slices } from "../../birds/web/static/native-text.js";
import { wordOrder, reordered } from "../../birds/web/static/native-order.js";

test("styles use UTF-16 offsets, independent properties and later overrides",()=>{
  const base={text:"A😀BC",runs:[{start:1,end:4,bold:true}]};
  const patch={inline:[{start:1,end:5,color:"#202020"},{start:3,end:4,bold:false}]};
  assert.deepEqual(slices({...base,...patch},base,patch),[
    {start:0,end:1,style:{}},
    {start:1,end:3,style:{bold:true,color:"#202020"}},
    {start:3,end:4,style:{bold:false,color:"#202020"}},
    {start:4,end:5,style:{color:"#202020"}},
  ]);
  assert.equal(slices(base,base,{bold:false})[1].style.bold,undefined);
});

test("insertion before selected text moves its formatting, deletion removes it",()=>{
  const ranges=[{start:2,end:6,italic:true}];
  assert.deepEqual(rebase(ranges,"A Bird","A new Bird"),[{start:6,end:10,italic:true}]);
  assert.deepEqual(rebase(ranges,"A Bird","A "),[]);
  assert.deepEqual(rebase(ranges,"A Bird","A Birds"),ranges);
  assert.deepEqual(ranges,[{start:2,end:6,italic:true}]);
});

test("keep unchanged ranks in a permutation, restoring the initial order retains text edits",()=>{
  const blocks=["a","b","c"].map((id,rank)=>({id,rank,moveGroup:"one"}));
  blocks.push({id:"end"});
  const map=new Map(blocks.map(b=>[b.id,b])), initial=new Map([["c",{text:"New"}]]);
  const moved=reordered(["a","b","c"],"b",0,map,initial);
  assert.deepEqual(wordOrder(blocks,moved),["b","a","c","end"]);
  assert.deepEqual(moved.get("c"),{text:"New",rank:2});
  const restored=reordered(["b","a","c"],"a",0,map,moved);
  assert.deepEqual(restored,initial);
});
