// PowerPointApi 1.10. The plan holds only plain data between the preview and the user's click.
import { revisionScope } from "./action-preview.js";

const fields = ["id", "creationId", "name", "type", "level", "visible", "rotation", "left", "top", "width", "height"];
const textTypes = ["TextBox", "GeometricShape", "Placeholder"];
const validId = value => typeof value === "string" && !!value.trim();
const oneLine = (value, limit) => validId(value) && value.length <= limit &&
  !/[\u0000-\u001f\u007f-\u009f\u2028\u2029\ud800-\udfff\ufffe\uffff]/u.test(value);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const ensure = ok => { if (!ok) throw new Error("unsupported"); };

function parse(actions) {
  if (!Array.isArray(actions) || !actions.length || actions.length > 8) throw new Error("invalid");
  const plan = { slides: [] };
  for (const action of actions) {
    if (!action || typeof action !== "object" || Array.isArray(action)) throw new Error("invalid");
    const { op, title, body, text, style, position } = action;
    const keys = Object.keys(action).sort().join(",");
    if (op === "add_slide" && keys === "body,op,style,title" && oneLine(title, 70) &&
        oneLine(body, style === "content" ? 560 : 280) &&
        ["cover", "content", "highlight"].includes(style)) {
      plan.slides.push({ title, body, style });
    } else if (op === "add_textbox" && keys === "op,style,text" && oneLine(text, 140) &&
               ["heading", "body", "caption"].includes(style) && !plan.box) {
      plan.box = { text, style };
    } else if (op === "align_shape" && keys === "op,position" &&
               ["left", "center", "right"].includes(position) && !plan.align) {
      plan.align = position;
    } else throw new Error("invalid");
  }
  return plan;
}

function queueDeck(p) {
  p.load("id");
  p.pageSetup.load("slideWidth,slideHeight");
  p.slides.load("items/id,items/index");
}

function deck(p) {
  const { slideWidth: w, slideHeight: h } = p.pageSetup;
  const ids = p.slides.items.map((slide, i) => {
    ensure(validId(slide.id) && slide.index === i);
    return slide.id;
  });
  ensure(validId(p.id) && new Set(ids).size === ids.length && [w,h].every(Number.isFinite) && w > 0 && h > 0);
  return { id: p.id, w, h, ids };
}

function selection(p, plan) {
  const slides = plan.box || plan.align || plan.format ? p.getSelectedSlides() : null;
  const shapes = plan.align ? p.getSelectedShapes() : null;
  slides?.load("items/id");
  shapes?.load("items/id,items/type,items/level");
  return () => {
    if (slides) ensure(slides.items.length === 1 && validId(slides.items[0].id));
    if (shapes) ensure(shapes.items.length === 1 && validId(shapes.items[0].id) && shapes.items[0].level === 0);
    return { slideId: slides?.items[0].id, shapeId: shapes?.items[0].id, type: shapes?.items[0].type };
  };
}

function queueTarget(p, { slideId, shapeId, type }) {
  const collection = slideId ? p.slides.getItem(slideId).shapes : null;
  collection?.load(fields.map(f => "items/" + f));
  const range = textTypes.includes(type) ? collection.getItem(shapeId).textFrame.textRange : null;
  range?.load("text");
  return () => {
    const shapes = (collection?.items ?? []).map(item => {
      ensure(validId(item.id) && [item.left, item.top, item.width, item.height, item.rotation].every(Number.isFinite) &&
             typeof item.visible === "boolean");
      return Object.fromEntries(fields.map(key => [key, item[key]]));
    });
    ensure(new Set(shapes.map(s => s.id)).size === shapes.length && (!range || typeof range.text === "string"));
    return { shapes, text:range?.text };
  };
}

