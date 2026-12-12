// Office.js contract double. No document, account, model, Office runtime or network required.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { test } from "node:test";
import { readWord } from "../../microsoft365/word.js";

function fakeWord(initial = {}) {
  const state = {
    text: "Bird", prefix: "Bonjour ", suffix: " !", id: "0409b299-6ef7-4226-aa2a-562d4670da8f",
    created: 1710000000000, body: "MainDoc", tracking: "Off", count: 1, hyperlink: "",
    list: false, control: false, ...initial,
  };
  const calls = { runs: 0, selections: 0, syncs: 0, writes: [] };
  const escape = s => s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const xml = () => {
    const text = escape(state.prefix + state.text + state.suffix);
    const markup = state.markup ?? ('<w:r>' + (state.properties || "") + '<w:t>' + text + '</w:t></w:r>');
    const doc = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      '<w:body><w:p>' + markup + '</w:p><w:sectPr/></w:body></w:document>';
    return state.xml ?? '<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage">' +
      '<pkg:part pkg:name="/word/document.xml"><pkg:xmlData>' + doc + '</pkg:xmlData></pkg:part></pkg:package>';
  };
  async function run(batch) {
    calls.runs++;
    // Loaded values and method results are unavailable until the next sync.
    const queue = [];
    function proxy(get) {
      return {
        load(names) {
          queue.push(() => {
            const values = get();
            for (const name of names.split(",")) {
              const key = name.split("/")[0];
              if (!(key in values) && !(name === "id" && values.isNullObject)) throw Error("Unknown property");
              this[key] = values[key];
            }
            if ("isNullObject" in values) this.isNullObject = values.isNullObject;
          });
          return this;
        },
      };
    }
    const paragraph = {
      getRange(place) {
        if (place !== "Start") throw Error("Bad paragraph location");
        return { expandTo(point) {
          if (point !== "Start") throw Error("Bad range location");
          return proxy(() => ({ text: state.prefix }));
        } };
      },
      getOoxml() {
        const result = {};
        queue.push(() => { result.value = xml(); });
        return result;
      },
    };
    function range() {
      const paragraphs = proxy(() => ({ items: Array.from({ length: state.count },
        () => ({ uniqueLocalId: state.id, isListItem: state.list })) }));
      paragraphs.getFirst = () => paragraph;
      return {
        ...proxy(() => ({ text: state.text, hyperlink: state.hyperlink })),
        paragraphs,
        parentBody: proxy(() => ({ type: state.body })),
        parentContentControlOrNullObject: proxy(() => ({ isNullObject: !state.control, id: 2 })),
        getRange(place) { return place; },
        insertText(value, mode) {
          calls.writes.push([value, mode]);
          queue.push(() => {
            state.text = value;
            Object.assign(state, state.afterWrite);
          });
          return range();
        },
      };
    }
    const document = {
      ...proxy(() => ({ changeTrackingMode: state.tracking })),
      properties: proxy(() => ({ creationDate: new Date(state.created) })),
      getSelection() {
        calls.selections++;
        if (calls.writes.length) throw Error("The new cursor is not the inserted range");
        return range();
      },
    };
    return batch({ document, async sync() {
      calls.syncs++;
      for (const step of queue.splice(0)) step();
      if (state.hostFailure) throw Error("private document details");
    } });
  }
  return { run, state, calls };
}

test("Word refuses unavailable APIs, blank selections, non-prose, lists and protected targets", async () => {
  await assert.rejects(readWord({}), { message: "unsupported" });
  for (const text of ["", "  "]) await assert.rejects(readWord(fakeWord({ text })), { message: "selection" });
  for (const options of [
    { text: "x".repeat(2001) }, { text: "A\rB" }, { text: "A\nB" }, { text: "A\tB" },
    { text: "A\ufffc" }, { list: true }, { count: 2 }, { hyperlink: "https://example.org" },
    { control: true }, { tracking: "TrackAll" }, { body: "TableCell" }, { body: "Header" },
    { id: "" }, { created: NaN }, { hostFailure: true },
  ]) {
    const api = fakeWord(options);
    await assert.rejects(readWord(api), { message: "unsupported" });
    assert.deepEqual(api.calls.writes, []);
  }
});

// Use the browser's real XML parser and serializer. Supply the entire module
// from memory so no page, package or Office service is contacted.
let chromium;
try { ({ chromium } = createRequire(import.meta.url)("playwright")); } catch {}

