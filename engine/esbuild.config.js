/**
 * @license
 * Copyright 2025 Google LLC
 * SPDX-License-Identifier: Apache-2.0
 */

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { writeFileSync, rmSync, readFileSync } from 'node:fs';
import { wasmLoader } from 'esbuild-plugin-wasm';
import {
  workspaceSourcePlugin,
  stripVendorHostsPlugin,
} from './bird/esbuild-plugins.js';

let esbuild;
try {
  esbuild = (await import('esbuild')).default;
} catch (_error) {
  console.warn('esbuild not available, skipping bundle step');
  process.exit(0);
}

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const require = createRequire(import.meta.url);
const pkg = require(path.resolve(__dirname, 'package.json'));

// Clean dist directory (cross-platform)
rmSync(path.resolve(__dirname, 'dist'), { recursive: true, force: true });

// Bird: the workspace packages are bundled from their TypeScript sources (no
// per-package tsc build), see bird/esbuild-plugins.js.
const birdPlugins = [workspaceSourcePlugin(__dirname), stripVendorHostsPlugin()];

/**
 * Resolve `import X from '*.wasm?binary'` imports to an inline Uint8Array.
 *
 * The `?binary` suffix is a build-time hint: at bundle time (esbuild) the WASM
 * bytes are embedded as base64 and exported as a default Uint8Array, so no
 * external vendor files are needed at runtime.  In source / transpiled mode
 * the dynamic import throws and the caller falls back to reading from
 * node_modules via `require.resolve`.
 */
const wasmBinaryPlugin = {
  name: 'wasm-binary',
  setup(build) {
    build.onResolve({ filter: /\.wasm\?binary$/ }, (args) => {
      const specifier = args.path.replace(/\?binary$/, '');
      const localRequire = createRequire(
        path.resolve(args.resolveDir || __dirname, '_dummy_.js'),
      );
      return {
        path: localRequire.resolve(specifier),
        namespace: 'wasm-binary',
      };
    });
    build.onLoad({ filter: /.*/, namespace: 'wasm-binary' }, (args) => {
      const contents = readFileSync(args.path);
      return { contents, loader: 'binary' };
    });
  },
};

// OpenCC's prebuilt converter has no license banner for esbuild to preserve.
const openccLicensePlugin = {
  name: 'opencc-license',
  setup(build) {
    build.onLoad(
      { filter: /[/\\]opencc-js[/\\]dist[/\\]esm[/\\]t2cn\.js$/ },
      ({ path: source }) => {
        const packageDir = path.resolve(path.dirname(source), '../..');
        const license = readFileSync(path.join(packageDir, 'LICENSE'), 'utf8');
        const notices = readFileSync(
          path.join(packageDir, 'THIRD_PARTY_LICENSES.md'),
          'utf8',
        );
        return {
          contents:
            '/** @license opencc-js\n' +
            (license + '\n' + notices).replaceAll('*/', '* /') +
            '\n*/\n' +
            readFileSync(source, 'utf8'),
          loader: 'js',
        };
      },
    );
  },
};

// Bird: the OpenTelemetry SDK and its exporters were removed from the engine,
// so the upstream sdk-node exporter stub plugin is gone with them.

const syncFileEncodingTreeShakePlugin = {
  name: 'sync-file-encoding-tree-shake',
  setup(build) {
    build.onResolve(
      { filter: /^\.\/services\/sync-file-encoding\.js$/ },
      (args) => {
        if (
          !/[\\/]packages[\\/]core[\\/](?:src|dist[\\/]src)[\\/]index\.(?:ts|js)$/.test(
            args.importer,
          )
        ) {
          return null;
        }
        const sourceExtension = args.importer.endsWith('.ts') ? '.ts' : '.js';
        return {
          path: path.resolve(
            args.resolveDir,
            args.path.replace(/\.js$/, sourceExtension),
          ),
          sideEffects: false,
        };
      },
    );
  },
};

const external = [
  '@lydell/node-pty',
  'node-pty',
  '@lydell/node-pty-darwin-arm64',
  '@lydell/node-pty-darwin-x64',
  '@lydell/node-pty-linux-arm64',
  '@lydell/node-pty-linux-x64',
  '@lydell/node-pty-win32-arm64',
  '@lydell/node-pty-win32-x64',
  '@teddyzhu/clipboard',
  '@teddyzhu/clipboard-darwin-arm64',
  '@teddyzhu/clipboard-darwin-x64',
  '@teddyzhu/clipboard-linux-x64-gnu',
  '@teddyzhu/clipboard-linux-arm64-gnu',
  '@teddyzhu/clipboard-win32-x64-msvc',
  '@teddyzhu/clipboard-win32-arm64-msvc',
  'sharp',
];

// Name of the directory under `dist/` that esbuild emits shared chunks into.
// MUST stay in sync with `BUNDLE_CHUNK_DIR` in
// `packages/core/src/utils/bundlePaths.ts`, whose `resolveBundleDir` helper
// strips this exact segment when modules look up sibling assets at runtime.
// Renaming here without renaming there silently breaks bundled-binary lookup
// in skill-manager / ripgrepUtils / i18n / extensions/new.
const BUNDLE_CHUNK_DIR = 'chunks';

