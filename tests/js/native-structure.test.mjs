import { test } from "node:test";
import assert from "node:assert/strict";
import { afterStructure } from "../../birds/web/static/native-structure.js";

test("page notes follow their own slide, including moves across several pages",()=>{
  const source = new Map([[0,"Deck"],[1,"A"],[2,"B"],[3,"C"],[4,"D"]]);
  function move(page,to,expected){
    const saved=afterStructure(source,{id:"deck",action:"move",page,to},page);
    assert.equal(saved.slide,to);
    assert.equal(saved.page,to);
    assert.deepEqual([0,1,2,3,4].map(n=>saved.notes.get(n)),["Deck",...expected]);
    assert.equal(source.get(1),"A");
  }
  move(1,4,"BCDA");
  move(4,2,"ADBC");
  move(2,2,"ABCD");
});

test("a new slide has no instructions carried over from its neighbour",()=>{
  for (const action of ["duplicate","insert"]) {
    const result=afterStructure(new Map([[0,"Deck"],[1,"A"],[2,"B"]]),{id:"deck",action,page:1},1);
    assert.equal(result.slide,2);
    assert.deepEqual([...result.notes],[[0,"Deck"],[1,"A"],[3,"B"]]);
  }
});

test("continue editing the saved page or target the first cell of the new table",()=>{
  const notes=new Map([[1,"intro"]]);
  const normal=afterStructure(notes,undefined,3);
  assert.equal(normal.slide,3);
  assert.equal(normal.editing,true);
  assert.notEqual(normal.notes,notes);
  const word=afterStructure(notes,{id:"new:table",kind:"table"},1);
  assert.equal(word.inserted,"new:table");
  assert.deepEqual(word.notes,notes);
});
