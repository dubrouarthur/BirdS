// PowerPointApi 1.8. The task pane owns approval. Never keep an Office proxy between runs.
const fontFlags = ["bold", "italic", "allCaps", "smallCaps", "strikethrough", "doubleStrikethrough", "subscript", "superscript"];
const fontKeys = [...fontFlags, "name", "color", "size", "underline"];
const shapeKeys = ["id", "type", "name", "level", "left", "top", "width", "height", "zOrderPosition"];
const titles = ["Title", "CenterTitle", "VerticalTitle", "Subtitle"];
const validString = value => typeof value === "string" && value.trim().length > 0;
const simpleText = value => validString(value) && value.length <= 2000 &&
  !/[\u0000-\u001f\u007f\u2028\u2029\ud800-\udfff\ufffe\uffff]/u.test(value);

function queueSelection(presentation) {
  presentation.load("id");
  const slides = presentation.getSelectedSlides();
  const shapes = presentation.getSelectedShapes();
  const selected = presentation.getSelectedTextRangeOrNullObject();
  slides.load("items/id,items/index");
  shapes.load(shapeKeys.map(key => "items/" + key));
  selected.load("start,length,text");
  return { presentation, slides, shapes, selected };
}

function selection({ presentation, slides, shapes, selected }) {
  if (slides.items.length !== 1 || shapes.items.length !== 1) throw new Error("selection");
  const [slide] = slides.items, [shape] = shapes.items;
  if (![presentation.id, slide.id, shape.id, shape.name].every(validString) ||
      !Number.isInteger(slide.index) || slide.index < 0 || !Number.isInteger(shape.zOrderPosition) ||
      ![shape.left, shape.top, shape.width, shape.height].every(Number.isFinite) || shape.width <= 0 || shape.height <= 0 ||
      !["TextBox", "GeometricShape", "Placeholder"].includes(shape.type) || shape.level !== 0 ||
      typeof selected.isNullObject !== "boolean") throw new Error("unsupported");
  const wholeShape = selected.isNullObject;
  if (!wholeShape && (selected.start !== 0 || !Number.isInteger(selected.length) || selected.length < 1))
    throw new Error("selection");
  return {
    documentId: presentation.id, slideId: slide.id, index: slide.index, shapeId: shape.id, type: shape.type,
    length: wholeShape ? null : selected.length,
    position: shapeKeys.map(key => shape[key]),
  };
}

// Resolve the actual write target by IDs, never by position in a mutable selection collection.
// The last batch before writing also samples the live selection in the same context.sync().
async function inspect(ctx, expected) {
  const live = queueSelection(ctx.presentation);
  const slide = ctx.presentation.slides.getItem(expected.slideId);
  const shape = slide.shapes.getItem(expected.shapeId);
  slide.load("id,index");
  shape.load(shapeKeys);
  // 1.8 cannot reliably attribute a shape hyperlink. Fail closed on linked slides without reading URLs.
  const links = slide.hyperlinks.getCount();
  const placeholder = expected.type === "Placeholder" ? shape.placeholderFormat : null;
  if (placeholder) placeholder.load("type,containedType");
  const frame = shape.textFrame;
  const range = frame.textRange;
  const font = range.font, paragraph = range.paragraphFormat;
  const highlighted = expected.length === null ? null : live.selected.getParentTextFrame().getParentShape();
  if (highlighted) highlighted.load("id");
  frame.load("hasText");
  range.load("text");
  font.load(fontKeys);
  paragraph.load("horizontalAlignment");
  paragraph.bulletFormat.load("visible");
  await ctx.sync();

  if (JSON.stringify(selection(live)) !== JSON.stringify(expected) ||
      slide.id !== expected.slideId || slide.index !== expected.index ||
      shapeKeys.some((key, i) => shape[key] !== expected.position[i])) throw new Error("changed");
  if (links.value !== 0 || (placeholder && (!titles.includes(placeholder.type) ||
      !["TextBox", "GeometricShape"].includes(placeholder.containedType)))) throw new Error("unsupported");
  if (!frame.hasText || !validString(range.text)) throw new Error("selection");
  // A highlighted substring is not consent to edit the rest of the text box.
  if (expected.length !== null && (expected.length !== range.text.length || highlighted.id !== shape.id ||
      live.selected.text !== range.text)) throw new Error("selection");
  if (!simpleText(range.text) || !validString(paragraph.horizontalAlignment) || paragraph.bulletFormat.visible !== false ||
      !fontFlags.every(key => typeof font[key] === "boolean") || !Number.isFinite(font.size) || font.size <= 0 ||
      ![font.name, font.color, font.underline, paragraph.horizontalAlignment].every(
        value => validString(value) && !/^(?:mixed|unsupported)$/i.test(value))) throw new Error("unsupported");
  const style = JSON.stringify([placeholder?.type, placeholder?.containedType, paragraph.horizontalAlignment,
    ...fontKeys.map(key => font[key])]);
  return { range, text: range.text, style, title: !!placeholder };
}

export async function readPowerPoint(api = globalThis.PowerPoint) {
  let snapshot;
  try {
    snapshot = await api.run(async ctx => {
      const queued = queueSelection(ctx.presentation);
      await ctx.sync();
      const expected = selection(queued);
      const { text, style, title } = await inspect(ctx, expected);
      return { expected, text, style, title };
    });
  } catch (error) {
    // Don't surface raw Office errors, which can contain document data.
    throw new Error(["selection", "changed"].includes(error?.message) ? error.message : "unsupported");
  }
  const { expected, text, style, title } = snapshot;
  const en = globalThis.Office?.context?.displayLanguage?.toLowerCase().startsWith("en");
  const label = title ? (en ? "Title" : "Titre") : (en ? "Text box" : "Zone de texte");
  const target = (en ? "Slide " : "Diapositive ") + (expected.index + 1) + " · " + label;
  let spent = false;
  async function checkSelection(ctx) {
    const current = await inspect(ctx, expected);
    if (current.text !== text || current.style !== style) throw new Error("changed");
    return current;
  }
  async function verify() {
    if (spent) throw new Error("changed");
    try {
      const valid = await api.run(async ctx => {
        await checkSelection(ctx);
        return true;
      });
      if (valid !== true || spent) throw new Error("changed");
    } catch {
      throw new Error("changed");
    }
  }
  return { text, target, verify, async apply(proposedText) {
    if (!simpleText(proposedText)) throw new Error("unsupported");
    if (spent) throw new Error("changed");
    spent = true;
    let writing = false;
    try {
      return await api.run(async ctx => {
        const current = await checkSelection(ctx);
        if (proposedText === text) return text;
        writing = true;
        current.range.text = proposedText;
        await ctx.sync();
        // Reacquire from the presentation, not the optimistic property on the proxy used for the write.
        const slide = ctx.presentation.slides.getItem(expected.slideId);
        const shape = slide.shapes.getItem(expected.shapeId);
        const saved = shape.textFrame.textRange;
        const links = slide.hyperlinks.getCount();
        ctx.presentation.load("id");
        slide.load("id,index");
        shape.load("id,type");
        saved.load("text");
        await ctx.sync();
        if (ctx.presentation.id !== expected.documentId || slide.id !== expected.slideId || slide.index !== expected.index ||
            shape.id !== expected.shapeId || shape.type !== expected.type || saved.text !== proposedText || links.value !== 0)
          throw new Error("verify");
        return saved.text;
      });
    } catch {
      throw new Error(writing ? "verify" : "changed");
    }
  } };
}