const mainBuild = esbuild.build({
  entryPoints: {
    cli: 'packages/cli/src/cli.ts',
    'execution-worker': 'packages/core/src/services/execution-worker-main.ts',
  },
  bundle: true,
  outdir: 'dist',
  entryNames: '[name]',
  chunkNames: `${BUNDLE_CHUNK_DIR}/[name]-[hash]`,
  splitting: true,
  platform: 'node',
  format: 'esm',
  target: 'node22',
  external,
  packages: 'bundle',
  inject: [path.resolve(__dirname, 'scripts/esbuild-shims.js')],
  banner: {
    js: `// Force strict mode and setup for ESM
"use strict";`,
  },
  alias: {
    'is-in-ci': path.resolve(__dirname, 'packages/cli/src/patches/is-in-ci.ts'),
    'jsonc-parser': require.resolve('jsonc-parser/lib/esm/main.js'),
    '@qwen-code/web-templates': path.resolve(
      __dirname,
      'packages/web-templates/src/index.ts',
    ),
    // Resolve to userland punycode instead of deprecated node:punycode built-in
    punycode: require.resolve('punycode/'),
  },
  define: {
    'process.env.CLI_VERSION': JSON.stringify(pkg.version),
    // react-reconciler ≥0.33 (ink 7) gates its dev build behind NODE_ENV
    // and calls performance.measure() on every render, leaking
    // PerformanceMeasure objects into the global measureEntryBuffer.
    // Setting production here tree-shakes the entire dev build (~15k lines).
    'process.env.NODE_ENV': JSON.stringify('production'),
    // Make global available for compatibility
    global: 'globalThis',
    // Redirect free __dirname/__filename references to the shim so that
    // vendored libraries that emit their own `var __dirname` locals don't
    // collide with our injected bindings when code-splitting is enabled.
    //
    // CONTRIBUTOR WARNING: this rewrite applies to *all* source files, so
    // any bare `__dirname` / `__filename` in our own code resolves to the
    // shim chunk's on-disk location (i.e. `dist/chunks/`), NOT the source
    // file's own directory. To get a per-file path, declare a local shadow
    // at the top of the module:
    //
    //   import { fileURLToPath } from 'node:url';
    //   const __filename = fileURLToPath(import.meta.url);
    //   const __dirname  = path.dirname(__filename);
    //
    // esbuild leaves the local binding alone (it's a declared identifier,
    // not a free reference). For sibling-asset lookups in modules that may
    // be hoisted into a shared chunk, prefer
    // `resolveBundleDir(import.meta.url)` from
    // `packages/core/src/utils/bundlePaths.ts` — it both produces a
    // per-file path and strips the chunk segment when the module ends up
    // under `dist/chunks/`.
    __dirname: '__qwen_dirname',
    __filename: '__qwen_filename',
  },
  loader: { '.node': 'file' },
  plugins: [
    ...birdPlugins,
    syncFileEncodingTreeShakePlugin,
    wasmBinaryPlugin,
    openccLicensePlugin,
    wasmLoader({ mode: 'embedded' }),
  ],
  metafile: true,
  write: true,
  keepNames: true,
  minifyWhitespace: true,
});

// Worker entries must be self-contained files beside cli.js, included in
// both package layouts, because worker_threads cannot reuse the main chunks.
const workerBuild = esbuild.build({
  entryPoints: {
    fzfWorker: 'packages/core/src/utils/filesearch/fzfWorker.ts',
    'glob-search-worker': 'packages/core/src/tools/glob-search-worker.ts',
    'mod-worker': 'packages/core/src/mods/mod-worker.ts',
  },
  bundle: true,
  outdir: 'dist',
  platform: 'node',
  format: 'esm',
  target: 'node22',
  external,
  packages: 'bundle',
  plugins: birdPlugins,
  // Bundled CJS dependencies need the same require()-shim the main bundle uses for
  // CJS interop in ESM output.
  inject: [path.resolve(__dirname, 'scripts/esbuild-shims.js')],
  define: {
    __dirname: '__qwen_dirname',
    __filename: '__qwen_filename',
  },
  banner: {
    js: `"use strict";`,
  },
  write: true,
  keepNames: true,
});

const codeModeHostBuild = esbuild.build({
  entryPoints: ['packages/core/src/code-mode/host.ts'],
  bundle: true,
  outfile: 'dist/codeModeHost.js',
  platform: 'node',
  format: 'esm',
  target: 'node22',
  packages: 'bundle',
  plugins: birdPlugins,
  inject: [path.resolve(__dirname, 'scripts/esbuild-shims.js')],
  banner: { js: `"use strict";` },
  write: true,
  keepNames: true,
});

const sandboxWorkersBuild = esbuild.build({
  entryPoints: {
    sandboxBwrapRelay: 'packages/core/src/sandbox/bwrap-relay.ts',
    sandboxLandlockRelay: 'packages/core/src/sandbox/landlock-relay.ts',
    sandboxFileWorker: 'packages/core/src/sandbox/file-worker.ts',
  },
  bundle: true,
  plugins: birdPlugins,
  outdir: 'dist',
  platform: 'node',
  format: 'esm',
  target: 'node22',
});

// Bird: the external-memory (mem0) bundle was removed.

Promise.all([
  mainBuild,
  workerBuild,
  codeModeHostBuild,
  sandboxWorkersBuild,
])
  .then(([{ metafile }]) => {
    // Bird: the main bundle's metafile is always kept beside dist/ (not in it):
    // build.sh reads it for the manifest (bundled packages and their inputs).
    writeFileSync(
      path.resolve(__dirname, 'esbuild-meta.json'),
      JSON.stringify(metafile),
    );
  })
  .catch((error) => {
    console.error('esbuild build failed:', error);
    process.exitCode = 1;
  });