test("Word.run inspects the selection, writes once and verifies the returned range", { skip: !chromium }, async t => {
  const source = await readFile(new URL("../../microsoft365/word.js", import.meta.url), "utf8");
  const moduleUrl = "data:text/javascript;base64," +
    Buffer.from(source + "\nexport " + fakeWord.toString()).toString("base64");
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || undefined });
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.route("**/*", route => route.abort());
  await page.evaluate(async url => { globalThis.lib = await import(url); }, moduleUrl);
  await t.test("verify rereads identity, text and style without editing or consuming the Word snapshot", async () => {
    const changes = [
      { id: "5600dbee-f24e-48ae-bb88-5719f4171acc" }, { created: 1700000000000 },
      { prefix: "Ailleurs " }, { text: "Autre" }, { text: "" }, { list: true },
      { properties: "<w:rPr><w:i/></w:rPr>" }, { hostFailure: true },
    ];
    const result = await page.evaluate(async changes => {
      const api = lib.fakeWord();
      const snapshot = await lib.readWord(api);
      const initial = { ...api.state };
      await snapshot.verify();
      await snapshot.verify();
      const failures = [];
      for (const change of changes) {
        Object.assign(api.state, change);
        try { await snapshot.verify(); } catch (e) { failures.push(e.message); }
        for (const key of Object.keys(change)) api.state[key] = initial[key];
      }
      await snapshot.verify();
      const before = structuredClone(api.calls);
      const value = await snapshot.apply("Oiseau");
      try { await snapshot.verify(); } catch (e) { failures.push(e.message); }
      return { before, failures, value, writes: api.calls.writes };
    }, changes);
    const reads = 4 + changes.length;
    assert.deepEqual(result.before, { runs: reads, selections: reads, syncs: reads, writes: [] });
    assert.deepEqual(result.failures, Array(changes.length + 1).fill("changed"));
    assert.equal(result.value, "Oiseau");
    assert.deepEqual(result.writes, [["Oiseau", "Replace"]]);
  });
  const scenario = (before = {}, changes = {}, value = "Oiseau") => page.evaluate(async ({ before, changes, value }) => {
    const api = globalThis.Word = lib.fakeWord(before);
    const out = { calls: api.calls };
    try {
      const snapshot = await lib.readWord();
      out.snapshot = { text: snapshot.text, target: snapshot.target };
      Object.assign(api.state, changes);
      out.result = await snapshot.apply(value);
      try { await snapshot.apply(value); } catch (e) { out.replay = e.message; }
    } catch (e) { out.error = e.message; }
    return out;
  }, { before, changes, value });

  const sample = await scenario({ text: "Été 🐦", properties: "<w:rPr><w:b/></w:rPr>" }, {}, "Café & thé <3");
  assert.deepEqual(sample.snapshot, { text: "Été 🐦", target: "Sélection Word · 5 caractères" });
  assert.equal(sample.result, "Café & thé <3");
  assert.equal(sample.replay, "changed");
  assert.deepEqual(sample.calls, { runs: 2, selections: 2, syncs: 3, writes: [["Café & thé <3", "Replace"]] });
  assert.deepEqual((await scenario({}, {}, "Bird")).calls.writes, []);

  for (const changes of [
    { id: "5600dbee-f24e-48ae-bb88-5719f4171acc" }, { created: 1700000000000 },
    { text: "Autre" }, { text: "" }, { count: 2 }, { list: true }, { control: true },
    { properties: "<w:rPr><w:i/></w:rPr>" }, { hostFailure: true },
  ]) {
    const result = await scenario({}, changes);
    assert.equal(result.error, "changed");
    assert.deepEqual(result.calls.writes, []);
  }
  const moved = await scenario({ prefix: "", suffix: " Bird" }, { prefix: "Bird ", suffix: "" });
  assert.equal(moved.error, "changed");
  assert.deepEqual(moved.calls.writes, []);

  for (const value of ["", "  ", null, 42, "a\tb", "a\nb", "x".repeat(2001), "\ud800"]) {
    const result = await scenario({}, {}, value);
    assert.equal(result.error, "unsupported");
    assert.deepEqual(result.calls.writes, []);
  }
  for (const afterWrite of [{ text: "altéré" }, { prefix: "Ailleurs " }, { hostFailure: true }]) {
    const result = await scenario({ afterWrite });
    assert.equal(result.error, "verify");
    assert.equal(result.calls.writes.length, 1);
  }
  for (const markup of [
    "<w:r><w:t>Bonjour Bi</w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>rd !</w:t></w:r>",
    "<w:hyperlink><w:r><w:t>Bonjour Bird !</w:t></w:r></w:hyperlink>",
    "<w:pPr><w:numPr/></w:pPr><w:r><w:t>Bonjour Bird !</w:t></w:r>",
    ...["drawing", "pict", "fldChar", "instrText", "footnoteReference", "commentReference", "br", "tab"]
      .map(tag => "<w:r><w:t>Bonjour Bird !</w:t><w:" + tag + "/></w:r>"),
    "<w:r><w:t>Différent</w:t></w:r>", "<broken>",
  ]) {
    const result = await scenario({ markup });
    assert.equal(result.error, "unsupported", markup);
    assert.deepEqual(result.calls.writes, []);
  }
});
