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
    cache: new Map(), signal: new AbortController().signal,
    allowed: () => true, progress() {}, wait: async () => {}, ...extra,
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
  f.mock.mockImplementation(async () => Response.json({upload_id:"not-an-id"}));
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options()), {code:"attachment_upload"});
  assert.equal(f.mock.callCount(),4);
  f.mock.mockImplementation(async () => Response.json({detail:{code:"attachment_type"}},{status:415}));
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options()), {code:"attachment_type"});
  assert.equal(f.mock.callCount(),5);
});

test("a large file travels once per conversation: follow-up messages reuse its reference", async t => {
  const doc = binary(5_000_000);
  const cache = new Map();
  const f = t.mock.method(globalThis, "fetch", success);
  const first = await uploadAttachments({ attachments:[doc], messages:[{content:"résume"}] }, options({cache}));
  assert.equal(f.mock.callCount(), 3);
  // The next turn builds new attachment objects around the same content.
  const again = { ...doc, fresh:false };
  const progress = [];
  const next = await uploadAttachments({ attachments:[again], messages:[{content:"traduis-le"}] },
    options({cache, progress:n => progress.push(n)}));
  assert.equal(f.mock.callCount(), 3);
  assert.equal(next.attachments[0].upload_id, first.attachments[0].upload_id);
  assert.equal(next.attachments[0].content, "");
  assert.deepEqual(progress, []);
  // Another file under the same name, or an expired reference, is sent again.
  const other = { ...doc, content: Buffer.alloc(5_000_000, 66).toString("base64") };
  await uploadAttachments({ attachments:[other] }, options({cache}));
  assert.equal(f.mock.callCount(), 6);
  const clock = t.mock.method(Date, "now", () => 1e12);
  const timed = new Map();
  await uploadAttachments({ attachments:[doc] }, options({cache:timed}));
  clock.mock.mockImplementation(() => 1e12 + 24 * 60_000);
  await uploadAttachments({ attachments:[doc] }, options({cache:timed}));
  assert.equal(f.mock.callCount(), 9);
  clock.mock.mockImplementation(() => 1e12 + 26 * 60_000);
  await uploadAttachments({ attachments:[doc] }, options({cache:timed}));
  assert.equal(f.mock.callCount(), 12);
  // Another conversation has its own references.
  await uploadAttachments({ attachments:[doc] }, options());
  assert.equal(f.mock.callCount(), 15);
});

test("a short network drop is retried with backoff and a manual resend continues from the failed part", async t => {
  const doc = binary(5_000_000);
  const cache = new Map(), waits = [], seen = [];
  let down = 0;
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    const p = JSON.parse(init.body);
    seen.push(p.part);
    if (p.part === 1 && down-- > 0) throw new TypeError("network");
    if (p.part) assert.equal(p.upload_id, id);
    return success();
  });
  const wait = async ms => { waits.push(ms); };
  down = 3;
  await uploadAttachments({ attachments:[doc] }, options({cache, wait}));
  assert.deepEqual(seen, [0,1,1,1,1,2]);
  assert.deepEqual(waits, [1000,2000,4000]);
  // A longer cut ends the attempt after five tries; the parts already sent are not sent again.
  seen.length = waits.length = 0;
  down = 99;
  const second = new Map();
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options({cache:second, wait})), {code:"attachment_upload"});
  assert.deepEqual(seen, [0,1,1,1,1,1]);
  assert.deepEqual(waits, [1000,2000,4000,8000]);
  seen.length = 0;
  down = 0;
  const progress = [];
  const out = await uploadAttachments({ attachments:[{...doc}] }, options({cache:second, wait, progress:n => progress.push(n)}));
  assert.deepEqual(seen, [1,2]);
  assert.equal(out.attachments[0].upload_id, id);
  assert.ok(progress[0] > 30 && progress.at(-1) === 100);
  // A resumed transfer the server no longer has starts again from its first part, once.
  seen.length = 0;
  const third = new Map();
  down = 99;
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options({cache:third, wait})), {code:"attachment_upload"});
  seen.length = 0;
  let gone = true;
  f.mock.mockImplementation(async (_, init) => {
    const p = JSON.parse(init.body);
    seen.push(p.part);
    if (p.upload_id && gone) { gone = false; return Response.json({detail:{code:"attachment_invalid"}},{status:410}); }
    return success();
  });
  await uploadAttachments({ attachments:[doc] }, options({cache:third, wait}));
  assert.deepEqual(seen, [1,0,1,2]);
  assert.equal(f.mock.callCount() > 0, true);
});

test("an upload rate limit pauses and continues the same upload instead of failing the turn", async t => {
  const doc = binary(2_000_001);
  const waits = [], paused = [], seen = [];
  let limited = 1;
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    const p = JSON.parse(init.body);
    seen.push(p.part);
    if (p.part === 1 && limited-- > 0)
      return Response.json({detail:{code:"rate_limited", retry_after:60}}, {status:429, headers:{"Retry-After":"3"}});
    return success();
  });
  const opts = () => options({ wait: async ms => { waits.push(ms); }, paused: n => paused.push(n) });
  const out = await uploadAttachments({ attachments:[doc] }, opts());
  assert.equal(out.attachments[0].upload_id, id);
  assert.deepEqual(seen, [0,1,1]);
  assert.deepEqual(waits, [1000,1000,1000]);
  assert.deepEqual(paused, [3,2,1,0]);
  // A limit that never lifts ends with its own code, after bounded waits.
  seen.length = 0;
  f.mock.mockImplementation(async () => Response.json({detail:{code:"rate_limited"}},{status:429,headers:{"Retry-After":"1"}}));
  await assert.rejects(uploadAttachments({ attachments:[doc] }, opts()), {code:"rate_limited"});
  assert.equal(f.mock.callCount(), 3 + 4);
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
      const wait = activityText({ui:{streamNotice:"att.paused",uploadPercent:42}});
      assert.match(wait.text,lang==="fr"?/en pause · reprise dans 42 s/:/paused · resuming in 42 s/);
    }
  } finally {state.prefs.lang=before;}
});

