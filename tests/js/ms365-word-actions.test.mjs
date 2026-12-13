import assert from "node:assert/strict";
import { test } from "node:test";
import { prepareWord } from "../../microsoft365/word-actions.js";

const text = (value = "Synthèse", style = "body") => ({ op: "append_text", text: value, style });
const table = (rows = [["Poste", "Euros"], ["A", 12]]) => ({ op: "append_table", rows });
const format = style => ({ op: "format_selection", style });
const id = "133eca58-8834-46ce-a9db-7f6fb02fc91e";
const other = "5793deea-fcc8-49b0-930e-212731e758d7";

// Behave like Word.run. Properties must be loaded and synced. A cached setter
// value is not proof of a successful write, so simulated host edits are only
// visible to a client that actually reloads the inserted objects.
function host(t, options = {}) {
  const s = {
    created: 1710000000000, body: "Avant\rBird\r", mode: "ReadWrite", tracking: "Off",
    paragraph: { text: "Bird", style: "Normal", styleBuiltIn: "Normal", uniqueLocalId: id, isListItem: false },
    last: { style: "Normal", styleBuiltIn: "Normal", uniqueLocalId: id, isListItem: false },
    font: { bold: false, italic: false, name: "Aptos", size: 12, color: "#161616", underline: "None" },
    selected: "Bird", prefix: "", story: "MainDoc", paragraphs: 1,
    blocks: [], writes: [], reads: 0, selections: 0, syncs: 0, ...options,
  };
  const api = { async run(callback) {
    const queue = [], priorWrites = s.writes.length;
    function write(name, apply) {
      s.writes.push(name);
      queue.push(apply);
    }
    function proxy(get, writable = []) {
      const cache = {};
      const p = {
        load(names) {
          queue.push(() => {
            const data = get();
            for (const field of names.split(",")) {
              const key = field.split("/")[0];
              if (!Object.hasOwn(data, key)) throw new Error("Missing " + field);
              cache[key] = structuredClone(data[key]);
              if (!Object.hasOwn(p, key)) Object.defineProperty(p, key, { get: () => cache[key] });
            }
            if ("isNullObject" in data) p.isNullObject = data.isNullObject;
          });
          return p;
        },
      };
      for (const key of writable) Object.defineProperty(p, key, {
        get: () => cache[key],
        set(value) {
          cache[key] = value;
          write(key, () => { get()[key] = value; });
        },
      });
      return p;
    }
    const collection = name => proxy(() => ({ items: s[name] ? [{}] : [] }));
    const control = key => proxy(() => ({ id: 8, isNullObject: !s[key] }));
    const last = Object.assign(proxy(() => s.last), { parentContentControlOrNullObject: control("endLocked") });
    const par = Object.assign(proxy(() => s.paragraph, ["styleBuiltIn"]), {
      fields: collection("field"), inlinePictures: collection("picture"), contentControls: collection("nested"),
      getRange(place) {
        if (place === "Content") return { getHyperlinkRanges: () => collection("linked") };
        assert.equal(place, "Start");
        return { expandTo(start) {
          assert.equal(start, "Start");
          return proxy(() => ({ text: s.prefix }));
        } };
      },
    });
    const selection = Object.assign(proxy(() => ({ text: s.selected, hyperlink: s.link || "" })), {
      getRange: point => point, parentBody: proxy(() => ({ type: s.story })),
      parentContentControlOrNullObject: control("locked"), font: proxy(() => s.font, ["bold", "italic"]),
      paragraphs: Object.assign(proxy(() => ({ items: Array(s.paragraphs).fill(s.paragraph) })), { getFirst: () => par }),
    });
    function append(block, location) {
      assert.equal(location, "End");
      write("append", () => {
        s.blocks.push(block);
        s.body += (block.text || block.values.flat().join("\t")) + "\r";
      });
      return proxy(() => block, ["styleBuiltIn"]);
    }
    const body = Object.assign(proxy(() => ({ text: s.body })), {
      paragraphs: { getLast: () => last },
      insertParagraph: (value, where) => append({ text: value }, where),
      insertTable(rows, cols, where, values) {
        assert.equal(values.length, rows);
        assert.ok(values.every(row => row.length === cols && row.every(v => typeof v === "string")));
        return append({ values: structuredClone(values) }, where);
      },
    });
    if (s.noTables) delete body.insertTable;
    const doc = Object.assign(proxy(() => ({
      changeTrackingMode: s.tracking, isReadOnly: !!s.readOnly, protectionType: s.protection || "NoProtection",
    })), {
      body, properties: proxy(() => ({ creationDate: new Date(s.created) })),
      getSelection() {
        s.selections++;
        if (s.writes.length !== priorWrites) throw Error("Cursor moved");
        return selection;
      },
    });
    s.reads++;
    return callback({ document: doc, async sync() {
      s.syncs++;
      for (const op of queue.splice(0)) op();
      if (s.fail === s.syncs) throw Error("Private Word message");
      if (s.syncs === 3) s.afterWrite?.(s);
    } });
  } };
  const previous = { Word: globalThis.Word, Office: globalThis.Office };
  globalThis.Word = api;
  globalThis.Office = {
    context: { document: { get mode() { return s.mode; } },
      requirements: { isSetSupported: (set, version) => !s.web && set === "WordApiDesktop" && version === "1.4" } },
    DocumentMode: { ReadWrite: "ReadWrite" },
  };
  t.after(() => Object.assign(globalThis, previous));
  return s;
}

