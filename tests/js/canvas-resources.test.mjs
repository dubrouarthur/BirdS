// Test the trusted toolbar without an iframe, browser storage or a live network.
// node --test tests/js/canvas-resources.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { previewResources, resourcePicker, resources } from "../../birds/web/static/canvas-resources.js";
import { install } from "../fixtures/fakedom.mjs";

install();
const { h } = await import("../../birds/web/static/core.js");

const geo = "https://geo.api.gouv.fr/regions";
const photo = "https://images.unsplash.com/photo-1502602898657-3e91760cbb34?w=800&auto=format";
const encoded = photo.replace("&", "&amp;");
const data = { kind: "json", text: '[{"nom":"Centre-Val de Loire"}]' };
const image = { kind: "image", src: "data:image/webp;base64,UkI=" };
const source = [{ name: "index.html", text: '<img src="' + encoded + '"><script>fetch("' + geo + '")</script>' }];

function picker(view, doc, rows = source, en = true) {
  const reads = previewResources(view, doc, rows);
  const redraws = [];
  const node = resourcePicker(reads, {
    h, en,
    active: () => view.webReads === reads.ctx,
    headers: () => ({ "X-Bird-Access": "fixture" }),
    redraw: index => redraws.push(index),
  });
  document.body.append(node);
  // fakedom models listeners but has neither isConnected nor async dispatch.
  Object.defineProperty(node, "isConnected", { get: () => document.contains(node) });
  const row = i => node.querySelectorAll(".cv-resource-row")[i];
  const button = (i, j = 0) => row(i).querySelectorAll("button")[j];
  const click = (i, j = 0) => button(i, j).listeners.click[0]();
  const status = i => row(i).querySelector("[role]").textContent;
  return { ...reads, node, redraws, click, button, status };
}

test("deduplicate static references across files, CSS, JS and escaped HTML and cap the list at eight", () => {
  const files = [...source, { text: 'background:url(' + photo + ');fetch(\x27' + geo + '\x27)' }];
  assert.deepEqual(resources(files), [
    { url: photo, kind: "image", host: "images.unsplash.com" },
    { url: geo, kind: "json", host: "geo.api.gouv.fr" },
  ]);
  const many = Array.from({ length: 10 }, (_, n) => ({ text: 'fetch("' + geo + '/1' + n + '")' }));
  assert.deepEqual(resources(many).map(x => x.url), many.slice(0, 8).map((_, n) => geo + "/1" + n));
});

test("do not offer template substitutions, computed addresses or partial URL strings", () => {
  const lines = [
    'fetch(`' + geo + '/${region}`)',
    'fetch("' + geo + '" + suffix)',
    'fetch(prefix + "' + geo + '")',
    'fetch("' + geo + '".concat(suffix))',
    'fetch("https://" + host + "/regions")',
  ];
  for (const text of lines) assert.deepEqual(resources([{ name: "app.js", text }]), [], text);
});

test("hide unapproved hosts, alternate ports, protocol-relative and secret-bearing links", () => {
  const urls = ["//geo.api.gouv.fr/regions", "https://geo.api.gouv.fr.example.org/a", "https://geo.api.gouv.fr:8443/a",
    "http://geo.api.gouv.fr/regions", geo + "?token=hidden", photo + "&api_key=hidden", geo + "?signature=x"];
  const reads = previewResources({}, {}, urls.map(url => ({ text: '"' + url + '"' })));
  assert.equal(resourcePicker(reads, {}), "");
});

test("only an explicit action makes a same-site POST, and a duplicate click does not start a second request", async t => {
  let release;
  const wait = new Promise(resolve => { release = resolve; });
  const network = t.mock.method(globalThis, "fetch", () => wait);
  const view = {}, doc = { version: 1 };
  const load = picker(view, doc);
  load.node.dispatch("toggle");
  assert.equal(network.mock.callCount(), 0);
  assert.deepEqual(load.payload, []);
  assert.equal(load.images.size, 0);
  assert.equal(load.button(1).getAttribute("aria-label"), "Load " + geo);
  const pending = load.click(1);
  assert.equal(load.button(1).disabled, true);
  await load.click(1);
  assert.equal(network.mock.callCount(), 1);
  const [target, init] = network.mock.calls[0].arguments;
  assert.equal(target, "/api/canvas/resource");
  assert.equal(init.method, "POST");
  assert.equal(init.cache, "no-store");
  assert.equal(init.redirect, "error");
  assert.equal(init.headers["X-Bird-Access"], "fixture");
  assert.deepEqual(JSON.parse(init.body), { kind: "json", url: geo });
  release(Response.json({ ...data, extra: "discard" }));
  await pending;
  assert.deepEqual(load.redraws, [1]);
  assert.equal(load.ctx.pending.size, 0);
  assert.deepEqual(previewResources(view, doc, source).payload, [{ url: geo, ...data }]);
  assert.deepEqual(doc, { version: 1 });
  assert.equal(network.mock.callCount(), 1);
});

