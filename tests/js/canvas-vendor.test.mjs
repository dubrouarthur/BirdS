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
