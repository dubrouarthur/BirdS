import assert from "node:assert/strict";
import { createHash, webcrypto } from "node:crypto";
import { test } from "node:test";
import { install } from "../fixtures/fakedom.mjs";
import { uploadAttachments } from "../../birds/web/static/chat-upload.js";
import { binaryBytes, uploadLimit } from "../../birds/web/static/sync-data.js";
import { madePayload } from "../../birds/web/static/made-data.js";
import { makeT } from "../../birds/web/static/i18n.js";

const page = install();
page.documentElement.hasAttribute = key => key === "data-account-history";
globalThis.crypto ||= webcrypto;
const { readDocument } = await import("../../birds/web/static/attach.js");
const { state } = await import("../../birds/web/static/core.js");
const { activityText } = await import("../../birds/web/static/activity.js");
const limits = { max_upload_bytes: 20_000_000, max_binary_chars: 3_400_000 };
const id = "abcdefghijklmnopqrstuvwxyz";
function options(extra = {}) {
  return {
    limits, headers: { "X-Bird-Access": "test", "X-Bird-Lang": "fr", "X-Bird-Mode": "server",
      "X-Bird-Endpoint": "https://example.invalid", "X-Bird-Token": "excluded", "X-Bird-Model": "excluded" },
    cache: new WeakMap(), signal: new AbortController().signal,
    allowed: () => true, progress() {}, ...extra,
  };
}
const binary = (size, name = "test.pdf") => ({ name, content: Buffer.alloc(size, 65).toString("base64"), encoding: "base64" });
const success = () => Response.json({ upload_id: id });

test("chat uses the server's transfer capability, project imports stay inline", async () => {
  assert.equal(uploadLimit(limits), 20_000_000);
  assert.equal(uploadLimit({ max_upload_bytes: 100_000_000 }), 20_000_000);
  for (const x of [undefined, {}, { max_upload_bytes: 0 }]) assert.equal(uploadLimit(x), 0);
  const old = state.health;
  try {
    state.health = { limits, computer_files: ["zip"] };
    for (const ext of ["pdf", "docx", "xlsx", "xlsm", "xls", "pptx", "zip"]) {
      const dropped = { name: "test." + ext, size: 20_000_001, arrayBuffer() { assert.fail("checked too late"); } };
      const refused = await readDocument(dropped, uploadLimit(limits));
      assert.equal(refused.limit, 20);
      assert.match(refused.error, /toolarge/);
      const project = await readDocument({ ...dropped, size: 2_000_001 });
      assert.equal(project.limit, 2);
      for (const lang of ["fr", "en"]) {
        const t = makeT(() => lang);
        const reason = t(refused.error, { name: refused.name, limit: refused.limit });
        assert.ok(reason.includes("20") && !reason.includes("{"));
      }
    }
  } finally { state.health = old; }
});

test("5 MB+ picked PDF is checksummed, sent in order and never inlined again on a continuation", async t => {
  const size = 5_000_003;
  const bytes = Buffer.alloc(size, 17);
  bytes.write("%PDF-1.7");
  bytes.write("%%EOF", size-5);
  const sum = createHash("sha256").update(bytes).digest("hex");
  const source = await readDocument({ name: "audit.pdf", size, arrayBuffer: () => bytes }, uploadLimit(limits));
  assert.equal(binaryBytes(source.content), size);
  const doc = Object.freeze({ ...source, fresh: true, ocr: { "1": "text" } });
  const body = Object.freeze({ attachments: [doc], messages: [{ role: "user", content: "résume" }] });
  const parts = [], progress = [];
  const opts = options({ progress: n => progress.push(n) });
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "/api/chat/upload");
    assert.equal(init.credentials, "same-origin");
    assert.equal(init.redirect, "error");
    assert.equal(init.method, "POST");
    assert.equal(init.headers["X-Bird-Access"], "test");
    assert.ok(!JSON.stringify(init.headers).includes("excluded"));
    assert.ok(Buffer.byteLength(init.body) < 2_404_096);
    const p = JSON.parse(init.body);
    assert.equal(p.name, "audit.pdf");
    assert.equal(p.part, parts.length);
    assert.equal(p.sha256, sum);
    assert.equal(p.size, size);
    if (p.part) assert.equal(p.upload_id, id);
    else assert.ok(!Object.hasOwn(p, "upload_id"));
    parts.push(p.content);
    return success();
  });
  const out = await uploadAttachments(body, opts);
  assert.equal(parts.length, 3);
  assert.equal(parts[0].length, 2_400_000);
  assert.equal(parts[1].length, 2_400_000);
  assert.equal(parts.join(""), source.content);
  assert.deepEqual(out.attachments, [{ ...doc, content: "", upload_id: id }]);
  assert.ok(JSON.stringify(out).length < 500);
  assert.ok(!("upload_id" in doc));
  assert.equal(doc.content.length, Math.ceil(size / 3) * 4);
  assert.equal(progress[0], 0);
  assert.equal(progress.at(-1), 100);
  assert.ok(progress.every((n,i) => !i || n >= progress[i-1]));
  const next = await uploadAttachments({ ...body, agent_slice: "continue" }, opts);
  assert.equal(next.attachments[0].upload_id, id);
  assert.equal(parts.length, 3);
});

