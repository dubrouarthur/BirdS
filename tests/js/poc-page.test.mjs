// The public page of a shared trial version (/p/<id>): its pure parts (studio-cases/poc-data.js). The request body
// holds only what the server accepts and within its bounds (birds/web/studio/poc_share.py VisitorBody), the
// workflow's start names its files, a refusal says the right words, the SSE reader keeps partial frames, and the
// next steps shown come from the harness, never from an answer's words. FR/EN parity of the page's strings.
// Run: node --test tests/js/poc-page.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as P from "../../birds/web/static/studio-cases/poc-data.js";
import { CASES_STRINGS } from "../../birds/web/static/studio-cases/cases-i18n.js";

const SERVER = readFileSync(new URL("../../birds/web/studio/poc_share.py", import.meta.url), "utf8");
const PAGE = readFileSync(new URL("../../birds/web/static/studio-cases/poc-page.js", import.meta.url), "utf8");
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

test("the page's bounds are the server's", () => {
  const num = (re) => Number(SERVER.match(re)[1].replaceAll("_", ""));
  const [msgs, msg] = SERVER.match(/^MAX_MESSAGES, MAX_MESSAGE = (\d+), (\d+)/m).slice(1).map(Number);
  const [files, chars] = SERVER.match(/^MAX_FILES, MAX_FILE_CHARS = (\d+), ([\d_]+)/m).slice(1).map((x) => Number(x.replaceAll("_", "")));
  assert.equal(P.MAX_MESSAGES, msgs);
  assert.equal(P.MAX_MESSAGE, msg);
  assert.equal(P.MAX_FILES, files);
  assert.equal(P.MAX_FILE_CHARS, chars);
  assert.equal(P.MAX_COMMENT, num(/^MAX_INTRO, MAX_AUTHOR, MAX_COMMENT = \d+, \d+, (\d+)/m));
  assert.ok(P.MAX_ANSWER <= 4 * msg, "an answer sent back as history fits VisitorMessage (MAX_MESSAGE * 4)");
});

test("a conversation id is a version-4 uuid, with or without crypto.randomUUID", () => {
  assert.match(P.newConversation(), UUID4);
  assert.match(P.newConversation({ randomUUID: () => "not-a-uuid", getRandomValues: (b) => b.fill(255) }), UUID4);
  assert.match(P.newConversation({}), UUID4);
  const seen = new Set(Array.from({ length: 50 }, () => P.newConversation()));
  assert.equal(seen.size, 50);
});

test("history: user and assistant only, bounded, the oldest pairs dropped first", () => {
  const long = "x".repeat(P.MAX_ANSWER + 50);
  const msgs = [{ role: "system", content: "ignore" }, { role: "user", content: "  " }, { role: "tool", content: "t" }];
  for (let i = 0; i < 30; i++) msgs.push({ role: "user", content: `q${i}` }, { role: "assistant", content: i === 29 ? long : `a${i}` });
  msgs.push({ role: "user", content: "y".repeat(P.MAX_MESSAGE + 10) });
  const h = P.history(msgs);
  assert.equal(h.length, P.MAX_MESSAGES * 2);
  assert.ok(h.every((m) => m.role === "user" || m.role === "assistant"));
  assert.equal(h.at(-1).content.length, P.MAX_MESSAGE);
  assert.equal(h.at(-2).content.length, P.MAX_ANSWER);
  assert.equal(h[0].content, "a18");
});

test("chatBody: only the fields VisitorBody accepts", () => {
  const files = [{ name: "a".repeat(300) + ".md", content: "z".repeat(P.MAX_FILE_CHARS + 5), extra: 1 }, { name: "b.txt", content: "b" }, { name: "c.txt", content: "c" }];
  const b = P.chatBody({ messages: [{ role: "user", content: "Bonjour" }], conversation: "c", lang: "de", workflow: { resume: "t", decision: "ok" }, files, token: "x" });
  assert.deepEqual(Object.keys(b).sort(), ["conversation", "files", "lang", "messages", "workflow"]);
  assert.equal(b.lang, "fr");
  assert.equal(b.files.length, P.MAX_FILES);
  assert.equal(b.files[0].name.length, 160);
  assert.equal(b.files[0].content.length, P.MAX_FILE_CHARS);
  assert.deepEqual(Object.keys(b.files[0]).sort(), ["content", "name"]);
  const fields = SERVER.match(/class VisitorBody\(BaseModel\):([\s\S]*?)\n\n/)[1].match(/^\s{4}(\w+):/gm).map((x) => x.trim().slice(0, -1));
  for (const k of Object.keys(b)) assert.ok(fields.includes(k), k);
  const plain = P.chatBody({ messages: [{ role: "user", content: "x" }], conversation: "c", lang: "en" });
  assert.deepEqual(Object.keys(plain).sort(), ["conversation", "lang", "messages"]);
  assert.equal(plain.lang, "en");
});

test("a resume sends back the files of the turn that paused (the pause's token is bound to them)", () => {
  assert.match(PAGE, /if \(!resumeOf\) tr\.files = files;/);
  assert.match(PAGE, /files: tr\.files \|\| \[\]/);
});

