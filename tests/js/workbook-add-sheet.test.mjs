import test from "node:test";
import assert from "node:assert/strict";
import { install } from "../fixtures/fakedom.mjs";

install();
const { __test: { Viewer } } = await import("../../birds/web/static/workbook.js");

function setup(t, lang) {
  const v = new Viewer({ name: "Budget.xlsx" }, lang);
  v.sheets = [{ name: "Feuille 1" }, { name: "Sheet 1" }, { name: "PRIX" }];
  const foot = document.createElement("footer"), tabs = document.createElement("div"), add = document.createElement("button");
  foot.append(tabs, add);
  foot.isConnected = true;
  const create = document.createElement;
  t.mock.method(document, "createElement", tag => {
    const el = create(tag);
    if (tag === "input") {
      el.select = () => {};
      el.setCustomValidity = message => { el.validationMessage = message; };
      el.reportValidity = () => el.focus();
    }
    return el;
  });
  return { v, foot, tabs, add };
}

test("the new sheet has an available localized name and Escape restores the original footer and focus", t => {
  const { v, foot, tabs, add } = setup(t, "fr");
  v.addSheet(add);
  const [field] = foot.children;
  assert.equal(field.value, "Feuille 2");
  assert.equal(field.getAttribute("aria-label"), "Nom de la feuille");
  assert.equal(document.activeElement, field);
  foot.onkeydown({ key: "Escape", stopPropagation() {}, preventDefault() {} });
  assert.deepEqual(foot.children, [tabs, add]);
  assert.equal(document.activeElement, add);
});

test("invalid Excel names never commit, and a rejected edit keeps the field editable", async t => {
  const { v, foot, add } = setup(t, "en");
  const commits = [];
  v.commit = async op => { commits.push(op); return "Server refused"; };
  v.addSheet(add);
  const [field, ok, cancel] = foot.children;
  assert.equal(field.value, "Sheet 2");
  for (const name of ["", " ", "Prix", " prix ", "a/b", "A:B", "[abc]", "\\", "?", "*", "'abc", "abc'",
    "\u200b", "\u0001", "\uD800", "History", "a".repeat(32), "🦜".repeat(16)]) {
    field.value = name;
    field.dispatch("input");
    ok.click();
    assert.ok(field.validationMessage, name);
  }
  assert.deepEqual(commits, []);
  field.value = "  L'été  ";
  field.dispatch("input");
  foot.onkeydown({ key: "Enter", target: field, isComposing: true, stopPropagation() {} });
  assert.deepEqual(commits, []);
  ok.click();
  assert.ok(ok.disabled && field.disabled && cancel.disabled);
  await Promise.resolve();
  assert.deepEqual(commits, [{ op: "add_sheet", name: "L'été" }]);
  assert.equal(field.value, "  L'été  ");
  assert.equal(field.validationMessage, "Server refused");
  assert.equal(ok.disabled || field.disabled || cancel.disabled, false);
  assert.equal(document.activeElement, field);
});

test("a detached workbook cannot expose an add-sheet editor", t => {
  const { v, foot, tabs, add } = setup(t, "fr");
  v.readOnly = () => true;
  v.addSheet(add);
  assert.deepEqual(foot.children, [tabs, add]);
});
