// The simulated host commits commands at sync. Every getItem resolves a fresh proxy by ID.
import assert from "node:assert/strict";
import { test } from "node:test";

import { preparePowerPoint } from "../../microsoft365/powerpoint-actions.js";

const page = (style = "content") => ({ op:"add_slide", style, title:"Un nouveau marché", body:"Les ventes ont augmenté de 12 %." });
const box = (style = "body") => ({ op:"add_textbox", style, text:"Les données couvrent les douze derniers mois." });
const align = (position = "center") => ({ op:"align_shape", position });
const prior = globalThis.PowerPoint;
const slide = (id, index) => ({ id, index, shapes:[], background:{} });
const shape = (id, type, rect) => ({ id, type, creationId:"created-"+id, name:type+" "+id, visible:true, level:0,
  rotation:0, ...rect, frame:{range:{font:{},paragraph:{}}}, fill:{}, line:{} });

function mock(t) {
  t.after(() => { globalThis.PowerPoint = prior; });
  const doc = { id:"one", size:{slideWidth:960,slideHeight:540}, properties:{ revisionNumber:2 },
    slides:[slide("240",0),slide("261",1)], masters:[{id:"A", layouts:[{id:"L",type:"Title"}]},
      {id:"B", layouts:[{id:"M",type:"Blank"}]}] };
  const existing = shape("45","TextBox",{left:20,top:15,width:280,height:90});
  existing.frame.range.text = "À conserver";
  doc.slides[0].shapes.push(existing);
  const host = { doc, existing, selected:["240"], selectedShapes:["45"], syncs:0, runs:0, writes:[], next:68 };
  globalThis.PowerPoint = { async run(callback) {
    host.runs++;
    const pending = [];
    function mutate(op, apply) {
      pending.push(() => {
        host.writes.push(op);
        if (host.ignore !== op) apply();
      });
    }
    function proxy(read, methods = {}, writable = []) {
      const obj = { ...methods, load(fields) {
        const keys = Array.isArray(fields) ? fields : fields.split(",");
        pending.push(() => {
          const values = read();
          if (!values) throw new Error("Missing host object");
          if ("isNullObject" in values) obj.isNullObject = values.isNullObject;
          if (!obj.isNullObject) for (const key of keys) {
            assert.ok(key in values, "Unsupported property " + key);
            obj[key] = values[key];
          }
        });
        return this;
      } };
      return new Proxy(obj, { set(target,key,value) {
        assert.ok(writable.includes(key), "Unsupported setter " + String(key));
        target[key] = value;
        mutate(key, () => { read()[key] = value; });
        return true;
      } });
    }
    function collection(source, item, extra = {}) {
      return { ...extra, getItem(id) { return item(() => source().find(x => x.id === id)); },
        load(fields) {
          const names = (Array.isArray(fields) ? fields : fields.split(",")).map(k => k.replace(/^items\//,""));
          pending.push(() => {
            this.items = source().map(value => {
              const data = Object.fromEntries(names.map(k => {
                assert.ok(k in value,"Unknown collection field "+k);
                return [k,value[k]];
              }));
              return item === master ? { ...data, layouts:collection(() => value.layouts,proxy) } : data;
            });
          });
        } };
    }
    const master = read => proxy(read);
    function makeShape(read) {
      const font = proxy(() => read().frame.range.font, {}, ["name","size","bold","color"]);
      const paragraphFormat = proxy(() => read().frame.range.paragraph, {}, ["horizontalAlignment"]);
      const textRange = proxy(() => read().frame.range, {font,paragraphFormat});
      const textFrame = proxy(() => read().frame,{textRange}, ["leftMargin","rightMargin","topMargin","bottomMargin",
        "wordWrap","autoSizeSetting","verticalAlignment"]);
      const lineFormat = proxy(() => read().line, {}, ["visible"]);
      const fill = proxy(() => read().fill, {
        clear:() => mutate("clearFill",() => {read().fill={};}),
        setSolidColor:color => mutate("solid",() => {read().fill.foregroundColor=color;}),
      });
      return proxy(read,{textFrame,fill,lineFormat},["left","isDecorative"]);
    }
    function makeSlide(read) {
      function add(type,rect,values) {
        let added;
        mutate("addShape",() => {
          added=shape(String(host.next++),type,rect);
          if (values.text && host.ignore!=="text") added.frame.range.text=values.text;
          if (values.kind) added.kind=values.kind;
          read().shapes.push(added);
        });
        return makeShape(()=>added);
      }
      const shapes=collection(()=>read().shapes,makeShape,{
        addGeometricShape:(kind,rect)=>add("GeometricShape",rect,{kind}),
        addTextBox:(text,rect)=>add("TextBox",rect,{text}),
      });
      const background=proxy(()=>read().background,{fill:{
        setSolidFill:({color})=>mutate("bg",()=>{read().background.color=color;}),
        getSolidFillOrNullObject:()=>proxy(()=>({isNullObject:!read().background.color,color:read().background.color})),
      }},["areBackgroundGraphicsHidden"]);
      return proxy(read,{shapes,background});
    }
    const slides=collection(()=>doc.slides,makeSlide,{add(options) {
      // PowerPointApi SlideCollection.add returns void, unlike ShapeCollection.addTextBox.
      mutate("addSlide",()=>{
        assert.deepEqual(options,{slideMasterId:"B",layoutId:"M"});
        const s=slide("new-"+doc.slides.length,doc.slides.length);
        doc.slides.push(s);
        host.selected=[s.id]; host.selectedShapes=[];
      });
    }});
    const presentation=proxy(()=>doc,{
      pageSetup:proxy(()=>doc.size),properties:proxy(()=>doc.properties),slides,
      slideMasters:collection(()=>doc.masters,master),
      getSelectedSlides:()=>collection(()=>doc.slides.filter(s=>host.selected.includes(s.id)),makeSlide),
      getSelectedShapes:()=>collection(()=>doc.slides.filter(s=>host.selected.includes(s.id))
        .flatMap(s=>s.shapes.filter(x=>host.selectedShapes.includes(x.id))),makeShape),
    });
    const answer=await callback({presentation,async sync(){
      host.syncs++;
      host.before?.(host);
      for(const op of pending.splice(0)) op();
    }});
    assert.equal(pending.length,0);
    return answer;
  }};
  return host;
}

test("all actions stay native, target the original selection, and are applied once after approval",async t=>{
  const h=mock(t);
  const actions=[page("cover"),box("heading"),page("content"),align(),page("highlight")];
  const apply=await preparePowerPoint(actions);
  assert.deepEqual(h.writes,[]);
  actions[0].title="Changed after approval"; actions[1].text="Different"; actions[3].position="right";
  const result=await apply();
  assert.deepEqual(result,{slidesAdded:3,textboxesAdded:1,shapesAligned:1});
  assert.equal(h.runs,2);
  assert.equal(h.existing.left,340);
  assert.equal(h.existing.frame.range.text,"À conserver");
  const [first,other,...added]=h.doc.slides;
  assert.equal(other.shapes.length,0);
  assert.equal(first.shapes.length,2);
  assert.equal(first.shapes[1].frame.range.text,box().text);
  assert.ok(first.shapes[1].top > h.existing.top+h.existing.height);
  assert.equal(new Set(added.map(s=>s.background.color)).size,3);
  for(const s of added) {
    const [title,body]=s.shapes.filter(x=>x.type==="TextBox");
    assert.equal(title.frame.range.text,page().title);
    assert.equal(body.frame.range.text,page().body);
    assert.ok(title.frame.range.font.size>body.frame.range.font.size);
    assert.equal(title.frame.range.font.bold,true);
    assert.ok(s.shapes.some(x=>x.kind && x.isDecorative && !x.line.visible));
  }
  await assert.rejects(apply(),{message:"changed"});
  assert.equal(h.runs,2);
});

test("eight slides on an empty standard or wide presentation, long text and exact UTF-16 limits",async t=>{
  for (const w of [720,960]) {
    const h=mock(t);
    h.doc.size.slideWidth=w;
    h.doc.slides=[]; h.selected=[]; h.selectedShapes=[];
    const pages=Array.from({length:8},(_,i)=>({...page(["highlight","content","cover"][i%3]),
      title:"🐦".repeat(35),body:"a".repeat(280)}));
    await (await preparePowerPoint(pages))();
    assert.equal(h.doc.slides.length,8);
    for(const s of h.doc.slides) for(const x of s.shapes) {
      assert.ok(x.left>=0 && x.top>=0 && x.left+x.width<=w+.01 && x.top+x.height<=540.01);
      if (x.type==="TextBox") {
        assert.equal(x.frame.wordWrap,true);
        assert.equal(x.frame.autoSizeSetting,"AutoSizeTextToFitShape");
      }
    }
  }
});

test("align a single image to each edge or center, preserving vertical position and size",async t=>{
  for(const [position,x] of [["left",0],["center",220],["right",440]]) {
    const h=mock(t);
    h.doc.size.slideWidth=720;
    h.existing.type="Image";
    h.doc.masters=[];
    await (await preparePowerPoint([align(position)]))();
    assert.deepEqual(h.writes,["left"]);
    assert.equal(h.existing.left,x);
    assert.equal(h.existing.top,15);
    assert.equal(h.existing.width,280);
  }
});

test("a textbox avoids existing geometry and works without a selected shape",async t=>{
  for (const style of ["caption","body","heading"]) {
    const h=mock(t);
    h.selectedShapes=[];
    h.doc.masters=[];
    await (await preparePowerPoint([{...box(style),text:"a".repeat(140)}]))();
    const added=h.doc.slides[0].shapes.at(-1);
    assert.equal(added.frame.range.text.length,140);
    assert.equal(added.frame.range.font.bold,style==="heading");
    assert.ok(added.top>=105 && added.top+added.height<=540);
  }
});

test("invalid plans never enter Office, including a bad last action",async t=>{
  const h=mock(t);
  for(const actions of [null,{},[],Array(9).fill(page()),[null],[{}],[{op:"delete"}],[box(),box()],[align(),align()],
    [{...align(),position:"centered"}],[{...box(),style:"title"}],[{...page(),style:"bullet"}],
    [{...page(),title:"🐦".repeat(35)+"a"}],[{...page(),body:"a".repeat(281)}],
    [page(),{...box(),text:"x".repeat(141)}],[page(),{...align(),slide:1}],
    ...[""," ","\n","foo\r","\ud800","a\u2028b","\u0000",3].map(v=>[{...box(),text:v}])])
    await assert.rejects(preparePowerPoint(actions),{message:"invalid"});
  assert.equal(h.runs,0);
});

test("the complete plan is refused before appending anything if any target is unsupported",async t=>{
  for(const change of [h=>h.doc.masters=[],h=>h.doc.masters[1].layouts[0].type="Title",h=>h.selected=[],
    h=>h.selected=["240","261"],h=>h.selectedShapes=[],h=>h.doc.id="",h=>h.doc.size.slideWidth=NaN,
    h=>h.existing.level=1,h=>h.existing.rotation=30,h=>h.existing.type="Group",h=>h.existing.visible=false,
    h=>h.existing.width=965,h=>Object.assign(h.existing,{width:960,height:540,top:0,left:0})]) {
    const h=mock(t);change(h);
    await assert.rejects(preparePowerPoint([page(),box(),align()]),{message:"unsupported"});
    assert.deepEqual(h.writes,[]);
  }
});

test("different deck, selection, layout or changed target refuses every write",async t=>{
  for(const change of [h=>h.doc.id="other",h=>h.doc.properties.revisionNumber++,h=>h.doc.size.slideHeight++,
    h=>h.doc.slides[1].id="other",h=>h.doc.masters[1].layouts[0].id="other",h=>h.selected=["261"],
    h=>h.selectedShapes=[],h=>h.existing.creationId="other",h=>h.existing.frame.range.text+="!",
    h=>h.existing.top++,h=>h.existing.width++,h=>h.existing.name="New",
    h=>h.doc.slides[0].shapes.push(shape("40","Image",{left:0,top:250,width:110,height:40}))]) {
    const h=mock(t);
    const apply=await preparePowerPoint([page(),box(),align()]);
    change(h);
    await assert.rejects(apply(),{message:"changed"});
    assert.deepEqual(h.writes,[]);
  }
});

test("a concurrent edit while appending slides prevents a late write to the original target",async t=>{
  const h=mock(t);
  const apply=await preparePowerPoint([page(),box(),align()]);
  h.before=host=>{if(host.syncs===5)host.existing.frame.range.text="Édité entre-temps";};
  await assert.rejects(apply(),{message:"verify"});
  assert.deepEqual(h.writes,["addSlide"]);
  assert.equal(h.existing.left,20);
  assert.equal(h.existing.frame.range.text,"Édité entre-temps");
});

test("an older host without slide dimensions is unsupported before approval",async t=>{
  const h=mock(t);
  h.doc.size=undefined;
  await assert.rejects(preparePowerPoint([page()]),{message:"unsupported"});
  assert.deepEqual(h.writes,[]);
});

test("lost writes, interrupted sync and readback drift yield verify without retry or raw host diagnostics",async t=>{
  for(const fail of [h=>h.ignore="addSlide",h=>h.ignore="text",h=>h.ignore="left",h=>h.ignore="bg",
    h=>h.ignore="size",h=>h.ignore="solid",h=>h.before=h=>{if(h.syncs===7)h.doc.id="changed";},
    h=>h.before=h=>{if(h.syncs===6)throw new Error("Confidential slide contents");}]) {
    const h=mock(t);
    const apply=await preparePowerPoint([page(),box(),align()]);
    fail(h);
    await assert.rejects(apply(),{message:"verify"});
    const count=h.writes.length;
    await assert.rejects(apply(),{message:"changed"});
    assert.equal(h.writes.length,count);
  }
});

test("slide edits use the preview geometry and never switch to a different presentation", async t=>{
  const h=mock(t);
  const apply=await preparePowerPoint([page(),align()]);
  const edited=[{...page("cover"),title:"September review"},align()];
  apply.revise(edited);
  assert.throws(()=>apply.revise([page(),align("right")]));
  assert.throws(()=>apply.revise([{...page(),title:""},align()]));
  const view=apply.slides();
  assert.equal(view.w,960);
  assert.equal(view.slides[0].parts.find(p=>p.bold).text,"September review");
  view.slides[0].parts.find(p=>p.bold).text="Unapproved";
  assert.deepEqual(h.writes,[]);
  await apply();
  const added=h.doc.slides.at(-1);
  assert.equal(added.background.color,view.slides[0].background);
  assert.equal(added.shapes.find(s=>s.type==="TextBox").frame.range.text,"September review");
  assert.throws(()=>apply.revise(edited));
  const other=mock(t);
  const pending=await preparePowerPoint([page()]);
  other.doc.properties.revisionNumber++;
  pending.revise([page("cover")]);
  await assert.rejects(pending(),{message:"changed"});
  assert.deepEqual(other.writes,[]);
});
