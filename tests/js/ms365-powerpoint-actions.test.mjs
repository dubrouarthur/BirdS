import assert from "node:assert/strict";
import { test } from "node:test";
import { mock, shape, slide } from "./ms365-powerpoint-host.mjs";

import { preparePowerPoint, prepareFormat } from "../../microsoft365/powerpoint-actions.js";

const page = (style = "content") => ({ op:"add_slide", style, title:"Un nouveau marché", body:"Les ventes ont augmenté de 12 %." });
const box = (style = "body") => ({ op:"add_textbox", style, text:"Les données couvrent les douze derniers mois." });
const align = (position = "center") => ({ op:"align_shape", position });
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

test("detailed content keeps every point editable and legible on standard and wide slides",async t=>{
  const points=[
    "Prendre la mesure du problème. Les délais de livraison incluent le temps de préparation, le transport et la réception.",
    "Repérer les retards. Comparer les jours ouvrés à périmètre constant avant de classer les fournisseurs par zone.",
    "Vérifier sur le terrain. Croiser les écarts avec le registre des incidents avant de définir le prochain objectif.",
  ];
  const title="Délai de livraison par zone";
  const body=("Collect evidence, verify and report. ".repeat(16)).slice(0,556)+" end";
  for(const w of [720,960]){
    const h=mock(t);
    h.doc.size.slideWidth=w;
    const actions=[points.join(" • "),body].map(body=>({...page(),title,body}));
    const apply=await preparePowerPoint(actions);
    const slides=apply.slides().slides;
    assert.deepEqual(h.writes,[]);
    for(const [i,s] of slides.entries()){
      const texts=s.parts.filter(p=>p.text);
      assert.deepEqual(texts.map(p=>p.text),[title,...(i ? [body] : points)]);
      for(const {rect:r,size,checkFit} of texts){
        assert.ok(size>=16 && !checkFit);
        assert.ok(r.left>=0 && r.top>=0 && r.left+r.width<=w && r.top+r.height<=540);
      }
      for(let j=1;j<texts.length;j++)
        assert.ok(texts[j-1].rect.top+texts[j-1].rect.height<=texts[j].rect.top);
    }
    await apply();
    for(const [i,s] of h.doc.slides.slice(-2).entries()){
      const words=s.shapes.filter(x=>x.type==="TextBox").map(x=>x.frame.range.text);
      assert.equal(words[0],title);
      assert.equal(words.slice(1).join(" • "),actions[i].body);
    }
  }
});