async function inspect(ctx, plan) {
  const p = ctx.presentation;
  queueDeck(p);
  p.properties.load("revisionNumber");
  const getSelection = selection(p, plan);
  const masters = plan.slides.length ? p.slideMasters : null;
  masters?.load("items/id");
  await ctx.sync();
  const before = deck(p), target = getSelection(), revision = p.properties.revisionNumber;
  ensure(Number.isFinite(revision));
  if (target.slideId) ensure(before.ids.includes(target.slideId));
  const readTarget = queueTarget(p, target);
  const layouts = (masters?.items ?? []).map(master => {
    const layouts = master.layouts;
    layouts.load("items/id,items/type");
    return { id:master.id, layouts };
  });
  // Recheck the live selection in the batch that resolves the write targets by ID.
  const reread = selection(p, plan);
  queueDeck(p);
  p.properties.load("revisionNumber");
  await ctx.sync();
  ensure(same(before, deck(p)) && revision === p.properties.revisionNumber && same(target, reread()));
  const { shapes, text } = readTarget();
  const selected = shapes.find(s => s.id === target.shapeId);
  if (plan.align) {
    ensure(selected && selected.type === target.type && selected.level === 0 && selected.visible &&
           !selected.rotation && selected.width > 0 && selected.width <= before.w &&
           selected.height > 0 && selected.height <= before.h &&
           !["Group", "Line", "Unsupported", "ContentApp", "Ole"].includes(selected.type));
  }
  let blank;
  if (masters) {
    for (const master of layouts) {
      const layout = master.layouts.items.find(l => l.type === "Blank");
      if (layout) {
        blank = { slideMasterId: master.id, layoutId: layout.id };
        break;
      }
    }
    ensure(validId(blank?.layoutId) && validId(blank?.slideMasterId));
  }
  return { ...before, revision, target, shapes, text, blank };
}

// All measurements are in slide points. Estimate line breaks, with PowerPoint's native
// fit-to-shape as the final guard for host-specific font substitutions and long words.
const widthUnits = text => Array.from(text).reduce((sum, c) =>
  sum + (/[^\u0000-\u024f]/u.test(c) ? 1 : /[MW@%]/.test(c) ? .92 : /[ iIl.,]/.test(c) ? .3 : .59), 0);

function typeset(text, rect, maximum, bold, color, alignment = "Left", vertical = "Middle") {
  const fit = Math.sqrt(rect.width * rect.height / (Math.max(1, widthUnits(text)) * 1.62));
  return { text, rect, size: Math.max(1, Math.floor(Math.min(maximum, fit))), bold, color, alignment, vertical };
}

// A local estimate, not a guarantee about the fonts installed in PowerPoint.
function fitRisk({text, rect, size}) {
  const limit = rect.width / size;
  let lines = 1, used = 0;
  for (const word of text.split(" ")) {
    const width = widthUnits(word);
    if (width > limit) return true;
    if (used + width > limit) { lines++; used = 0; }
    used += width + .3;
  }
  return lines * size * 1.25 > rect.height;
}

function compose({ title, body, style }, w, h) {
  const scale = Math.min(w / 960, h / 540);
  const rect = (x,y,width,height) => ({ left:x*w, top:y*h, width:width*w, height:height*h });
  const ink = "#102542", paper = "#F5F8FC", mint = "#67E7BE", cobalt = "#1749BD";
  const accent = (kind, color, ...args) => ({ kind, color, rect:rect(...args) });
  const heading = (area, size, color, align, v) => typeset(title, area, size*scale, true, color, align, v);
  const copy = (area, size, color, align, v) => typeset(body, area, size*scale, false, color, align, v);
  if (style === "cover") return { background:ink, parts:[
    accent("Parallelogram", "#2358C7", .765,.15,.17,.28),
    accent("Parallelogram", mint, .72,.45,.17,.15),
    accent("Parallelogram", "#F8B991", .69,.62,.17,.07),
    heading(rect(.068,.095,.604,.365), 56, "#FFFFFF", "Left", "Bottom"),
    copy(rect(.07,.53,.586,.39), 24, "#CFE3FA", "Left", "Top"),
  ] };
  if (style === "highlight") return { background:cobalt, parts:[
    accent("Rectangle", mint, .453,.112,.094,.012),
    heading(rect(.1,.18,.8,.33), 60, "#FFFFFF", "Center", "Bottom"),
    copy(rect(.14,.565,.72,.34), 25, "#E4F4FF", "Center", "Top"),
  ] };
  const points = body.split(" • ");
  const grouped = [2,3].includes(points.length) && points.every(point => point.trim());
  if (grouped || body.length > 280) {
    const unit = Math.min(w/720, h/540);
    const block = (text, area, bold = false) => {
      const minimum = Math.max(1, Math.round((bold ? 24 : 16)*unit));
      const part = typeset(text, area, (bold ? 38 : 25)*unit, bold, ink);
      part.size = Math.max(minimum, part.size);
      while (part.size > minimum && fitRisk(part)) part.size--;
      return part;
    };
    const rows = items => {
      const pitch = .64/items.length;
      return items.map((text,i) => block(text, rect(.098,.296+i*pitch,.84,pitch-.024)));
    };
    let copyParts = rows(grouped ? points : [body]);
    // Keep an unbalanced list together when one point needs much more room.
    if (grouped && copyParts.some(fitRisk)) copyParts = rows([body]);
    const parts = [block(title, rect(.062,.055,.876,.195), true),
      accent("Rectangle", "#CEDDF4", .062,.26,.876,.004)];
    for (const [i,part] of copyParts.entries()) {
      const {top,height} = part.rect;
      parts.push(accent("Rectangle", i%2 ? "#118069" : cobalt, .062,(top+.14*height)/h,.006,.72*height/h), part);
    }
    return { background:paper, parts };
  }
  return { background:paper, parts:[
    accent("Rectangle", "#DEE9FF", 0,0,.402,1),
    accent("Parallelogram", cobalt, .055,.117,.052,.045),
    heading(rect(.056,.215,.306,.665), 38, ink, "Left", "Top"),
    copy(rect(.458,.174,.47,.666), 27, ink),
  ] };
}