test("Word validates one entire plan, appends at the end and verifies native formatting and cells", async t => {
  const s = host(t);
  const actions = [text("Bilan", "title"), text("Résultats", "heading1"), text("Mai", "heading2"), table(),
    text("Synthèse 🐦"), format("heading2"), format("bold"), format("italic")];
  const apply = await prepareWord(actions);
  assert.deepEqual(s.writes, []);
  actions[0].text = "Changed";
  actions[3].rows[1][1] = "=SUM(A1)";
  await apply();
  assert.deepEqual(s.blocks, [
    { text: "Bilan", styleBuiltIn: "Title" }, { text: "Résultats", styleBuiltIn: "Heading1" },
    { text: "Mai", styleBuiltIn: "Heading2" },
    { values: [["Poste", "Euros"], ["A", "12"]], styleBuiltIn: "TableGrid" },
    { text: "Synthèse 🐦", styleBuiltIn: "Normal" },
  ]);
  assert.ok(s.body.startsWith("Avant\rBird\r"));
  assert.equal(s.font.bold, true);
  assert.equal(s.font.italic, true);
  assert.equal(s.paragraph.styleBuiltIn, "Heading2");
  assert.equal(s.selections, 2);
  assert.equal(s.syncs, 4);
  await assert.rejects(apply(), { message: "changed" });
  assert.equal(s.reads, 2);
});

test("A blank document accepts appends. A partial selection only accepts character formatting", async t => {
  const s = host(t, { selected: "", body: "", web: true });
  s.paragraph.text = "";
  const apply = await prepareWord([text("🦉".repeat(1000)), table(Array(50).fill(Array(12).fill(-1.5)))]);
  await apply();
  assert.equal(s.blocks[1].values[49][11], "-1.5");
  s.paragraph.text = "Bonjour Bird !";
  s.prefix = "Bonjour ";
  s.selected = "Bird";
  await assert.rejects(prepareWord([format("title")]), { message: "unsupported" });
  await (await prepareWord([format("bold")]))();
  assert.equal(s.font.bold, true);
  assert.equal(s.paragraph.styleBuiltIn, "Normal");
});

test("Invalid or ambiguous Word plans fail before accessing a document", async t => {
  const s = host(t);
  for (const plan of [null, [], Array(9).fill(text()), [null], [format("title"), format("heading2")],
    [text(), { ...text(), html: "" }], [format("body")], [text("Titre", "bold")], [{ op: "replace" }],
    [text(" ")], [text("a\rb")], [text("x".repeat(2001))], [text("\ud800")], [text("x\ufffc")],
    [table([])], [table([[]])], [table([[1], [1, 2]])], [table([[1], null])], [table([Array(13).fill(0)])],
    [table(Array(51).fill([1]))], [table([Array(1)])]]) {
    await assert.rejects(prepareWord(plan), { message: "invalid" });
  }
  for (const bad of [false, null, {}, [], NaN, Infinity, "", "\tA", "a\nb", "x".repeat(161),
    "=1", "  =1", "'=1", "-1", "+1", "@test", "＝1", "\u200b=1"]) {
    await assert.rejects(prepareWord([text(), table([[bad]])]), { message: "invalid" });
  }
  assert.equal(s.reads, 0);
});

