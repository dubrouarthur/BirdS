// WordApi 1.6 (Microsoft 365). No tracked proxies, document contents or URLs
// are persisted. Only the selected text and its label leave this adapter.
const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const guid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function requirePlain(value) {
  if (typeof value !== "string" || !value.trim() || value.length > 2000 ||
      /[\u0000-\u001f\u007f-\u009f\u2028\u2029\ufffc\ufffe\uffff\ud800-\udfff]/u.test(value)) {
    throw new Error("unsupported");
  }
}

function check(condition) {
  if (!condition) throw new Error("unsupported");
}

// Inspect the containing paragraph locally. A range inside a hyperlink, field
// or revision can look like plain text when only that fragment is exported.
function plainFormat(xml, prefix, selected) {
  check(typeof xml === "string" && xml.length <= 2_000_000 && !/<!DOCTYPE|<!ENTITY/i.test(xml));
  const tree = new DOMParser().parseFromString(xml, "application/xml");
  check(!tree.getElementsByTagNameNS("*", "parsererror").length);
  const bodies = tree.getElementsByTagNameNS(W, "body");
  check(bodies.length === 1);
  const paragraphs = bodies[0].getElementsByTagNameNS(W, "p");
  check(paragraphs.length === 1 && paragraphs[0].parentNode === bodies[0]);
  const p = paragraphs[0];
  for (const tag of ["numPr", "pPrChange", "rPrChange", "ins", "del", "moveFrom", "moveTo", "vanish", "webHidden"]) {
    check(!p.getElementsByTagNameNS(W, tag).length);
  }
  const serializer = new XMLSerializer();
  let text = "", format, style = "";
  for (const child of p.children) {
    check(child.namespaceURI === W);
    if (child.localName === "proofErr") continue;
    if (child.localName === "pPr") {
      style = child.getElementsByTagNameNS(W, "pStyle")[0]?.getAttributeNS(W, "val") || "";
      continue;
    }
    check(child.localName === "r");
    let properties = "";
    for (const item of child.children) {
      check(item.namespaceURI === W);
      if (item.localName === "rPr") {
        properties = serializer.serializeToString(item);
        continue;
      }
      // Only literal text can be replaced. Reject drawings, fields, notes,
      // tabs, breaks and any unfamiliar inline content.
      check(item.localName === "t" && !item.childElementCount);
      const start = text.length;
      text += item.textContent;
      if (text.length > start && text.length > prefix.length && start < prefix.length + selected.length) {
        check(format === undefined || format === properties);
        format = properties;
      }
    }
  }
  check(format !== undefined && text.startsWith(prefix + selected));
  return JSON.stringify([style, format]);
}

async function inspect(context, range) {
  const doc = context.document;
  const properties = doc.properties;
  const paragraphs = range.paragraphs;
  const paragraph = paragraphs.getFirst();
  const body = range.parentBody;
  const control = range.parentContentControlOrNullObject;
  const prefix = paragraph.getRange("Start").expandTo(range.getRange("Start"));
  const xml = paragraph.getOoxml();
  range.load("text,hyperlink");
  paragraphs.load("items/uniqueLocalId,items/isListItem");
  body.load("type");
  control.load("id");
  prefix.load("text");
  doc.load("changeTrackingMode");
  properties.load("creationDate");
  await context.sync();

  const text = range.text;
  if (typeof text === "string" && !text.trim()) throw new Error("selection");
  requirePlain(text);
  check(body.type === "MainDoc" && doc.changeTrackingMode === "Off" && control.isNullObject === true);
  check(range.hyperlink === "" && paragraphs.items.length === 1 && paragraphs.items[0].isListItem === false);
  const id = paragraphs.items[0].uniqueLocalId;
  const created = properties.creationDate.getTime();
  check(guid.test(id) && Number.isFinite(created) && typeof prefix.text === "string");
  const format = plainFormat(xml.value, prefix.text, text);
  // The paragraph GUID is local to this Word session. An offset distinguishes
  // identical phrases within the same paragraph, even for an unsaved file.
  return { text, id, created, offset: prefix.text.length, format };
}

function sameTarget(a, b) {
  return a.id === b.id && a.created === b.created && a.offset === b.offset && a.format === b.format;
}

export async function readWord(api = globalThis.Word) {
  let snapshot;
  try {
    snapshot = await api.run(context => inspect(context, context.document.getSelection()));
  } catch (error) {
    throw new Error(error?.message === "selection" ? "selection" : "unsupported");
  }
  const { text } = snapshot;
  const en = globalThis.Office?.context?.displayLanguage?.toLowerCase().startsWith("en");
  const count = Array.from(text).length;
  const target = (en ? "Word selection" : "Sélection Word") + " · " + count +
    (en ? " character" : " caractère") + (count > 1 ? "s" : "");
  let used = false;
  async function checkSelection(context, selection) {
    const current = await inspect(context, selection);
    check(sameTarget(snapshot, current) && current.text === text);
  }
  return {
    text,
    target,
    async verify() {
      try {
        check(!used);
        const valid = await api.run(async context => {
          await checkSelection(context, context.document.getSelection());
          return true;
        });
        check(valid === true && !used);
      } catch {
        throw new Error("changed");
      }
    },
    async apply(proposedText) {
      requirePlain(proposedText);
      if (used) throw new Error("changed");
      used = true;
      let writing = false;
      try {
        return await api.run(async context => {
          const selection = context.document.getSelection();
          await checkSelection(context, selection);
          if (proposedText === text) return text;
          // Use the range just inspected, never fetch a new cursor for writing.
          writing = true;
          const inserted = selection.insertText(proposedText, "Replace");
          const result = await inspect(context, inserted);
          check(sameTarget(snapshot, result) && result.text === proposedText);
          return result.text;
        });
      } catch {
        // A failed sync after insertText leaves the write outcome uncertain.
        // Never retry or undo automatically over a possible intervening edit.
        throw new Error(writing ? "verify" : "changed");
      }
    },
  };
}