function clearance(occupied, pad) {
  const areas = occupied.filter(s => s.visible).map(s => {
    const theta = s.rotation * Math.PI / 180;
    const width = Math.abs(Math.cos(theta))*s.width + Math.abs(Math.sin(theta))*s.height;
    const height = Math.abs(Math.sin(theta))*s.width + Math.abs(Math.cos(theta))*s.height;
    return { left:s.left+(s.width-width)/2, top:s.top+(s.height-height)/2, width, height };
  });
  return rect => areas.every(a => rect.left >= a.left+a.width+pad || rect.left+rect.width+pad <= a.left ||
    rect.top >= a.top+a.height+pad || rect.top+rect.height+pad <= a.top);
}

function placement(box, w, h, occupied) {
  const scale = Math.min(w/960, h/540);
  const heading = box.style === "heading", caption = box.style === "caption";
  const size = heading ? 34 : caption ? 15 : 22;
  const lines = Math.ceil(box.text.length * size * scale * .62 / (w * .85));
  const height = Math.min(h*.45, (Math.max(1, lines)*size*1.35 + 18) * scale);
  const free = clearance(occupied, 8*scale);
  const positions = Array.from({length:41}, (_,i) => i/40);
  if (caption) positions.reverse();
  if (box.style === "body") positions.sort((a,b) => Math.abs(a-.5)-Math.abs(b-.5));
  for (const [left,width] of [[.06,.88],[.06,.416],[.524,.416]]) {
    for (const fraction of positions) {
      const rect = { left:left*w, top:.055*h + fraction*(.89*h-height), width:width*w, height };
      if (free(rect)) return { ...typeset(box.text, rect, size*scale, heading, heading ? "#FFFFFF" : "#102542"),
        fill:heading ? "#173B86" : caption ? "#E3F8F1" : "#F0F5FF", inset:10*scale };
    }
  }
  throw new Error("unsupported");
}

function layout(plan, state) {
  const { w,h,shapes,target } = state;
  const moved = shapes.find(s => s.id === target.shapeId);
  const left = moved && (w - moved.width) * ({ left:0, center:.5, right:1 })[plan.align];
  const positions = shapes.map(s => s === moved ? { ...s, left } : s);
  const box = plan.box && placement(plan.box, w, h, positions);
  return { left, box, slides:plan.slides.map(s => compose(s,w,h)) };
}

function draw(slide, slideId, part) {
  const { rect, text, kind, color, inset = 0 } = part;
  const shape = kind ? slide.shapes.addGeometricShape(kind, rect) : slide.shapes.addTextBox(text, rect);
  shape.lineFormat.visible = false;
  if (kind) {
    shape.fill.setSolidColor(color);
    shape.isDecorative = true;
  } else {
    if (part.fill) shape.fill.setSolidColor(part.fill);
    else shape.fill.clear();
    const frame = shape.textFrame;
    frame.leftMargin = frame.rightMargin = inset;
    frame.topMargin = frame.bottomMargin = 0;
    frame.wordWrap = true;
    frame.autoSizeSetting = "AutoSizeTextToFitShape";
    frame.verticalAlignment = part.vertical;
    frame.textRange.paragraphFormat.horizontalAlignment = part.alignment;
    const font = frame.textRange.font;
    font.name = "Aptos";
    font.size = part.size;
    font.bold = part.bold;
    font.color = color;
  }
  shape.load("id");
  return { slideId, shape, part };
}