test("Unsupported or changed Word targets block all actions including earlier appends", async t => {
  const s = host(t);
  const plan = [text(), table(), format("italic")];
  for (const invalid of [{ mode: "ReadOnly" }, { tracking: "TrackAll" }, { readOnly: true },
    { story: "Header" }, { locked: true }, { endLocked: true }, { protection: "AllowOnlyReading" },
    { paragraphs: 2 }, { selected: "" }, { field: true }, { nested: true }, { link: "https://example.org" },
    { linked: true }, { picture: true }, { noTables: true }, { created: NaN }]) {
    const previous = { ...s };
    Object.assign(s, invalid);
    await assert.rejects(prepareWord(plan), { message: "unsupported" });
    assert.deepEqual(s.writes, []);
    for (const key of Object.keys(invalid)) s[key] = previous[key];
  }
  s.paragraph.text = "Bird Bird";
  for (const change of [{ created: 123 }, { body: "New content" }, { selected: "Bir" }, { prefix: "Bird " },
    { last: { ...s.last, uniqueLocalId: other } }, { paragraph: { ...s.paragraph, uniqueLocalId: other } },
    { font: { ...s.font, bold: true } }, { paragraph: { ...s.paragraph, styleBuiltIn: "Title" } },
    { font: { ...s.font, color: "#993322" } }, { paragraph: { ...s.paragraph, style: "My style" } },
    { mode: "ReadOnly" }, { nested: true }, { tracking: "TrackMineOnly" }, { noTables: true }]) {
    const restore = { ...s };
    const apply = await prepareWord(plan);
    Object.assign(s, change);
    await assert.rejects(apply(), { message: "changed" });
    assert.deepEqual(s.writes, []);
    for (const key of Object.keys(change)) s[key] = restore[key];
  }
});

test("Word reads back every write and never retries a partially applied batch or reveals host errors", async t => {
  const s = host(t);
  const initial = structuredClone(s);
  for (const change of [{ fail: 1 }, { fail: 2 }, { fail: 3 }, { fail: 4 },
    ...[x => x.blocks[0].text = "Other", x => x.blocks[0].styleBuiltIn = "Title",
      x => x.blocks[1].values[1][1] = "11", x => x.font.bold = false, x => x.paragraph.styleBuiltIn = "Normal",
      x => x.selected = "Elsewhere", x => x.body = ""].map(afterWrite => ({ afterWrite }))]) {
    Object.assign(s, structuredClone(initial), { fail: 0, afterWrite: null, ...change });
    const prepared = prepareWord([text(), table(), format("heading1"), format("bold")]);
    if (s.fail === 1) {
      await assert.rejects(prepared, { message: "unsupported" });
      continue;
    }
    const apply = await prepared;
    await assert.rejects(apply(), { message: s.fail === 2 ? "changed" : "verify" });
    const writes = s.writes.length;
    assert.equal(writes === 0, s.fail === 2);
    await assert.rejects(apply(), { message: "changed" });
    assert.equal(s.writes.length, writes);
  }
});

test("Word revises content locally without rebinding the original selection or accepting formulas", async t => {
  const s = host(t);
  const apply = await prepareWord([text(),table()]);
  const edited = [text("Septembre", "heading1"),table([["Ligne","Euros"],["Rail",31]])];
  apply.revise(edited);
  assert.throws(() => apply.revise([text(),format("bold")]));
  assert.throws(() => apply.revise([text(),table([["Ligne","Euros"],["=A1",31]])]));
  edited[0].text = "Obsolete";
  assert.deepEqual(s.writes, []);
  await apply();
  assert.equal(s.blocks[0].text,"Septembre");
  assert.equal(s.blocks[0].styleBuiltIn,"Heading1");
  assert.equal(s.blocks[1].values[1][1],"31");
  assert.throws(() => apply.revise(edited));
  const otherHost = host(t);
  const pending = await prepareWord([text()]);
  otherHost.body += "!";
  pending.revise([text("Edited")]);
  await assert.rejects(pending(), {message:"changed"});
  assert.deepEqual(otherHost.writes, []);
});
