// three.js in the code canvas's preview (canvas-vendor.js, docs/CANVAS.md § 20): the usual ways a page loads it —
// a bare import with an import map to a CDN, a CDN URL in the import itself, the classic three.min.js — all resolve to
// Bird's own copies (vendor/three/), and what Bird does not carry is named. Run: node --test tests/js/
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";

const V = await import("../../birds/web/static/canvas-vendor.js");
const C = await import("../../birds/web/static/canvas-code.js");
const { THREE_FILES } = await import("../../birds/web/static/vendor/three/manifest.js");
const ROOT = new URL("../../birds/web/static/vendor/three/", import.meta.url);

const MODULE_PAGE = `<!doctype html><html><head><script type="importmap">{"imports":{
"three":"https://unpkg.com/three@0.160.0/build/three.module.js",
"three/addons/":"https://unpkg.com/three@0.160.0/examples/jsm/",
"cannon":"https://cdn.jsdelivr.net/npm/cannon-es/+esm"}}</script></head><body><script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EffectComposer } from "https://cdn.jsdelivr.net/npm/three@0.150/examples/jsm/postprocessing/EffectComposer.js";
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
</script></body></html>`;

test("every file the manifest names is there, and imports only what the manifest says", () => {
  for (const [spec, [path, deps]] of Object.entries(THREE_FILES)) {
    const text = fs.readFileSync(new URL(path, ROOT), "utf8");
    assert.ok(text.length > 100, spec);
    for (const d of deps) assert.ok(Object.hasOwn(THREE_FILES, d), `${spec} → ${d}`);
    // no relative import left (a blob: module cannot resolve one), no CDN address
    assert.doesNotMatch(text, /from\s*["']\.{1,2}\//, spec);
    assert.doesNotMatch(text, /https?:\/\/(?:unpkg|cdn\.jsdelivr|esm\.sh)/, spec);
  }
  assert.ok(fs.readFileSync(new URL("LICENSE", ROOT), "utf8").includes("MIT License"));
});

test("a module page: one import map first, Bird's files, the page's other entries kept and named", () => {
  const r = V.vendorize(MODULE_PAGE);
  assert.ok(r.specs.includes("three") && r.specs.includes("three/addons/controls/OrbitControls.js"));
  assert.ok(r.specs.includes("three/addons/postprocessing/EffectComposer.js"));
  assert.ok(r.specs.includes("three/addons/postprocessing/Pass.js")); // followed through the addon's own imports
  assert.deepEqual(r.missing, ["three/addons/loaders/GLTFLoader.js"]);
  assert.deepEqual(r.offline, ["cannon"]);
  assert.equal((r.html.match(/type="importmap"/g) || []).length, 1);
  assert.ok(r.html.indexOf('data-bird-vendor="map"') < r.html.indexOf('type="module"'));
  const map = JSON.parse(r.html.match(/data-bird-vendor="map">([^<]*)</)[1]).imports;
  assert.equal(map.three, "bird-vendor:three");
  assert.equal(map.cannon, "https://cdn.jsdelivr.net/npm/cannon-es/+esm");
  assert.doesNotMatch(r.html, /unpkg\.com|jsdelivr\.net\/npm\/three/);
});

test("the CDN addresses a model writes all mean three or one of its addons", () => {
  for (const u of [
    "https://unpkg.com/three@0.160.0/build/three.module.js",
    "https://cdn.jsdelivr.net/npm/three@0.165.0/build/three.module.min.js",
    "https://esm.sh/three@0.170.0",
    "https://cdn.skypack.dev/three",
    "https://cdn.jsdelivr.net/npm/three/+esm",
    "three",
  ])
    assert.equal(V.specOf(u), "three", u);
  assert.equal(V.specOf("https://esm.sh/three@0.160/examples/jsm/controls/OrbitControls.js"),
    "three/addons/controls/OrbitControls.js");
  assert.equal(V.specOf("three/examples/jsm/controls/OrbitControls"), "three/addons/controls/OrbitControls.js");
  assert.equal(V.specOf("https://cdn.jsdelivr.net/npm/lil-gui@0.19/+esm"), "three/addons/libs/lil-gui.module.min.js");
  assert.equal(V.specOf("https://unpkg.com/react@18"), null);
});

test("the classic three.min.js: Bird's global build, its old addons dropped, nothing named offline", () => {
  const doc = {
    code: {
      files: [{ name: "index.html", text: `<!doctype html><html><head></head><body>
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script src="https://unpkg.com/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
<script>const c = new THREE.OrbitControls(cam, el)</script></body></html>` }],
    },
  };
  const b = C.bundle(doc);
  assert.equal(b.vendorGlobal, true);
  assert.deepEqual(b.external, []);
  assert.match(b.html, /<script data-bird-vendor="three:global"><\/script>/);
  assert.doesNotMatch(b.html, /cdnjs|unpkg|console\.error/);
});

test("a page without three is left exactly as it was", () => {
  const doc = { code: { files: [{ name: "index.html", text: "<!doctype html><p>Bonjour</p>" }] } };
  const b = C.bundle(doc);
  assert.deepEqual(b.vendor, []);
  assert.doesNotMatch(b.html, /importmap/);
});

test("the classic offline ZIP preserves sources, nested paths and the exact MIT licence", async () => {
  const cdn = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>';
  const addon = '<script src="https://unpkg.com/three@0.128.0/examples/js/controls/OrbitControls.js"></script>';
  const files = [
    { name: "index.html", lang: "html", text: cdn + addon + cdn + "<script>new THREE.Scene()</script>" },
    { name: "a/b/page.html", lang: "html", text: '<script src="../../lib/three.min.js?v=128"></script>' },
    { name: "Bird-Three/logo.svg", lang: "svg", text: "<svg/>" },
  ];
  const before = structuredClone(files);
  const libs = {
    [V.GLOBAL_SPEC]: fs.readFileSync(new URL(THREE_FILES[V.GLOBAL_SPEC][0], ROOT), "utf8"),
    LICENSE: fs.readFileSync(new URL("LICENSE", ROOT), "utf8"),
  };
  let calls = 0;
  const result = await C.classicZipFiles(files, async (names, global) => {
    assert.deepEqual(names, ["LICENSE"]);
    assert.equal(global, true);
    calls++;
    return libs;
  });
  assert.equal(calls, 1);
  assert.deepEqual(files, before);
  const zip = Object.fromEntries(result.map(f => [f.name, f.text]));
  assert.equal(zip["index.html"], '<script src="bird-three-2/three.min.js"></script><script>new THREE.Scene()</script>');
  assert.equal(zip["a/b/page.html"], '<script src="../../bird-three-2/three.min.js"></script>');
  assert.equal(zip["bird-three-2/source/index.html"], before[0].text);
  assert.equal(zip["bird-three-2/source/a/b/page.html"], before[1].text);
  assert.equal(zip["bird-three-2/LICENSE"], libs.LICENSE);
  assert.equal(zip["bird-three-2/three.min.js"], libs[V.GLOBAL_SPEC]);
  assert.equal(zip["Bird-Three/logo.svg"], "<svg/>");
  assert.equal(await C.classicZipFiles(files, async () => ({ LICENSE: libs.LICENSE })), null);
  assert.equal(await C.classicZipFiles(files, async () => ({ [V.GLOBAL_SPEC]: libs[V.GLOBAL_SPEC] })), null);
  assert.deepEqual(files, before);
});

test("local three.min.js uses Bird only when missing, never for modules or lookalikes", async () => {
  const html = text => ({ name: "index.html", lang: "html", text });
  const files = [html('<script src="./lib/three.min.js?v=128"></script>')];
  assert.deepEqual(C.missingWebFiles(files), []);
  assert.equal(C.bundle({ code: { files } }).vendorGlobal, true);
  files.push({ name: "lib/three.min.js", lang: "js", text: "window.ownBuild = true;" });
  const custom = C.bundle({ code: { files } });
  assert.equal(custom.vendorGlobal, false);
  assert.match(custom.html, /window.ownBuild/);
  const noLoad = () => assert.fail("unnecessary library read");
  assert.equal(await C.classicZipFiles(files, noLoad), files);
  for (const text of [
    MODULE_PAGE,
    '<script type="module" src="three.min.js"></script>',
    '<script src="my-three.min.js"></script>',
    '<script data-src="three.min.js"></script>',
    '<!-- <script src="three.min.js"></script> -->',
  ]) {
    const f = [html(text)];
    assert.equal(await C.classicZipFiles(f, noLoad), f);
  }
  assert.deepEqual(C.missingWebFiles([html('<script type="module" src="three.min.js"></script>')]), ["three.min.js"]);
});

test("an addon Bird does not carry is named in the console, after the import map", () => {
  const doc = {
    code: {
      files: [
        { name: "index.html", text: '<!doctype html><html><head></head><body><script type="module" src="main.js"></script></body></html>' },
        { name: "main.js", text: "import * as THREE from 'three';\nimport { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';" },
      ],
    },
  };
  const b = C.bundle(doc);
  assert.ok(b.vendor.includes("three"));
  assert.ok(b.external.some((x) => x.name === "three/addons/loaders/GLTFLoader.js"));
  const map = b.html.indexOf('data-bird-vendor="map"');
  const err = b.html.indexOf("console.error");
  assert.ok(map > 0 && err > map && err < b.html.indexOf('type="module"'));
});

test("the three-file page a model writes (classic <script src> + a bare three import) resolves through Bird's map", () => {
  // CODE_ENV names « import * as THREE from "three" » and the index.html / style.css / script.js split together
  const doc = {
    code: {
      files: [
        { name: "index.html", text: '<!doctype html><html><head><link rel="stylesheet" href="style.css"></head><body><canvas id="c"></canvas><script src="script.js"></script></body></html>' },
        { name: "style.css", text: "body{margin:0}" },
        { name: "script.js", text: "import * as THREE from 'three';\nimport { OrbitControls } from 'three/addons/controls/OrbitControls.js';\nnew THREE.Scene();" },
      ],
    },
  };
  const b = C.bundle(doc);
  assert.ok(b.vendor.includes("three") && b.vendor.includes("three/addons/controls/OrbitControls.js"));
  assert.deepEqual(b.external, []);
  const map = JSON.parse(b.html.match(/<script type="importmap" data-bird-vendor="map">(.*?)<\/script>/)[1]);
  assert.equal(map.imports.three, "bird-vendor:three");
  assert.match(b.html, /<script type="module">import \* as THREE from 'three';/);
  assert.ok(b.html.indexOf("importmap") < b.html.indexOf('type="module"'));
  for (const spec of b.vendor) assert.ok(fs.existsSync(new URL(THREE_FILES[spec][0], ROOT)), spec);
});
