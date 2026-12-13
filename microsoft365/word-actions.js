// Native WordApi 1.6 operations. The preview keeps a local fingerprint, not
// Office proxies or a copy of the user's document. Never submit the snapshot.
import { revisionScope } from "./action-preview.js";

const styles = { title: "Title", heading1: "Heading1", heading2: "Heading2", body: "Normal" };
const guid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function check(ok) {
  if (!ok) throw new Error("invalid");
}

function plain(value, limit) {
  return typeof value === "string" && value.trim() && value.length <= limit &&
    !/[\p{C}\u2028\u2029\ufffc]/u.test(value);
}

function cell(value) {
  if (Number.isFinite(value)) return String(value); // Word.Table.values is string[][].
  check(plain(value, 160));
  const start = value.normalize("NFKC").replace(/^[\s\p{Default_Ignorable_Code_Point}']+/u, "");
  check(start && !/^[=+@-]/.test(start));
  return value;
}

// Copy the complete plan before any await. The caller cannot swap the rows or
// change a style between preview and confirmation.
function validate(actions) {
  check(Array.isArray(actions) && actions.length >= 1 && actions.length <= 8);
  const append = [], font = new Set();
  let style;
  for (const action of actions) {
    check(action && typeof action === "object" && !Array.isArray(action));
    const keys = Object.keys(action).sort().join(",");
    if (action.op === "append_text") {
      check(keys === "op,style,text" && plain(action.text, 2000) &&
        typeof action.style === "string" && Object.hasOwn(styles, action.style));
      append.push({ text: action.text, style: styles[action.style] });
    } else if (action.op === "append_table") {
      const { rows } = action;
      check(keys === "op,rows" && Array.isArray(rows) && rows.length >= 1 && rows.length <= 50);
      const cols = rows[0]?.length;
      check(cols >= 1 && cols <= 12);
      append.push({ rows: Array.from(rows, row => {
        check(Array.isArray(row) && row.length === cols);
        return Array.from(row, cell);
      }) });
    } else {
      check(action.op === "format_selection" && keys === "op,style");
      if (["bold", "italic"].includes(action.style)) font.add(action.style);
      else {
        check(["title", "heading1", "heading2"].includes(action.style));
        check(!style || style === styles[action.style]);
        style = styles[action.style];
      }
    }
  }
  return { append, font, style, format: !!style || font.size > 0 };
}

async function inspect(ctx, plan) {
  const office = globalThis.Office;
  const mode = office?.context?.document?.mode;
  if (mode != null) check(mode === office.DocumentMode.ReadWrite);
  const doc = ctx.document, body = doc.body, properties = doc.properties;
  const range = doc.getSelection(), font = range.font, paragraphs = range.paragraphs;
  const paragraph = paragraphs.getFirst(), last = body.paragraphs.getLast();
  const prefix = paragraph.getRange("Start").expandTo(range.getRange("Start"));
  const story = range.parentBody;
  const control = range.parentContentControlOrNullObject;
  const endControl = last.parentContentControlOrNullObject;
  const desktop = office?.context?.requirements?.isSetSupported("WordApiDesktop", "1.4");
  doc.load(desktop ? "changeTrackingMode,isReadOnly,protectionType" : "changeTrackingMode");
  properties.load("creationDate");
  body.load("text");
  range.load("text,hyperlink");
  font.load("bold,italic,name,size,color,underline");
  paragraphs.load("items/uniqueLocalId");
  paragraph.load("text,uniqueLocalId,style,styleBuiltIn,isListItem");
  last.load("uniqueLocalId,style,styleBuiltIn,isListItem");
  prefix.load("text");
  story.load("type");
  control.load("id");
  endControl.load("id");
  const complex = [];
  if (plan.format) {
    complex.push(paragraph.fields.load("items/type"), paragraph.contentControls.load("items/id"),
      paragraph.inlinePictures.load("items/width"), paragraph.getRange("Content").getHyperlinkRanges().load("items/text"));
  }
  await ctx.sync();

  check(doc.changeTrackingMode === "Off" && (!desktop || (doc.isReadOnly === false &&
    doc.protectionType === "NoProtection")));
  const created = properties.creationDate.getTime();
  check(Number.isFinite(created) && guid.test(last.uniqueLocalId) && guid.test(paragraph.uniqueLocalId));
  check(typeof body.text === "string" && typeof range.text === "string" && typeof prefix.text === "string");
  check(story.type === "MainDoc" && control.isNullObject === true && paragraphs.items.length === 1);
  if (plan.append.length) {
    check(endControl.isNullObject === true && last.isListItem === false);
    check(plan.append.every(item => typeof body[item.rows ? "insertTable" : "insertParagraph"] === "function"));
  }
  if (plan.format) {
    const selected = range.text.replace(/\r$/, "");
    check(plain(selected, 2000) && range.hyperlink === "" && paragraph.isListItem === false);
    check(complex.every(collection => collection.items.length === 0));
    check(paragraph.text.startsWith(prefix.text + selected));
    // Applying a built-in heading to a fragment would restyle the unselected text too.
    if (plan.style) check(!prefix.text && selected === paragraph.text);
  }
  const state = [created, body.text, last.uniqueLocalId, last.style, last.styleBuiltIn, paragraph.uniqueLocalId,
    paragraph.text, paragraph.style, paragraph.styleBuiltIn, prefix.text.length, range.text,
    font.bold, font.italic, font.name, font.size, font.color, font.underline];
  const bytes = new TextEncoder().encode(JSON.stringify(state));
  const fingerprint = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)).join(".");
  return { fingerprint, body, paragraph, range, font };
}

