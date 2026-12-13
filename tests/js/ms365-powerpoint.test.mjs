// Run with node --test tests/js/ms365-powerpoint.test.mjs. No Office login, network, or deck needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { readPowerPoint } from "../../microsoft365/powerpoint.js";

// PowerPointApi 1.8 contract. New proxies per run and per getItem. A load or write is not reflected in
// the host until sync, so reading the optimistic property on the old proxy cannot verify a failed write.
function mock() {
  const host = {
    runs:0, syncs:0, writes:[], text:"Les ventes 🐦 progressent", doc:"presentation-1",
    slide:{id:"256",index:2}, shape:{id:"7",type:"TextBox",name:"Zone de texte 2",level:0,
      left:12,top:26,width:310,height:72,zOrderPosition:4},
    placeholder:{type:"Title",containedType:"TextBox"},
    font:{name:"Aptos",size:26,color:"#123456",bold:false,italic:false,underline:"None",
      allCaps:false,smallCaps:false,strikethrough:false,doubleStrikethrough:false,subscript:false,superscript:false},
    alignment:"Left", bullets:false, links:0, shapes:1, slides:1,
    selected:{isNullObject:true}, hasText:true,
  };
  host.api = { async run(callback) {
    host.runs++;
    const pending = [];
    function loadable(read, extra={}) {
      return Object.assign(extra, {load(fields) {
        const keys = Array.isArray(fields) ? fields : fields.split(",");
        pending.push(()=>{
          const values = read();
          if ("isNullObject" in values) this.isNullObject=values.isNullObject;
          if (!values.isNullObject) for (const key of keys) {
            assert.ok(key in values, "unknown load property "+key);
            this[key]=values[key];
          }
        });
        return this;
      }});
    }
    function collection(source, count) {
      return {load(fields){
        const names=(Array.isArray(fields)?fields:fields.split(",")).map(k=>k.replace(/^items\//,""));
        pending.push(()=>{
          this.items = Array.from({length:host[count]},()=>Object.fromEntries(names.map(k=>[k,host[source][k]])));
        });
      }};
    }
    function getShape(id) {
      if (id!==host.shape.id) throw new Error("Missing shape");
      const font=loadable(()=>host.font);
      const paragraphFormat=loadable(()=>({horizontalAlignment:host.alignment}),{
        bulletFormat:loadable(()=>({visible:host.bullets})),
      });
      const range={font,paragraphFormat,load(keys){
        assert.equal(keys,"text");
        pending.push(()=>this.value=host.text);
      },get text(){return this.value;},set text(value){
        this.value=value;
        pending.push(()=>{
          host.writes.push({id,value});
          if(!host.ignoreWrite) host.text=value;
        });
      }};
      return loadable(()=>host.shape,{
        textFrame:loadable(()=>({hasText:host.hasText}),{textRange:range}),
        get placeholderFormat(){
          assert.equal(host.shape.type,"Placeholder");
          return loadable(()=>host.placeholder);
        },
      });
    }
    const presentation=loadable(()=>({id:host.doc}),{
      getSelectedShapes:()=>collection("shape","shapes"), getSelectedSlides:()=>collection("slide","slides"),
      getSelectedTextRangeOrNullObject:()=>loadable(()=>({text:host.text,...host.selected}),{
        getParentTextFrame:()=>({getParentShape:()=>loadable(()=>({id:host.highlightId ?? host.shape.id}))}),
      }),
      slides:{getItem(id) {
        if(id!==host.slide.id) throw new Error("Missing slide");
        return loadable(()=>host.slide,{shapes:{getItem:getShape},hyperlinks:{getCount() {
          const result={};
          pending.push(()=>result.value=host.links);
          return result;
        }}});
      }},
    });
    const result = await callback({presentation,async sync(){
      host.syncs++;
      host.beforeSync?.(host);
      for(const task of pending.splice(0)) task();
    }});
    assert.equal(pending.length,0);
    return result;
  }};
  return host;
}

for(const type of ["TextBox","GeometricShape","Placeholder"]) {
  test("PowerPoint reads exactly one "+type+", then writes and reads back by ID",async()=>{
    const h=mock();
    h.shape.type=type;
    const captured=await readPowerPoint(h.api);
    assert.equal(captured.text,h.text);
    assert.equal(captured.target,type==="Placeholder"?"Diapositive 3 · Titre":"Diapositive 3 · Zone de texte");
    assert.deepEqual(h.writes,[]);
    const updated="Ventes en hausse 🐦";
    assert.equal(await captured.apply(updated),updated);
    assert.deepEqual(h.writes,[{id:"7",value:updated}]);
    assert.equal(h.runs,2);
    assert.equal(h.syncs,5);
    await assert.rejects(captured.apply("Encore"),{message:"changed"});
    assert.equal(h.writes.length,1);
  });
}

test("a whole highlighted text range can be edited, never just a prefix or cursor", async()=>{
  const h=mock();
  h.selected={isNullObject:false,start:0,length:h.text.length};
  const source=await readPowerPoint(h.api);
  assert.equal(await source.apply("Correct"),"Correct");
  for(const [start,length] of [[0,2],[2,5],[0,0]]) {
    h.selected={isNullObject:false,start,length};
    await assert.rejects(readPowerPoint(h.api),{message:"selection"});
  }
  h.selected={isNullObject:false,start:0,length:h.text.length,text:"Another"};
  await assert.rejects(readPowerPoint(h.api),{message:"selection"});
  h.selected.text=h.text;
  h.highlightId="other";
  await assert.rejects(readPowerPoint(h.api),{message:"selection"});
});

test("reject no selection, multiple selections and empty text",async()=>{
  for(const values of [{slides:0},{slides:2},{shapes:0},{shapes:2},{text:"  "},{hasText:false}]) {
    const h=Object.assign(mock(),values);
    await assert.rejects(readPowerPoint(h.api),{message:"selection"});
    assert.deepEqual(h.writes,[]);
  }
});

test("deny unsafe targets, incomplete Office APIs, links, mixed formatting and lists",async()=>{
  await assert.rejects(readPowerPoint({}),{message:"unsupported"});
  for(const change of [
    h=>h.doc="", h=>h.slide.index=undefined, h=>h.shape.level=1, h=>h.shape.type="Group",
    h=>h.shape.type="Chart", h=>h.shape.type="Image",h=>h.shape.type="Table",h=>h.shape.left=NaN,
    h=>{h.shape.type="Placeholder";h.placeholder.type="SlideNumber";},
    h=>{h.shape.type="Placeholder";h.placeholder.containedType="Chart";},
    h=>h.links=1,h=>h.links=undefined,h=>h.alignment=null,h=>h.font.underline="Mixed",h=>h.bullets=true,h=>h.bullets=null,
    h=>h.text="Plusieurs\rparagraphes",h=>h.text="a".repeat(2001),
    ...Object.keys(mock().font).map(key=>h=>h.font[key]=null),
  ]) {
    const h=mock();
    change(h);
    await assert.rejects(readPowerPoint(h.api),{message:"unsupported"});
    assert.equal(h.writes.length,0);
  }
});

test("a host changing selection during the initial read cannot be silently captured",async()=>{
  const h=mock();
  h.beforeSync=host=>{if(host.syncs===2)host.shape.left++;};
  await assert.rejects(readPowerPoint(h.api),{message:"changed"});
  assert.deepEqual(h.writes,[]);
});

test("repeated read-only verification and host failures leave the PowerPoint snapshot usable",async()=>{
  const h=mock();
  const source=await readPowerPoint(h.api);
  await source.verify();
  await source.verify();
  assert.equal(h.runs,3);
  assert.equal(h.syncs,4);
  h.beforeSync=()=>{throw new Error("Confidential slide contents");};
  await assert.rejects(source.verify(),{message:"changed"});
  h.beforeSync=null;
  await source.verify();
  assert.deepEqual(h.writes,[]);
  assert.equal(await source.apply("Correct"),"Correct");
  await assert.rejects(source.verify(),{message:"changed"});
  assert.deepEqual(h.writes,[{id:"7",value:"Correct"}]);
});

test("any target or content drift before confirmation stops verification and the write",async()=>{
  for(const change of [
    h=>h.doc="presentation-2",h=>h.slide.id="257",h=>h.shape.id="8",h=>h.slide.index++,
    h=>h.shape.left++,h=>h.shape.top++,h=>h.shape.height++,h=>h.shape.width++,h=>h.shape.name="New",
    h=>h.shape.zOrderPosition++,h=>h.shape.type="GeometricShape",h=>h.links++,h=>h.font.size++,
    h=>h.font.bold=true,h=>h.font.underline="Single",h=>h.text+="!",h=>h.alignment="Center",
    h=>h.shapes=0,h=>h.shapes=2,h=>h.selected={isNullObject:false,start:0,length:h.text.length},
  ]) {
    const h=mock();
    const source=await readPowerPoint(h.api);
    change(h);
    await assert.rejects(source.verify(),{message:"changed"});
    assert.deepEqual(h.writes,[]);
    await assert.rejects(source.apply("Interdit"),{message:"changed"});
    assert.equal(h.writes.length,0);
  }
});

test("reject empty, unbounded, malformed or multiline proposals before entering Office",async()=>{
  const h=mock();
  const source=await readPowerPoint(h.api);
  for(const value of [null,1,"", "   ","x\ry","x\ny","x\u0000y","\ud800","x".repeat(2001)])
    await assert.rejects(source.apply(value),{message:"unsupported"});
  assert.equal(h.runs,1);
  assert.equal(await source.apply(h.text),h.text);
  assert.equal(h.writes.length,0);
});

test("lost write, failed sync or change of slide during verification always requests manual verification",async()=>{
  for (const fail of [h=>h.ignoreWrite=true, h=>h.beforeSync=host=>{if(host.syncs===5)host.slide.index++;},
    h=>h.beforeSync=host=>{if(host.syncs===5)host.links++;},
    h=>h.beforeSync=host=>{if(host.syncs===4)throw new Error("Confidential slide contents");}]) {
    const h=mock();
    const source=await readPowerPoint(h.api);
    fail(h);
    await assert.rejects(source.apply("Remplacement"),{message:"verify"});
    assert.ok(h.writes.length<=1);
  }
});

test("rewriting a formatted title cannot silently undo the approved appearance or layout",async()=>{
  for(const [field,change] of [
    ["font",h=>h.font.name="Calibri"],["size",h=>h.font.size--],["colour",h=>h.font.color="#FFFFFF"],
    ["weight",h=>h.font.bold=false],["alignment",h=>h.alignment="Left"],["list",h=>h.bullets=true],
    ["position",h=>h.shape.left++],["width",h=>h.shape.width--],["order",h=>h.shape.zOrderPosition++],
    ["placeholder",h=>h.placeholder.type="Subtitle"],["text frame",h=>h.hasText=false],
  ]) {
    const h=mock();
    h.shape.type="Placeholder";
    h.font.name="Georgia";
    h.font.bold=true;
    h.alignment="Center";
    const source=await readPowerPoint(h.api);
    // The text was written, but the host dropped formatting or moved the title at the next sync.
    h.beforeSync=host=>{if(host.writes.length) change(host);};
    await assert.rejects(source.apply("New title"),{message:"verify"},field);
    assert.equal(h.text,"New title");
    await assert.rejects(source.apply("Try again"),{message:"changed"});
    assert.deepEqual(h.writes,[{id:"7",value:"New title"}]);
  }
});

test("readback stays on the approved shape when rewriting collapses the selection",async()=>{
  const h=mock();
  h.font.name="Georgia";
  h.selected={isNullObject:false,start:0,length:h.text.length};
  const source=await readPowerPoint(h.api);
  h.beforeSync=host=>{if(host.writes.length) {
    host.shapes=0;
    host.selected={isNullObject:true};
  }};
  assert.equal(await source.apply("Shorter"),"Shorter");
  assert.equal(h.font.name,"Georgia");
  assert.deepEqual(h.writes,[{id:"7",value:"Shorter"}]);
});

test("raw host errors never escape in the error message",async()=>{
  await assert.rejects(readPowerPoint({run(){throw new Error("Confidential slide contents");}}),{message:"unsupported"});
});
