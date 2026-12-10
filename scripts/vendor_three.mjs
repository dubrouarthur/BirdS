// three.js for the code canvas's preview (docs/CANVAS.md § 20): the library and a chosen set of its addons, served by
// Bird itself (birds/web/static/vendor/three/), never by a CDN. The preview frame has no network: canvas.js fetches
// the files a page imports from Bird and the frame runs them from blob: URLs under one import map, so
// `import * as THREE from "three"`, "three/addons/controls/OrbitControls.js" and the usual unpkg / jsDelivr / esm.sh
// addresses all resolve to these copies (canvas-code.js, vendorSpecs).
//
// Each addon is minified on its own and its relative imports are rewritten to bare specifiers ("three/addons/…"), so
// one import map covers the library, the addons and what they import from each other (no duplicated classes).
//
//   npm pack three@0.187.0 && tar -xzf three-0.187.0.tgz        (MIT, its LICENSE copied beside the files)
//   npm i esbuild@0.25
//   node scripts/vendor_three.mjs <unpacked package dir> <esbuild package dir>
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const [PKG, ESB] = process.argv.slice(2);
if (!PKG || !ESB) {
  console.error("usage: node scripts/vendor_three.mjs <three package dir> <esbuild package dir>");
  process.exit(2);
}
const esbuild = createRequire(path.join(path.resolve(ESB), "x.js"))("esbuild");
const OUT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "../birds/web/static/vendor/three");
const JSM = path.join(PKG, "examples/jsm");
const version = JSON.parse(fs.readFileSync(path.join(PKG, "package.json"), "utf8")).version;

// what pages for games, simulations and visualisations reach for (their own imports follow)
const ADDONS = [
  "controls/OrbitControls.js", "controls/MapControls.js", "controls/PointerLockControls.js",
  "controls/TrackballControls.js", "controls/FirstPersonControls.js", "controls/FlyControls.js",
  "controls/TransformControls.js", "controls/DragControls.js", "controls/ArcballControls.js",
  "postprocessing/EffectComposer.js", "postprocessing/RenderPass.js", "postprocessing/ShaderPass.js",
  "postprocessing/UnrealBloomPass.js", "postprocessing/OutputPass.js", "postprocessing/BloomPass.js",
  "postprocessing/FilmPass.js", "postprocessing/GlitchPass.js", "postprocessing/AfterimagePass.js",
  "postprocessing/BokehPass.js", "postprocessing/FXAAPass.js", "postprocessing/RenderPixelatedPass.js",
  "postprocessing/HalftonePass.js", "postprocessing/DotScreenPass.js", "postprocessing/OutlinePass.js",
  "postprocessing/SSAOPass.js",
  "math/ImprovedNoise.js", "math/SimplexNoise.js", "math/Capsule.js", "math/Octree.js", "math/OBB.js",
  "math/ConvexHull.js", "math/MeshSurfaceSampler.js", "math/Lut.js",
  "geometries/RoundedBoxGeometry.js", "geometries/ConvexGeometry.js", "geometries/ParametricGeometry.js",
  "geometries/ParametricFunctions.js", "geometries/TeapotGeometry.js", "geometries/BoxLineGeometry.js",
  "objects/Sky.js", "objects/Reflector.js", "objects/Refractor.js", "objects/Lensflare.js",
  "objects/MarchingCubes.js", "objects/GroundedSkybox.js",
  "environments/RoomEnvironment.js",
  "lines/Line2.js", "lines/LineMaterial.js", "lines/LineGeometry.js", "lines/LineSegments2.js",
  "lines/LineSegmentsGeometry.js",
  "misc/GPUComputationRenderer.js", "misc/ConvexObjectBreaker.js",
  "utils/BufferGeometryUtils.js", "utils/SkeletonUtils.js", "utils/GeometryUtils.js",
  "libs/lil-gui.module.min.js", "libs/stats.module.js", "libs/tween.module.js",
];

const IMPORT = /(\b(?:import|export)\b[^'"`;]*?\bfrom\s*|\bimport\s*\(?\s*)(["'])([^"']+)\2/g;
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });

// the library: one minified module (three.module.js + three.core.js)
const core = esbuild.buildSync({
  entryPoints: [path.join(PKG, "build/three.module.js")], bundle: true, format: "esm", minify: true,
  write: false, legalComments: "none", target: "es2020",
}).outputFiles[0].text;
fs.writeFileSync(path.join(OUT, "three.module.min.js"), core);
const files = { three: { path: "three.module.min.js", deps: [] } };

