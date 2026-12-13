// The simulated host commits commands at sync. Every getItem resolves a fresh proxy by ID.
const prior = globalThis.PowerPoint;
export const slide = (id, index) => ({ id, index, shapes:[], background:{ type:"Solid", color:"#FFFFFF", transparency:0 } });
export const shape = (id, type, rect) => ({ id, type, creationId:"created-"+id, name:type+" "+id, visible:true, level:0,
  rotation:0, isDecorative:false, ...rect, frame:{isNullObject:false,get hasText(){return !!this.range.text;},range:{font:{name:"Calibri"},paragraph:{}}}, fill:{type:"NoFill"}, line:{} });

export function mock(t) {
  function ensure(condition, message) {
    if (!condition) throw new Error(message);
  }
  t?.after(() => { if (prior) globalThis.PowerPoint = prior; else delete globalThis.PowerPoint; });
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
            ensure(key in values, "Unsupported property " + key);
            obj[key] = values[key];
          }
        });
        return this;
      } };
      return new Proxy(obj, { set(target,key,value) {
        ensure(writable.includes(key), "Unsupported setter " + String(key));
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
                ensure(k in value,"Unknown collection field "+k);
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
      const textFrame = proxy(() => read().frame,{textRange},
        ["leftMargin","rightMargin","topMargin","bottomMargin",
        "wordWrap","autoSizeSetting","verticalAlignment"]);
      const lineFormat = proxy(() => read().line, {}, ["visible"]);
      const fill = proxy(() => read().fill, {
        clear:() => mutate("clearFill",() => {read().fill={};}),
        setSolidColor:color => mutate("solid",() => {read().fill.foregroundColor=color;}),
        setImage:host.noPhoto ? undefined : base64 => mutate("photo",() => {read().fill={type:"PictureAndTexture",base64};}),
      });
      return proxy(read,{textFrame,fill,lineFormat,getTextFrameOrNullObject:()=>textFrame},["left","isDecorative"]);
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
      const background=proxy(()=>read().background,{fill:proxy(()=>read().background,{
        setSolidFill:({color,transparency=0})=>mutate("bg",()=>Object.assign(read().background,{type:"Solid",color,transparency})),
        getSolidFillOrNullObject:()=>proxy(()=>({...read().background,isNullObject:read().background.type!=="Solid"})),
      })},["areBackgroundGraphicsHidden"]);
      return proxy(read,{shapes,background});
    }
    const slides=collection(()=>doc.slides,makeSlide,{add(options) {
      // PowerPointApi SlideCollection.add returns void, unlike ShapeCollection.addTextBox.
      mutate("addSlide",()=>{
        ensure(options.slideMasterId==="B" && options.layoutId==="M", "Unknown slide layout");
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
    ensure(!pending.length, "Pending PowerPoint commands");
    return answer;
  }};
  return host;
}