async function writeAndVerify(ctx, target, plan) {
  const { body, paragraph, range, font } = target;
  const before = body.text.replace(/\r$/, ""), selected = range.text, id = paragraph.uniqueLocalId;
  if (plan.style) paragraph.styleBuiltIn = plan.style;
  for (const key of plan.font) font[key] = true;
  const inserted = plan.append.map(item => {
    if (item.rows) {
      const table = body.insertTable(item.rows.length, item.rows[0].length, "End", item.rows);
      table.styleBuiltIn = "TableGrid";
      return table;
    }
    const block = body.insertParagraph(item.text, "End");
    block.styleBuiltIn = item.style;
    return block;
  });
  await ctx.sync();

  // Reload the actual objects returned by Word. Never write to a new cursor.
  body.load("text");
  if (plan.format) {
    paragraph.load("uniqueLocalId,styleBuiltIn");
    range.load("text");
    font.load("bold,italic");
  }
  inserted.forEach((block, i) => block.load(plan.append[i].rows ? "values,styleBuiltIn" : "text,styleBuiltIn"));
  await ctx.sync();
  check(body.text.startsWith(before));
  if (plan.format) {
    check(id === paragraph.uniqueLocalId && selected === range.text);
    if (plan.style) check(paragraph.styleBuiltIn === plan.style);
    for (const key of plan.font) check(font[key] === true);
  }
  inserted.forEach((block, i) => {
    const item = plan.append[i];
    if (item.rows) check(block.styleBuiltIn === "TableGrid" && JSON.stringify(block.values) === JSON.stringify(item.rows));
    else check(block.styleBuiltIn === item.style && block.text === item.text);
  });
}

export async function prepareWord(actions) {
  let plan, expected;
  try { plan = validate(actions); } catch { throw new Error("invalid"); }
  const sameScope = revisionScope(actions);
  try {
    expected = await globalThis.Word.run(async ctx => (await inspect(ctx, plan)).fingerprint);
  } catch { throw new Error("unsupported"); }

  let used = false;
  const apply = async () => {
    if (used) throw new Error("changed");
    used = true;
    let writing = false;
    try {
      await globalThis.Word.run(async ctx => {
        const target = await inspect(ctx, plan);
        check(target.fingerprint === expected);
        writing = true;
        await writeAndVerify(ctx, target, plan);
      });
    } catch {
      // Office batches are not transactions. Never retry a possibly partial write.
      throw new Error(writing ? "verify" : "changed");
    }
  };
  apply.revise = next => {
    if (used) throw new Error("changed");
    const updated = validate(next);
    sameScope(next);
    plan = updated;
  };
  return apply;
}
