import {test} from "node:test";
import assert from "node:assert/strict";
import {matcher} from "../../birds/web/static/canvas-find.js";
import {replacements} from "../../birds/web/static/native-replace.js";

function revise(rows,term,by){
  const nodes=new Map(rows.map(row=>[row.id,row]));
  return replacements({nodes,current:id=>nodes.get(id)},matcher(term),by);
}

test("Word revises every occurrence literally, leaving intervening styles and images alone",()=>{
  const text="Île 🚲 île";
  const inline=[{start:0,end:3,bold:true},{start:4,end:6,italic:true},{start:7,end:10,bold:true}];
  const blocks=[{kind:"text",id:"a",text,inline},{kind:"image",text,id:"b"}];
  assert.deepEqual(revise(blocks,"île","$&"),[{id:"a",text:"$& 🚲 $&",inline:[
    {start:0,end:2,bold:true},{start:3,end:5,italic:true},{start:6,end:8,bold:true}]}]);
  assert.deepEqual(revise(blocks,"île",""),[{id:"a",text:" 🚲 ",inline:[{start:1,end:3,italic:true}]}]);
  assert.equal(blocks[0].text,text);
  assert.deepEqual(blocks[0].inline,inline);
});
test("A paragraph outside the native writer's limit prevents the whole edit",()=>{
  const blocks=[{id:"1",kind:"text",text:"a"},{id:"2",kind:"text",text:"a".repeat(20000)}];
  assert.equal(revise(blocks,"a","bc"),null);
  assert.deepEqual(revise(blocks,"a","a"),[]);
  assert.equal(revise(blocks,"a","🍵")[1].text.length,40000);
});
test("Unchanged matches keep their inline styles, offsets in a changed word stay inside its new text",()=>{
  const blocks=[{id:"p",kind:"text",text:"Port port",inline:[{start:1,end:3,underline:true},{start:5,end:9,bold:true}]}];
  assert.deepEqual(revise(blocks,"port","port"),[{id:"p",text:"port port",inline:[
    {start:0,end:4,underline:true},{start:5,end:9,bold:true}]}]);
});
