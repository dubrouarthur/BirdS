import { test } from "node:test";
import assert from "node:assert/strict";
import { paperInk } from "../../birds/web/static/native-paper.js";

test("PowerPoint cover ink follows the uppermost rectangle behind the title, leaving Office colors intact", () => {
  const shape = {preset:"rect",page:1,x:0,y:0,w:1,h:1};
  const text = {id:"title",page:1,x:.04,y:.2,w:.5,h:.2,color:"#FFFFFF"};
  const blocks = [
    {...shape,id:"full",fill:"#0c1112"}, {...shape,id:"cover",fill:"#3b1f14"},
    {...shape,id:"other",page:2,fill:"#000000"}, {...shape,id:"line",h:.03,fill:"#26c3ca"},
    text, {...shape,id:"above",fill:"#001133"}
  ];
  const before = JSON.stringify(blocks);
  const input = {style:{}};
  const paint = edits => paperInk({},input,text,"#d4fefe",blocks,id=>({...blocks.find(b=>b.id===id),...edits[id]}));
  paint({});
  assert.equal(input.style.backgroundColor,"#3b1f14");
  paint({cover:{x:.5}});
  assert.equal(input.style.backgroundColor,"#0c1112");
  assert.equal(JSON.stringify(blocks),before);
});