test("an awkward block warns without cutting content and revisions reflow in place", async t=>{
  const h=mock(t);
  const body="W".repeat(560);
  const apply=await preparePowerPoint([{...page(),body}]);
  const copy=apply.slides().slides[0].parts.find(p=>p.text===body);
  assert.ok(copy.checkFit);
  assert.throws(()=>apply.revise([{...page("cover"),body}]),{message:"invalid"});
  assert.deepEqual(h.writes,[]);
  apply.revise([{...page(),body:"One point • Another point"}]);
  await apply();
  assert.deepEqual(h.doc.slides.at(-1).shapes.filter(x=>x.type==="TextBox").map(x=>x.frame.range.text),
    [page().title,"One point","Another point"]);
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
    [{...page(),title:"🐦".repeat(35)+"a"}],[{...page(),body:"a".repeat(561)}],
    [{...page("cover"),body:"a".repeat(281)}],[{...page("highlight"),body:"a".repeat(281)}],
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

const style = { background:"#FF7900", font:"Georgia" };
const photo = { width:1, height:1, base64:"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==" };

test("restyle the selected Bird cover in place, preserving text, layout and other slides",async t=>{
  const h=mock(t);
  await (await preparePowerPoint([page("cover")]))();
  const cover=h.doc.slides.at(-1), earlier=JSON.stringify(h.doc.slides.slice(0,2));
  const copy=cover.shapes.filter(s=>s.type==="TextBox");
  const original=copy.map(s=>s.frame.range.text);
  const local={...photo};
  h.writes=[];
  const {apply,target}=await prepareFormat(style,local);
  assert.deepEqual(target,{slideNumber:3,textCount:2,hasPhoto:true});
  assert.deepEqual(h.writes,[]);
  local.base64="changed";
  const summary=await apply();
  assert.deepEqual(summary,{slidesAdded:0,slidesFormatted:1,textsFormatted:2,photosAdded:1});
  assert.equal(h.doc.slides.length,3);
  assert.equal(JSON.stringify(h.doc.slides.slice(0,2)),earlier);
  assert.equal(cover.background.color,style.background);
  assert.ok(copy.every(s=>s.frame.range.font.name==="Georgia"));
  assert.deepEqual(copy.map(s=>s.frame.range.text),original);
  const picture=cover.shapes.at(-1);
  assert.equal(picture.fill.base64,photo.base64);
  assert.equal(picture.width,picture.height);
  assert.ok(picture.left > Math.max(...copy.map(s=>s.left+s.width)));
  assert.equal(h.writes.filter(op=>op==="addShape").length,1);
  await assert.rejects(apply(),{message:"changed"});
});

test("font and background also work separately, including mixed fonts, empty placeholders and photos",async t=>{
  const h=mock(t);
  h.selectedShapes=[];
  const s=h.doc.slides[0];
  s.background={type:"Gradient"};
  h.existing.frame.range.font.name=null;
  const empty=shape("104","Placeholder",{left:330,top:15,width:300,height:140});
  empty.frame.isNullObject=true;
  s.shapes.push(empty,shape("105","Image",{left:680,top:100,width:190,height:150}));
  const apply=await preparePowerPoint([{op:"format_slide",font:"Georgia"}]);
  assert.deepEqual(apply.target,{slideNumber:1,textCount:1,hasPhoto:false});
  await apply();
  assert.deepEqual(h.writes,["name"]);
  assert.equal(h.existing.frame.range.font.name,"Georgia");
  h.selected=["261"];
  await (await prepareFormat({background:style.background})).apply();
  assert.deepEqual(h.writes,["name","bg"]);
  assert.equal(h.doc.slides[1].background.color,style.background);
  await assert.rejects(prepareFormat(style),{message:"unsupported"});
});

test("a stale slide, background, font, selection or text stops the whole format before writing",async t=>{
  for (const change of [h=>h.doc.id="other",h=>h.selected=["261"],h=>h.selected=["240","261"],
    h=>h.doc.slides[0].background.color="#F00000",h=>h.existing.frame.range.text+="!",
    h=>h.existing.frame.range.font.name="Arial",h=>h.existing.width++,
    h=>h.before=h=>{ if(h.syncs===8) h.selected=["261"]; },
    h=>h.before=h=>{ if(h.syncs===8) h.doc.slides[0].background.color="#000000"; }]) {
    const h=mock(t);
    const {apply}=await prepareFormat(style,photo);
    change(h);
    await assert.rejects(apply(),{message:"changed"});
    assert.deepEqual(h.writes,[]);
  }
});

test("never report success on a dropped write, different picture geometry, or a duplicate slide",async t=>{
  for (const fail of [h=>h.ignore="name", h=>h.ignore="bg", h=>h.ignore="photo",
    h=>h.before=h=>{if(h.syncs===10) h.doc.slides[0].shapes.at(-1).width++;},
    h=>h.before=h=>{if(h.syncs===10) h.doc.slides.push(slide("extra",2));},
    h=>h.before=h=>{if(h.syncs===10) h.existing.frame.range.text="changed";}]) {
    const h=mock(t);
    const {apply}=await prepareFormat(style,photo);
    fail(h);
    await assert.rejects(apply(),{message:"verify"});
    const count=h.writes.length;
    await assert.rejects(apply(),{message:"changed"});
    assert.equal(h.writes.length,count);
    assert.ok(!h.writes.includes("addSlide"));
  }
});

test("invalid styles, embedded image data, unsupported files and no available space fail closed",async t=>{
  const h=mock(t);
  for (const options of [{},{background:"orange"},{font:"Georgia\nArial"},{font:5},{...style,photo}])
    await assert.rejects(prepareFormat(options),{message:"invalid"});
  for (const item of [{...photo,width:0},{...photo,height:5000},{...photo,base64:"https://example.invalid/photo"}])
    await assert.rejects(prepareFormat(style,item),{message:"photo"});
  await assert.rejects(preparePowerPoint([{op:"format_slide",...style},page()]),{message:"invalid"});
  assert.equal(h.runs,0);
  h.noPhoto=true;
  await assert.rejects(prepareFormat(style,photo),{message:"photo"});
  h.noPhoto=false;
  Object.assign(h.existing,{left:0,top:0,width:960,height:540});
  await assert.rejects(prepareFormat(style,photo),{message:"photo"});
  assert.deepEqual(h.writes,[]);
});

test("the photo picker preserves the original cover and consumes only the superseded draft",async t=>{
  const h=mock(t);
  await (await preparePowerPoint([page("cover")]))();
  h.writes=[];
  const first=await prepareFormat(style);
  assert.equal(first.target.hasPhoto,false);
  await assert.rejects(first.withPhoto({...photo,base64:"not an image"}),{message:"photo"});
  const attached=await first.withPhoto(photo);
  assert.deepEqual(attached.target,{slideNumber:3,textCount:2,hasPhoto:true});
  await assert.rejects(first.apply(),{message:"changed"});
  const removed=await attached.withPhoto(null);
  assert.deepEqual(removed.target,first.target);
  await assert.rejects(attached.apply(),{message:"changed"});
  const final=await removed.withPhoto(photo);
  assert.deepEqual(h.writes,[]);
  await final.apply();
  assert.equal(h.doc.slides.at(-1).shapes.at(-1).fill.base64,photo.base64);
  assert.equal(h.writes.filter(op=>op==="photo").length,1);
  await assert.rejects(final.withPhoto(photo),{message:"changed"});
});

test("photo selection and approval independently reject a change of target, content or selection",async t=>{
  for (const change of [h=>h.doc.id="other",h=>h.selected=["261"],h=>h.selected=[],h=>h.existing.frame.range.text+="!"]) {
    const h=mock(t);
    const draft=await prepareFormat(style);
    change(h);
    await assert.rejects(draft.withPhoto(photo),{message:"changed"});
    await assert.rejects(draft.apply(),{message:"changed"});
    assert.deepEqual(h.writes,[]);
    const later=mock(t);
    const updated=await (await prepareFormat(style)).withPhoto(photo);
    change(later);
    await assert.rejects(updated.apply(),{message:"changed"});
    assert.deepEqual(later.writes,[]);
  }
});

test("two simultaneous image choices cannot produce two active apply handles",async t=>{
  const h=mock(t);
  const draft=await prepareFormat(style);
  const choices=await Promise.allSettled([draft.withPhoto(photo),draft.withPhoto(photo)]);
  assert.equal(choices.filter(c=>c.status==="fulfilled").length,1);
  assert.equal(choices.find(c=>c.status==="rejected").reason.message,"changed");
  await choices.find(c=>c.status==="fulfilled").value.apply();
  assert.equal(h.writes.filter(op=>op==="photo").length,1);
});

test("photo-only preview captures the selected slide before the file picker, with no empty write",async t=>{
  const h=mock(t);
  const draft=await prepareFormat({},null);
  assert.equal(draft.apply,null);
  assert.equal(draft.target.slideNumber,1);
  await assert.rejects(draft.withPhoto(null),{message:"photo"});
  const attached=await draft.withPhoto(photo);
  assert.deepEqual(h.writes,[]);
  assert.deepEqual(await attached.apply(),{slidesAdded:0,slidesFormatted:1,textsFormatted:0,photosAdded:1});
  assert.equal(h.doc.slides[0].shapes.at(-1).fill.base64,photo.base64);
  assert.equal(h.existing.frame.range.font.name,"Calibri");
  assert.equal(h.doc.slides[0].background.color,"#FFFFFF");
});