test("an empty file is refused when it is attached, in both languages", async () => {
  const old = state.health;
  try {
    state.health = { limits };
    for (const name of ["vide.pdf", "vide.txt", "vide.docx"]) {
      const refused = await readDocument({ name, size: 0, type: "", arrayBuffer() { assert.fail("read"); } }, uploadLimit(limits));
      assert.equal(refused.error, "att.doc.empty");
      for (const lang of ["fr", "en"]) {
        const text = makeT(() => lang)(refused.error, { name: refused.name });
        assert.ok(text.includes(name) && !text.includes("{"));
      }
    }
    const blank = await readDocument({ name: "blanc.txt", size: 3, type: "text/plain", arrayBuffer: async () => new TextEncoder().encode(" \n ").buffer });
    assert.equal(blank.error, "att.doc.empty");
    const ok = await readDocument({ name: "note.txt", size: 4, type: "text/plain", arrayBuffer: async () => new TextEncoder().encode("abcd").buffer });
    assert.equal(ok.content, "abcd");
  } finally { state.health = old; }
});

test("a copy the server already holds is joined at the first part and kept only as long as the server says", async t => {
  const doc = binary(5_000_000);
  const seen = [];
  const clock = t.mock.method(Date, "now", () => 2e12);
  t.mock.method(globalThis, "fetch", async (_, init) => {
    seen.push(JSON.parse(init.body).part);
    return Response.json({ upload_id: id, complete: true, expires_in: 420 });
  });
  const cache = new Map();
  const out = await uploadAttachments({ attachments:[doc] }, options({cache}));
  assert.deepEqual(seen, [0]);
  assert.equal(out.attachments[0].upload_id, id);
  // 420 s left on the server: reused for two minutes, then sent again (the server decides what it still holds).
  clock.mock.mockImplementation(() => 2e12 + 110_000);
  await uploadAttachments({ attachments:[doc] }, options({cache}));
  assert.deepEqual(seen, [0]);
  clock.mock.mockImplementation(() => 2e12 + 130_000);
  await uploadAttachments({ attachments:[doc] }, options({cache}));
  assert.deepEqual(seen, [0, 0]);
});

test("the day's quota refused at the first part reaches the chat with its details, and a continuation says so", async t => {
  const doc = binary(2_000_001);
  const detail = { code:"quota_reached", quota:{ scope:"messages", messages:{ limit:2, remaining:0 } } };
  const sent = [];
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    sent.push(init.headers);
    return Response.json({detail}, {status:429, headers:{"Retry-After":"3600"}});
  });
  const waits = [];
  const error = await uploadAttachments({ attachments:[doc] }, options({ wait: async ms => { waits.push(ms); } }))
    .then(() => null, e => e);
  assert.equal(error.code, "quota_reached");
  assert.deepEqual(error.detail, detail);
  assert.equal(error.headers.get("Retry-After"), "3600");
  assert.equal(f.mock.callCount(), 1);
  assert.deepEqual(waits, []);
  assert.equal("X-Bird-Continuation" in sent[0], false);
  f.mock.mockImplementation(async (_, init) => { sent.push(init.headers); return success(); });
  await uploadAttachments({ attachments:[doc], agent_slice:"signed" }, options());
  await uploadAttachments({ attachments:[doc], approved:["signed"] }, options());
  assert.equal(sent[1]["X-Bird-Continuation"], "1");
  assert.equal(sent.at(-1)["X-Bird-Continuation"], "1");
});

test("a new upload refused as unknown after its first part starts again once (a guest's second tab replaced the cookie)", async t => {
  const doc = binary(5_000_000);
  const seen = [];
  let lost = 1;
  const f = t.mock.method(globalThis, "fetch", async (_, init) => {
    const p = JSON.parse(init.body);
    seen.push([p.part, p.upload_id || null]);
    if (p.part === 1 && lost-- > 0) return Response.json({detail:{code:"attachment_invalid"}},{status:410});
    return Response.json({ upload_id: p.upload_id || (seen.length > 2 ? "b".repeat(26) : id) });
  });
  const out = await uploadAttachments({ attachments:[doc] }, options());
  assert.deepEqual(seen.map(s => s[0]), [0,1,0,1,2]);
  assert.equal(seen[2][1], null);
  assert.equal(out.attachments[0].upload_id, "b".repeat(26));
  // Still unknown after the restart: the refusal stands.
  seen.length = 0;
  f.mock.mockImplementation(async (_, init) => {
    const p = JSON.parse(init.body);
    seen.push(p.part);
    return p.part ? Response.json({detail:{code:"attachment_invalid"}},{status:410}) : success();
  });
  await assert.rejects(uploadAttachments({ attachments:[doc] }, options()), {code:"attachment_invalid", status:410});
  assert.deepEqual(seen, [0,1,0,1]);
});
