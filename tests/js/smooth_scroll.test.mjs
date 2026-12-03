// Scrolls started from code respect « prefers-reduced-motion » (UX audit 03/12/2026): an explicit
// `behavior: "smooth"` overrides the stylesheet's reduced-motion rule, so every one goes through core.js smooth().
// Run: node --test tests/js/*.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const STATIC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "birds", "web", "static");

test("no literal behavior: \"smooth\" in the front's scripts", () => {
  const bad = [];
  for (const f of fs.readdirSync(STATIC).filter((n) => n.endsWith(".js"))) {
    const text = fs.readFileSync(path.join(STATIC, f), "utf8");
    text.split("\n").forEach((line, i) => {
      if (/behavior:\s*["']smooth["']/.test(line)) bad.push(`${f}:${i + 1}`);
    });
  }
  assert.deepEqual(bad, []);
});

test("smooth() is « auto » when the person asked for less motion", async () => {
  const saved = globalThis.matchMedia;
  try {
    const { smooth } = await import("../../birds/web/static/core.js");
    globalThis.matchMedia = (q) => ({ matches: /reduce/.test(q) });
    assert.equal(smooth(), "auto");
    globalThis.matchMedia = () => ({ matches: false });
    assert.equal(smooth(), "smooth");
  } finally {
    globalThis.matchMedia = saved;
  }
});