const todo = [...ADDONS];
while (todo.length) {
  const rel = todo.shift();
  const spec = `three/addons/${rel}`;
  if (files[spec]) continue;
  const src = fs.readFileSync(path.join(JSM, rel), "utf8");
  const deps = [];
  const text = src.replace(IMPORT, (all, lead, q, target) => {
    let to = target;
    if (target.startsWith(".")) {
      const abs = path.posix.normalize(path.posix.join(path.posix.dirname(rel), target));
      if (!fs.existsSync(path.join(JSM, abs))) throw new Error(`${rel}: ${target} not found`);
      to = `three/addons/${abs}`;
      todo.push(abs);
    } else if (target.startsWith("three/addons/")) {
      return all; // a usage example in a doc comment (removed by the minifier)
    } else if (target !== "three") {
      throw new Error(`${rel}: imports ${target} (not vendored)`);
    }
    if (!deps.includes(to)) deps.push(to);
    return `${lead}${q}${to}${q}`;
  });
  const min = rel.endsWith(".min.js")
    ? text
    : esbuild.transformSync(text, { format: "esm", minify: true, legalComments: "none", target: "es2020" }).code;
  const out = path.join(OUT, "addons", rel);
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, min);
  files[spec] = { path: `addons/${rel}`, deps };
}
fs.copyFileSync(path.join(PKG, "LICENSE"), path.join(OUT, "LICENSE"));

// the classic-script way (`<script src=".../three.min.js">` then `new THREE.OrbitControls(…)`, as in countless
// examples): one script that sets window.THREE, with the addons such pages attach to it
const GLOBAL = {
  "controls/OrbitControls.js": ["OrbitControls"], "controls/MapControls.js": ["MapControls"], "controls/PointerLockControls.js": ["PointerLockControls"],
  "controls/TrackballControls.js": ["TrackballControls"], "controls/FirstPersonControls.js": ["FirstPersonControls"],
  "controls/FlyControls.js": ["FlyControls"], "controls/DragControls.js": ["DragControls"],
  "postprocessing/EffectComposer.js": ["EffectComposer"], "postprocessing/RenderPass.js": ["RenderPass"],
  "postprocessing/ShaderPass.js": ["ShaderPass"], "postprocessing/UnrealBloomPass.js": ["UnrealBloomPass"],
  "postprocessing/OutputPass.js": ["OutputPass"], "shaders/CopyShader.js": ["CopyShader"],
  "math/ImprovedNoise.js": ["ImprovedNoise"], "math/SimplexNoise.js": ["SimplexNoise"],
  "geometries/RoundedBoxGeometry.js": ["RoundedBoxGeometry"], "objects/Sky.js": ["Sky"],
  "misc/GPUComputationRenderer.js": ["GPUComputationRenderer"],
};
const entry = [
  `import * as T from ${JSON.stringify(path.join(PKG, "build/three.module.js"))};`,
  ...Object.entries(GLOBAL).map(([f, names]) =>
    `import { ${names.join(", ")} } from ${JSON.stringify(path.join(JSM, f))};`),
  `import * as BufferGeometryUtils from ${JSON.stringify(path.join(JSM, "utils/BufferGeometryUtils.js"))};`,
  `window.THREE = Object.assign({}, T, { ${Object.values(GLOBAL).flat().join(", ")}, BufferGeometryUtils });`,
].join("\n");
const global = esbuild.buildSync({
  stdin: { contents: entry, resolveDir: PKG, loader: "js" }, bundle: true, format: "iife", minify: true,
  write: false, legalComments: "none", target: "es2020",
  alias: { three: path.join(path.resolve(PKG), "build/three.module.js") },
}).outputFiles[0].text;
fs.writeFileSync(path.join(OUT, "three.global.min.js"), global);
files["three:global"] = { path: "three.global.min.js", deps: [] };
const sorted = Object.fromEntries(Object.keys(files).sort().map((k) => [k, [files[k].path, files[k].deps]]));
fs.writeFileSync(
  path.join(OUT, "manifest.js"),
  `// Generated by scripts/vendor_three.mjs: three.js ${version} (MIT, LICENSE beside it), served by Bird.\n` +
    `// spec -> [file under vendor/three/, [the specs it imports]]\n` +
    `export const THREE_VERSION = ${JSON.stringify(version)};\n` +
    `export const THREE_FILES = ${JSON.stringify(sorted, null, 0).replace(/\],"/g, '],\n  "')};\n`,
);
let bytes = 0;
for (const f of Object.values(files)) bytes += fs.statSync(path.join(OUT, f.path)).size;
console.log(JSON.stringify({ version, files: Object.keys(files).length, bytes }));
