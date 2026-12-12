/**
 * @license
 * Copyright 2026 Bird Models
 * SPDX-License-Identifier: Apache-2.0
 *
 * Bird's esbuild plugins for the engine build (engine/build.sh, never run on
 * Bird's server):
 *
 * - workspaceSourcePlugin: the workspace packages (`@qwen-code/*` names kept
 *   as internal module ids) resolve to their TypeScript sources through their
 *   package.json "exports" (dist/X.js -> X.ts), so the bundle is built straight
 *   from engine/packages without a per-package tsc build.
 * - stripVendorHostsPlugin: a few third-party packages carry a vendor default
 *   endpoint (used only when no base URL is configured). Bird's engine always
 *   passes the relay's URL and fails closed without one; the defaults are
 *   rewritten to an address that cannot resolve (RFC 6761 `.invalid`), so the
 *   bundle names no vendor host at all.
 */

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';

const EXTS = ['.ts', '.tsx', '.mts', '.js', '.mjs', '.cjs', '.json'];

function findPackages(root) {
  const out = new Map();
  const walk = (dir, depth) => {
    if (depth > 3) return;
    let entries;
    try {
      entries = readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of entries) {
      if (!e.isDirectory()) continue;
      if (['node_modules', 'dist', 'src', '.git'].includes(e.name)) continue;
      const d = path.join(dir, e.name);
      const pj = path.join(d, 'package.json');
      if (existsSync(pj)) {
        try {
          const pkg = JSON.parse(readFileSync(pj, 'utf8'));
          if (pkg.name) out.set(pkg.name, { dir: d, pkg });
        } catch {
          // not a package
        }
      }
      walk(d, depth + 1);
    }
  };
  walk(path.join(root, 'packages'), 0);
  return out;
}

function fileCandidates(base) {
  const stem = base.replace(/\.(js|mjs|cjs|jsx)$/, '');
  const c = EXTS.map((e) => stem + e);
  c.push(base);
  for (const e of EXTS) c.push(path.join(base, 'index' + e));
  return c;
}

function resolveFile(base) {
  for (const c of fileCandidates(base)) {
    try {
      if (statSync(c).isFile()) return c;
    } catch {
      // next
    }
  }
  return null;
}

function exportTarget(pkg, sub) {
  const key = sub ? './' + sub : '.';
  const exp = pkg.exports;
  const pick = (v) =>
    typeof v === 'string' ? v : v && (v.import || v.default || v.require);
  if (exp && typeof exp === 'object') {
    if (exp[key] !== undefined) return pick(exp[key]);
    for (const [k, v] of Object.entries(exp)) {
      if (k.endsWith('/*') && key.startsWith(k.slice(0, -1))) {
        const t = pick(v);
        return t ? t.replace('*', key.slice(k.length - 1)) : null;
      }
    }
  }
  if (!sub) return pkg.main || 'index.js';
  return sub;
}

export function workspaceSourcePlugin(root) {
  const packages = findPackages(root);
  return {
    name: 'bird-workspace-source',
    setup(build) {
      build.onResolve({ filter: /^@qwen-code\// }, (args) => {
        const parts = args.path.split('/');
        const name = parts.slice(0, 2).join('/');
        const sub = parts.slice(2).join('/');
        const ent = packages.get(name);
        if (!ent) return null;
        const t = String(exportTarget(ent.pkg, sub) || '').replace(/^\.\//, '');
        const cands = [];
        if (t.startsWith('dist/src/')) cands.push('src/' + t.slice(9));
        if (t.startsWith('dist/')) cands.push(t.slice(5), 'src/' + t.slice(5));
        cands.push(t);
        for (const c of cands) {
          const r = resolveFile(path.join(ent.dir, c));
          if (r) return { path: r };
        }
        return {
          errors: [{ text: `Bird: no source for workspace module ${args.path}` }],
        };
      });
    },
  };
}

// package-relative file -> [[from, to], ...] (each `from` must be found)
const VENDOR_DEFAULTS = [
  {
    file: /[/\\]node_modules[/\\]openai[/\\](?:src[/\\])?(?:client|index)\.(?:m?js|ts)$/,
    pairs: [['https://api.openai.com/v1', 'https://no-base-url.invalid/v1']],
  },
];

export function stripVendorHostsPlugin() {
  return {
    name: 'bird-strip-vendor-hosts',
    setup(build) {
      build.onLoad({ filter: /[/\\]node_modules[/\\]openai[/\\]/ }, (args) => {
        const rule = VENDOR_DEFAULTS.find((r) => r.file.test(args.path));
        if (!rule) return null;
        let src = readFileSync(args.path, 'utf8');
        let changed = false;
        for (const [from, to] of rule.pairs) {
          if (src.includes(from)) {
            src = src.split(from).join(to);
            changed = true;
          }
        }
        if (!changed) return null;
        return {
          contents: src,
          loader: args.path.endsWith('.ts') ? 'ts' : 'js',
          resolveDir: path.dirname(args.path),
        };
      });
    },
  };
}