test("removing a photo drops both URL representations and leaves other snapshots intact", async t => {
  const network = t.mock.method(globalThis, "fetch", async (_, init) =>
    Response.json(JSON.parse(init.body).kind === "image" ? image : data));
  const view = {}, doc = {};
  await picker(view, doc).click(1);
  await picker(view, doc).click(0);
  const loaded = picker(view, doc);
  assert.deepEqual(loaded.payload, [{ url: photo, ...image }, { url: geo, ...data }]);
  assert.equal(loaded.images.get(photo), "bird-public:0");
  assert.equal(loaded.images.get(encoded), "bird-public:0");
  assert.equal(loaded.button(0, 1).getAttribute("aria-label"), "Remove " + photo);
  await loaded.click(0, 1);
  const removed = picker(view, doc);
  assert.equal(removed.images.size, 0);
  assert.deepEqual(removed.payload, [{ url: geo, ...data }]);
  assert.deepEqual(previewResources(view, doc, [{ text: "no links" }]).payload, []);
  assert.equal(network.mock.callCount(), 2);
});

test("switching versions, closing and reopening do not restore consent or replay the import", async t => {
  const network = t.mock.method(globalThis, "fetch", async () => Response.json(data));
  const view = {}, doc = { version: 1 };
  const first = picker(view, doc);
  await first.click(1);
  const second = picker(view, { version: 2 });
  assert.notEqual(first.ctx, second.ctx);
  assert.deepEqual(second.payload, []);
  await first.click(1);
  const closed = previewResources(view, null, source);
  assert.deepEqual(closed.items, []);
  assert.deepEqual(picker(view, doc).payload, []);
  assert.equal(network.mock.callCount(), 1);
});

test("a late response body cannot attach to a different version", async t => {
  let release, reading;
  const ready = new Promise(resolve => { reading = resolve; });
  t.mock.method(globalThis, "fetch", async () => ({
    ok: true, json: () => new Promise(resolve => { release = resolve; reading(); }),
  }));
  const view = {};
  const old = picker(view, { version: 1 });
  const pending = old.click(1);
  await ready;
  const next = picker(view, { version: 2 });
  release(data);
  await pending;
  assert.equal(old.ctx.saved.size + next.ctx.saved.size, 0);
  assert.equal(old.ctx.pending.size, 0);
  assert.deepEqual(old.redraws, []);
});

for (const [status, message] of [[401, /Connectez-vous/], [429, /plus tard/], [403, /refusée/], [502, /indisponible/]]) {
  test("server refusal " + status + " gives safe feedback in French, then allows a retry", async t => {
    const network = t.mock.method(globalThis, "fetch", async () => new Response("private response", { status }));
    const ui = picker({}, {}, source, false);
    await ui.click(1);
    assert.match(ui.status(1), message);
    assert.doesNotMatch(ui.status(1), /private response/);
    assert.equal(ui.button(1).disabled, false);
    assert.equal(ui.ctx.pending.size + ui.ctx.saved.size, 0);
    assert.equal(network.mock.callCount(), 1);
  });
}

for (const [name, index, reply] of [
  ["active image", 0, { kind: "image", src: "data:image/svg+xml,<svg/>" }],
  ["external image", 0, { kind: "image", src: photo }],
  ["ill-formed JSON", 1, { kind: "json", text: "bad" }],
  ["wrong response kind", 1, image],
  ["network failure", 1, null],
]) {
  test(name + " cannot replace a saved snapshot or leave a permanent loading state", async t => {
    const good = index === 1 ? data : image;
    const url = index === 1 ? geo : photo;
    let failed = false;
    t.mock.method(globalThis, "fetch", async () => {
      if (failed && !reply) throw Error("offline");
      return Response.json(failed ? reply : good);
    });
    const view = {}, doc = {};
    await picker(view, doc).click(index);
    failed = true;
    const ui = picker(view, doc);
    await ui.click(index);
    assert.deepEqual(ui.ctx.saved.get(url), good);
    assert.deepEqual(ui.redraws, []);
    assert.equal(ui.ctx.pending.size, 0);
    assert.equal(ui.button(index).disabled, false);
    assert.match(ui.status(index), /Retry|unavailable/);
  });
}

test("revoking a refresh cancels the read and its late completion cannot clear a newer pending load", async t => {
  const view = {}, doc = {}, requests = [];
  let fresh = true;
  t.mock.method(globalThis, "fetch", async (_, init) => {
    if (fresh) return Response.json(data);
    // Imitate a response already handed to the application, which may still settle after abort().
    return new Promise(resolve => requests.push({ signal: init.signal, resolve }));
  });
  await picker(view, doc).click(1);
  fresh = false;
  const refresh = picker(view, doc);
  const old = refresh.click(1);
  assert.equal(requests[0].signal.aborted, false);
  await refresh.click(1, 1);
  assert.equal(requests[0].signal.aborted, true);
  assert.deepEqual(refresh.redraws, [1]);
  assert.equal(refresh.ctx.pending.size + refresh.ctx.saved.size, 0);
  const next = picker(view, doc);
  assert.deepEqual(next.payload, []);
  const loading = next.click(1);
  requests[0].resolve(Response.json({ kind: "json", text: '[{"stale":true}]' }));
  await old;
  assert.equal(next.ctx.pending.size, 1);
  assert.equal(next.ctx.saved.size, 0);
  assert.deepEqual(refresh.redraws, [1]);
  assert.equal(requests[1].signal.aborted, false);
  requests[1].resolve(Response.json(data));
  await loading;
  assert.equal(next.ctx.pending.size, 0);
  assert.deepEqual(picker(view, doc).payload, [{ url: geo, ...data }]);
});