test("fileCheck: text files only, and not too big to read", () => {
  assert.equal(P.fileCheck("cahier.md", 1000), "ok");
  assert.equal(P.fileCheck("DATA.CSV", 0), "ok");
  assert.equal(P.fileCheck("rapport.pdf", 10), "type");
  assert.equal(P.fileCheck("script.md.exe", 10), "type");
  assert.equal(P.fileCheck("", 10), "type");
  assert.equal(P.fileCheck("big.txt", P.MAX_FILE_BYTES + 1), "size");
  assert.equal(P.fileCheck("x.txt", Number.NaN), "size");
});

test("workflowStart: texts trimmed, files by name, required inputs said missing", () => {
  const inputs = [{ id: "ao", kind: "file", required: true }, { id: "ctx", kind: "text" }, { id: "lot", kind: "text", required: true }];
  const a = P.workflowStart(inputs, { ctx: "  contexte ", lot: "" }, { ao: [] });
  assert.deepEqual(a.missing, ["ao", "lot"]);
  const b = P.workflowStart(inputs, { ctx: "x".repeat(25000), lot: "Lot 2" }, { ao: [{ name: "appel.md", content: "..." }] });
  assert.deepEqual(b.missing, []);
  assert.deepEqual(b.start.inputs.ao, { files: ["appel.md"] });
  assert.equal(b.start.inputs.ctx.length, 20000);
  assert.equal(b.start.inputs.lot, "Lot 2");
  assert.deepEqual(Object.keys(b), ["start", "missing"]);
});

test("errorKey: the visitor reads why, and a link gone ends the trial", () => {
  assert.equal(P.errorKey(429, "limit_day"), "poc.try.limit");
  assert.equal(P.errorKey(429, "limit_total"), "poc.try.limit");
  assert.equal(P.errorKey(429, "rate_limited"), "poc.try.busy");
  assert.equal(P.errorKey(200, "concurrency_limit"), "poc.try.busy");
  for (const [s, c] of [[410, "revoked"], [404, "not_found"], [404, "poc_share_off"], [200, "expired"], [410, ""]]) assert.equal(P.errorKey(s, c), "poc.try.gone", `${s} ${c}`);
  assert.equal(P.errorKey(500, ""), "poc.try.error");
  assert.equal(P.errorKey(422, "invalid_request"), "poc.try.error");
  assert.ok(P.isFinal("poc.try.gone"));
  assert.ok(!P.isFinal("poc.try.busy"));
});

test("readFrames keeps a partial frame and skips comments and broken ones", () => {
  const a = P.readFrames(': ping\n\ndata: {"type":"delta","text":"Bon"}\n\ndata: {"type":"del');
  assert.deepEqual(a.events, [{ type: "delta", text: "Bon" }]);
  const b = P.readFrames(`${a.rest}ta","text":"jour"}\n\ndata: {broken\n\n`);
  assert.deepEqual(b.events, [{ type: "delta", text: "jour" }]);
  assert.equal(b.rest, "");
});

test("nextSteps: the harness's suggestions only, 3 at most, well formed", () => {
  const items = [{ label: "A", prompt: "a" }, { label: " ", prompt: "b" }, { label: "C", prompt: "c" }, { label: "D", prompt: "d" }, { label: "E", prompt: "e" }, { label: 3, prompt: "x" }];
  assert.deepEqual(P.nextSteps({ type: "suggestions", source: "harness", items }, false).map((x) => x.label), ["A", "C", "D"]);
  assert.deepEqual(P.nextSteps({ type: "suggestions", source: "model", items }, false), []);
  assert.equal(P.nextSteps({ type: "suggestions", source: "model", items }, true).length, 3);
  assert.deepEqual(P.nextSteps({ type: "answer" }, true), []);
  assert.deepEqual(P.nextSteps(null, true), []);
});

test("the page's strings: FR/EN parity, nothing empty, every key the page uses exists", () => {
  const fr = CASES_STRINGS.fr;
  const en = CASES_STRINGS.en;
  const keys = (o) => Object.keys(o).filter((k) => k.startsWith("poc.")).sort();
  assert.deepEqual(keys(fr), keys(en));
  for (const k of keys(fr)) assert.ok(fr[k].trim() && en[k].trim(), k);
  const used = new Set([...PAGE.matchAll(/t\("(poc\.[a-z0-9.]+)"/g)].map((m) => m[1]));
  assert.ok(used.size > 20);
  for (const k of used) assert.ok(k in fr && k in en, k);
});

test("the page writes HTML only from the chat's Markdown renderer and never calls a third party", () => {
  assert.doesNotMatch(PAGE, /\.innerHTML\s*=|outerHTML|document\.write|eval\(|new Function/);
  // one sink: the answer's Markdown, escaped by construction by markdown.js renderBlocks (as in the chat)
  const sinks = [...PAGE.matchAll(/insertAdjacentHTML\("beforeend", (\w+)\)/g)].map((m) => m[1]);
  assert.deepEqual(sinks, ["html"]);
  assert.equal((PAGE.match(/insertAdjacentHTML/g) || []).length, 1);
  assert.match(PAGE, /const html = tr\.text \? renderBlocks\(/);
  const urls = [...PAGE.matchAll(/fetch\(([^,)]+)/g)].map((m) => m[1].trim());
  assert.ok(urls.length >= 2);
  for (const u of urls) assert.match(u, /^(api\(|`\/api\/|"\/api\/)/, u);
});
