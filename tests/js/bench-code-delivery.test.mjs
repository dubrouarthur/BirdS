import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import bench from "../../scripts/bench_code_delivery.cjs";

function temp(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "devis-test-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  return dir;
}

test("the oracle rounds the discount before subtracting it, then rounds VAT", () => {
  const lines = [{qty: 2, cents: 1895}, {qty: 3, cents: 335}];
  assert.deepEqual(bench.totals([], 0), [0, 0, 0]);
  assert.deepEqual(bench.totals(lines, 0), [4795, 959, 5754]);
  assert.deepEqual(bench.totals(lines, 10), [4315, 863, 5178]);
  assert.deepEqual(bench.totals(lines.slice(1), 10), [904, 181, 1085]);
  assert.deepEqual(bench.totals(lines, 100), [0, 0, 0]);
});

test("parse a complete euro amount, not a substring or a rounded approximation", () => {
  assert.equal(bench.amount("1 234,56 €"), 123456);
  assert.equal(bench.amount("0,00 €"), 0);
  for (const bad of ["12,3 €", "12,30", "12,30 € 22,30 €", "-12,30 €"]) assert.equal(bench.amount(bad), null);
});

test("generate two prompts without overwriting existing files", t => {
  const dir = temp(t);
  bench.make(dir);
  assert.deepEqual(fs.readdirSync(dir).sort(), ["01.txt", "02.txt"]);
  assert.match(fs.readFileSync(path.join(dir, "02.txt"), "utf8"), /rechargement/);
  assert.throws(() => bench.make(dir));
});

test("require explicit isolation and reject unexpected files and symlinks", async t => {
  const dir = temp(t);
  await assert.rejects(bench.score(dir), /isolation required/);
  assert.throws(() => bench.readStatic(dir));
  fs.writeFileSync(path.join(dir, "index.html"), "<html></html>");
  assert.equal(bench.readStatic(dir).size, 1);
  fs.writeFileSync(path.join(dir, "package.json"), "{}");
  assert.throws(() => bench.readStatic(dir));
  fs.unlinkSync(path.join(dir, "package.json"));
  fs.symlinkSync("index.html", path.join(dir, "alias.js"));
  assert.throws(() => bench.readStatic(dir));
});
