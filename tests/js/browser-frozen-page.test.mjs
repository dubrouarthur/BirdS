// A page that blocks its main thread must not hold the browser service: every evaluate has its own
// timeout and the context is closed anyway (security review, 2026-12-10).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(import.meta.url);
let chromium;
try {
  ({ chromium } = require("playwright"));
} catch {
  chromium = null;
}
const { within, dispose } = require("../../deploy/browser/server.cjs");

test("a frozen page gives a timeout, and its context still closes", { skip: !chromium }, async () => {
  const b = await chromium.launch();
  try {
    const context = await b.newContext();
    const page = await context.newPage();
    await page.setContent("<p>x</p><script>setTimeout(() => { for (;;) {} }, 50)</script>");
    await new Promise((r) => setTimeout(r, 300));
    const t0 = Date.now();
    await assert.rejects(within(page.evaluate(() => document.body.innerText), 1000), (e) => e.code === "timeout");
    assert.ok(Date.now() - t0 < 3000);
    const t1 = Date.now();
    await dispose(context);
    assert.ok(Date.now() - t1 < 7000, "the context closes despite the frozen page");
  } finally {
    await b.close();
  }
});