test("small files stay inline except when combined files or UTF-8 metadata would exceed the request budget", async t => {
  const small = binary(2_000_000);
  const text = { name:"note.txt", encoding:"text", content:"rapport" };
  const body = { attachments: [small, text] };
  const calls = t.mock.method(globalThis, "fetch", success);
  assert.equal(await uploadAttachments(body, options()), body);
  assert.equal(calls.mock.callCount(), 0);
  for (const build of [
    { ...body, attachments: [small, text, binary(900_000, "suivi.docx")] },
    { ...body, images: [{ url: "A".repeat(900_000) }] },
    { ...body, messages: [{ content: "à".repeat(800_000) }] },
  ]) {
    const out = await uploadAttachments(build, options());
    assert.equal(out.attachments[0].upload_id, id);
    assert.equal(out.attachments[1], text);
    if (out.attachments[2]) assert.ok(out.attachments[2].content.length);
    assert.ok(Buffer.byteLength(JSON.stringify(out)) < 4_200_000);
  }
  assert.equal(calls.mock.callCount(), 6);
});

test("the 20 MB ceiling applies to all binary sources together before posting any byte", async t => {
  const calls = t.mock.method(globalThis, "fetch", success);
  const a = binary(20_000_000);
  await assert.rejects(uploadAttachments({ attachments:[a,binary(1,"b.xlsx")] }, options()), {code:"attachment_total"});
  assert.equal(calls.mock.callCount(), 0);
  const out = await uploadAttachments({ attachments:[a] }, options());
  assert.equal(out.attachments[0].upload_id,id);
  assert.equal(calls.mock.callCount(), 12);
});

test("only the failed part is retried and a permanent refusal is not retried", async t => {
  const doc = binary(2_000_001);
  const seen = [];
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    const {part} = JSON.parse(init.body);
    seen.push(part);
    return seen.length === 2 ? Response.json({}, {status:503}) : success();
  });
  await uploadAttachments({ attachments:[doc] }, options());
  assert.deepEqual(seen,[0,1,1]);
  f.mock.mockImplementation(async () => Response.json({detail:{code:"rate_limited"}},{status:429}));
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options()), {code:"rate_limited"});
  assert.equal(f.mock.callCount(),4);
  f.mock.mockImplementation(async () => Response.json({upload_id:"not-an-id"}));
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options()), {code:"attachment_upload"});
  assert.equal(f.mock.callCount(),5);
});

test("canceling or switching account stops the transfer without modifying the source", async t => {
  const doc = binary(2_000_001);
  const body = { attachments:[doc] };
  const controller = new AbortController();
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    controller.abort();
    assert.ok(init.signal.aborted);
    return success();
  });
  await assert.rejects(uploadAttachments(body, options({signal:controller.signal})), {name:"AbortError"});
  assert.equal(f.mock.callCount(),1);
  let owner = true;
  f.mock.mockImplementation(async () => { owner=false;return success(); });
  await assert.rejects(uploadAttachments(body, options({allowed:() => owner})),{code:"stopped"});
  assert.equal(f.mock.callCount(),2);
  assert.equal(binaryBytes(doc.content),2_000_001);
  assert.ok(!("upload_id" in doc));
});

test("the previous deliverable is still present when a large document travels by reference", () => {
  const old = {role:"assistant",files:[{name:"prior.pdf",data:"QUJD"}]};
  const lastUser = {role:"user",content:"Compare"};
  const turn = {role:"assistant"};
  const conv = {turns:[old,lastUser,turn]};
  const payload = madePayload(conv,turn,{docs:[binary(5_000_000)],lastUser,health:{limits}});
  assert.equal(payload.made[0].name,"prior.pdf");
});

test("large hosted originals stay within tab memory, respect the global limit and vanish on logout", async () => {
  const { keep, load } = await import("../../birds/web/static/keep.js");
  const { clearHistory, accountHistory } = await import("../../birds/web/static/chat-memory.js");
  assert.equal(accountHistory, true);
  const source = { encoding: "base64", content: "A".repeat(26_666_664) + "QUE=" };
  assert.equal(await keep("first", "doc", "note.pdf", source), true);
  assert.equal((await load("first")).get("doc/note.pdf"), source);
  assert.equal(await keep("second", "doc", "note.pdf", source), true);
  assert.equal((await load("first")).size, 0);
  assert.equal((await load("second")).size, 1);
  assert.equal(await keep("project:p1", "doc", "note.pdf", source), false);
  clearHistory();
  assert.equal((await load("second")).size, 0);
});

test("progress in the activity line is available in both languages", () => {
  const before = state.prefs.lang;
  try {
    for (const lang of ["fr","en"]) {
      state.prefs.lang = lang;
      const view = activityText({ui:{streamNotice:"att.uploading",uploadPercent:45}});
      assert.match(view.text,/45\s*%/);
      assert.match(view.text,lang==="fr"?/Envoi/:/Uploading/);
    }
  } finally {state.prefs.lang=before;}
});