const close = (a,b) => Number.isFinite(a) && Math.abs(a-b) <= .1;
const colorOf = color => String(color).replace(/^#/, "").toUpperCase();
async function verify(ctx, state, result, ids, drawn) {
  const p = ctx.presentation;
  queueDeck(p);
  const checks = [];
  const { slideId, shapeId } = state.target;
  if (shapeId) {
    const shape = p.slides.getItem(slideId).shapes.getItem(shapeId);
    shape.load(fields);
    const old = state.shapes.find(s => s.id === shapeId);
    const range = textTypes.includes(old.type) ? shape.textFrame.textRange : null;
    range?.load("text");
    checks.push(() => fields.every(k => k === "left" ? close(shape.left, result.left) : shape[k] === old[k]) &&
      range?.text === state.text);
  }
  result.slides.forEach(({ background }, i) => {
    const fill = p.slides.getItem(ids[state.ids.length+i]).background.fill.getSolidFillOrNullObject();
    fill.load("color");
    checks.push(() => fill.isNullObject === false && colorOf(fill.color) === colorOf(background));
  });
  const newIds = new Set();
  for (const { slideId:destination, shape, part } of drawn) {
    const key = JSON.stringify([destination, shape.id]);
    ensure(validId(shape.id) && !newIds.has(key) &&
      !(destination === slideId && state.shapes.some(s => s.id === shape.id)));
    newIds.add(key);
    const saved = p.slides.getItem(destination).shapes.getItem(shape.id);
    saved.load("id,type,left,top,width,height,visible");
    checks.push(() => saved.id === shape.id && saved.visible &&
      saved.type === (part.kind ? "GeometricShape" : "TextBox") &&
      Object.keys(part.rect).every(k => close(saved[k],part.rect[k])));
    if (part.kind || part.fill) {
      const fill = saved.fill;
      fill.load("foregroundColor");
      checks.push(() => colorOf(fill.foregroundColor) === colorOf(part.fill || part.color));
    }
    if (part.text) {
      const range = saved.textFrame.textRange, font = range.font;
      range.load("text");
      font.load("bold,size,color");
      checks.push(() => range.text === part.text && font.bold === part.bold &&
        close(font.size,part.size) && colorOf(font.color) === colorOf(part.color));
    }
  }
  await ctx.sync();
  ensure(same(deck(p), { id:state.id, w:state.w, h:state.h, ids }) && checks.every(check => check()));
}

// The photo belongs to the local approval only. Never accept URLs, Office object
// references or image bytes embedded in a plan returned by the model.
function localPhoto(photo) {
  if (photo == null) return null;
  const { base64, width, height } = photo;
  if (![width,height].every(n => Number.isInteger(n) && n > 0 && n <= 4096) ||
      typeof base64 !== "string" || base64.length > 4*1024*1024 || base64.length % 4 ||
      !/^(?:iVBORw0KGgo|\/9j\/)[A-Za-z0-9+/]+={0,2}$/.test(base64)) throw new Error("photo");
  return { base64, width, height };
}

function photoPlacement(photo, { w,h,shapes,decorative,texts }) {
  // A Bird cover has diagonal decorative accents on the right. They may sit
  // behind the photo, but never cover existing text, photos or other content.
  const occupied = shapes.filter(s => !decorative.includes(s.id) || texts.some(t => t.id === s.id));
  const free = clearance(occupied, .018*h);
  const fit = Math.min(.44*w/photo.width, .82*h/photo.height);
  for (let step=20; step>=7; step--) {
    const width = photo.width*fit*step/20, height = photo.height*fit*step/20;
    for (const x of [1,0,.5,.75,.25]) for (const y of [.5,0,1,.25,.75]) {
      const rect = { left:.045*w+x*(.91*w-width), top:.06*h+y*(.88*h-height), width, height };
      if (free(rect)) return rect;
    }
  }
  throw new Error("photo");
}

async function inspectFormat(ctx, photo, pictureId) {
  const plan = { slides:[], format:true };
  const state = await inspect(ctx, plan);
  const p = ctx.presentation, slide = p.slides.getItem(state.target.slideId);
  const frames = [], decorations = [];
  if (photo && (typeof slide.shapes.addGeometricShape !== "function" ||
      (state.shapes.length && typeof slide.shapes.getItem(state.shapes[0].id).fill?.setImage !== "function")))
    throw new Error("photo");
  for (const item of state.shapes) {
    if (!item.visible || item.level !== 0) continue;
    const shape = slide.shapes.getItem(item.id);
    if (item.type === "GeometricShape") decorations.push(shape);
    if (textTypes.includes(item.type) || ["Callout","Freeform"].includes(item.type)) {
      const frame = shape.getTextFrameOrNullObject();
      frame.load("hasText");
      frames.push({ id:item.id, frame });
    }
  }
  await ctx.sync();
  for (const shape of decorations) shape.load("id,isDecorative");
  const fill = slide.background.fill, solid = fill.getSolidFillOrNullObject();
  fill.load("type");
  solid.load("color,transparency");
  const pictureFill = pictureId && slide.shapes.getItem(pictureId).fill;
  pictureFill?.load("type");
  const ranges = frames.filter(({ frame }) => !frame.isNullObject && frame.hasText).map(({ id,frame }) => {
    const range = frame.textRange;
    range.load("text");
    range.font.load("name");
    return { id, range };
  });
  // Resolve by stable IDs and recheck the selected slide after reading the text.
  const target = selection(p,plan), geometry = queueTarget(p,state.target);
  queueDeck(p);
  p.properties.load("revisionNumber");
  await ctx.sync();
  ensure(same(target(),state.target) && same(geometry().shapes,state.shapes) &&
    same(deck(p),{ id:state.id, w:state.w, h:state.h, ids:state.ids }) && p.properties.revisionNumber === state.revision);
  if (pictureFill) ensure(pictureFill.type === "PictureAndTexture");
  const background = solid.isNullObject ? { type:fill.type } :
    { type:fill.type, color:colorOf(solid.color), transparency:solid.transparency };
  const decorative = decorations.filter(s => s.isDecorative).map(s => s.id);
  const texts = ranges.map(({ id,range }) => {
    ensure(typeof range.text === "string" && (range.font.name === null || typeof range.font.name === "string"));
    return { id, text:range.text, font:range.font.name };
  });
  return { ...state, background, decorative, texts };
}

export async function prepareFormat(options, photo) {
  if (!options || typeof options !== "object" || Array.isArray(options) ||
      Object.keys(options).some(k => !["background","font"].includes(k))) throw new Error("invalid");
  const { background, font } = options;
  const image = localPhoto(photo);
  if ((!background && !font && photo === undefined) ||
      (background != null && (typeof background !== "string" || !/^#[0-9a-f]{6}$/i.test(background))) ||
      (font != null && (typeof font !== "string" || !/^\p{L}[\p{L}\p{M}\p{N} -]{0,63}$/u.test(font) ||
        font.trim() !== font))) throw new Error("invalid");
  let before;
  try {
    before = await globalThis.PowerPoint.run(ctx => inspectFormat(ctx,image));
    if (font) ensure(before.texts.length);
  } catch (e) { throw new Error(e?.message === "photo" ? "photo" : "unsupported"); }
  return formatDraft(before,background,font,image);
}

function formatDraft(before, background, font, image) {
  const rect = image && photoPlacement(image,before);
  const { slideId } = before.target;
  const target = Object.freeze({ slideNumber:before.ids.indexOf(slideId)+1, textCount:before.texts.length, hasPhoto:!!image });
  let spent = false;
  async function withPhoto(photo) {
    if (spent) throw new Error("changed");
    const next = localPhoto(photo);
    if (!next && !background && !font) throw new Error("photo");
    // A file picker can stay open while the active deck or slide changes.
    // Never rebind the approved operation to a fresh target.
    try {
      const current = await globalThis.PowerPoint.run(ctx => inspectFormat(ctx,next));
      ensure(!spent && same(before,current));
    } catch (e) {
      if (e?.message === "photo") throw new Error("photo");
      spent = true;
      throw new Error("changed");
    }
    const draft = formatDraft(before,background,font,next);
    spent = true;
    return draft;
  }
  async function apply() {
    if (spent) throw new Error("changed");
    spent = true;
    let writing = false;
    try {
      return await globalThis.PowerPoint.run(async ctx => {
        ensure(same(before,await inspectFormat(ctx,image)));
        const slide = ctx.presentation.slides.getItem(slideId);
        writing = true;
        // ImageCoercion targets the current selection. Instead fill a rectangle
        // by approved slide ID (PowerPointApi 1.8), in the same native batch.
        let picture;
        if (image) {
          picture = slide.shapes.addGeometricShape("Rectangle",rect);
          picture.fill.setImage(image.base64);
          picture.lineFormat.visible = false;
          picture.load("id");
        }
        if (background) slide.background.fill.setSolidFill({ color:background, transparency:0 });
        if (font) for (const { id } of before.texts) slide.shapes.getItem(id).textFrame.textRange.font.name = font;
        await ctx.sync();

        // Reacquire from the presentation. A successful sync alone doesn't
        // prove that PowerPoint saved the requested font, background or image.
        const after = await inspectFormat(ctx,image,picture?.id);
        ensure(after.id === before.id && after.w === before.w && after.h === before.h &&
          same(after.ids,before.ids) && after.target.slideId === slideId &&
          same(after.shapes.filter(s => s.id !== picture?.id),before.shapes) &&
          same(after.texts,before.texts.map(t => font ? { ...t, font } : t)) &&
          same(after.background,background ? { type:"Solid", color:colorOf(background), transparency:0 } : before.background));
        if (picture) {
          const saved = after.shapes.find(s => s.id === picture.id);
          ensure(saved?.visible && saved.type === "GeometricShape" && !saved.rotation &&
            Object.keys(rect).every(k => close(saved[k],rect[k])));
        }
        return { slidesAdded:0, slidesFormatted:1, textsFormatted:font ? target.textCount : 0, photosAdded:Number(!!image) };
      });
    } catch { throw new Error(writing ? "verify" : "changed"); }
  }
  // An explicit null is the photo-only picker's initial, read-only snapshot.
  if (!background && !font && !image) return { apply:null, target, withPhoto };
  apply.target = target;
  return { apply, target, withPhoto };
}

export async function preparePowerPoint(actions, photo) {
  if (Array.isArray(actions) && actions.length === 1 && actions[0]?.op === "format_slide") {
    const { op, ...options } = actions[0];
    const { apply } = await prepareFormat(options,photo);
    if (!apply) throw new Error("invalid");
    return apply;
  }
  if (photo != null) throw new Error("invalid");
  let plan = parse(actions);
  const sameScope = revisionScope(actions);
  let snapshot, result;
  try {
    snapshot = await globalThis.PowerPoint.run(ctx => inspect(ctx, plan));
    result = layout(plan, snapshot);
  } catch { throw new Error("unsupported"); }
  let spent = false;
  const apply = async () => {
    if (spent) throw new Error("changed");
    spent = true;
    let writing = false;
    try {
      return await globalThis.PowerPoint.run(async ctx => {
        ensure(same(snapshot, await inspect(ctx, plan)));
        const p = ctx.presentation, { slideId, shapeId } = snapshot.target;
        let ids = snapshot.ids;
        const drawn = [];
        writing = true;
        if (result.slides.length) {
          // slides.add returns void. Resolve the appended slides from the host, never infer an ID.
          for (let i=0; i<result.slides.length; i++) p.slides.add(snapshot.blank);
          const original = queueTarget(p, snapshot.target);
          queueDeck(p);
          await ctx.sync();
          const after = deck(p);
          ids = after.ids;
          ensure(after.id === snapshot.id && after.w === snapshot.w && after.h === snapshot.h &&
                 ids.length === snapshot.ids.length + result.slides.length &&
                 snapshot.ids.every((id,i) => id === ids[i]) &&
                 same(original(), { shapes:snapshot.shapes, text:snapshot.text }));
          result.slides.forEach((spec, i) => {
            const destination = ids[snapshot.ids.length+i];
            const slide = p.slides.getItem(destination);
            slide.background.areBackgroundGraphicsHidden = true;
            slide.background.fill.setSolidFill({ color:spec.background });
            for (const part of spec.parts) drawn.push(draw(slide, destination, part));
          });
        }
        // Adding a slide may move the active selection. Always use the originally approved IDs.
        if (slideId) {
          const slide = p.slides.getItem(slideId);
          if (shapeId) slide.shapes.getItem(shapeId).left = result.left;
          if (result.box) drawn.push(draw(slide, slideId, result.box));
        }
        await ctx.sync();
        await verify(ctx,snapshot,result,ids,drawn);
        return { slidesAdded:result.slides.length, textboxesAdded:Number(!!result.box), shapesAligned:Number(!!shapeId) };
      });
    } catch { throw new Error(writing ? "verify" : "changed"); }
  };
  // Return only a copy of the proposed slides, never the existing shapes.
  apply.slides = () => {
    const slides = JSON.parse(JSON.stringify(result.slides));
    for (const slide of slides) for (const part of slide.parts)
      if (part.text && fitRisk(part)) part.checkFit = true;
    return { w:snapshot.w, h:snapshot.h, slides };
  };
  apply.revise = next => {
    if (spent) throw new Error("changed");
    const updated = parse(next);
    sameScope(next);
    result = layout(updated, snapshot);
    plan = updated;
  };
  return apply;
}
